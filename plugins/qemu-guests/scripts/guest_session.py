"""Recover a foreground work session without ever adopting or signalling an orphan."""
from contextlib import contextmanager
import json
import re
import uuid

import guest_lease as lease
from guest_registry import registered
from guest_reuse import check_endpoints, check_idle, check_registration
from process_identity import write_record
from resource_ownership import defer_cancellation


def _set_work(home, token, work):
    path = home / lease.SESSION
    owner = lease.read(path)
    if owner['token'] != token:
        raise RuntimeError('Session lease changed; inspect retained state')
    updated = {**owner, 'phase': 'active', 'work': work}
    write_record(path / 'owner.json', updated)
    return updated


def initializing(home, token):
    _set_work(home, token, {'kind': 'initializing'})


def begin_launch(home, token):
    # A cold boot reuses the session token. The previous PID cannot attest to
    # the next child in the gap between Popen and publication of running.json.
    lease.check_scope(home)
    launch = uuid.uuid4().hex
    _set_work(home, token, {'kind': 'qemu', 'launch': launch})
    return launch


@contextmanager
def launch_slot(home, token, previous=None):
    """Cover the final admission check through PID publication on every boot."""
    with lease.guard(home / lease.TEST), defer_cancellation():
        if previous is not None and (home / f'stop-{token}.json').exists():
            yield None
            return
        check_idle(home)
        running = home / 'running.json'
        if ((previous is None and running.exists())
                or previous is not None and json.loads(running.read_text()) != previous):
            raise RuntimeError('Guest ownership changed before launch; inspect retained state')
        yield begin_launch(home, token)


def _read_stop(request):
    """Validate the record shape. Only stop_order may authorize a live action."""
    order = json.loads(request.read_text())
    if not isinstance(order, dict) or type(order.get('force')) is not bool or request.is_symlink():
        raise ValueError('Invalid guest stop request')
    if set(order) == {'force'}:
        return order
    if (set(order) != {'force', 'publisher', 'scope'}
            or not isinstance(order['publisher'], str) or not re.fullmatch('[0-9a-f]{32}', order['publisher'])
            or order['scope'] is not None and (not isinstance(order['scope'], str)
                                               or not re.fullmatch('[0-9a-f]{64}', order['scope']))):
        raise ValueError('Invalid guest stop metadata')
    return order


def stop_order(home, token):
    """Consume an authorized request even if this supervisor's old scope changed.

    The publisher held the test guard and validated the live supervisor. The
    pending request closes admission. Never authorize a new borrow this way.
    """
    path = home / lease.TEST
    try:
        with lease.mutex(path):
            order = _read_stop(home / f'stop-{token}.json')
            if 'scope' not in order:
                lease.check_scope(home)  # Legacy orders carry no scope handoff.
            elif order['scope'] != lease.scope_id(home):
                return None
            if path.exists():
                old = lease.abandoned(path)
                if old['token'] != order.get('publisher') or old['work'] != {'kind': 'idle'}:
                    return None
                lease.retire(path, old)
            return order['force']
    except (OSError, ValueError, RuntimeError):
        return None  # A racing publisher or unconfirmed borrower must finish first.


def finish(home, token):
    """Called after a positive wait, or after _verify_exit under both guards."""
    with lease.mutex(home / lease.STOP, wait=True):
        _finish(home, token)


def _finish(home, token):
    path = home / lease.SESSION
    running = home / 'running.json'
    exited = {'kind': 'exited'}
    if running.exists():
        record = json.loads(running.read_text())
        if (not isinstance(record, dict) or record.get('token') != token
                or not isinstance(record.get('launch'), str)):
            raise RuntimeError('Running guest changed during cleanup; inspect retained state')
        exited['launch'] = record['launch']
    owner = _set_work(home, token, exited)
    running.unlink(missing_ok=True)
    (home / f'stop-{token}.json').unlink(missing_ok=True)
    (path / 'draining').unlink(missing_ok=True)
    lease.retire(path, owner)


def _verify_exit(home, owner):
    token = owner['token']
    work = owner['work']
    request = home / f'stop-{token}.json'
    if any(path != request for path in home.glob('stop-*.json')):
        raise RuntimeError('Unrelated stop request; inspect retained state')
    if request.exists():
        _read_stop(request)
        if work == {'kind': 'idle'}:
            raise RuntimeError('Unverified stop request; inspect retained state')
    running = home / 'running.json'
    if not running.exists():
        if (work in ({'kind': 'idle'}, {'kind': 'exited'})
                or set(work) == {'kind', 'launch'} and work['kind'] == 'exited'
                and isinstance(work['launch'], str) and re.fullmatch('[0-9a-f]{32}', work['launch'])):
            return
        raise RuntimeError('Guest launch or initialization unconfirmed; inspect retained state')
    record = json.loads(running.read_text())
    if (running.is_symlink() or not isinstance(record, dict)
            or set(record) != {'token', 'identity', 'pid', 'launch', 'phase'}
            or record['token'] != token or not isinstance(record['launch'], str)
            or not re.fullmatch('[0-9a-f]{32}', record['launch'])
            or work not in ({'kind': 'qemu', 'launch': record['launch']},
                            {'kind': 'exited', 'launch': record['launch']})
            or record['phase'] not in ('booting', 'ready', 'paused', 'stopping')
            or not lease.retired_process(record)):
        raise RuntimeError('QEMU is still running or ownership is uncertain; inspect retained state')


def recover(config, home):
    """Called with the session guard. Always take the test guard second."""
    path = home / lease.SESSION
    owner = lease.abandoned(path) if path.exists() else None
    test = home / lease.TEST
    try:
        with lease.guard(test):
            if owner is not None:
                _verify_exit(home, owner)
                check_registration(config, home)
                item = registered(home)
                if item:
                    check_endpoints(item)
                check_endpoints(config)
            elif (home / 'running.json').exists():
                raise RuntimeError('Retained VM ownership record; inspect status before recovery')
            elif any(home.glob('stop-*.json')):
                raise RuntimeError('Unverified stop request; inspect retained state')
            recovered = lease.recover_test(test)
            if owner is not None:
                lease.check_scope(home)
                finish(home, owner['token'])
            check_idle(home)
    except FileExistsError as error:
        raise RuntimeError('Active or retained test lease; inspect before recovery') from error
    return recovered or owner is not None
