"""Real lease CLI and remote templates against a private fake adb filesystem."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tests'))
from shell_test_support import ShellTestCase

RECORD = dict(project_dir='/fixture', test_name='expired-fixture',
              requested_at_utc='1970-01-01T00:00:00Z', acquired_at_utc='1970-01-01T00:00:00Z',
              max_timeout_seconds=1, expires_at_epoch=1, host='fixture-host', pid=1,
              owner_token='expired-private-token')
ENTRY = 'bash "$REPOSITORY/plugins/test-environments/android-device-lock/scripts/adb-device-lock.sh"'
OPTIONS = '--serial fake-device --lock-path /data/local/tmp/test.lock.d --wait-timeout-seconds 0 --poll-seconds 1'


class DeviceLeaseTests(ShellTestCase):
    def setUp(self):
        super().setUp()
        self.install_mocks(Path(__file__).parent / 'fixtures/device-lock')
        (self.root / 'device').mkdir()
        self.env['FAKE_DEVICE_ROOT'] = self.path(self.root / 'device')
        self.lease = self.root / 'device/test.lock.d'

    def command(self, action, token='owner.token', extra='', env=None, status=0):
        return self.run_shell(f'{ENTRY} {action} {OPTIONS} --token-file "$FIXTURE/{token}" {extra}',
                              env=env, status=status)

    def assert_released(self, token='owner.token'):
        for name in ('device/test.lock.d', 'device/test.lock.d.guard', token):
            self.assert_missing(name)

    def test_minimum_lease_duration(self):
        for action in ("acquire", "renew"):
            self.command(action, extra="--max-timeout-seconds 60")
            record = json.loads(self.read("device/test.lock.d/lock.json"))
            self.assertEqual(record["max_timeout_seconds"], 60)
        self.command("release")
        self.assert_released()

    def test_no_sync_skips_device_sync_for_each_command(self):
        for action in ('acquire', 'renew', 'release'):
            self.command(action, extra='--no-sync', env={'FAIL_SYNC': '1'})
        self.assert_missing('device/sync.log')
        self.assert_released()

    def test_acquire_sync_failure_keeps_published_lease_without_retry(self):
        result = self.command('acquire', env={'FAIL_SYNC': '1'}, status=2)
        self.assertIn('Lease published. Device sync failed. Persistence unconfirmed', result.stderr)
        self.assertNotIn('Acquired Android device lock', result.stderr)
        self.assertEqual(self.read('device/sync.log').splitlines(), ['sync'])
        self.assert_missing('device/test.lock.d.guard')
        self.assertIn(self.read('owner.token').strip(), self.read('device/test.lock.d/lock.json'))
        self.command('release')
        self.assert_released()

    def test_renew_sync_failure_keeps_updated_record_and_token(self):
        self.command('acquire')
        before = self.read('owner.token')
        result = self.command('renew', extra='--max-timeout-seconds 123', env={'FAIL_SYNC': '1'}, status=2)
        self.assertIn('Renewal published. Device sync failed', result.stderr)
        self.assertNotIn('Renewed Android device lock', result.stderr)
        self.assertEqual(self.read('owner.token'), before)
        record = json.loads(self.read('device/test.lock.d/lock.json'))
        self.assertEqual(record['max_timeout_seconds'], 123)
        self.assertEqual(record['owner_token'], before.strip())
        self.assert_missing('device/test.lock.d.guard')

    def test_release_can_retry_sync_after_remote_deletion(self):
        self.command('acquire')
        before = self.read('owner.token')
        for outcome in ('Lease deleted', 'Lease already absent'):
            result = self.command('release', env={'FAIL_SYNC': '1'}, status=2)
            self.assertIn(outcome + '. Device sync failed. Persistence unconfirmed', result.stderr)
            self.assertNotIn('Released Android device lock', result.stderr)
            self.assertNotIn(before.strip(), result.stderr)
            self.assertFalse(self.lease.exists())
            self.assert_missing('device/test.lock.d.guard')
            self.assertEqual(self.read('owner.token'), before)
        self.command('release')
        self.assertEqual(self.read('device/sync.log').splitlines(), ['sync'] * 4)
        self.assertEqual(self.read('owner.token'), before)

    def test_invalid_lock_paths(self):
        for path in ('/data/local/tmp/', '/data/local/tmp/../other', '/data/local/tmp/./other', '/'):
            with self.subTest(path=path):
                self.run_shell(f'{ENTRY} acquire {OPTIONS} --token-file "$FIXTURE/owner.token" --lock-path "$1"',
                               path, status=2)

    def test_expired_lease_race_has_one_owner_and_hides_tokens(self):
        self.write('device/test.lock.d/lock.json', json.dumps(RECORD))
        # Both real CLI processes contend on the same fake remote filesystem.
        self.run_shell(f'''{ENTRY} acquire {OPTIONS} --token-file "$FIXTURE/a.token" > "$FIXTURE/a.log" 2>&1 &
a=$!
{ENTRY} acquire {OPTIONS} --token-file "$FIXTURE/b.token" > "$FIXTURE/b.log" 2>&1 &
b=$!
a_status=0; wait "$a" || a_status=$?
b_status=0; wait "$b" || b_status=$?
printf '%s %s' "$a_status" "$b_status" > "$FIXTURE/status"''')
        statuses = self.read('status')
        self.assertIn(statuses, ('0 1', '1 0'),
                      f"contender outputs:\na: {self.read('a.log')}\nb: {self.read('b.log')}")
        token = 'a.token' if self.read('status').startswith('0') else 'b.token'
        self.assertIn(self.read(token).strip(), self.read('device/test.lock.d/lock.json'))
        for name in ('a.log', 'b.log'):
            self.assertNotIn('owner_token', self.read(name))
        self.command('release', token)
        self.assert_released(token)

    def test_existing_token_is_not_reused_for_another_lock(self):
        self.command('acquire')
        before = self.read('owner.token')
        result = self.command('acquire', extra='--lock-path /data/local/tmp/other.lock.d', status=2)
        self.assertIn('already exists', result.stderr)
        self.assertNotIn(before.strip(), result.stderr)
        self.assertEqual(self.read('owner.token'), before)
        self.assert_missing('device/other.lock.d')
        self.assert_missing('device/other.lock.d.guard')
        self.command('release')
        self.assert_released()

    def test_wrong_owner_cannot_renew_or_release(self):
        self.command('acquire')
        before = self.read('device/test.lock.d/lock.json')
        self.write('wrong.token', 'wrong-owner')
        for action in ('renew', 'release'):
            with self.subTest(action=action):
                result = self.command(action, 'wrong.token', status=1)
                self.assertIn('owner token does not match', result.stderr)
                self.assertNotIn('wrong-owner', result.stderr)
                self.assertEqual(self.read('device/test.lock.d/lock.json'), before)
                self.assert_missing('device/test.lock.d.guard')
        self.command('release')
        self.assert_released()

    def test_failed_expired_lease_replacement_is_not_a_timeout(self):
        self.write('device/test.lock.d/lock.json', json.dumps(RECORD))
        result = self.command('acquire', env={'FAIL_REMOTE_RM': '1'}, status=2)
        self.assertIn('Failed to replace expired lease', result.stderr)
        self.assertNotIn('Timed out', result.stderr)
        self.assertEqual(json.loads(self.read('device/test.lock.d/lock.json')), RECORD)
        self.assert_missing('owner.token')
        self.assert_missing('device/test.lock.d.guard')

    def test_failed_publication_removes_lease_and_guard(self):
        self.assertNotEqual(self.command('acquire', env={'FAIL_PUSH': '1'}, status=None).returncode, 0)
        self.assert_released()

    def test_failed_publication_reports_remote_rollback_failure(self):
        result = self.command('acquire', env={'FAIL_PUSH': '1', 'FAIL_REMOTE_RM': '1'}, status=2)
        self.assertIn('Failed to upload lease metadata', result.stderr)
        self.assertIn('Failed to roll back remote lease', result.stderr)
        self.assertNotIn('Acquired Android device lock', result.stderr)
        token = self.read('owner.token').strip()
        self.assertTrue(token)
        self.assertNotIn(token, result.stdout + result.stderr)
        self.assertTrue(self.lease.is_dir())
        self.assert_missing('device/test.lock.d/lock.json')
        self.assert_missing('device/test.lock.d.guard')
        self.assert_missing('device/sync.log')

    def test_guard_cleanup_failure_preserves_local_token_creation_error(self):
        result = self.command('acquire', 'missing-dir/owner.token', env={'FAIL_GUARD_RMDIR': '1'}, status=2)
        self.assertIn('owner.token', result.stderr)
        self.assertIn('Failed to remove mutation guard', result.stderr)
        self.assertNotIn('Acquired Android device lock', result.stderr)
        self.assert_missing('missing-dir/owner.token')
        self.assert_missing('device/test.lock.d')
        self.assertTrue((self.root / 'device/test.lock.d.guard').is_dir())
        self.assert_missing('device/sync.log')

    def test_existing_guard_is_preserved(self):
        (self.root / 'device/test.lock.d.guard').mkdir()
        result = self.command('acquire', status=1)
        self.assertIn('Timed out waiting for Android device lock', result.stderr)
        self.assertIn('Mutation guard exists', result.stderr)
        self.assertTrue((self.root / 'device/test.lock.d.guard').is_dir())
        self.assertFalse(self.lease.exists())

    def test_failed_acquire_guard_cleanup_keeps_published_lease_recoverable(self):
        result = self.command('acquire', env={'FAIL_GUARD_RMDIR': '1'}, status=2)
        self.assertNotIn('Acquired Android device lock', result.stderr)
        self.assertIn('Failed to remove mutation guard', result.stderr)
        self.assertTrue((self.root / 'device/test.lock.d.guard').is_dir())
        record = json.loads(self.read('device/test.lock.d/lock.json'))
        self.assertEqual(record['owner_token'], self.read('owner.token').strip())

    def test_active_lease_timeout_hides_owner(self):
        self.command('acquire')
        token = self.read('owner.token').strip()
        result = self.command('acquire', 'other.token', status=1)
        self.assertIn('Timed out waiting for Android device lock', result.stderr)
        self.assertIn('Active lease', result.stderr)
        self.assertNotIn(token, result.stdout + result.stderr)
        self.assert_missing('other.token')
        self.assertEqual(self.read('device/sync.log').splitlines(), ['sync'])
        self.command('release')

    def test_missing_metadata_is_not_an_expired_lease(self):
        self.lease.mkdir()
        result = self.command('acquire', status=1)
        self.assertIn('Lease metadata is missing', result.stderr)
        self.assertTrue(self.lease.is_dir())
        self.assert_missing('device/test.lock.d/lock.json')

    def test_unavailable_device_is_not_guard_contention(self):
        for failure in ('FAIL_GET_STATE', 'FAIL_MKDIR'):
            with self.subTest(failure=failure):
                result = self.command('acquire', env={failure: '1'}, status=1)
                self.assertIn('ADB', result.stderr)
                self.assertNotIn('Mutation guard exists', result.stderr)
                self.assert_released()

    def test_failed_read_preserves_expired_lease(self):
        self.write('device/test.lock.d/lock.json', json.dumps(RECORD))
        result = self.command('acquire', env={'FAIL_CAT': '1'}, status=1)
        self.assertIn('ADB failed to read lease metadata', result.stderr)
        self.assertNotIn(RECORD['owner_token'], result.stdout + result.stderr)
        self.assertEqual(json.loads(self.read('device/test.lock.d/lock.json')), RECORD)

    def test_failed_probe_cannot_confirm_release(self):
        self.command('acquire')
        before = self.read('owner.token')
        result = self.command('release', env={'FAIL_PROBE': '1'}, status=1)
        self.assertIn('ADB failed to check', result.stderr)
        self.assertNotIn('Released Android device lock', result.stderr)
        self.assertEqual(self.read('owner.token'), before)
        self.assertIn(before.strip(), self.read('device/test.lock.d/lock.json'))
        self.assert_missing('device/test.lock.d.guard')

    def test_invalid_metadata_is_preserved_without_disclosure(self):
        records = {
            'corrupt': '{"expires_at_epoch":1,"owner_token":"must-stay-private", broken}',
            'boolean': json.dumps(RECORD | {'expires_at_epoch': True}),
            'missing': json.dumps({key: value for key, value in RECORD.items() if key != 'host'}),
            'duplicate': json.dumps(RECORD)[:-1] + ',"expires_at_epoch":1}',
            'nonfinite': json.dumps(RECORD | {'extra': float('nan')}),
        }
        for name, content in records.items():
            with self.subTest(kind=name):
                self.write('device/test.lock.d/lock.json', content)
                result = self.command('acquire', status=1)
                self.assertIn('Lease metadata is invalid', result.stderr)
                self.assertEqual(self.read('device/test.lock.d/lock.json'), content)
                self.assertNotIn('must-stay-private', result.stdout + result.stderr)
                self.assertNotIn(RECORD['owner_token'], result.stdout + result.stderr)

    def test_control_characters_roundtrip_through_renewal(self):
        name = 'quoted "name"\nnext line ${owner_token}\n'
        self.run_shell(f'{ENTRY} acquire {OPTIONS} --token-file "$FIXTURE/owner.token" --test-name "$1"', name)
        self.command('renew')
        record = json.loads(self.read('device/test.lock.d/lock.json'))
        self.assertEqual(record['test_name'], name)
        self.assertIs(type(record['expires_at_epoch']), int)
        self.command('release')
        self.assert_released()

    def test_failed_remote_cleanup_keeps_recovery_token(self):
        self.command('acquire')
        before = self.read('owner.token')
        result = self.command('release', env={'FAIL_REMOTE_RM': '1'}, status=1)
        self.assertIn('Failed to delete Android device lock', result.stderr)
        self.assertTrue(before.strip())
        self.assertEqual(self.read('owner.token'), before)
        self.assertIn(before.strip(), self.read('device/test.lock.d/lock.json'))
        self.assert_missing('device/test.lock.d.guard')
        self.assertNotIn('Released Android device lock', result.stdout + result.stderr)
        self.command('release')
        self.assert_released()

    def test_failed_release_guard_cleanup_preserves_token_without_reporting_success(self):
        self.command('acquire')
        before = self.read('owner.token')
        result = self.command('release', env={'FAIL_GUARD_RMDIR': '1'}, status=2)
        self.assertNotIn('Released Android device lock', result.stdout + result.stderr)
        self.assertEqual(self.read('device/sync.log').splitlines(), ['sync'])
        self.assertIn('Failed to remove mutation guard', result.stderr)
        self.assertNotIn(before.strip(), result.stdout + result.stderr)
        self.assertFalse(self.lease.exists())
        self.assertTrue((self.root / 'device/test.lock.d.guard').is_dir())
        self.assertEqual(self.read('owner.token'), before)

    def test_guard_failure_does_not_hide_lease_deletion_failure(self):
        self.command('acquire')
        result = self.command('release', env={'FAIL_REMOTE_RM': '1', 'FAIL_GUARD_RMDIR': '1'}, status=2)
        self.assertIn('Failed to delete Android device lock', result.stderr)
        self.assertIn('Failed to remove mutation guard', result.stderr)
        self.assertNotIn('Released Android device lock', result.stderr)
        token = self.read('owner.token').strip()
        self.assertIn(token, self.read('device/test.lock.d/lock.json'))
        self.assertNotIn(token, result.stdout + result.stderr)

    def test_failed_renew_guard_cleanup_does_not_report_success(self):
        self.command('acquire')
        result = self.command('renew', extra='--max-timeout-seconds 123',
                              env={'FAIL_GUARD_RMDIR': '1'}, status=2)
        self.assertNotIn('Renewed Android device lock', result.stdout + result.stderr)
        self.assertIn('Failed to remove mutation guard', result.stderr)
        record = json.loads(self.read('device/test.lock.d/lock.json'))
        self.assertEqual(record['max_timeout_seconds'], 123)
        self.assertEqual(record['owner_token'], self.read('owner.token').strip())

    def test_repeated_release_does_not_remove_an_unverified_token(self):
        self.command('acquire')
        self.command('release')
        self.assert_released()
        self.write('other.token', 'another-lease')
        result = self.command('release', 'other.token')
        self.assertIn('No Android device lock exists', result.stderr)
        self.assertEqual(self.read('other.token'), 'another-lease')
        self.assert_missing('device/test.lock.d.guard')


if __name__ == '__main__':
    unittest.main()
