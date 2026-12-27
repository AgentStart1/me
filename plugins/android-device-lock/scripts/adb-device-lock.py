#!/usr/bin/env python3
"""Host lease owner; all remote mutations use the shared device-side guard."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from string import Template
import uuid

MIN_LEASE_SECONDS = 60

spec = importlib.util.spec_from_file_location("lock_metadata", Path(__file__).with_name("lock-metadata.py"))
metadata = importlib.util.module_from_spec(spec)
spec.loader.exec_module(metadata)


class LeaseError(Exception):
    def __init__(self, message, status=1):
        super().__init__(message)
        self.status = status


class RetryableLeaseError(LeaseError):
    """Acquisition may retry this observation before publishing a lease."""


class Cancelled(Exception):
    def __init__(self, number):
        self.status = 128 + number


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def adb_command():
    """Honor a PATH-provided adb script under Git Bash on Windows."""
    if os.name == "nt":
        for directory in os.get_exec_path():
            script = Path(directory) / "adb"
            if script.is_file():
                with script.open("rb") as source:
                    if source.read(2) == b"#!":
                        return [shutil.which("bash") or "bash", "-c", 'exec "$@"', "adb", str(script)]
                break
            if script.with_suffix(".exe").is_file():
                break
    return ["adb"]


class Controller:
    def __init__(self, args):
        self.args = args
        self.path = args.lock_path
        self.record_path = self.path + "/lock.json"
        self.token_file = Path(args.token_file)
        self.adb_args = ["-s", args.serial] if args.serial else []

    def adb(self, *args, capture=False):
        try:
            return subprocess.run(adb_command() + self.adb_args + list(args), env={**os.environ, "MSYS_NO_PATHCONV": "1"},
                                  stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
        except OSError as error:
            raise LeaseError(f"Failed to start ADB {args[0]}", 2) from error

    def shell(self, command, capture=False):
        return self.adb("shell", command, capture=capture)

    def connected(self):
        if self.adb("get-state").returncode:
            raise LeaseError("ADB device is unavailable")

    def exists(self, path, label):
        # A nonzero adb exit alone cannot distinguish a missing path from a disconnect.
        result = self.shell(f"if [ -e {shlex.quote(path)} ]; then echo present; else echo absent; fi",
                            capture=True)
        state = result.stdout.strip()
        if result.returncode or state not in ("present", "absent"):
            raise RetryableLeaseError(f"ADB failed to check {label}")
        return state == "present"

    def read(self):
        result = self.shell("cat " + shlex.quote(self.record_path) + " 2>/dev/null", capture=True)
        if result.returncode:
            if not self.exists(self.record_path, "lease metadata"):
                raise RetryableLeaseError("Lease metadata is missing")
            raise RetryableLeaseError("ADB failed to read lease metadata")
        try:
            return metadata.decode(result.stdout)
        except (ValueError, TypeError) as error:
            raise RetryableLeaseError("Lease metadata is invalid") from error

    def remove(self):
        return self.shell("rm -rf " + shlex.quote(self.path)).returncode == 0

    @contextmanager
    def guard(self):
        guard = self.path + ".guard"
        if self.shell("mkdir " + shlex.quote(guard)).returncode:
            if self.exists(guard, "mutation guard"):
                raise RetryableLeaseError("Mutation guard exists")
            raise RetryableLeaseError("ADB failed to create mutation guard. Guard absent on recheck")
        failure = None
        try:
            yield
        except (OSError, LeaseError, Cancelled) as error:
            failure = error
            raise
        finally:
            try:
                removed = self.shell("rmdir " + shlex.quote(guard)).returncode == 0
            except LeaseError:
                removed = False
            if not removed:
                message = "Failed to remove mutation guard via ADB. Inspect before recovery"
                # Preserve cancellation, but never retry acquisition after uncertain cleanup.
                if isinstance(failure, Cancelled):
                    print(message, file=sys.stderr)
                elif failure is not None:
                    raise LeaseError(f"{failure}. {message}", 2) from failure
                else:
                    raise LeaseError(message, 2)

    def sync_device(self, outcome):
        # The guard must already be gone. A failed sync cannot roll back the mutation.
        if self.args.no_sync:
            return
        try:
            synced = self.shell("sync").returncode == 0
        except LeaseError:
            synced = False
        if not synced:
            raise LeaseError(f"{outcome}. Device sync failed. Persistence unconfirmed", 2)

    def finish_publication(self, outcome, expires_at):
        self.sync_device(outcome)
        # Another caller may already have taken over. Never roll back after leaving the guard.
        if time.time() >= expires_at:
            raise LeaseError(f"{outcome}. Lease expired before completion. Owner token retained", 2)

    def publish(self, record):
        metadata.validate(record)
        template = Template(Path(__file__).with_name("lock.json.template").read_text(encoding="utf-8"))
        content = template.substitute({key: json.dumps(value, ensure_ascii=True) for key, value in record.items()})
        metadata.decode(content)
        with tempfile.TemporaryDirectory(prefix="android-lease-") as directory:
            source = Path(directory) / "lock.json"
            source.write_text(content, encoding="utf-8")
            if self.adb("push", str(source), self.record_path + ".tmp").returncode:
                raise LeaseError("Failed to upload lease metadata", 2)
            if self.shell("mv " + shlex.quote(self.record_path + ".tmp") + " " + shlex.quote(self.record_path)).returncode:
                raise LeaseError("Failed to publish lease metadata", 2)

    def rollback_acquisition(self, created_token):
        # Keep the recovery token unless remote cleanup is confirmed.
        try:
            removed = self.remove()
        except LeaseError as error:
            raise LeaseError(f"Failed to roll back remote lease. {error}", 2) from error
        if not removed:
            raise LeaseError("Failed to roll back remote lease. Inspect the lease directory before retrying", 2)
        if created_token:
            try:
                self.token_file.unlink(missing_ok=True)
            except OSError as error:
                raise LeaseError("Remote lease rolled back. Failed to remove local owner token file", 2) from error

    def acquire(self):
        if self.token_file.exists():
            raise LeaseError("Owner token file already exists. Use a new path", 2)
        self.connected()
        requested = utc_now()
        token = uuid.uuid4().hex
        deadline = time.monotonic() + self.args.wait_timeout_seconds
        last_reason = None
        while True:
            try:
                with self.guard():
                    if self.shell("mkdir " + shlex.quote(self.path)).returncode:
                        if not self.exists(self.path, "lease directory"):
                            raise RetryableLeaseError("ADB failed to create lease directory")
                        record = self.read()
                        if record["expires_at_epoch"] > int(time.time()):
                            raise RetryableLeaseError("Active lease")
                        if not self.remove() or self.shell("mkdir " + shlex.quote(self.path)).returncode:
                            raise LeaseError("Failed to replace expired lease", 2)
                    created_token = False
                    try:
                        # The path can become occupied while we wait for the device.
                        with self.token_file.open("x", encoding="utf-8") as stream:
                            created_token = True
                            stream.write(token + "\n")
                        expires_at = int(time.time()) + self.args.max_timeout_seconds
                        self.publish(dict(project_dir=self.args.project_dir, test_name=self.args.test_name,
                                          requested_at_utc=requested, acquired_at_utc=utc_now(),
                                          max_timeout_seconds=self.args.max_timeout_seconds,
                                          expires_at_epoch=expires_at,
                                          host=socket.gethostname(), pid=os.getpid(), adb_serial=self.args.serial,
                                          lock_path=self.path, owner_token=token))
                    except (OSError, LeaseError, Cancelled) as error:
                        try:
                            self.rollback_acquisition(created_token)
                        except LeaseError as cleanup:
                            if isinstance(error, Cancelled):
                                print(cleanup, file=sys.stderr)
                            else:
                                raise LeaseError(f"{error}. {cleanup}", 2) from error
                        if not created_token and isinstance(error, FileExistsError):
                            raise LeaseError("Owner token file already exists. Use a new path", 2) from error
                        raise
                break
            except RetryableLeaseError as error:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise LeaseError(f"Timed out waiting for Android device lock. Last reason: {error}") from error
                if str(error) != last_reason:
                    last_reason = str(error)
                    print(f"Waiting for Android device lock. Reason: {last_reason}", file=sys.stderr)
                time.sleep(min(self.args.poll_seconds, remaining))
        self.finish_publication("Lease published", expires_at)
        print("Acquired Android device lock", file=sys.stderr)

    def owned_record(self):
        try:
            expected = self.token_file.read_text(encoding="utf-8").rstrip("\r\n")
        except (OSError, UnicodeError) as error:
            raise LeaseError("Cannot read local owner token file", 2) from error
        record = self.read()
        if record["owner_token"] != expected:
            raise LeaseError("Refusing mutation: owner token does not match")
        return record

    def renew(self):
        self.connected()
        with self.guard():
            if not self.exists(self.path, "lease directory"):
                raise LeaseError("No Android device lock exists")
            record = self.owned_record()
            record.update(max_timeout_seconds=self.args.max_timeout_seconds,
                          expires_at_epoch=int(time.time()) + self.args.max_timeout_seconds,
                          adb_serial=self.args.serial, lock_path=self.path)
            self.publish(record)
        self.finish_publication("Renewal published", record["expires_at_epoch"])
        print("Renewed Android device lock", file=sys.stderr)

    def release(self):
        self.connected()
        with self.guard():
            exists = self.exists(self.path, "lease directory")
            if exists:
                self.owned_record()
                if not self.remove():
                    raise LeaseError("Failed to delete Android device lock; owner token retained for recovery")

        # Retrying release can confirm persistence even when the lease is already gone.
        self.sync_device("Lease deleted" if exists else "Lease already absent")
        if not exists:
            print("No Android device lock exists. Local token file left unchanged.", file=sys.stderr)
            return
        try:
            self.token_file.unlink(missing_ok=True)
        except OSError as error:
            raise LeaseError("Lease and guard removed. Failed to remove local owner token file", 2) from error
        print("Released Android device lock", file=sys.stderr)


def cancellation_signals():
    return [signal.SIGINT, signal.SIGTERM] + ([signal.SIGBREAK] if hasattr(signal, "SIGBREAK") else [])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("acquire", "renew", "release"))
    parser.add_argument("--token-file", required=True, help="private owner token path for this lease")
    parser.add_argument("--no-sync", action="store_true", help="skip device-wide sync after guard cleanup")
    for name, default in (("serial", ""), ("lock-path", "/data/local/tmp/android-device-test.lock.d"),
                          ("project-dir", os.getcwd()), ("test-name", "android-device-test")):
        parser.add_argument("--" + name, default=default)
    parser.add_argument("--max-timeout-seconds", type=int, default=1800,
                        help=f"lease duration for acquire and renew (seconds, minimum {MIN_LEASE_SECONDS}, default %(default)s)")
    for name, default in (("wait-timeout-seconds", 1800), ("poll-seconds", 5)):
        parser.add_argument("--" + name, type=int, default=default)
    args = parser.parse_args()
    if not args.token_file:
        parser.error("--token-file must not be empty")
    if not re.fullmatch(r"/data/local/tmp/[^/]+(?:/[^/]+)*", args.lock_path) or any(part in (".", "..") for part in args.lock_path.split("/")):
        parser.error("lock path must name a directory below /data/local/tmp without parent traversal")
    if args.mode in ("acquire", "renew") and args.max_timeout_seconds < MIN_LEASE_SECONDS:
        parser.error(f"--max-timeout-seconds must be at least {MIN_LEASE_SECONDS} seconds for acquire and renew")
    if args.max_timeout_seconds <= 0 or args.poll_seconds <= 0 or args.wait_timeout_seconds < 0:
        parser.error("invalid lease duration, wait timeout or poll interval")

    def cancel(number, _frame):
        raise Cancelled(number)
    for number in cancellation_signals():
        signal.signal(number, cancel)
    controller = Controller(args)
    try:
        if args.mode == "acquire":
            controller.acquire()
        elif args.mode == "renew":
            controller.renew()
        else:
            controller.release()
        return 0
    except Cancelled as error:
        return error.status
    except (LeaseError, OSError) as error:
        print(str(error), file=sys.stderr)
        return error.status if isinstance(error, LeaseError) else 1


if __name__ == "__main__":
    sys.exit(main())
