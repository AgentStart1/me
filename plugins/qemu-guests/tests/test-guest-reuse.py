"""Work-guest reuse, compatibility and bounded Ubuntu dependency checks."""
import hashlib
from contextlib import ExitStack
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import guest_config
import guest_apt_guard
import guest_registry
import guest_reuse as reuse
from guest_packages import ensure_packages
from guest_seed import prepare_seed
from process_identity import identity
from test_environment_owner import TestEnvironmentOwner
from test_requirements import load

spec = importlib.util.spec_from_file_location('guest_vm', SCRIPTS / 'guest-vm.py')
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)


class ReuseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.home = root / 'state'
        self.home.mkdir()
        environment = patch.dict(os.environ, {'QEMU_GUESTS_REGISTRY_DIR': str(root / 'registry'),
                                               'QEMU_GUEST_SCOPE': ''})
        environment.start()
        self.addCleanup(environment.stop)
        self.profile = root / 'guest.json'
        self.media = root / 'base'
        self.media.write_bytes(b'fixture')
        (root / 'access').touch()
        (root / 'access.pub').write_text('ssh-ed25519 AAAA fixture')
        self.config = {'name': 'original', 'os': 'ubuntu', 'state_dir': str(self.home),
                       'base_image': str(self.media), 'media_sha256': hashlib.sha256(b'fixture').hexdigest(),
                       'ssh_port': 2322, 'graphical': True, 'qmp_port': 2340, 'cpus': 2, 'memory': 2048,
                       'access_key': str(root / 'access'), 'appium': {
                           'host_port': 24723, 'runtime_archive': 'old.zip', 'sha256': '1' * 64}}
        self.profile.write_text(json.dumps(self.config))
        for filename in ['known_hosts', 'disk.qcow2']:
            (self.home / filename).touch()
        self.installation = self.home / 'installation.json'
        self.installation.write_text(json.dumps({'os': 'ubuntu', 'media_sha256': self.config['media_sha256']}))
        (self.home / 'installed.json').write_text('{"os":"ubuntu"}')
        self.file = root / 'requirements.json'
        self.record = self.home / 'runtime-requirements.json'
        self.runtime = {'java': 21, 'packages': ['python3-tk'],
                        'appium': {'version': '3', 'drivers': {}, 'plugins': {}}}
        self.record.write_text(json.dumps(self.capture()))

    def capture(self, **values):
        self.file.write_text(json.dumps({'version': 1, 'desktop': {},
                                         'platforms': {'Linux': {**self.runtime, **values}}}))
        return load(self.file, 'ubuntu')

    def running(self):
        guest_registry.register(self.config, self.home)
        lease = self.home / 'session.lock'
        lease.mkdir()
        owner = {'pid': os.getpid(), 'identity': identity(os.getpid()), 'token': 'a' * 32}
        (lease / 'owner.json').write_text(json.dumps(owner))
        (self.home / 'running.json').write_text(json.dumps({**owner, 'phase': 'ready'}))

    def test_legacy_disk_can_be_renamed_without_changing_identity(self):
        original = guest_registry.register(self.config, self.home)
        renamed = {**self.config, 'name': 'next-project', 'memory': 4096}
        reuse.check_idle(self.home)
        reuse.check_installation(renamed, self.home)
        self.assertEqual(original, guest_registry.register(renamed, self.home))
        self.assertEqual([item['name'] for item in guest_registry.entries()], ['next-project'])

    def test_digest_case_does_not_invalidate_or_rewrite_an_installation(self):
        self.config['appium']['sha256'] = 'ab' * 32
        original = reuse.installation_record(self.config)
        original['media_sha256'] = original['media_sha256'].upper()
        self.installation.write_text(json.dumps(original))
        self.config['appium']['sha256'] = 'AB' * 32
        reuse.check_installation(self.config, self.home)
        self.assertEqual(json.loads(self.installation.read_text()), original)
        self.config['appium']['sha256'] = 'cd' * 32
        with self.assertRaisesRegex(ValueError, 'appium_sha256'):
            reuse.check_installation(self.config, self.home)

    def test_unpinned_ssh_port_change_fails_before_registration(self):
        guest_registry.register(self.config, self.home)
        changed = {**self.config, 'ssh_port': 3333}
        with patch('subprocess.run', return_value=Mock(returncode=1)) as lookup, \
                self.assertRaisesRegex(ValueError, 'SSH port'):
            vm.supervise(changed, self.home, False)
        self.assertIn('[127.0.0.1]:3333', lookup.call_args.args[0])
        self.assertEqual(guest_registry.registered(self.home)['ssh_port'], self.config['ssh_port'])

    def test_operator_pinned_port_change_preserves_strict_key_checking(self):
        guest_registry.register(self.config, self.home)
        changed = {**guest_config.load(self.profile), 'ssh_port': 22}
        with patch('subprocess.run', return_value=Mock(returncode=0)) as lookup:
            reuse.check_registration(changed, self.home)
        self.assertIn('127.0.0.1', lookup.call_args.args[0])
        self.assertIn('StrictHostKeyChecking=yes', vm.acceptance(changed, self.home))

    def test_desktop_seed_rejects_unreviewed_direct_packages(self):
        from test_requirements import apply
        config = guest_config.load(self.profile)
        Path(config['appium']['runtime_archive']).write_bytes(b'fixture')
        config['appium']['sha256'] = config['media_sha256']
        for package in ('gfortran', 'golang-go', 'unreviewed-tool'):
            with self.subTest(package=package):
                self.capture(packages=[package])
                requested = apply(config, self.file)
                with self.assertRaisesRegex(ValueError, 'Unreviewed'):
                    guest_config.verify_inputs(requested)
                with self.assertRaisesRegex(ValueError, 'Unreviewed'):
                    prepare_seed(requested, self.home / package)

    def test_stop_racing_natural_exit_does_not_block_the_next_boot(self):
        self.running()
        write = vm.write_record
        def exit_before_publication(path, value):
            (self.home / 'running.json').unlink()
            (self.home / 'session.lock/owner.json').unlink()
            (self.home / 'session.lock').rmdir()
            write(path, value)
        with patch.object(vm, 'write_record', side_effect=exit_before_publication):
            vm.main(['stop', str(self.profile)])
        self.assertEqual(guest_registry.state(self.config)[0], 'stopped')
        reuse.check_idle(self.home)

    def test_orphan_stop_request_is_visible_as_recovery_required(self):
        (self.home / 'stop-stale.json').touch()
        self.assertEqual(guest_registry.state(self.config)[0], 'recovery-required')
        with self.assertRaisesRegex(RuntimeError, 'stop request'):
            reuse.check_idle(self.home)

    def test_foreign_scope_blocks_macos_before_writing_desktop_state(self):
        spec = importlib.util.spec_from_file_location('macos_desktop', SCRIPTS / 'macos-desktop.py')
        desktop = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(desktop)
        (self.home / 'dedicated.json').write_text('{"scope":"private"}')
        with patch.object(desktop, 'GuestTransport') as transport, self.assertRaisesRegex(RuntimeError, 'Dedicated'):
            desktop.run('prepare', {**self.config, 'os': 'macos'}, Mock(), False)
        transport.assert_not_called()
        self.assertFalse((self.home / 'macos-desktop').exists())
        self.assertFalse((self.home / 'test-environment.lock').exists())

    def test_macos_admission_checks_both_console_and_ssh_ownership(self):
        self.config['os'] = 'macos'
        self.installation.write_text(json.dumps(reuse.installation_record(self.config)))
        (self.home / 'installed.json').write_text('{"os":"macos"}')
        self.record.unlink()
        self.running()
        with TestEnvironmentOwner() as owner, patch.object(reuse, 'owns_listeners', return_value=True) as listeners:
            reuse.reserve_guest(owner, self.config)
            listeners.assert_called_once_with(os.getpid(), {self.config['ssh_port'], self.config['qmp_port']})

    def test_pending_stop_refuses_standalone_tunnel_before_ssh(self):
        self.running()
        spec = importlib.util.spec_from_file_location('tunnel', SCRIPTS / 'connect-appium.py')
        tunnel = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tunnel)
        (self.home / ('stop-' + 'a' * 32 + '.json')).touch()
        with patch.object(tunnel, 'GuestTransport') as transport, self.assertRaisesRegex(RuntimeError, 'ready'):
            tunnel.main([str(self.profile)])
        transport.assert_not_called()
        self.assertFalse((self.home / 'test-environment.lock').exists())

    def test_lost_published_tunnel_keeps_reservation_and_ssh_status(self):
        from contextlib import redirect_stderr
        self.running()
        spec = importlib.util.spec_from_file_location('tunnel', SCRIPTS / 'connect-appium.py')
        tunnel = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tunnel)
        transport = Mock()
        transport.forward.return_value.wait.return_value = 255
        with patch.object(tunnel, 'GuestTransport', return_value=transport), \
                patch.object(reuse, 'owns_listeners', return_value=True), redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(tunnel.main([str(self.profile)]), 255)
        self.assertIn('lease retained', errors.getvalue())
        transport.close.assert_called_once()
        with self.assertRaises(FileExistsError):
            with TestEnvironmentOwner(self.home):
                self.fail('A lost tunnel does not prove the remote session ended')

    def test_operator_interrupt_takes_priority_over_simultaneous_ssh_exit(self):
        self.running()
        spec = importlib.util.spec_from_file_location('tunnel', SCRIPTS / 'connect-appium.py')
        tunnel = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tunnel)
        transport = Mock()

        def interrupted_wait(timeout):
            signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
            return 255

        transport.forward.return_value.wait.side_effect = interrupted_wait
        with patch.object(tunnel, 'GuestTransport', return_value=transport), \
                patch.object(reuse, 'owns_listeners', return_value=True):
            self.assertEqual(tunnel.main([str(self.profile)]), 130)
        transport.close.assert_called_once()
        self.assertFalse((self.home / 'test-environment.lock').exists())

    def test_dedicated_marker_follows_state_not_profile(self):
        (self.home / 'dedicated.json').write_text('{"scope":"designated"}')
        with self.assertRaisesRegex(RuntimeError, 'Dedicated'):
            vm.supervise({**self.config, 'name': 'renamed'}, self.home, False)
        self.assertFalse((self.home / 'session.lock').exists())
        with patch.dict(os.environ, {'QEMU_GUEST_SCOPE': 'designated'}):
            reuse.check_idle(self.home)

    def test_test_lease_prevents_boot_and_stop_even_with_force(self):
        with TestEnvironmentOwner(self.home):
            self.assertEqual(guest_registry.state(self.config)[0], 'recovery-required')
            with self.assertRaisesRegex(RuntimeError, 'lease'):
                vm.supervise(self.config, self.home, False)
            self.running()
            with self.assertRaises(FileExistsError):
                vm.main(['stop', str(self.profile), '--force'])
            self.assertFalse(list(self.home.glob('stop-*')))

    def test_slow_runtime_preparation_cannot_bypass_a_new_reservation(self):
        config = guest_config.load(self.profile)
        with patch.object(vm.subprocess, 'Popen', side_effect=AssertionError('unexpected launch')):
            def dedicate(config):
                (self.home / 'dedicated.json').write_text('{"scope":"other"}')
                return config

            with self.assertRaisesRegex(RuntimeError, 'Dedicated'):
                vm.supervise(config, self.home, False, dedicate)
            (self.home / 'dedicated.json').unlink()
            with ExitStack() as resources:
                def borrow(config):
                    resources.enter_context(TestEnvironmentOwner(self.home))
                    return config
                with self.assertRaisesRegex(RuntimeError, 'lease'):
                    vm.supervise(config, self.home, False, borrow)
            unknown = self.home / 'running.json'
            def publish(config):
                unknown.write_text('{}')
                return config
            with self.assertRaisesRegex(RuntimeError, 'ownership'):
                vm.supervise(config, self.home, False, publish)
            self.assertEqual(unknown.read_text(), '{}')
            self.assertFalse(guest_registry.entries())

    def test_final_launch_holds_the_test_guard_until_pid_publication(self):
        child = self.supervised_child()
        write = vm.write_record

        def publish(path, record):
            if path.name == 'running.json' and record.get('phase') == 'booting':
                with self.assertRaises(FileExistsError), TestEnvironmentOwner(self.home):
                    self.fail('Borrower entered the QEMU launch window')
            write(path, record)

        vm.time.sleep.side_effect = lambda _: setattr(child, 'returncode', 0)
        with patch.object(vm, 'write_record', side_effect=publish):
            vm.supervise(dict(guest_config.load(self.profile), qmp_port=None), self.home, False)
        self.assertFalse((self.home / 'session.lock').exists())

    def test_scope_change_during_drain_keeps_supervision_until_authorized(self):
        child = self.supervised_child()
        dedicated = self.home / 'dedicated.json'

        def tick(_):
            if not dedicated.is_file():
                dedicated.write_text('{"scope":"other"}')
                raise vm.Cancelled(signal.SIGINT)
            vm.terminate.assert_not_called()
            self.assertTrue((self.home / 'session.lock').is_dir())
            dedicated.unlink()

        vm.time.sleep.side_effect = tick
        with self.assertRaises(vm.Cancelled):
            vm.supervise(dict(guest_config.load(self.profile), qmp_port=None), self.home, False)
        vm.terminate.assert_called_once()
        self.assertFalse((self.home / 'session.lock').exists())

    def test_authorized_stop_reaches_a_draining_supervisor_after_a_scope_change(self):
        child = self.supervised_child()

        def tick(_):
            if vm.time.sleep.call_count == 1:
                (self.home / 'dedicated.json').write_text('{"scope":"next"}')
                raise vm.Cancelled(signal.SIGINT)
            self.assertEqual(vm.time.sleep.call_count, 2, 'authorized stop was ignored')
            vm.terminate.assert_not_called()
            current = vm.read_record(self.home)
            with patch.dict(os.environ, QEMU_GUEST_SCOPE='next'), \
                    patch.object(vm, 'state', return_value=('ready', current)):
                vm.main(['stop', str(self.profile), '--force'])

        vm.time.sleep.side_effect = tick
        with self.assertRaises(vm.Cancelled):
            vm.supervise(dict(guest_config.load(self.profile), qmp_port=None), self.home, False)
        vm.terminate.assert_called_once()
        child.stdin.write.assert_not_called()
        self.assertFalse((self.home / 'session.lock').exists())

    def test_supervisor_cancel_after_unanswered_acpi_still_stops_its_own_guest(self):
        child = self.supervised_child()

        def tick(_):
            if vm.time.sleep.call_count == 1:
                record = vm.read_record(self.home)
                vm.write_record(self.home / ('stop-' + record['token'] + '.json'), {'force': False})
                return
            self.assertEqual(vm.time.sleep.call_count, 2, 'cancel was lost behind an ACPI request')
            child.stdin.write.assert_called_once_with(b'system_powerdown\n')
            raise vm.Cancelled(signal.SIGINT)

        vm.time.sleep.side_effect = tick
        with self.assertRaises(vm.Cancelled):
            vm.supervise(dict(guest_config.load(self.profile), qmp_port=None), self.home, False)
        vm.terminate.assert_called_once()
        child.stdin.write.assert_called_once()
        self.assertFalse((self.home / 'session.lock').exists())

    def test_status_and_start_fail_closed_on_unknown_ownership(self):
        for original in ('{}', 'null', 'not JSON'):
            with self.subTest(original=original):
                path = self.home / 'running.json'
                path.write_text(original)
                self.assertEqual(guest_registry.state(self.config)[0], 'unknown')
                with self.assertRaisesRegex(RuntimeError, 'ownership'):
                    vm.supervise(self.config, self.home, False)
                self.assertEqual(path.read_text(), original)

    def test_pending_stop_or_unverified_ssh_listener_blocks_tests(self):
        self.running()
        with TestEnvironmentOwner(self.home), patch.object(reuse, 'owns_listeners') as listener:
            listener.return_value = False
            with self.assertRaises(RuntimeError):
                reuse.ready_record(self.config)
            listener.return_value = True
            record = reuse.ready_record(self.config)
            (self.home / ('stop-' + record['token'] + '.json')).touch()
            with self.assertRaises(RuntimeError):
                reuse.ready_record(self.config)

    def test_invalid_installation_never_relabels_or_replaces_existing_state(self):
        guest_registry.register(self.config, self.home)
        for key, value in [('os', 'windows'), ('arch', 'arm64'), ('graphics_backend', 'virgl'),
                           ('media_sha256', '0' * 64), ('unknown', 'field')]:
            record = {**reuse.installation_record(self.config), key: value}
            self.installation.write_text(json.dumps(record))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                vm.supervise({**self.config, 'name': 'new'}, self.home, False)
            self.assertEqual(guest_registry.entries()[0]['name'], 'original')
            self.assertEqual(json.loads(self.installation.read_text()), record)

    def test_legacy_package_delta_reuses_original_record_and_checks_real_packages(self):
        previous = self.record.read_bytes()
        for packages in [['libfaketime', 'python3-tk'], ['xclip'], [], ['python3-tk']]:
            requested = self.capture(packages=packages)
            self.assertEqual(reuse.required_packages(self.home, requested, 'ubuntu'), tuple(packages))
        self.assertEqual(self.record.read_bytes(), previous)

    def test_init_only_changes_require_separate_state(self):
        for change in [{'java': 22}, {'classpath': ['new']}, {'environment': ['new']},
                       {'appium': {**self.runtime['appium'], 'version': '4'}}]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'separate state_dir'):
                reuse.required_packages(self.home, self.capture(**change), 'ubuntu')

    def test_unchanged_guest_setup_can_add_packages_but_changed_script_cannot(self):
        script = self.file.with_name('setup.sh')
        script.write_text('echo first')
        self.runtime['hooks'] = {'guest_setup': [{'script': 'setup.sh', 'interpreter': 'bash',
                                                  'arguments': [], 'timeout_seconds': 30}]}
        recorded = self.capture()
        self.record.write_text(json.dumps(recorded))
        requested = self.capture(packages=['xclip'])
        self.assertEqual(reuse.required_packages(self.home, requested, 'ubuntu'), ('xclip',))
        script.write_text('echo second')
        with self.assertRaisesRegex(ValueError, 'guest_scripts'):
            reuse.required_packages(self.home, self.capture(), 'ubuntu')
        legacy = dict(recorded)
        del legacy['guest_scripts_v2']
        self.record.write_text(json.dumps(legacy))
        self.assertEqual(reuse.required_packages(self.home, recorded, 'ubuntu'), ('python3-tk',))
        with self.assertRaisesRegex(ValueError, 'Legacy'):
            reuse.required_packages(self.home, requested, 'ubuntu')

    def test_unknown_or_inconsistent_records_never_authorize_installation(self):
        requested = self.capture()
        for invalid in [{}, {**requested, 'extra': 1}, {**requested, 'sha256': 'bad'},
                        {**requested, 'desktop': {'packages': ['xclip']}}]:
            self.record.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):
                reuse.required_packages(self.home, requested, 'ubuntu')

    def test_ubuntu_without_appium_has_no_java_or_appium_bootstrap(self):
        del self.config['appium']
        self.profile.write_text(json.dumps(self.config))
        native = guest_config.load(self.profile)
        guest_config.verify_inputs(native)
        seed = self.home / 'seed'
        prepare_seed(native, seed)
        cloud = json.loads((seed / 'user-data').read_text().split('\n', 1)[1])
        self.assertFalse((seed / 'payload.zip').exists())
        self.assertNotIn('appium', json.dumps(cloud))
        self.assertNotIn('java', json.dumps(cloud))
        self.assertNotIn('write_files', cloud)
        self.assertTrue(cloud['runcmd'])
        headless = self.home / 'headless'
        prepare_seed({**native, 'graphical': False}, headless)
        cloud = json.loads((headless / 'user-data').read_text().split('\n', 1)[1])
        self.assertNotIn('write_files', cloud)
        self.assertNotIn('runcmd', cloud)
        self.assertIn('dpkg --print-architecture', vm.acceptance(native, self.home)[-1])
        with self.assertRaisesRegex(ValueError, 'Incompatible'):
            reuse.check_installation(native, self.home)
        for change in [{'os': 'windows'}, {'qemu_runtime': 'virgl-whpx'}, {'arch': 'aarch64'}]:
            self.profile.write_text(json.dumps({**self.config, **change}))
            with self.assertRaises(ValueError):
                guest_config.load(self.profile)

    def test_a_corrupt_registration_is_not_overwritten(self):
        key = guest_registry.register(self.config, self.home)
        path = guest_registry.directory() / (key + '.json')
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'registry'):
            vm.supervise(self.config, self.home, False)
        self.assertEqual(path.read_text(), '{}')

    def test_missing_pid_file_does_not_override_an_active_listener(self):
        import socket
        with socket.socket() as busy:
            busy.bind(('127.0.0.1', 0))
            busy.listen()
            conflict = {**self.config, 'ssh_port': busy.getsockname()[1]}
            with self.assertRaisesRegex(RuntimeError, 'endpoint'):
                vm.supervise(conflict, self.home, False)
        self.assertEqual(guest_registry.entries(), [])

    def supervised_child(self):
        child = Mock(pid=1234, returncode=None)
        child.poll.side_effect = lambda: child.returncode
        clock = Mock()
        clock.monotonic.side_effect = lambda: 1 + clock.sleep.call_count * 5
        for target, name, value in [
                (vm, 'check_endpoints', Mock()), (vm, 'identity', Mock(return_value='owned')),
                (vm, 'owns_listeners', Mock(return_value=True)), (vm, 'terminate', Mock()),
                (vm.subprocess, 'Popen', Mock(return_value=child)),
                (vm.subprocess, 'run', Mock(return_value=Mock(returncode=0))),
                (vm, 'time', clock)]:
            override = patch.object(target, name, value)
            override.start()
            self.addCleanup(override.stop)
        return child

    def test_resume_preserves_acceptance_without_mutating_a_borrowed_guest(self):
        config = guest_config.load(self.profile)
        config['packages'] = ['xclip']
        child = self.supervised_child()
        qmp = Mock()
        qmp.execute.side_effect = [{'running': True}, {'running': False}, {'running': True}]
        phases = []
        resources = ExitStack()
        self.addCleanup(resources.close)

        def tick(_):
            phases.append(vm.read_record(self.home)['phase'])
            if len(phases) == 1:
                resources.enter_context(TestEnvironmentOwner(self.home))
            if len(phases) >= 3:
                child.returncode = 0

        vm.time.sleep.side_effect = tick
        with patch('guest_screen.Qmp', return_value=qmp), patch.object(vm, 'prepare_runtime', return_value=0) as prepare:
            vm.supervise(config, self.home, False)
        self.assertEqual(phases, ['ready', 'paused', 'ready'])
        prepare.assert_called_once()
        child.stdin.write.assert_not_called()

    def test_resume_publication_is_retried_after_one_write_failure(self):
        child = self.supervised_child()
        qmp = Mock()
        qmp.execute.side_effect = [{'running': flag} for flag in (True, False, True, True)]
        phases = []
        write = vm.write_record

        def publish(path, record):
            if record.get('phase') == 'ready' and len(phases) == 2:
                raise PermissionError('resume receipt')
            write(path, record)

        def tick(_):
            phases.append(vm.read_record(self.home)['phase'])
            if len(phases) == 4:
                child.returncode = 0

        vm.time.sleep.side_effect = tick
        with patch('guest_screen.Qmp', return_value=qmp), patch.object(vm, 'write_record', side_effect=publish):
            vm.supervise(guest_config.load(self.profile), self.home, False)
        self.assertEqual(phases, ['ready', 'paused', 'paused', 'ready'])

    def test_boot_reservation_contention_waits_without_an_apt_attempt(self):
        child = self.supervised_child()
        config = dict(guest_config.load(self.profile), qmp_port=None, packages=['xclip'])
        borrower = ExitStack()
        self.addCleanup(borrower.close)

        def accept(*args, **kwargs):
            if vm.subprocess.run.call_count == 1:
                borrower.enter_context(TestEnvironmentOwner(self.home))
            return Mock(returncode=0)

        def tick(_):
            if vm.time.sleep.call_count == 1:
                self.assertEqual(vm.read_record(self.home)['phase'], 'booting')
                install.assert_not_called()
                borrower.close()
            else:
                self.assertEqual(vm.read_record(self.home)['phase'], 'ready')
                child.returncode = 0

        vm.subprocess.run.side_effect = accept
        vm.time.sleep.side_effect = tick
        with patch.object(vm, 'ensure_packages') as install:
            vm.supervise(config, self.home, False)
        install.assert_called_once()
        child.stdin.write.assert_not_called()

    def test_supervisor_cancel_waits_for_an_active_borrower_to_finish(self):
        child = self.supervised_child()
        borrower = ExitStack()
        self.addCleanup(borrower.close)

        def tick(_):
            if vm.time.sleep.call_count == 1:
                borrower.enter_context(TestEnvironmentOwner(self.home))
                raise vm.Cancelled(signal.SIGINT)
            vm.terminate.assert_not_called()
            self.assertEqual(vm.read_record(self.home)['phase'], 'ready')
            self.assertTrue((self.home / 'session.lock/draining').exists())
            borrower.close()
            with TestEnvironmentOwner() as newcomer, self.assertRaisesRegex(RuntimeError, 'draining'):
                reuse.reserve_guest(newcomer, config)

        vm.time.sleep.side_effect = tick
        config = dict(guest_config.load(self.profile), qmp_port=None)
        with self.assertRaises(vm.Cancelled):
            vm.supervise(config, self.home, False)
        vm.terminate.assert_called_once()
        self.assertFalse((self.home / 'test-environment.lock').exists())
        self.assertFalse((self.home / 'session.lock').exists())

    def test_supervisor_retains_uncertain_apt_without_retry_or_powerdown(self):
        config = guest_config.load(self.profile)
        config.update(packages=['xclip'], qmp_port=None, timeout=15)
        child = self.supervised_child()
        transport = Mock(target='guest')
        transport.ssh.return_value = ['ssh']
        transport.run.side_effect = [b'amd64', b'', b'Inst xclip (1)', subprocess.TimeoutExpired('apt', 300)]
        def tick(_):
            self.assertEqual(vm.read_record(self.home)['phase'], 'runtime-uncertain')
            if vm.time.sleep.call_count == 1:
                raise vm.Cancelled(signal.SIGINT)
            if vm.time.sleep.call_count == 2:
                child.returncode = 0
        vm.time.sleep.side_effect = tick
        with patch.object(vm, 'GuestTransport', return_value=transport), self.assertRaises(subprocess.TimeoutExpired):
            vm.supervise(config, self.home, False)
        self.assertEqual(transport.run.call_count, 4)
        transport.close.assert_called_once()
        child.stdin.write.assert_not_called()
        vm.terminate.assert_not_called()
        self.assertEqual(guest_registry.state(self.config)[0], 'recovery-required')
        self.assertTrue((self.home / 'test-environment.lock').is_dir())

    def test_recovery_status_write_failure_does_not_authorize_shutdown(self):
        config = dict(guest_config.load(self.profile), qmp_port=None, packages=['xclip'])
        child = self.supervised_child()
        write = vm.write_record

        def publish(path, record):
            if record.get('phase') == 'runtime-uncertain':
                raise PermissionError('unwritable')
            write(path, record)

        def interrupt(transport, packages, owner):
            with owner.guest_mutation():
                owner.cancellation.request(signal.SIGINT)
                owner.cancellation.request(signal.SIGTERM)
                owner.checkpoint()

        def tick(_):
            self.assertTrue((self.home / 'test-environment.lock').exists())
            child.returncode = 0

        vm.time.sleep.side_effect = tick
        diagnostics = Mock()
        diagnostics.write.side_effect = BrokenPipeError()
        with patch.object(vm, 'write_record', side_effect=publish), patch.object(sys, 'stderr', diagnostics), \
                patch.object(vm, 'ensure_packages', side_effect=interrupt), self.assertRaises(vm.Cancelled) as caught:
            vm.supervise(config, self.home, False)
        self.assertEqual(caught.exception.status, 128 + signal.SIGINT)
        vm.time.sleep.assert_called_once()
        vm.terminate.assert_not_called()
        child.stdin.write.assert_not_called()

    def test_repeated_signals_during_recovery_preserve_original_cancellation(self):
        config = dict(guest_config.load(self.profile), qmp_port=None, packages=['xclip'])
        child = self.supervised_child()

        def interrupt(transport, packages, owner):
            with owner.guest_mutation():
                signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
                owner.checkpoint()

        def tick(_):
            self.assertEqual(vm.read_record(self.home)['phase'], 'runtime-uncertain')
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
            child.returncode = 0

        def cancel(number, frame):
            raise vm.Cancelled(number)

        vm.time.sleep.side_effect = tick
        self.addCleanup(signal.signal, signal.SIGTERM, signal.signal(signal.SIGTERM, cancel))
        with patch.object(vm, 'ensure_packages', side_effect=interrupt), self.assertRaises(vm.Cancelled) as caught:
            vm.supervise(config, self.home, False)
        self.assertEqual(caught.exception.status, 130)
        vm.terminate.assert_not_called()
        self.assertFalse((self.home / 'session.lock').exists())
        self.assertTrue((self.home / 'test-environment.lock').exists())

    def test_retained_runtime_only_stops_after_recovery_and_explicit_request(self):
        config = dict(guest_config.load(self.profile), qmp_port=None, packages=['xclip'])
        child = self.supervised_child()
        child.stdin.write.side_effect = lambda data: setattr(child, 'returncode', 0)
        lock = self.home / 'test-environment.lock'

        def lost_reply(transport, packages, owner):
            with owner.guest_mutation():
                raise RuntimeError('lost reply')

        def tick(_):
            if child.poll() is not None:
                return
            self.assertLessEqual(vm.time.sleep.call_count, 2)
            child.stdin.write.assert_not_called()
            if vm.time.sleep.call_count == 1:
                self.assertEqual(json.loads((lock / 'owner.json').read_text())['phase'], 'cleanup-uncertain')
                # Simulate verified out-of-band recovery in the fixture.
                (lock / 'owner.json').unlink()
                lock.rmdir()
            elif vm.time.sleep.call_count == 2:
                current = vm.read_record(self.home)
                vm.write_record(self.home / ('stop-' + current['token'] + '.json'), {'force': False})

        vm.time.sleep.side_effect = tick
        with patch.object(vm, 'ensure_packages', side_effect=lost_reply), self.assertRaisesRegex(RuntimeError, 'lost reply'):
            vm.supervise(config, self.home, False)
        child.stdin.write.assert_called_once_with(b'system_powerdown\n')
        vm.terminate.assert_not_called()
        reuse.check_idle(self.home)

    def test_failed_package_check_requests_shutdown_once_without_marking_ready(self):
        config = guest_config.load(self.profile)
        config['packages'] = ['xclip']
        receipt = self.home / 'installed.json'
        original = receipt.read_bytes()
        child = self.supervised_child()
        config['qmp_port'] = None

        def powerdown(data):
            self.assertEqual(data, b'system_powerdown\n')
            child.returncode = 0
        child.stdin.write.side_effect = powerdown
        with patch.object(vm, 'prepare_runtime', side_effect=RuntimeError('first failure')) as prepare, \
                patch.object(vm, 'write_record', wraps=vm.write_record) as write, \
                self.assertRaisesRegex(RuntimeError, 'first failure'):
            vm.supervise(config, self.home, False)
        prepare.assert_called_once()
        child.stdin.write.assert_called_once()
        vm.terminate.assert_not_called()
        self.assertNotIn('ready', [call.args[1].get('phase') for call in write.call_args_list])
        self.assertEqual(receipt.read_bytes(), original)
        self.assertFalse((self.home / 'session.lock').exists())

    def test_appium_checks_additions_under_the_test_lease_before_forwarding(self):
        import test_environment as environment
        requested = self.capture(packages=['xclip'])
        original = self.record.read_bytes()
        transport = Mock()

        def verify(actual_transport, packages, owner):
            self.assertIs(actual_transport, transport)
            self.assertEqual(owner.path, self.home / 'test-environment.lock')
            self.assertTrue((self.home / 'test-environment.lock').is_dir())
            self.assertEqual(packages, tuple(requested['desktop']['packages']))
            raise RuntimeError('stop before forwarding')
        options = {'workspace': self.home, 'appium': {'guest': self.profile},
                   'environment': {}, 'requirements': self.file}
        with patch.object(reuse, 'ready_record'), \
                patch.object(environment, 'LinuxTransport', return_value=transport), \
                patch.object(environment, 'ensure_packages', side_effect=verify), \
                self.assertRaisesRegex(RuntimeError, 'stop before forwarding'):
            environment.run(options, ['unused'])
        transport.forward.assert_not_called()
        transport.close.assert_called_once()
        self.assertEqual(self.record.read_bytes(), original)
        self.assertFalse((self.home / 'test-environment.lock').exists())


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.transport = Mock(target='test@127.0.0.1')
        self.transport.ssh.return_value = ['ssh']
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.lock = self.home / 'test-environment.lock'

    def install(self, packages):
        with TestEnvironmentOwner(self.home) as owner:
            ensure_packages(self.transport, packages, owner)

    def commands(self):
        return [shlex.split(call.args[0][-1]) for call in self.transport.run.call_args_list]

    def test_install_missing_only_then_recheck_and_skip_installed(self):
        existing = b'python3-tk\tamd64\tinstall ok installed\n'
        complete = existing + b'libfaketime\tamd64\tinstall ok installed\n'
        self.transport.run.side_effect = [b'amd64', existing, b'Inst libfaketime (1.0 Ubuntu [amd64])',
                                          b'', b'', complete, b'amd64', complete]
        for _ in range(2):
            self.install(['libfaketime', 'python3-tk', 'libfaketime'])
        writes = [args for args in self.commands() if args[0] == 'sudo']
        self.assertEqual(len(writes), 1)
        self.assertRegex(writes[0][writes[0].index('-c') + 1],
                         r'^"\$@" && /usr/bin/mkdir -m 700 -- /run/qemu-guests-apt\.[0-9a-f]{32}$')
        self.assertEqual(writes[0][-2:], ['install', 'libfaketime'])
        self.assertIn('--no-remove', writes[0])
        self.assertIn('--no-upgrade', writes[0])
        self.assertIn('--no-install-recommends', writes[0])
        self.assertIn('--simulate', self.commands()[2])
        self.assertIn('DPkg::Tools::options::/usr/bin/python3::Version=3', writes[0])
        self.assertTrue(any(a.startswith('DPkg::Pre-Install-Pkgs::=') and 'libfaketime=1.0' in a
                            for a in writes[0]))
        self.assertIn(['dpkg', '--audit'], self.commands())
        self.assertFalse(self.lock.exists())

    def test_no_source_fallback_or_unreviewed_installation(self):
        for package in ['setup.sh', 'build-essential', 'gcc', 'foo-', 'foo+', '--option', 'tk;echo', '.*']:
            self.transport.reset_mock()
            self.transport.run.side_effect = [b'amd64', b'']
            with self.subTest(package=package), self.assertRaises(ValueError):
                self.install([package])
            self.assertFalse(any('apt-get' in args for args in self.commands()))

    def test_read_only_preflight_timeout_does_not_retain_a_lease(self):
        self.transport.run.side_effect = [b'amd64', b'', subprocess.TimeoutExpired('plan', 90)]
        with self.assertRaises(subprocess.TimeoutExpired):
            self.install(['xclip'])
        self.assertFalse(self.lock.exists())

    def test_lost_install_acknowledgement_retains_lease_until_recovery(self):
        self.transport.run.side_effect = [b'amd64', b'', b'Inst xclip (1)', subprocess.TimeoutExpired('apt', 300)]
        with self.assertRaises(subprocess.TimeoutExpired):
            self.install(['xclip'])
        self.assertEqual(json.loads((self.lock / 'owner.json').read_text())['phase'], 'cleanup-uncertain')
        with self.assertRaises(FileExistsError):
            self.install(['xclip'])
        self.assertEqual(sum('sudo' in args for args in self.commands()), 1)

    def test_cancellation_during_install_is_preserved_with_the_lease(self):
        cancelled = vm.Cancelled(2)
        self.transport.run.side_effect = [b'amd64', b'', b'Inst xclip (1)', cancelled]
        with self.assertRaises(vm.Cancelled) as raised:
            self.install(['xclip'])
        self.assertIs(raised.exception, cancelled)
        self.assertEqual(json.loads((self.lock / 'owner.json').read_text())['phase'], 'cleanup-uncertain')

    def test_unfinished_dpkg_configuration_prevents_release(self):
        self.transport.run.side_effect = [b'amd64', b'', b'Inst xclip (1)', b'', b'partially installed']
        with self.assertRaisesRegex(RuntimeError, 'verification failed'):
            self.install(['xclip'])
        self.assertTrue(self.lock.is_dir())

    def test_apt_hook_accepts_reviewed_unpack_and_configuration(self):
        transaction = ('VERSION 3\noption=value\n\n'
                       'xclip - - none < 1.0 amd64 none /path/xclip.deb\n'
                       'font - - none < 2:1.0 all foreign /path/font.deb\n'
                       'xclip - - none < 1.0 amd64 none **CONFIGURE**\n')
        self.assertTrue(guest_apt_guard.matches(io.StringIO(transaction), {'xclip': '1.0', 'font': '2:1.0'}))

    def test_apt_hook_rejects_unreviewed_changes_before_unpack(self):
        unpack = 'xclip - - none < 1.0 amd64 none /path/xclip.deb\n'
        for action in [unpack.replace('1.0', '2.0'), unpack.replace('amd64', 'i386'),
                       unpack.replace('- - none', '0.5 amd64 none'), unpack + unpack,
                       unpack + 'other - - none < 1.0 amd64 none /path/other.deb\n',
                       unpack + 'other - - none < 1.0 amd64 none **CONFIGURE**\n',
                       unpack.replace('/path/xclip.deb', '**REMOVE**'), '', 'invalid']:
            with self.subTest(action=action):
                self.assertFalse(guest_apt_guard.matches(io.StringIO('VERSION 3\n\n' + action), {'xclip': '1.0'}))

    def test_plan_rejects_upgrades_removals_and_transitive_build_tools(self):
        for extra in [b'Inst old [1] (2)', b'Remv package [1]', b'Inst g++ (1)', b'Inst gcc-14 (1)',
                      b'Inst python3-dev (1)', b'Inst linux-headers-dev (1)', b'Inst gfortran-14 (1)',
                      b'Inst golang-go (1)']:
            self.transport.reset_mock()
            self.transport.run.side_effect = [b'amd64', b'', b'Inst xclip (1)\n' + extra]
            with self.subTest(extra=extra), self.assertRaises(RuntimeError):
                self.install(['xclip'])
            self.assertFalse(any('sudo' in args for args in self.commands()))

    def test_no_retry_or_success_when_post_install_verification_fails(self):
        self.transport.run.side_effect = [b'amd64', b'', b'Inst xclip (1)', b'', b'', b'']
        with self.assertRaisesRegex(RuntimeError, 'verification failed'):
            self.install(['xclip'])
        self.assertEqual(sum('sudo' in args for args in self.commands()), 1)

    def test_foreign_library_does_not_satisfy_amd64_requirement(self):
        self.transport.run.side_effect = [b'amd64', b'libfaketime\ti386\tinstall ok installed\n', b'']
        with self.assertRaisesRegex(RuntimeError, 'plan'):
            self.install(['libfaketime'])
        self.assertIn('--simulate', self.commands()[-1])

    def test_arch_independent_and_held_packages_are_already_installed(self):
        self.transport.run.side_effect = [
            b'amd64', b'fonts-noto-core\tall\tinstall ok installed\nxclip\tamd64\thold ok installed\n']
        self.install(['fonts-noto-core', 'xclip'])
        self.assertEqual(len(self.commands()), 2)

    def test_foreign_architecture_cannot_install_anything(self):
        self.transport.run.return_value = b'arm64'
        with self.assertRaisesRegex(RuntimeError, 'amd64'):
            self.install(['xclip'])
        self.assertEqual(self.commands(), [['dpkg', '--print-architecture']])


if __name__ == '__main__':
    unittest.main()
