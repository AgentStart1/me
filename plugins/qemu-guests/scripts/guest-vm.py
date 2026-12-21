#!/usr/bin/env python3
"""Supervised, concurrent work VMs; the Alpine Docker backend is independent."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import uuid

from guest_config import load, verify_inputs
import guest_lease
import guest_session
from guest_seed import prepare_seed
from guest_registry import register, state
from guest_reuse import (check_endpoints, check_installation, check_registration, check_scope, completion_check,
                         installation_record, required_packages)
from guest_packages import ensure_packages
from test_cli_lifecycle import CliSignalScope
from test_environment_owner import TestEnvironmentOwner
from test_guest_transport import GuestTransport, known_hosts_option
from process_identity import identity, owns_listeners, terminate, write_record
from resource_ownership import Cancelled, defer_cancellation, signals


def read_record(home):
    try:
        return json.loads((home / 'running.json').read_text())
    except FileNotFoundError:
        return None


def alive(record):
    return identity(record['pid']) == record['identity']


def process_environment(config):
    if config.get('qemu_runtime') == 'reims-whpx':
        # The qualified Windows path presents through QMP; SDL is not qualified.
        return {**os.environ, 'REIMS_VGPU_WINDOW': '0'}
    return None


def arguments(config, home, installing, first_boot=True):
    disk = str(home / 'disk.qcow2').replace(',', ',,')
    port = config['ssh_port']
    hardware = config['hardware_args'] or [
        '-drive', f'file={disk},format=qcow2,if=ide',
        '-netdev', f'user,id=worknet,hostfwd=tcp:127.0.0.1:{port}-:22',
        '-device', 'e1000,netdev=worknet']
    hardware = [v.replace('{state}', str(home)).replace('{disk}', disk).replace('{ssh_port}', str(port))
                for v in hardware]
    command = [config.get('qemu', 'qemu-system-x86_64'), '-name', config['name'],
               '-m', str(config['memory']), '-smp', str(config['cpus']),
               *hardware, '-display', 'none',
               '-serial', 'file:' + str(home / 'console.log'), '-monitor', 'stdio',
               *config['qemu_args']]
    if config['graphical'] or config['os'] == 'macos':
        command += ['-qmp', f'tcp:127.0.0.1:{config["qmp_port"]},server=on,wait=off']
    if installing:
        if config.get('install_reboots', 0):
            command += ['-no-reboot']
        seed = str(home / 'seed.iso').replace(',', ',,')
        if config.get('installer_iso'):
            media = config['installer_iso'].replace(',', ',,')
            if config['os'] == 'macos':
                # createinstallmedia/UDTO is a partitioned Apple disk image,
                # not ISO9660 optical media. OpenCore must remain the bootloader.
                command += ['-drive', f'file={media},format=raw,if=none,readonly=on,id=macos-installer',
                            '-device', 'usb-storage,drive=macos-installer', '-boot', 'order=c']
            else:
                # Later Windows installer reboots must select the disk.
                command += ['-drive', f'file={media},format=raw,media=cdrom,readonly=on,index=2',
                            '-boot', 'order=c,once=d' if first_boot else 'order=c']
        command += ['-drive', f'file={seed},format=raw,media=cdrom,readonly=on,index=3']
        command += [v.replace('{state}', str(home)).replace('{seed}', str(home / 'seed'))
                    for v in config['install_args']]
    return command


def child_owns_listeners(child, ports):
    """An exited child is not ready; inspection failures of a live child stay fatal."""
    try:
        return owns_listeners(child.pid, ports)
    except OSError:
        # Linux may revoke access to /proc/PID/fd between poll() and the scan
        # during exit. Reap our child to prove exit, never infer it from errno.
        if child.poll() is None:
            raise
        return False


def acceptance(config, home):
    if config['acceptance']:
        return [v.replace('{state}', str(home)).replace('{ssh_port}', str(config['ssh_port']))
                for v in config['acceptance']]
    if config['os'] == 'macos':
        remote = '/bin/bash /opt/qemu-guests/verify-macos.sh'
    elif config['os'] == 'ubuntu':
        remote = ('sudo python3 /opt/qemu-guests/verify.py' if 'appium' in config
                  or config.get('qemu_runtime') == 'virgl-whpx' else
                  'test "$(dpkg --print-architecture)" = amd64 && /usr/bin/python3 -I -B -V')
        if not (home / 'installed.json').exists():
            remote = ('status=$(sudo cloud-init status --format=json) && printf \'%s\' "$status" | '
                      'python3 -c "import json,sys; sys.exit(json.load(sys.stdin)[\'status\'] != \'done\')" && '
                      + remote)
    else:
        remote = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:/ProgramData/qemu-guests/verify.ps1'
    policy = 'yes' if (home / 'known_hosts').is_file() else 'accept-new'
    return ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=' + policy,
            '-o', known_hosts_option(home / 'known_hosts'), '-o', 'ConnectTimeout=3',
            '-i', config['access_key'], '-p', str(config['ssh_port']),
            config['ssh_user'] + '@127.0.0.1', remote]


def acceptance_passed(config, home):
    # Only the read-only acceptance probe may time out and be retried.
    with open(home / 'acceptance.log', 'ab') as log:
        try:
            return subprocess.run(acceptance(config, home), stdout=log, stderr=log, timeout=15).returncode == 0
        except subprocess.TimeoutExpired:
            return False


def runtime_checks(config, home):
    packages = config.get('packages', ())
    if 'runtime_requirements' in config:
        from initialization_snapshot import record_for
        packages = (*packages, *required_packages(home, record_for(config), config['os']))
    return packages


def reserve_if_idle(owner, home, verify=None):
    try:
        owner.acquire_lease(home, verify)
    except (FileExistsError, guest_lease.ScopeUnavailable):
        if owner.path is not None:
            raise  # Failure publishing our own reservation, not contention.
        return False
    return True


def prepare_runtime(config, home, packages, owner):
    """Return zero on success or one for contention before any SSH work."""
    if not (home / 'known_hosts').is_file():
        raise RuntimeError('Cannot prepare runtime without a pinned SSH host key')
    with owner:
        if not reserve_if_idle(owner, home) or any(home.glob('stop-*.json')):
            return 1
        transport = GuestTransport(config, home / 'session')
        owner.own_transport(transport)
        ensure_packages(transport, packages, owner)
        return 0


@contextmanager
def finish_supervision():
    """Complete teardown without letting a later signal replace an accepted cancellation."""
    original = sys.exc_info()[1]
    try:
        with defer_cancellation():
            yield
    except Cancelled:
        if not isinstance(original, Cancelled):
            raise


def recovery_notice(message):
    try:
        print(message, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass  # A closed diagnostic pipe must not abandon a live guest.


def drain_guest(home, record, child, runtime_owner, config, stopping):
    """Serialize supervisor cancellation with borrowers, including remote writes.

    A retained startup lease also needs explicit stop after recovery.
    Ownership, not successful status publication, decides this.
    """
    request = home / ('stop-' + record['token'] + '.json')
    recovery = runtime_owner is not None and runtime_owner.lease_retained
    if recovery:
        try:
            write_record(home / 'running.json', {**record, 'phase': 'runtime-uncertain'})
        except OSError:
            recovery_notice('Cannot publish recovery status. Guest is still supervised.')
        recovery_notice('Runtime lease retained. Verify APT and dpkg before stopping the guest.')
    elif record['phase'] in {'ready', 'paused'}:
        # Close admission before waiting. Do not invalidate the running
        # identity needed for a current borrower's final verified cleanup.
        (home / 'session.lock/draining').touch()
    next_probe = 0
    while child.poll() is None:
        try:
            # A local cancellation can still stop this supervisor's own guest
            # after an unanswered ACPI request, but only with current authority.
            if not recovery:
                with TestEnvironmentOwner() as owner:
                    verify = None
                    if time.monotonic() >= next_probe:
                        verify = completion_check(config)
                        next_probe = time.monotonic() + 5
                    if reserve_if_idle(owner, home, verify):
                        terminate(record)
                        child.wait(timeout=15)
                        return
            if request.exists():
                force = guest_session.stop_order(home, record['token'])
                if force:
                    terminate(record)
                    child.wait(timeout=15)
                    return
                if force is False and not stopping:
                    child.stdin.write(b'system_powerdown\n')
                    child.stdin.flush()
                    stopping = True
            time.sleep(.2)
        except Cancelled:
            # A repeated cancellation is not evidence of dpkg completion.
            continue


def initialize(config, home):
    verify_inputs(config)
    if config['os'] == 'windows':
        from windows_image import editions, select
        config = {**config, 'windows_image': select(editions(config['installer_iso']),
                  config.get('windows_image', 'Windows 10 Pro'), config['graphical'])}
    if any((home / name).exists() for name in ('disk.qcow2', 'seed', 'seed.iso', 'installation.json',
                                                 'installed.json', 'runtime-requirements.json')):
        raise ValueError('Installation state already exists; inspect before resuming with run')
    image_tool = config.get('qemu_img', 'qemu-img')
    if config.get('base_image'):
        subprocess.run([image_tool, 'convert', '-O', 'qcow2', config['base_image'], str(home / 'disk.qcow2')], check=True)
        subprocess.run([image_tool, 'resize', str(home / 'disk.qcow2'), config['disk_size']], check=True)
    else:
        subprocess.run([image_tool, 'create', '-f', 'qcow2', str(home / 'disk.qcow2'), config['disk_size']], check=True)
    prepare_seed(config, home / 'seed')
    if 'runtime_requirements' in config:
        from initialization_snapshot import record_for
        write_record(home / 'runtime-requirements.json', record_for(config))
    write_record(home / 'installation.json', installation_record(config))


def private_home(home):
    """Restrict a newly created state directory before staging private seed files."""
    home.parent.mkdir(parents=True, exist_ok=True)
    try:
        home.mkdir(mode=0o700)
    except FileExistsError:
        return  # Existing state belongs to its operator; never rewrite its ACL.
    if os.name == 'nt':
        try:
            output = subprocess.check_output(['whoami', '/user', '/fo', 'csv', '/nh'])
            sid = re.search(rb'S-1-5-[0-9-]+', output)
            if sid is None:
                raise RuntimeError('Cannot identify Windows account for private state ACL')
            subprocess.run(['icacls', str(home), '/inheritance:r', '/grant:r',
                            '*' + sid.group().decode() + ':(OI)(CI)F',
                            '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F'],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            home.rmdir()  # Only our still-empty directory; no seed has been written.
            raise


def supervise(config, home, installing, prepare=None):
    """Hold a per-VM lease for the entire foreground session; never adopt a process."""
    with defer_cancellation():
        private_home(home)
    with guest_lease.guard(home / guest_lease.SESSION):
        with defer_cancellation():
            guest_session.recover(config, home)
        if prepare:
            config = prepare(config)
            # Runtime preparation may take minutes. New scopes, stop requests
            # and ownership records are authoritative before any VM mutation.
            with defer_cancellation():
                guest_session.recover(config, home)
        _supervise(config, home, installing)


def _supervise(config, home, installing):
    child = None
    record = None
    token = uuid.uuid4().hex
    acquired = False
    runtime_owner = None
    stopping = False
    try:
        with defer_cancellation():
            guest_lease.create(home / guest_lease.SESSION, token)
            acquired = True
        check_registration(config, home)
        check_endpoints(config)
        packages = ()
        if installing:
            guest_session.initializing(home, token)
            initialize(config, home)
        else:
            check_installation(config, home)
            if ((home / 'installed.json').exists() and not config['acceptance']
                    and not (home / 'known_hosts').is_file()):
                raise ValueError('Missing pinned host key for installed guest; inspect before reconnecting')
            packages = runtime_checks(config, home)
        # Interrupted installations keep their seed attached when resumed.
        boot_install = not (home / 'installed.json').exists()
        with open(home / 'qemu.log', 'ab') as qemu_log:
            with guest_session.launch_slot(home, token) as launch:
                register(config, home)
                child = subprocess.Popen(arguments(config, home, boot_install, first_boot=installing), stdin=subprocess.PIPE,
                                         stdout=qemu_log, stderr=qemu_log, env=process_environment(config),
                                         start_new_session=os.name != 'nt',
                                         creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0)
                native = identity(child.pid)
                if native is None:
                    raise RuntimeError('QEMU exited during launch; see qemu.log')
                record = {'pid': child.pid, 'identity': native, 'token': token, 'launch': launch, 'phase': 'booting'}
                write_record(home / 'running.json', record)
            deadline = time.monotonic() + config['timeout']
            macos_driver = None
            if config['os'] == 'macos' and boot_install:
                from macos_install import RecoveryInstaller
                macos_driver = RecoveryInstaller(config, home, record)
            next_probe = 0
            next_machine_probe = 0
            accepted = False
            runtime_failure = None
            reboot_count = 0
            while True:
                request_path = home / ('stop-' + token + '.json')
                exited = child.poll() is not None
                if exited:
                    stopping = stopping or request_path.exists()
                    if (not stopping and not accepted and child.returncode == 0 and boot_install
                            and record['phase'] == 'booting'
                            and reboot_count < config.get('install_reboots', 0)
                            and time.monotonic() < deadline):
                        # Explicit installer-only cold boot budget avoids WHPX
                        # reset failures. Never retry crashes or boot installer
                        # media ahead of the retained disk after the first boot.
                        child.stdin.close()
                        with guest_session.launch_slot(home, token, record) as launch:
                            if launch is None:
                                stopping = True
                                break
                            child = subprocess.Popen(arguments(config, home, True, first_boot=False), stdin=subprocess.PIPE,
                                stdout=qemu_log, stderr=qemu_log, env=process_environment(config),
                                start_new_session=os.name != 'nt',
                                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0)
                            record = {**record, 'pid': child.pid, 'identity': identity(child.pid), 'launch': launch}
                            if record['identity'] is None:
                                raise RuntimeError('QEMU exited during installer cold boot')
                            write_record(home / 'running.json', record)
                        reboot_count += 1
                        next_probe = 0
                        print(f'Installer cold boot {reboot_count}; disk retained and acceleration unchanged.', flush=True)
                        continue
                    break
                if request_path.exists():
                    force = guest_session.stop_order(home, token)
                    if force is None:
                        time.sleep(.2)
                        continue
                    if force:
                        stopping = True
                        terminate(record)
                        child.wait(timeout=15)
                        break
                    if not stopping:
                        child.stdin.write(b'system_powerdown\n')
                        child.stdin.flush()
                        stopping = True
                        record = {**record, 'phase': 'stopping'}
                        write_record(home / 'running.json', record)
                        print('ACPI shutdown requested; use stop --force if the guest cannot shut down.', flush=True)
                if not stopping and not accepted and time.monotonic() > deadline:
                    raise RuntimeError('Guest readiness timed out; installation is retained for run/resume')
                if (not stopping and config.get('qmp_port') and time.monotonic() >= next_machine_probe
                        and child_owns_listeners(child, {config['qmp_port']})):
                    from guest_screen import Qmp
                    try:
                        client = Qmp(config['qmp_port'])
                        try:
                            machine = client.execute('query-status')
                        finally:
                            client.close()
                        # QMP pause is orthogonal to acceptance. Never replay
                        # startup mutations under a borrower after resume.
                        phase = ('ready' if accepted else 'booting') if machine['running'] else 'paused'
                        if phase != record['phase']:
                            candidate = {**record, 'phase': phase}
                            write_record(home / 'running.json', candidate)
                            record = candidate
                    except (OSError, ValueError, RuntimeError):
                        pass  # A transient QMP failure does not establish a new VM state.
                    next_machine_probe = time.monotonic() + 3
                if not stopping and record['phase'] == 'booting':
                    if macos_driver is not None:
                        macos_driver.tick()
                    if time.monotonic() >= next_probe and child_owns_listeners(child, {config['ssh_port']}):
                        passed = acceptance_passed(config, home)
                        next_probe = time.monotonic() + 3
                        if not passed or child.poll() is not None or not alive(record) or request_path.exists():
                            continue
                        if packages:
                            with CliSignalScope() as cli:
                                runtime_owner = TestEnvironmentOwner(cancellation=cli.cancellation)
                                cli.execute(lambda: prepare_runtime(config, home, packages, runtime_owner))
                                outcome = cli.result(runtime_owner)
                            if outcome.error is not None:
                                runtime_failure = outcome.error
                                if runtime_owner.lease_retained or isinstance(runtime_failure, Cancelled):
                                    break
                                stopping = True
                                record = {**record, 'phase': 'stopping'}
                                write_record(home / 'running.json', record)
                                print('Runtime check failed. Requesting ACPI shutdown.', file=sys.stderr, flush=True)
                                if child.poll() is None:
                                    child.stdin.write(b'system_powerdown\n')
                                    child.stdin.flush()
                                continue
                            if outcome.status or child.poll() is not None or not alive(record) or request_path.exists():
                                continue
                        record = {**record, 'phase': 'ready'}
                        accepted = True
                        if boot_install:
                            write_record(home / 'installed.json', {'os': config['os']})
                        write_record(home / 'running.json', record)
                        print('Guest ready. Configured acceptance passed. Session remains supervised.', flush=True)
                time.sleep(.2)
            if runtime_failure is not None:
                raise runtime_failure
            if child.returncode and not stopping:
                raise RuntimeError('QEMU exited unsuccessfully; inspect qemu.log')
            if record['phase'] != 'ready' and not stopping:
                raise RuntimeError('Guest exited before acceptance; installation is retained')
    finally:
        # Forced cancellation stops only this session's native QEMU. Failed cleanup
        # retains the lock and process record rather than permitting a second writer.
        with finish_supervision():
            if child is not None:
                if child.poll() is None:
                    if record is not None:
                        drain_guest(home, record, child, runtime_owner, config, stopping)
                    else:
                        child.kill()
                child.wait(timeout=15)
            if acquired:
                guest_session.finish(home, token)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['install', 'run', 'stop', 'status', 'plan'])
    parser.add_argument('profile', type=Path)
    parser.add_argument('--force', action='store_true', help='force stop the owned guest process')
    parser.add_argument('--requirements', type=Path, help='Portable project desktop runtime requirements')
    parser.add_argument('--package', action='append', default=[], help='Ubuntu binary runtime package for run (repeatable)')
    args = parser.parse_args(argv)
    config = load(args.profile)
    home = Path(config['state_dir'])
    if args.package:
        if args.action != 'run' or config['os'] != 'ubuntu':
            raise ValueError('--package requires run and Ubuntu')
        config['packages'] = args.package
    if args.requirements:
        if 'appium' not in config:
            raise ValueError('Desktop requirements need Appium. Use --package for native Ubuntu tests')
        from test_requirements import apply
        config = apply(config, args.requirements)
        if args.action == 'run':
            # Early diagnostic before preparing any runtime. Check again under session.lock.
            runtime_checks(config, home)
    if args.action == 'plan':
        from whpx_runtime import prepare
        config = prepare(config, build_runtime=False)
        print(json.dumps(arguments(config, home, True), indent=2))
        return
    if args.action in {'status', 'stop'}:
        phase, record = state(config)
        if args.action == 'status':
            print(json.dumps({'name': config['name'], 'phase': phase,
                              'pid': record['pid'] if record else None,
                              'dedicated': (home / 'dedicated.json').exists(),
                              'draining': (home / 'session.lock/draining').exists(),
                              'supervisor_owner': guest_lease.owner_status(home / guest_lease.SESSION),
                              'test_owner': guest_lease.owner_status(home / guest_lease.TEST),
                              'test_lease': (home / 'test-environment.lock').exists()}))
        else:
            check_scope(home)
            if phase == 'recovery-required':
                with guest_lease.guard(home / guest_lease.SESSION):
                    if guest_session.recover(config, home):
                        print('Recovered abandoned guest reservation. No stop signal was sent.')
                        return
            if record is None or phase not in {'booting', 'ready', 'paused', 'stopping', 'runtime-uncertain'}:
                raise RuntimeError('No verified supervised guest; inspect retained state before recovery')
            # Serialize the stop request with tests. A new test also checks for a pending stop.
            with TestEnvironmentOwner() as owner:
                owner.acquire_lease(home, completion_check(config))
                # The stop writer and the final removal of running.json form
                # one handoff, including sudden death just after publication.
                with guest_lease.guard(home / guest_lease.STOP), defer_cancellation():
                    current_phase, current = state(config)
                    if current != record or current_phase != phase:
                        raise RuntimeError('Guest ownership or state changed; refusing stop')
                    request = home / ('stop-' + record['token'] + '.json')
                    write_record(request, {'force': args.force, 'publisher': owner.token,
                                           'scope': guest_lease.scope_id(home, issuing=True)})
                    # Older supervisors do not take the stop guard.
                    published = read_record(home)
                    if published is None or published['token'] != record['token']:
                        request.unlink(missing_ok=True)
            print('Stop requested; the supervising session will report completion.')
        return
    if args.action == 'run' and not home.is_dir():
        raise ValueError('No initialized disk; run install first')
    from whpx_runtime import prepare
    def cancel(number, _frame):
        raise Cancelled(number)
    for number in signals():
        signal.signal(number, cancel)
    supervise(config, home, args.action == 'install', prepare)


if __name__ == '__main__':
    try:
        main()
    except Cancelled as error:
        sys.exit(error.status)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'Guest operation failed: {error}', file=sys.stderr)
        sys.exit(1)
