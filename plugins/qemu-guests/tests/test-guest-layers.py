"""Exercise real QCOW2 backing files and transitions on tiny disposable disks."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import guest_layers as layers
import guest_lease as lease
import guest_registry as registry
import guest_templates as templates
from guest_reuse import installation_record
from process_identity import write_record

spec = importlib.util.spec_from_file_location('vm', SCRIPTS / 'guest-vm.py')
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)


class DiskAdmissionTests(unittest.TestCase):
    def test_missing_receipt_does_not_admit_an_overlay_as_a_legacy_disk(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            disk = home / layers.DISK
            disk.write_bytes(b'QFI\xfb' + b'\0' * 11 + b'\x01')
            with self.assertRaisesRegex(ValueError, 'Unregistered'):
                layers.check_disk({}, home)
            disk.write_bytes(b'QFI\xfb' + b'\0' * 12)
            self.assertIsNone(layers.check_disk({}, home))

    def test_clones_require_independent_writable_hardware(self):
        drive = ['-drive', 'if=ide,file={disk},format=qcow2']
        templates.check_layout({'hardware_args': drive + ['-drive', 'file={state}/vars.fd,if=pflash']})
        for other in (['-drive', 'file=shared.fd,if=pflash'], ['-hda', 'extra'], ['-snapshot']):
            with self.subTest(other=other), self.assertRaises(ValueError):
                templates.check_layout({'hardware_args': drive + other})
        for option in ('snapshot=on', 'readonly=on', 'read-only=on', 'auto-read-only=on', 'format=raw', 'file=other.qcow2'):
            with self.subTest(option=option), self.assertRaises(ValueError):
                templates.check_layout({'hardware_args': ['--drive', drive[1] + ',' + option]})


    def test_managed_backend_must_be_attached_and_cannot_be_redirected(self):
        drive = ['-drive', 'id=work,if=none,file={disk},format=qcow2']
        attached = [*drive, '-device', 'ide-hd,drive=work']
        templates.check_layout({'hardware_args': attached})
        for args in (drive, [*drive, '-device', 'ide-hd,drive=another'],
                     [*attached, '-drive', 'file=other.qcow2,snapshot=on,if=ide'],
                     [*attached, '-set', 'drive.work.file=other.qcow2'],
                     [*attached, '--set', 'drive.work.snapshot=on']):
            with self.subTest(args=args), self.assertRaises(ValueError):
                templates.check_layout({'hardware_args': args})

    def test_install_and_interrupted_install_use_the_same_disk_rules_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            config = vm.load(SCRIPTS.parent / 'profiles' / 'ubuntu.json')
            home = root / 'new'
            config.update(state_dir=str(home), hardware_args=['-drive', 'file=other.qcow2,format=qcow2'])
            with self.assertRaisesRegex(ValueError, 'drive|disk'):
                vm.launch(config, home, True)
            self.assertFalse(home.exists())
            home.mkdir()
            (home / layers.BOOTSTRAP).touch()
            with self.assertRaisesRegex(ValueError, 'drive|disk'):
                vm.arguments(config, home, True, launch='a' * 32)

    def test_supplied_macos_bootloader_and_system_disk_are_distinct(self):
        config = vm.load(SCRIPTS.parent / 'profiles' / 'macos-kvm.json')
        templates.check_layout(config)


@unittest.skipUnless(shutil.which('qemu-img'), 'Install qemu-img to exercise real backing files')
class LayerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.addCleanup(self.unlock)
        env = patch.dict(os.environ, QEMU_GUESTS_REGISTRY_DIR=str(self.root / 'registry'), QEMU_GUEST_SCOPE='')
        env.start()
        self.addCleanup(env.stop)
        self.home = self.root / 'source'
        self.home.mkdir()
        key = self.root / 'key'
        key.touch()
        (self.root / 'key.pub').write_text('ssh-ed25519 AAAA test')
        self.profile = self.root / 'profile.json'
        self.profile.write_text(json.dumps(dict(name='source', os='ubuntu', state_dir=str(self.home),
                                                base_image='unused', media_sha256='a' * 64, disk_size='8M',
                                                access_key=str(key), ssh_port=38415)))
        self.config = vm.load(self.profile)
        for module in (layers, templates):
            endpoint = patch.object(module, 'check_endpoints')
            endpoint.start()
            self.addCleanup(endpoint.stop)
        registry.register(self.config, self.home)
        write_record(self.home / 'installation.json', installation_record(self.config))
        write_record(self.home / 'installed.json', {'os': 'ubuntu'})
        self.disk = self.home / layers.DISK
        self.store = self.root / 'image store'
        self.adapter = self.root / 'fixture.py'
        self.adapter.write_text("import json,sys\nassert sys.argv[1] == 'ubuntu'\n"
                                "print(json.dumps(dict(version=1, generalized=True, os='ubuntu')))\n")
        self.command('qemu-img', 'create', '-q', '-f', 'qcow2', self.disk, '8M')

    def unlock(self):
        for base in self.root.rglob('base.qcow2'):
            base.chmod(0o600)

    def command(self, *args):
        return subprocess.run(args, check=True, capture_output=True, timeout=30).stdout

    def publish(self):
        return Path(templates.publish(self.config, self.store, self.adapter, vm.private_home)['base']).parent

    def clone(self, source, index=1, **kwargs):
        config = dict(self.config, name='clone' + str(index), state_dir=str(self.root / str(index)),
                      ssh_port=38415 + index)
        config.update(kwargs)
        record = templates.clone(config, source, None, vm.private_home)
        self.assertEqual(record, layers.check_disk(config, Path(config['state_dir']), full=True))
        return config

    def test_original_bytes_become_private_read_only_base_and_not_a_template(self):
        original = layers.digest(self.disk)
        record = layers.layer(self.config, self.store)
        self.assertEqual(original, record['sha256'])
        self.assertEqual(layers.check_disk(self.config, self.home, full=True), record)
        self.assertEqual(layers.layer(self.config, self.store), record)
        base = Path(record['base'])
        self.assertFalse(base.stat().st_mode & 0o222)
        self.assertNotEqual(base.stat().st_ino, self.disk.stat().st_ino)
        with self.assertRaises(FileNotFoundError):
            self.clone(base.parent)
        self.assertFalse((self.home / layers.PENDING).exists())

    def test_first_cold_run_seals_only_a_newly_accepted_installation(self):
        marker = self.home / layers.BOOTSTRAP
        with lease.guard(self.home / lease.SESSION):
            layers.finish_install(self.config, self.home)
            self.assertFalse((self.home / layers.LAYER).exists())
            write_record(marker, {'disk': layers.fingerprint(self.disk)[:2]})
            (self.home / 'installed.json').unlink()
            layers.finish_install(self.config, self.home)
            self.assertTrue(marker.is_file())
            write_record(self.home / 'installed.json', {'os': 'ubuntu'})
            layers.finish_install(self.config, self.home)
            self.assertFalse(marker.exists())
            self.assertEqual(layers.check_disk(self.config, self.home)['mode'], 'private')

    def test_active_guards_block_disk_capture_and_preserve_the_only_original(self):
        original = layers.digest(self.disk)
        for name in (lease.SESSION, lease.TEST, lease.STOP):
            with lease.guard(self.home / name), self.assertRaises(FileExistsError):
                layers.layer(self.config, self.store)
        with patch.object(layers, 'check_endpoints', side_effect=RuntimeError('busy')), self.assertRaises(RuntimeError):
            layers.layer(self.config, self.store)
        self.assertFalse(self.store.exists())
        self.assertEqual(original, layers.digest(self.disk))

    def test_state_config_is_expanded_before_offline_changes(self):
        config = dict(self.config, hardware_args=['-readconfig', '{state}/hardware.qemu',
                                                '-drive', 'file={disk},format=qcow2'])
        (self.home / 'hardware.qemu').write_text('[drive "firmware"]\n  readonly = "on"\n')
        with self.assertRaisesRegex(ValueError, 'layered guest drives'):
            layers.layer(config, self.store)
        self.assertFalse((self.home / layers.LAYER).exists())
        self.assertFalse(self.store.exists())

    def test_failed_link_leaves_legacy_guest_usable_and_can_retry_elsewhere(self):
        with patch.object(layers.os, 'link', side_effect=PermissionError()), self.assertRaises(PermissionError):
            layers.layer(self.config, self.store)
        self.assertIsNone(layers.check_disk(self.config, self.home))
        self.assertEqual(layers.layer(self.config, self.root / 'other')['mode'], 'private')

    def test_partial_qcow2_is_never_reopened_as_a_migration_candidate(self):
        partial = []

        def interrupted(config, base, candidate):
            partial.append(candidate)
            candidate.write_bytes(b'partial')
            raise InterruptedError()

        with patch.object(layers, 'overlay', side_effect=interrupted), self.assertRaises(InterruptedError):
            layers.layer(self.config, self.store)
        partial[0].parent.mkdir(exist_ok=True)
        partial[0].write_bytes(b'retained')
        layers.layer(self.config, self.store)
        self.assertEqual(partial[0].read_bytes(), b'retained')
        layers.check_disk(self.config, self.home, full=True)

    def test_resume_before_atomic_swap_uses_the_original_and_refuses_a_different_root(self):
        with patch.object(layers, 'overlay', side_effect=InterruptedError()), self.assertRaises(InterruptedError):
            layers.layer(self.config, self.store)
        with self.assertRaisesRegex(RuntimeError, 'Interrupted'):
            layers.check_disk(self.config, self.home)
        with self.assertRaises(ValueError):
            layers.layer(self.config, self.root / 'different')
        record = layers.layer(self.config, self.store)
        self.assertEqual(layers.check_disk(self.config, self.home, full=True), record)

    def test_resume_after_swap_preserves_the_leaf_and_never_adds_a_third_layer(self):
        with patch.object(layers, 'readonly', side_effect=InterruptedError()), self.assertRaises(InterruptedError):
            layers.layer(self.config, self.store)
        before = self.disk.stat().st_ino
        layers.layer(self.config, self.store)
        self.assertEqual(before, self.disk.stat().st_ino)
        layers.check_disk(self.config, self.home, full=True)

    def test_changed_backing_file_refuses_cold_boot(self):
        record = layers.layer(self.config)
        base = Path(record['base'])
        base.chmod(0o600)
        with self.assertRaisesRegex(ValueError, 'writable'):
            layers.check_disk(self.config, self.home)
        with base.open('ab') as stream:
            stream.write(b'changed')
        layers.readonly(base)
        with self.assertRaises(ValueError):
            layers.check_disk(self.config, self.home)

    @unittest.skipUnless(shutil.which('qemu-io'), 'Need qemu-io for independent writes')
    def test_two_clones_share_only_the_generalized_base_and_keep_writes_private(self):
        layers.layer(self.config, self.store)
        self.command('qemu-io', '-f', 'qcow2', '-c', 'write -P 0x41 0 4096', self.disk)
        source = self.publish()
        a, b = self.clone(source), self.clone(source, 2)
        first, second = [Path(config['state_dir']) for config in (a, b)]
        left, right = [layers.check_disk(config, home) for config, home in ((a, first), (b, second))]
        self.assertEqual(left['base'], right['base'])
        self.assertNotEqual(left['guest'], right['guest'])
        self.command('qemu-io', '-f', 'qcow2', '-c', 'write -P 0x42 0 4096', first / layers.DISK)
        for disk in (self.disk, second / layers.DISK, Path(left['base'])):
            self.command('qemu-io', '-r', '-f', 'qcow2', '-c', 'read -P 0x41 0 4096', disk)
        self.command('qemu-io', '-r', '-f', 'qcow2', '-c', 'read -P 0x42 0 4096', first / layers.DISK)
        self.assertNotEqual((first / 'seed/meta-data').read_bytes(), (second / 'seed/meta-data').read_bytes())
        self.assertFalse((first / 'installed.json').exists())
        self.assertFalse((first / 'known_hosts').exists())
        with patch.object(vm, 'endpoint', return_value=first / 'socket'):
            self.assertIn('seed.iso', str(vm.arguments(a, first, False)))
            write_record(first / 'installed.json', {'os': 'ubuntu'})
            self.assertNotIn('seed.iso', str(vm.arguments(a, first, False)))

    def test_swapping_sibling_overlays_with_identical_bases_is_detected(self):
        source = self.publish()
        a, b = self.clone(source), self.clone(source, 2)
        first, second = [Path(config['state_dir']) for config in (a, b)]
        (first / layers.DISK).replace(second / layers.DISK)
        with self.assertRaisesRegex(ValueError, 'registered instance'):
            layers.check_disk(b, second)

    def test_ubuntu_clone_binds_actual_drive_and_seed_until_first_acceptance(self):
        source = self.publish()
        config = self.clone(source)
        home = Path(config['state_dir'])
        receipt = layers.check_disk(config, home)
        self.assertIn(receipt['instance'], vm.acceptance(config, home)[-1])
        with patch.object(vm, 'endpoint', return_value=home / 'control'):
            for option in (['-drive', f'file={self.disk},format=qcow2'],
                           ['--drive', 'file={disk},format=qcow2,snapshot=on']):
                with self.subTest(option=option), self.assertRaises(ValueError):
                    vm.arguments(dict(config, hardware_args=option), home, False)
        with self.assertRaises(ValueError):
            layers.check_disk(dict(config, acceptance=['custom']), home)
        other = Path(self.clone(source, 2)['state_dir'])
        shutil.copyfile(other / 'seed.iso', home / 'seed.iso')
        with self.assertRaisesRegex(ValueError, 'identity or seed'):
            layers.check_disk(config, home)

    def test_native_desktop_clones_keep_the_receipt_and_reject_a_runtime_switch(self):
        self.config.update(graphical=True, qmp_port=38450)
        record = {'sha256': 'c' * 64, 'desktop': {'width': 1280, 'height': 800, 'packages': []},
                  'runtime': {}, 'hooks': {'host_prepare': [], 'guest_setup': []}}
        write_record(self.home / 'runtime-requirements.json', record)
        write_record(self.home / 'installation.json', installation_record(self.config, record))
        registry.register(self.config, self.home)
        source = self.publish()
        clone = self.clone(source, qmp_port=38451)
        home = Path(clone['state_dir'])
        layers.check_installation(clone, home)
        self.assertIn('/opt/qemu-guests/verify.py', vm.acceptance(clone, home)[-1])
        with self.assertRaisesRegex(ValueError, 'does not match'):
            self.clone(source, index=2, qmp_port=38452, appium={'sha256': 'f' * 64})
        (home / 'runtime-requirements.json').unlink()
        with self.assertRaisesRegex(ValueError, 'Incompatible'):
            layers.check_installation(clone, home)

    def test_clone_publication_never_reserves_a_partial_instance(self):
        source = self.publish()

        def interrupted(path, data):
            if path.name == 'installation.json':
                raise InterruptedError()
            write_record(path, data)

        with patch.object(templates, 'write_record', side_effect=interrupted), self.assertRaises(InterruptedError):
            self.clone(source)
        home = self.root / '1'
        self.assertFalse(home.exists())
        self.assertIsNone(registry.registered(home))
        with patch.object(registry, 'write_record', side_effect=InterruptedError), self.assertRaises(InterruptedError):
            self.clone(source)
        self.assertTrue((home / 'installation.json').is_file())
        clone = dict(self.config, name='clone1', state_dir=str(home), ssh_port=38416)
        self.assertEqual(layers.check_disk(clone, home)['mode'], 'clone')
        with self.assertRaisesRegex(ValueError, 'name and ports'):
            layers.check_disk(dict(clone, ssh_port=self.config['ssh_port']), home)
        self.clone(source, 2, name='clone1', ssh_port=38416)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            registry.register(clone, home, clone=True)
        self.assertIsNone(registry.registered(home))
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            registry.register(dict(self.config, ssh_port=38416), self.home)

    def test_clone_validates_generated_hardware_inside_unpublished_directory(self):
        source = self.publish()
        adapter = self.root / 'provision.py'
        config = dict(self.config, state_dir=str(self.root / 'new'), name='clone', ssh_port=38416,
                      hardware_args=['-readconfig', '{state}/devices.conf', '-drive', 'file={disk},format=qcow2'])
        for section in ('drive', 'device'):
            adapter.write_text(
                "import json,sys,pathlib\n"
                f"pathlib.Path('devices.conf').write_text('[{section}]\\n')\n"
                "record=json.loads(pathlib.Path(sys.argv[3]).read_text())\n"
                "print(json.dumps({'version':1,'os':'ubuntu','instance-id':record['instance-id']}))\n")
            home = Path(config['state_dir'])
            if section == 'drive':
                with self.assertRaisesRegex(ValueError, 'layered guest drives'):
                    templates.clone(config, source, adapter, vm.private_home)
                self.assertFalse(home.exists())
                self.assertIsNone(registry.registered(home))
            else:
                templates.clone(config, source, adapter, vm.private_home)
                self.assertTrue((home / 'devices.conf').is_file())
                templates.check_layout(config)

    def test_new_install_checks_for_an_existing_clone_before_creating_disk(self):
        source = self.publish()
        clone = self.clone(source)
        home = self.root / 'conflict'
        config = dict(clone, state_dir=str(home))
        with patch.object(vm, 'initialize', side_effect=AssertionError('disk creation')) as initialize, \
                self.assertRaisesRegex(ValueError, 'conflicts'):
            vm.launch(config, home, True)
        initialize.assert_not_called()

    def test_publication_requires_the_original_account(self):
        self.config['ssh_user'] = 'different'
        with self.assertRaisesRegex(ValueError, 'ssh_user'):
            self.publish()
        self.assertFalse(self.store.exists())
        legacy = installation_record(self.config)
        legacy.pop('ssh_user')
        write_record(self.home / 'installation.json', legacy)
        with self.assertRaisesRegex(ValueError, 'complete installation receipt'):
            self.publish()
        self.assertEqual(layers.layer(self.config, self.store)['mode'], 'private')

    def test_legacy_installation_cannot_attest_to_a_guessed_appium_archive(self):
        self.config['appium'] = {'sha256': 'b' * 64, 'host_port': 4731}
        write_record(self.home / 'installation.json', {'os': 'ubuntu', 'media_sha256': 'a' * 64})
        with self.assertRaisesRegex(ValueError, 'complete installation receipt'):
            self.publish()
        self.assertFalse(self.store.exists())
        self.assertEqual(layers.layer(self.config, self.store)['mode'], 'private')

    def test_clone_requires_matching_template_and_unused_name_path_and_ports(self):
        source = self.publish()
        for changes in (dict(media_sha256='b' * 64), dict(graphical=True), dict(disk_size='16M'),
                        dict(ssh_port=self.config['ssh_port']), dict(state_dir=str(self.home)), dict(name='source')):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.clone(source, **changes)
        self.clone(source)
        with self.assertRaises(ValueError):
            self.clone(source, 2, ssh_port=38416)

    def test_preparation_failure_cannot_publish_an_untreated_disk(self):
        self.adapter.write_text('pass')
        with self.assertRaises(ValueError):
            self.publish()
        self.adapter.write_text('raise SystemExit(17)')
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish()
        self.assertFalse(list(self.store.rglob('template.json')))
        self.assertTrue(self.disk.is_file())


if __name__ == '__main__':
    unittest.main()
