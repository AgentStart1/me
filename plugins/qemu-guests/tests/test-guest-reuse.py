"""Work-guest reuse, compatibility and bounded Ubuntu dependency checks."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import guest_config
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

    def test_failed_package_check_requests_shutdown_once_without_marking_ready(self):
        config = guest_config.load(self.profile)
        config['packages'] = ['xclip']
        receipt = self.home / 'installed.json'
        original = receipt.read_bytes()
        child = Mock(pid=1234, returncode=None)
        child.poll.side_effect = lambda: child.returncode

        def powerdown(data):
            self.assertEqual(data, b'system_powerdown\n')
            child.returncode = 0
        child.stdin.write.side_effect = powerdown
        with patch.object(vm, 'check_endpoints'), \
                patch.object(vm.subprocess, 'Popen', return_value=child), \
                patch.object(vm.subprocess, 'run', return_value=Mock(returncode=0)), \
                patch.object(vm, 'identity', return_value='owned'), \
                patch.object(vm, 'owns_listeners', side_effect=lambda pid, ports: ports == {config['ssh_port']}), \
                patch.object(vm, 'prepare_runtime', side_effect=RuntimeError('first failure')) as prepare, \
                patch.object(vm, 'write_record', wraps=vm.write_record) as write, \
                patch.object(vm, 'terminate') as terminate, \
                self.assertRaisesRegex(RuntimeError, 'first failure'):
            vm.supervise(config, self.home, False)
        prepare.assert_called_once()
        child.stdin.write.assert_called_once()
        terminate.assert_not_called()
        self.assertNotIn('ready', [call.args[1].get('phase') for call in write.call_args_list])
        self.assertEqual(receipt.read_bytes(), original)
        self.assertFalse((self.home / 'session.lock').exists())

    def test_appium_checks_additions_under_the_test_lease_before_forwarding(self):
        import test_environment as environment
        requested = self.capture(packages=['xclip'])
        original = self.record.read_bytes()
        transport = Mock()

        def verify(actual_transport, packages):
            self.assertIs(actual_transport, transport)
            self.assertTrue((self.home / 'test-environment.lock').is_dir())
            self.assertEqual(packages, tuple(requested['desktop']['packages']))
            raise RuntimeError('stop before forwarding')
        options = {'workspace': self.home, 'appium': {'guest': self.profile},
                   'environment': {}, 'requirements': self.file}
        with patch.object(environment, 'ready_record'), \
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

    def commands(self):
        return [shlex.split(call.args[0][-1]) for call in self.transport.run.call_args_list]

    def test_install_missing_only_then_recheck_and_skip_installed(self):
        existing = b'python3-tk\tamd64\tinstall ok installed\n'
        complete = existing + b'libfaketime\tamd64\tinstall ok installed\n'
        self.transport.run.side_effect = [b'amd64', existing, b'Inst libfaketime (1.0 Ubuntu [amd64])',
                                          b'', complete, b'amd64', complete]
        for _ in range(2):
            ensure_packages(self.transport, ['libfaketime', 'python3-tk', 'libfaketime'])
        writes = [args for args in self.commands() if args[0] == 'sudo']
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0][-2:], ['install', 'libfaketime'])
        self.assertIn('--no-remove', writes[0])
        self.assertIn('--no-upgrade', writes[0])
        self.assertIn('--no-install-recommends', writes[0])
        self.assertIn('--simulate', self.commands()[2])

    def test_no_source_fallback_or_unreviewed_installation(self):
        for package in ['setup.sh', 'build-essential', 'gcc', 'foo-', 'foo+', '--option', 'tk;echo', '.*']:
            self.transport.reset_mock()
            self.transport.run.side_effect = [b'amd64', b'']
            with self.subTest(package=package), self.assertRaises(ValueError):
                ensure_packages(self.transport, [package])
            self.assertFalse(any('apt-get' in args for args in self.commands()))

    def test_plan_rejects_upgrades_removals_and_transitive_build_tools(self):
        for extra in [b'Inst old [1] (2)', b'Remv package [1]', b'Inst g++ (1)', b'Inst gcc-14 (1)',
                      b'Inst python3-dev (1)', b'Inst linux-headers-dev (1)']:
            self.transport.reset_mock()
            self.transport.run.side_effect = [b'amd64', b'', b'Inst xclip (1)\n' + extra]
            with self.subTest(extra=extra), self.assertRaises(RuntimeError):
                ensure_packages(self.transport, ['xclip'])
            self.assertFalse(any('sudo' in args for args in self.commands()))

    def test_no_retry_or_success_when_post_install_verification_fails(self):
        self.transport.run.side_effect = [b'amd64', b'', b'Inst xclip (1)', b'', b'']
        with self.assertRaisesRegex(RuntimeError, 'verification failed'):
            ensure_packages(self.transport, ['xclip'])
        self.assertEqual(sum('sudo' in args for args in self.commands()), 1)

    def test_foreign_library_does_not_satisfy_amd64_requirement(self):
        self.transport.run.side_effect = [b'amd64', b'libfaketime\ti386\tinstall ok installed\n', b'']
        with self.assertRaisesRegex(RuntimeError, 'plan'):
            ensure_packages(self.transport, ['libfaketime'])
        self.assertIn('--simulate', self.commands()[-1])

    def test_arch_independent_and_held_packages_are_already_installed(self):
        self.transport.run.side_effect = [
            b'amd64', b'fonts-noto-core\tall\tinstall ok installed\nxclip\tamd64\thold ok installed\n']
        ensure_packages(self.transport, ['fonts-noto-core', 'xclip'])
        self.assertEqual(len(self.commands()), 2)

    def test_foreign_architecture_cannot_install_anything(self):
        self.transport.run.return_value = b'arm64'
        with self.assertRaisesRegex(RuntimeError, 'amd64'):
            ensure_packages(self.transport, ['xclip'])
        self.assertEqual(self.commands(), [['dpkg', '--print-architecture']])


if __name__ == '__main__':
    unittest.main()
