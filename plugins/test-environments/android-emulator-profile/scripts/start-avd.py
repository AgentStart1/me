#!/usr/bin/env python3
"""Start exactly one profile-owned emulator under its per-AVD guard."""
import argparse
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import signal
import subprocess
import sys

from command_tree import CommandTree, creation_handoff

from profile_controller import (FORBIDDEN_ARCH, apply_config, arguments, avd_config,
                                tool_environment, is_true, load_profile, native_path, read_config, resolve_tool, tool_command)


class Cancelled(Exception):
    def __init__(self, number):
        self.status = 128 + number


class AvdSession:
    """Keep the configuration guard until every owned command has stopped."""
    def __init__(self, config):
        self.config = config
        self.guard = config.with_name(config.name + '.profile-start.guard')
        self.tree = CommandTree()

    def __enter__(self):
        acquired = False
        try:
            with creation_handoff():
                try:
                    self.guard.mkdir()
                except OSError as error:
                    raise ValueError('AVD start guard is busy or its directory is unavailable; inspect the owning launch before recovery') from error
                acquired = True
            return self
        except BaseException:
            if acquired:
                self.guard.rmdir()
            raise

    def start(self, command, environment):
        return self.tree.start(command, env=environment)

    def __exit__(self, _kind, original, _traceback):
        previous = {number: signal.signal(number, signal.SIG_IGN) for number in cancellation_signals()}
        try:
            # Failed tree cleanup deliberately preserves the guard for recovery.
            self.tree.stop()
            self.guard.rmdir()
        except (OSError, subprocess.SubprocessError) as error:
            print(f'AVD cleanup failed; guard retained for recovery: {error}', file=sys.stderr)
            if original is None:
                raise
            # Preserve an original cancellation/failure without discarding evidence.
            return False
        finally:
            for number, handler in previous.items():
                signal.signal(number, handler)


def check_unix_owner(path):
    # AOSP filelock.cpp links a file containing a NUL-terminated PID.
    with path.open('rb') as source:
        pid = source.read(16).removesuffix(b'\0')
    if not pid.isdigit() or not 0 < int(pid) <= 0x7fffffff:
        raise ValueError('Invalid lock PID')
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return
    raise ValueError('Live lock owner')


@contextmanager
def configuration_locks(directory):
    """Hold native probes through config replacement, then hand off to the emulator."""
    with ExitStack() as stack:
        for path in directory.iterdir():
            if not path.match('*.lock'):
                continue
            try:
                if path.name == 'hardware-qemu.ini.lock':
                    if os.name == 'nt':
                        if path.is_symlink() or not path.is_dir():
                            raise ValueError('Unexpected PID directory')
                        path = path / 'pid'
                    else:
                        if path.is_symlink() or not path.is_file():
                            raise ValueError('Unexpected PID file')
                        check_unix_owner(path)
                        continue
                elif path.name != 'multiinstance.lock':
                    raise ValueError('Unknown lock')
                if path.is_symlink() or not path.is_file():
                    raise ValueError('Unexpected lock type')
                # On Windows both FileShareOpen and the hardware PID writer
                # deny write access while held. Never truncate either file.
                handle = stack.enter_context(path.open('r+b'))
                if os.name != 'nt':
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (OSError, ValueError) as error:
                raise ValueError(f'Existing AVD lock is busy or unverifiable: {path} ({error}). Configuration was not changed.') from error
        yield


def resize_requires_wipe(config, values):
    size = values.get('EMULATOR_CONFIG_disk__dataPartition__size')
    if not size or not config.is_file():
        return False
    current = read_config(config)
    if current.get('disk.dataPartition.size') == size:
        return False
    userdata = any((config.parent / name).exists() for name in ('userdata-qemu.img', 'userdata-qemu.img.qcow2'))
    paths = (current.get('disk.dataPartition.path'), values.get('EMULATOR_CONFIG_disk__dataPartition__path'))
    custom = values.get('EMULATOR_VALUE_data') or any(path and path != '<temp>' for path in paths)
    if not userdata and not custom:
        return False
    if not is_true(values.get('EMULATOR_ALLOW_DATA_WIPE')):
        raise ValueError('Resizing existing AVD data requires explicit EMULATOR_ALLOW_DATA_WIPE=true')
    return True


def cancellation_signals():
    return [signal.SIGTERM, signal.SIGINT] + ([signal.SIGBREAK] if hasattr(signal, 'SIGBREAK') else [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', nargs='?')
    args = parser.parse_args()
    default_dir = os.environ.get('ANDROID_PROFILE_DIR') or str(native_path(os.environ.get('HOME') or str(Path.home())) / 'android-profiles')
    profile = args.profile or os.environ.get('ANDROID_PROFILE') or str(Path(default_dir) / 'mobile.profile')
    status = 0
    def cancel(number, _frame):
        raise Cancelled(number)
    numbers = cancellation_signals()
    for number in numbers:
        signal.signal(number, cancel)
    try:
        loaded = load_profile(profile)
        if set(loaded).intersection(FORBIDDEN_ARCH):
            raise ValueError('profile must not define architecture; architecture is detected dynamically')
        values = loaded
        environment = tool_environment(values)
        if not values.get('AVD_NAME'):
            raise ValueError('required profile key AVD_NAME is missing or empty')
        executable = resolve_tool('emulator', environment)
        config = avd_config({**{key: environment[key] for key in ('HOME', 'ANDROID_AVD_HOME', 'ANDROID_USER_HOME') if key in environment}, **values})
        with AvdSession(config) as session:
            with configuration_locks(config.parent):
                wipe = resize_requires_wipe(config, values)
                apply_config(config, values)
            command = ['-avd', values['AVD_NAME']] + (['-wipe-data'] if wipe else []) + arguments(values, 'EMULATOR', '-')
            print('Starting emulator...', flush=True)
            child = session.start(tool_command(executable, command), environment)
            while True:
                try:
                    status = child.wait(timeout=.2)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if status < 0:
                status = 128 - status
            print('Emulator process has exited.', flush=True)
    except Cancelled as error:
        status = error.status
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'Error: {error}', file=sys.stderr)
        status = status or 1
    return status


if __name__ == '__main__':
    sys.exit(main())
