"""Native controller contracts without contacting an adb device."""
import argparse
import importlib.util
import io
from pathlib import Path
import os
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
            max_timeout_seconds=30, wait_timeout_seconds=0, poll_seconds=1))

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
            ("acquire", "--token-file", ""),
            ("acquire",), ("renew",), ("release",),
        ]
        for arguments in cases:
            with self.subTest(arguments=arguments), patch.object(sys, "argv", [str(ENTRY), *arguments]), \
                    patch.object(sys, "stderr", io.StringIO()), patch.object(module, "Controller") as controller:
                with self.assertRaises(SystemExit) as error:
                    module.main()
                self.assertEqual(error.exception.code, 2)
                controller.assert_not_called()

    def test_explicit_shell_command_path(self):
        with tempfile.TemporaryDirectory(prefix='lease command ') as directory:
            entry = Path(directory) / 'adb'
            entry.write_text('#!/usr/bin/env bash\nexit 17\n', encoding='utf-8', newline='\n')
            entry.chmod(0o755)
            command = module.host_command([str(entry)])
            self.assertEqual(subprocess.run(command).returncode, 17)

    def test_publication_failure_retains_token_when_remote_delete_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(directory)
            with patch.object(controller, "connected"), patch.object(controller, "shell", return_value=subprocess.CompletedProcess([], 0)), \
                 patch.object(controller, "publish", side_effect=module.LeaseError("publication failed", 2)), \
                 patch.object(controller, "remove", return_value=False):
                with self.assertRaises(module.LeaseError):
                    controller.acquire()
            self.assertTrue(controller.token_file.read_text().strip())

    def test_python_shebang_preserves_arguments(self):
        with tempfile.TemporaryDirectory(prefix="lease script ") as directory:
            entry = Path(directory) / "python-entry"
            interpreter = "python" if os.name == "nt" else "python3"
            entry.write_text(f"#!/usr/bin/env {interpreter}\nimport sys\n"
                             "assert sys.argv[1:] == ['space quote \" $value', '']\n"
                             "sys.exit(17)\n", encoding="utf-8", newline="\n")
            entry.chmod(0o755)
            self.assertEqual(subprocess.run(module.host_command(
                [str(entry), 'space quote " $value', ''])).returncode, 17)


if __name__ == "__main__":
    unittest.main()
