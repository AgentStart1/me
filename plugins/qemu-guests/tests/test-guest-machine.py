"""On-demand management contracts. No user profile, real VM or external service."""
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import guest_lease as lease
import guest_machine as machine
import guest_process
import guest_qmp
import guest_registry
import guest_session
from process_identity import identity, write_record


class IndependentGuestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.record_file = self.home / 'running.json'
        self.config = dict(state_dir=str(self.home), graphical=False, os='ubuntu', ssh_port=32230)
        self.record = machine.launched(self.config, self.home, 'a' * 32, 'b' * 32, os.getpid(), identity(os.getpid()))
        self.record['phase'] = 'ready'
        write_record(self.record_file, self.record)
        self.directory = self.home / '.qmp'
        self.directory.mkdir(mode=0o700)
        self.socket_path = self.directory / 'control'
        environment = patch.dict(os.environ, QEMU_GUESTS_REGISTRY_DIR=str(self.home / 'registry'),
                                 QEMU_GUEST_SCOPE='')
        environment.start()
        self.addCleanup(environment.stop)
        stop = patch('process_identity.terminate')
        self.kill = stop.start()
        self.addCleanup(stop.stop)

    def recover(self):
        with lease.guard(self.home / lease.SESSION):
            return guest_session.recover(self.config, self.home)

    def test_launch_does_not_depend_on_a_terminal_or_inherit_private_handles(self):
        with patch.object(subprocess, 'Popen') as start, patch.object(guest_process, '_job_limits', return_value=0):
            log = object()
            guest_process.spawn(['qemu'], log, None)
        options = start.call_args.kwargs
        self.assertEqual(options['stdin'], subprocess.DEVNULL)
        self.assertIs(options['stdout'], log)
        self.assertIs(options['stderr'], log)
        self.assertTrue(options['close_fds'])
        if os.name == 'nt':
            self.assertTrue(options['creationflags'] & subprocess.DETACHED_PROCESS)
            self.assertTrue(options['creationflags'] & subprocess.CREATE_NEW_PROCESS_GROUP)
        else:
            self.assertTrue(options['start_new_session'])

    def test_job_exit_policy_is_checked_before_spawning(self):
        self.assertFalse(guest_process._breakaway(0))
        self.assertFalse(guest_process._breakaway(0x3000))
        self.assertTrue(guest_process._breakaway(0x2800))
        with self.assertRaisesRegex(RuntimeError, 'Windows job'):
            guest_process._breakaway(0x2000)

    def test_changed_native_process_or_connected_peer_denies_even_force_before_qmp(self):
        with patch.object(guest_qmp, 'endpoint', return_value=self.socket_path), \
                patch.object(guest_qmp, 'Qmp') as protocol:
            for pid, native in [(os.getpid() + 1, self.record['identity']), (os.getpid(), None)]:
                with patch.object(guest_qmp, '_connect', return_value=pid), \
                        patch.object(guest_qmp, 'identity', return_value=native):
                    self.assertEqual(guest_registry.state(self.config)[0], 'unknown')
                    for force in (True, False):
                        with self.assertRaisesRegex(RuntimeError, 'peer'):
                            machine.powerdown(self.home, self.record, force=force)
                    self.assertEqual(machine.read(self.home), self.record)
                    self.kill.assert_not_called()
                    protocol.assert_not_called()

    def test_force_checks_peer_but_does_not_need_a_responsive_monitor(self):
        with patch.object(guest_qmp, 'endpoint', return_value=self.socket_path), \
                patch.object(guest_qmp, '_connect', return_value=os.getpid()) as peer, \
                patch.object(guest_qmp, 'Qmp', side_effect=TimeoutError) as protocol:
            machine.powerdown(self.home, self.record, force=True)
        peer.assert_called_once()
        protocol.assert_not_called()
        self.kill.assert_called_once_with(self.record)
        self.assertEqual(machine.read(self.home)['phase'], 'stopping')

    def test_windows_async_connect_preserves_the_refused_socket_error_for_recovery(self):
        client = Mock()
        client.fileno.return_value = 42
        client.getsockopt.return_value = 10061
        winsock = Mock()
        winsock.connect.return_value = -1
        winsock.WSAGetLastError.return_value = 10035
        with patch('ctypes.WinDLL', return_value=winsock, create=True), \
                patch('select.select', return_value=([], [], [client])), self.assertRaises(OSError) as caught:
            guest_qmp._windows_connect(client, Path('local'))
        self.assertEqual(caught.exception.errno, 10061)

    def test_failed_acpi_delivery_leaves_a_durable_barrier_for_borrowers(self):
        def dispatch(command):
            self.assertEqual(command, 'system_powerdown')
            self.assertEqual(machine.read(self.home)['phase'], 'stopping')
            raise TimeoutError('reply lost')

        with patch.object(machine, 'control') as stream:
            stream.return_value.__enter__.return_value.execute.side_effect = dispatch
            with self.assertRaisesRegex(TimeoutError, 'reply lost'):
                machine.powerdown(self.home, self.record)
            self.kill.assert_not_called()
            self.assertEqual(machine.read(self.home)['phase'], 'stopping')

    def test_force_rechecks_scope_and_launch_after_connecting(self):
        for changed in ('scope', 'launch'):
            @contextmanager
            def connect(*args, **kwargs):
                if changed == 'scope':
                    (self.home / 'dedicated.json').write_text('{"scope":"unavailable"}')
                else:
                    write_record(self.record_file, {**self.record, 'launch': 'c' * 32})
                yield None

            with patch.object(machine, 'control', connect), self.assertRaises(RuntimeError):
                machine.powerdown(self.home, self.record, force=True)
            self.kill.assert_not_called()
            (self.home / 'dedicated.json').unlink(missing_ok=True)
            self.assertEqual(machine.read(self.home)['phase'], 'ready')

    def test_recovery_refuses_foreign_corrupt_and_live_records_even_without_a_launcher(self):
        for changes in (dict(version=1), dict(version=2.0), dict(session='unknown'), dict(launch='../unsafe'),
                        dict(location='other'), dict(pid=False), dict(phase='done'), dict(ssh_port=0),
                        dict(identity=['relative', 1]), dict(unknown_field=True), {}):
            candidate = {**self.record, **changes}
            write_record(self.record_file, candidate)
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                self.recover()
            self.assertEqual(machine.read(self.home), candidate)
            self.kill.assert_not_called()

    def test_recovery_preserves_non_socket_entries_and_live_listeners(self):
        with patch.object(guest_qmp, 'endpoint', return_value=self.socket_path), \
                patch.object(lease, 'retired_process', return_value=True), \
                patch.object(guest_session, 'check_endpoints'):
            self.socket_path.write_bytes(b'operator')
            with self.assertRaisesRegex(RuntimeError, 'socket file'):
                self.recover()
            self.assertEqual(self.socket_path.read_bytes(), b'operator')
            self.assertEqual(machine.read(self.home), self.record)
            self.socket_path.unlink()
            if os.name != 'nt':
                with socket.socket(socket.AF_UNIX) as live:
                    live.bind(str(self.socket_path))
                    live.listen()
                    with self.assertRaisesRegex(RuntimeError, 'still in use'):
                        self.recover()
                self.assertEqual(machine.read(self.home), self.record)
                self.assertTrue(self.recover())
                self.assertFalse(self.socket_path.exists())

    def test_recovery_rechecks_the_actual_record_after_checking_the_retired_ports(self):
        foreign = {**self.record, 'launch': 'd' * 32}

        def replace(_):
            write_record(self.record_file, foreign)

        with patch.object(lease, 'retired_process', return_value=True), \
                patch.object(guest_session, 'check_endpoints', side_effect=replace), \
                self.assertRaisesRegex(RuntimeError, 'changed'):
            self.recover()
        self.assertEqual(machine.read(self.home), foreign)

    def test_dead_launcher_still_requires_the_original_listener_ports_to_be_idle(self):
        session = self.home / lease.SESSION
        token = machine.session_id(self.record)
        lease.create(session, token)
        launch = guest_session.begin_launch(self.home, token)
        write_record(self.record_file, {**self.record, 'launch': launch})
        self.config['ssh_port'] += 1

        def busy(record):
            if record['ssh_port'] == self.record['ssh_port']:
                raise RuntimeError('old port busy')

        with patch.object(lease, 'retired_process', return_value=True), \
                patch.object(guest_session, 'check_endpoints', side_effect=busy), \
                self.assertRaisesRegex(RuntimeError, 'old port busy'):
            self.recover()
        self.assertTrue(session.exists())
        self.assertTrue(self.record_file.exists())

    def test_panel_uses_concurrent_probes_with_one_deadline_and_preserves_order(self):
        first = threading.Event()
        second = threading.Event()
        budgets = []

        def probe(item, *, deadline):
            budgets.append(deadline)
            if item['id'] == 'first':
                first.set()
                self.assertTrue(second.wait(2))
                return 'unknown', None
            self.assertTrue(first.wait(2))
            second.set()
            return 'ready', self.record

        items = [dict(self.config, id=key, name=key, cpus=1, memory=512) for key in ('first', 'second')]
        with patch.object(guest_registry, 'entries', return_value=items), patch.object(guest_registry, 'state', probe):
            result = guest_registry.snapshot()['items']
        self.assertEqual(len(set(budgets)), 1)
        self.assertEqual([(x['id'], x['state']) for x in result], [('first', 'unknown'), ('second', 'ready')])

    def test_expired_panel_query_never_opens_a_connection_or_supplies_stale_ready(self):
        with patch.object(guest_qmp, 'endpoint', return_value=self.socket_path), \
                patch.object(guest_qmp, '_connect') as connect:
            self.assertEqual(machine.state(self.home, self.record, deadline=0)[0], 'unknown')
        connect.assert_not_called()

    def test_partial_qmp_reply_cannot_extend_the_panel_deadline(self):
        now = [0.0]
        chunks = iter([b'{"QMP":{}}\n', b'{"return":{}}\n', b'{"event":"STOP"}\n{"ret',
                       b'urn":{"running":', b'true}}\r\n'])
        client = Mock()

        def receive(_):
            now[0] += .55
            return next(chunks)

        client.recv.side_effect = receive
        with patch.object(guest_qmp.time, 'monotonic', side_effect=lambda: now[0]):
            monitor = guest_qmp.Qmp(client, deadline=2)
            try:
                with self.assertRaises(TimeoutError):
                    monitor.execute('query-status')
            finally:
                monitor.close()
        self.assertLess(client.settimeout.call_args.args[0], .5)

    def test_qmp_accepts_buffered_events_and_fragmented_replies(self):
        client = Mock()
        client.recv.side_effect = [b'{"QMP":{}}\r\n{"return":{}}\r\n',
                                   b'{"event":"RESUME"}\n{"ret', b'urn":{"running":true}}\n']
        monitor = guest_qmp.Qmp(client)
        try:
            self.assertEqual(monitor.execute('query-status'), {'running': True})
        finally:
            monitor.close()
        client.close.assert_called_once()

    def test_control_path_is_bounded_and_per_boot(self):
        first = guest_qmp.endpoint(Path('state'), 'a' * 32)
        self.assertNotEqual(first, guest_qmp.endpoint(Path('state'), 'b' * 32))
        long_path = Path('long' * 50)
        with patch.object(Path, 'home', return_value=Path('short')):
            short = guest_qmp.endpoint(long_path, 'c' * 32)
            self.assertLess(len(os.fsencode(short)), 108)
            self.assertEqual(short.parts[:2], ('short', '.qemu-guests'))
        with patch.object(Path, 'home', return_value=long_path), self.assertRaisesRegex(ValueError, 'short'):
            guest_qmp.endpoint(long_path, 'c' * 32)
        with self.assertRaises(ValueError):
            guest_qmp.endpoint(self.home, '../invalid')

    @unittest.skipUnless(os.name == 'posix', 'Linux peer credentials and permissions')
    def test_linux_peer_credentials_and_directory_permissions(self):
        self.directory.chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'private'):
            guest_qmp.check_directory(self.directory)
        self.directory.chmod(0o700)
        with socket.socket(socket.AF_UNIX) as server, socket.socket(socket.AF_UNIX) as client:
            server.bind(str(self.socket_path))
            server.listen()
            self.assertEqual(guest_qmp._connect(client, self.socket_path), os.getpid())


if __name__ == '__main__':
    unittest.main()
