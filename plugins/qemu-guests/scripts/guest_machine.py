"""One versioned QEMU launch record, independent of the short-lived launcher."""
import json
import re

import guest_lease as lease
from guest_qmp import control
from process_identity import identity, write_record


def read(home):
    path = home / 'running.json'
    if path.is_symlink():
        raise ValueError('Invalid guest ownership path')
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None


def launched(config, home, token, launch, pid, native):
    # Deliberately omit the old supervisor token field. Old clients must not
    # publish unconsumed stop orders during the short launch reservation.
    return {'version': 2, 'location': lease.location(home), 'session': token, 'launch': launch,
            'pid': pid, 'identity': native, 'phase': 'booting', 'ssh_port': config['ssh_port'],
            'qmp_port': config.get('qmp_port') if config['graphical'] or config['os'] == 'macos' else None}


def session_id(record):
    return record.get('session' if 'version' in record else 'token')


def validate(home, record):
    if (not isinstance(record, dict)
            or set(record) != {'version', 'location', 'session', 'launch', 'pid', 'identity',
                               'phase', 'ssh_port', 'qmp_port'}
            or type(record['version']) is not int or record['version'] != 2
            or record['location'] != lease.location(home)
            or not all(isinstance(record[k], str) and re.fullmatch('[0-9a-f]{32}', record[k])
                       for k in ('launch', 'session'))
            or not lease.valid_process(record)
            or record['phase'] not in ('booting', 'ready', 'stopping', 'runtime-uncertain')
            or type(record['ssh_port']) is not int or not 1 <= record['ssh_port'] <= 65535
            or record['qmp_port'] is not None and (type(record['qmp_port']) is not int
                                                  or not 1024 <= record['qmp_port'] <= 65535)):
        raise ValueError('Unverified QEMU ownership record')


def launcher(home, record):
    path = home / lease.SESSION
    if not path.exists():
        return None
    owner = lease.session_owner(path, record)
    if owner['token'] != record['session']:
        raise ValueError('Guest launcher changed')
    return owner


def require_current(home, record):
    if read(home) != record or identity(record['pid']) != record['identity']:
        raise RuntimeError('QEMU ownership changed during operation')


def running(home, record, *, deadline=None):
    with control(home, record, deadline=deadline) as client:
        reply = client.execute('query-status')
    if not isinstance(reply, dict) or type(reply.get('running')) is not bool:
        raise ValueError('Invalid QMP machine status')
    require_current(home, record)
    return reply['running']


def state(home, record, *, deadline=None):
    validate(home, record)
    if lease.retired_process(record):
        retained = ((home / lease.SESSION).exists() or (home / lease.TEST).exists()
                    or any(home.glob('stop-*.json')))
        return ('recovery-required' if retained else 'stopped'), None
    owner = launcher(home, record)
    phase = record['phase']
    if phase == 'booting' and (owner is None or identity(owner['pid']) != owner['identity']):
        return 'recovery-required', record
    try:
        active = running(home, record, deadline=deadline)
    except (OSError, ValueError, RuntimeError):
        return 'unknown', record
    if phase in ('ready', 'booting') and not active:
        return 'paused', record
    return phase, record


def powerdown(home, record, *, force=False):
    """Caller owns the test guard. Close admission before dispatch on the verified peer."""
    from process_identity import terminate
    validate(home, record)
    launcher(home, record)
    if any(home.glob('stop-*.json')):
        raise RuntimeError('Unexpected stop request. Inspect retained guest state')
    with control(home, record, peer_only=force) as client:
        require_current(home, record)
        lease.check_scope(home)
        if record['phase'] != 'stopping':
            write_record(home / 'running.json', {**record, 'phase': 'stopping'})
        if force:
            terminate(record)
        else:
            client.execute('system_powerdown')
