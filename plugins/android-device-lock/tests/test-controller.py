"""Native controller contracts without contacting an adb device."""
import argparse
import importlib.util
import io
from pathlib import Path
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ENTRY = Path(__file__).resolve().parents[1] / "scripts/adb-device-lock.py"
spec = importlib.util.spec_from_file_location("lease_controller", ENTRY)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ControllerTests(unittest.TestCase):
    def controller(self, directory):
        return module.Controller(argparse.Namespace(lock_path="/data/local/tmp/test.lock.d", serial="fixture",
            token_file=str(Path(directory) / "owner.token"), project_dir="fixture", test_name="quoted ' 名称",
            max_timeout_seconds=60, wait_timeout_seconds=0, poll_seconds=1, no_sync=False))

    def test_metadata_import_has_no_cli_side_effects(self):
        self.assertTrue(callable(module.metadata.decode))

    def test_native_entry_lists_only_lease_operations(self):
        result = subprocess.run([sys.executable, str(ENTRY), "--help"], capture_output=True, text=True, check=True)
        self.assertIn("{acquire,renew,release}", result.stdout)

    def test_invalid_invocations_fail_before_contacting_device(self):
        token = ("--token-file", "owner.token")
        cases = [
            ("run", *token, "--", "fixture"),
            ("acquire", *token, "--", "fixture"),
            ("acquire", *token, "--lock-path", "/data/local/tmp/../other"),
            ("acquire", *token, "--poll-seconds", "0"),
            *((mode, *token, "--max-timeout-seconds", seconds)
              for mode in ("acquire", "renew") for seconds in ("1", "2", "59")),
            ("acquire", "--token-file", ""),
            ("acquire", *token, "--no"),
            ("acquire",), ("renew",), ("release",),
        ]
        for arguments in cases:
            with self.subTest(arguments=arguments), patch.object(sys, "argv", [str(ENTRY), *arguments]), \
                    patch.object(sys, "stderr", io.StringIO()), patch.object(module, "Controller") as controller:
                with self.assertRaises(SystemExit) as error:
                    module.main()
                self.assertEqual(error.exception.code, 2)
                controller.assert_not_called()

    def test_publication_expired_before_success(self):
        for operation in ("acquire", "renew"):
            for no_sync in (False, True):
                with self.subTest(operation=operation, no_sync=no_sync), tempfile.TemporaryDirectory() as directory:
                    controller = self.controller(directory)
                    controller.args.no_sync = no_sync
                    if operation == "renew":
                        controller.token_file.write_text("fixture", encoding="utf-8")
                    now = 100
                    commands = []

                    def adb(*args, capture=False):
                        nonlocal now
                        commands.append(args)
                        if args == ("shell", "sync") or (no_sync and args[-1].startswith("rmdir ")):
                            now = 160
                        return subprocess.CompletedProcess(args, 0, "present")

                    with patch.object(module.time, "time", side_effect=lambda: now), \
                            patch.object(controller, "adb", side_effect=adb), \
                            patch.object(controller, "read", return_value={"owner_token": "fixture"}), \
                            patch.object(controller, "publish") as publish, patch.object(sys, "stderr", io.StringIO()) as log:
                        with self.assertRaisesRegex(module.LeaseError, "Lease expired") as error:
                            getattr(controller, operation)()
                        self.assertEqual(error.exception.status, 2)
                        publish.assert_called_once()
                        record = publish.call_args.args[0]
                        self.assertEqual(record["expires_at_epoch"], 160)
                        self.assertEqual(controller.token_file.read_text().strip(), record["owner_token"])
                        self.assertEqual(commands.count(("shell", "sync")), int(not no_sync))
                        self.assertFalse(any(cmd[-1].startswith("rm -rf") for cmd in commands))
                        self.assertEqual(log.getvalue(), "")

    def test_token_created_by_another_caller_while_waiting(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(directory)

            def shell(command):
                if command == "mkdir " + controller.path:
                    controller.token_file.write_text("other", encoding="utf-8")
                return subprocess.CompletedProcess([], 0)

            with patch.object(controller, "connected"), patch.object(controller, "shell", side_effect=shell) as remote, \
                    patch.object(controller, "publish") as publish:
                with self.assertRaisesRegex(module.LeaseError, "already exists"):
                    controller.acquire()
                self.assertEqual(controller.token_file.read_text(), "other")
                publish.assert_not_called()
                self.assertEqual([call.args[0] for call in remote.call_args_list[-2:]],
                                 ["rm -rf " + controller.path, "rmdir " + controller.path + ".guard"])

    def test_non_retryable_error_with_status_one_stops_acquisition(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(directory)
            with patch.object(controller, "connected"), patch.object(controller, "guard", side_effect=module.LeaseError("stop")):
                with self.assertRaisesRegex(module.LeaseError, "^stop$"):
                    controller.acquire()

    def test_rollback_adb_error_preserves_publication_failure_or_cancellation(self):
        for error in (module.LeaseError("publication failed", 2), module.Cancelled(signal.SIGINT)):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as directory:
                controller = self.controller(directory)
                with patch.object(controller, "connected"), patch.object(sys, "stderr", io.StringIO()) as output, \
                        patch.object(controller, "shell", return_value=subprocess.CompletedProcess([], 0)), \
                        patch.object(controller, "publish", side_effect=error), \
                        patch.object(controller, "remove", side_effect=module.LeaseError("Failed to start ADB shell", 2)):
                    with self.assertRaises(type(error)) as caught:
                        controller.acquire()
                    self.assertEqual(caught.exception.status, error.status)
                    message = output.getvalue() if isinstance(error, module.Cancelled) else str(caught.exception)
                    self.assertIn("Failed to roll back remote lease", message)
                    self.assertIn("Failed to start ADB shell", message)
                    if isinstance(error, module.LeaseError):
                        self.assertIn("publication failed", message)
                self.assertTrue(controller.token_file.read_text().strip())

    def test_local_rollback_error_preserves_publication_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(directory)
            with patch.object(controller, "connected"), patch.object(controller, "shell", return_value=subprocess.CompletedProcess([], 0)), \
                    patch.object(controller, "publish", side_effect=module.LeaseError("publication failed", 2)), \
                    patch.object(Path, "unlink", side_effect=PermissionError):
                with self.assertRaisesRegex(module.LeaseError, "publication failed.*local owner token"):
                    controller.acquire()
            self.assertTrue(controller.token_file.exists())

    def test_success_follows_guard_cleanup(self):
        for operation, message in (("renew", "Renewed"), ("release", "Released")):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as directory:
                controller = self.controller(directory)
                controller.token_file.write_text("fixture", encoding="utf-8")
                output = io.StringIO()
                at_cleanup = []

                def adb(*args, capture=False):
                    if args[0] == "shell" and args[1].startswith(("rmdir ", "sync")):
                        at_cleanup.append((args[1].split()[0], output.getvalue(), controller.token_file.exists()))
                    return subprocess.CompletedProcess(args, 0, "present\n")

                with patch.object(controller, "adb", side_effect=adb), patch.object(sys, "stderr", output), \
                        patch.object(controller, "read", return_value={"owner_token": "fixture"}), \
                        patch.object(controller, "publish"):
                    getattr(controller, operation)()
                self.assertEqual(at_cleanup, [("rmdir", "", True), ("sync", "", True)])
                self.assertEqual(output.getvalue().strip(), f"{message} Android device lock")
                self.assertEqual(controller.token_file.exists(), operation == "renew")

    def test_local_cleanup_failure_does_not_report_release_success(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(directory)
            with patch.object(controller, "adb", return_value=subprocess.CompletedProcess([], 0, "present\n")), \
                    patch.object(controller, "owned_record"), patch.object(Path, "unlink", side_effect=PermissionError), \
                    patch.object(sys, "stderr", io.StringIO()) as output:
                with self.assertRaisesRegex(module.LeaseError, "Failed to remove local owner token file"):
                    controller.release()
                self.assertNotIn("Released Android device lock", output.getvalue())

    def test_timeout_reports_last_reason_when_contention_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(directory)
            controller.args.wait_timeout_seconds = 1
            errors = [module.RetryableLeaseError("Mutation guard exists"), module.RetryableLeaseError("Active lease")]
            with patch.object(controller, "connected"), patch.object(controller, "guard", side_effect=errors), \
                    patch.object(module.time, "monotonic", side_effect=[0, 0, 1]), \
                    patch.object(module.time, "sleep"), patch.object(sys, "stderr", io.StringIO()) as output:
                with self.assertRaisesRegex(module.LeaseError, "Timed out.*Last reason: Active lease"):
                    controller.acquire()
                self.assertIn("Mutation guard exists", output.getvalue())

    def test_cancelled_publication_rolls_back_before_releasing_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(directory)
            with patch.object(controller, "connected"), \
                    patch.object(controller, "shell", return_value=subprocess.CompletedProcess([], 0)) as shell, \
                    patch.object(controller, "publish", side_effect=module.Cancelled(signal.SIGINT)):
                with self.assertRaises(module.Cancelled) as error:
                    controller.acquire()
                self.assertEqual(error.exception.status, 128 + signal.SIGINT)
                self.assertFalse(controller.token_file.exists())
                self.assertEqual([call.args[0] for call in shell.call_args_list[-2:]],
                                 ["rm -rf " + controller.path, "rmdir " + controller.path + ".guard"])

    def test_guard_cleanup_failure_preserves_cancellation(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(directory)
            created = subprocess.CompletedProcess([], 0)
            failed = subprocess.CompletedProcess([], 1)
            with patch.object(controller, "shell", side_effect=[created, failed]), \
                    patch.object(sys, "stderr", io.StringIO()) as output:
                with self.assertRaises(module.Cancelled) as error:
                    with controller.guard():
                        raise module.Cancelled(signal.SIGINT)
                self.assertEqual(error.exception.status, 128 + signal.SIGINT)
                self.assertIn("Failed to remove mutation guard", output.getvalue())

    def test_adb_shebang_preserves_arguments(self):
        with tempfile.TemporaryDirectory(prefix="lease script ") as directory:
            entry = Path(directory) / "adb"
            interpreter = "python" if os.name == "nt" else "python3"
            entry.write_text(f"#!/usr/bin/env {interpreter}\nimport sys\n"
                             "assert sys.argv[1:] == ['space quote \" $value', '']\n"
                             "sys.exit(17)\n", encoding="utf-8", newline="\n")
            entry.chmod(0o755)
            with patch.dict(os.environ, {"PATH": directory + os.pathsep + os.environ["PATH"]}):
                command = module.adb_command() + ['space quote " $value', '']
                self.assertEqual(subprocess.run(command).returncode, 17)


if __name__ == "__main__":
    unittest.main()
