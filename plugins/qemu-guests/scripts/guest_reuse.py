"""Checks shared by the work VM supervisor and the test entry points."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess

from guest_desktop import validate
from guest_registry import registered, state
from process_identity import owns_listeners


def check_scope(home):
    """A name or an old task id never grants or denies exclusive access."""
    try:
        marker = json.loads((home / 'dedicated.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        return
    if (not isinstance(marker, dict) or set(marker) != {'scope'}
            or not isinstance(marker['scope'], str) or not marker['scope'].strip()
            or marker['scope'] != os.environ.get('QEMU_GUEST_SCOPE')):
        raise RuntimeError('Dedicated guest: operator scope is missing or does not match')


def check_idle(home):
    check_scope(home)
    if (home / 'test-environment.lock').exists() or any(home.glob('stop-*.json')):
        raise RuntimeError('Active or retained test lease or stop request; inspect before recovery')


def check_endpoints(config):
    # A missing PID record does not imply the configured listeners are free.
    # QEMU still has to take the disk lock and own the listeners after launch.
    for port in (config['ssh_port'], config.get('qmp_port')):
        if port is not None:
            with socket.socket() as probe:
                try:
                    probe.bind(('127.0.0.1', port))
                except OSError as error:
                    raise RuntimeError('Work guest endpoint unavailable; inspect existing processes') from error


def check_registration(config, home):
    item = registered(home)
    if item and (item['os'] != config['os'] or item['graphical'] != config['graphical']):
        raise ValueError('Registered OS or desktop mode differs; use a separate state_dir')
    pins = home / 'known_hosts'
    if item and item['ssh_port'] != config['ssh_port'] and pins.is_file() and not config.get('acceptance'):
        # OpenSSH keys are scoped to the loopback port. Respect deliberate key
        # migrations (including hashed names) without accepting a new key on trust.
        port = config['ssh_port']
        address = '127.0.0.1' if port == 22 else f'[127.0.0.1]:{port}'
        if subprocess.run(['ssh-keygen', '-F', address, '-f', str(pins)],
                          capture_output=True, timeout=10).returncode:
            raise ValueError('SSH port changed without a matching host pin; restore the port or verify the key')


def differences(before, after):
    return sorted(k for k in before.keys() | after.keys()
                  if k not in before or k not in after or before[k] != after[k])


def _normalized_digests(record):
    result = dict(record)
    for key in ('media_sha256', 'appium_sha256'):
        if isinstance(result.get(key), str) and re.fullmatch('[a-fA-F0-9]{64}', result[key]):
            result[key] = result[key].lower()
    return result


def installation_record(config):
    record = {'os': config['os'], 'media_sha256': config['media_sha256'],
              'arch': 'x86_64', 'graphical': config.get('graphical', False),
              'appium_sha256': config.get('appium', {}).get('sha256')}
    if config.get('qemu_runtime') in {'virgl-whpx', 'reims-whpx'}:
        record['graphics_backend'] = config['qemu_runtime'].removesuffix('-whpx')
    return _normalized_digests(record)


def check_installation(config, home):
    if not (home / 'disk.qcow2').is_file() or not (home / 'installation.json').is_file():
        raise ValueError('No initialized disk; run install first')
    actual = json.loads((home / 'installation.json').read_text())
    if isinstance(actual, dict):
        actual = _normalized_digests(actual)
    expected = installation_record(config)
    # Original installers supported only x86_64 with Appium and recorded
    # virgl explicitly. Do not infer newly added capabilities on old disks.
    if isinstance(actual, dict) and 'arch' not in actual and 'appium' in config:
        for key in ('arch', 'graphical', 'appium_sha256'):
            expected.pop(key)
        if expected.get('graphics_backend') == 'reims':
            expected.pop('graphics_backend')
    if not isinstance(actual, dict) or actual != expected:
        changed = differences(actual, expected) if isinstance(actual, dict) else []
        raise ValueError('Incompatible installation (' + (', '.join(changed) or 'invalid record') +
                         '); use a separate state_dir')
    requirements = home / 'runtime-requirements.json'
    if requirements.exists():
        if 'appium' not in config:
            raise ValueError('Unexpected desktop initialization record on native guest')
        _initialization(json.loads(requirements.read_text()), config['os'])
    receipt = home / 'installed.json'
    if receipt.exists() and json.loads(receipt.read_text()) != {'os': config['os']}:
        raise ValueError('Unknown installation receipt; inspect retained state')


def _initialization(record, system):
    if (not isinstance(record, dict) or set(record) - {'desktop', 'runtime', 'hooks', 'sha256', 'guest_scripts_v2'}
            or not isinstance(record.get('sha256'), str) or not re.fullmatch('[0-9a-f]{64}', record['sha256'])
            or not isinstance(record.get('runtime'), dict) or not isinstance(record.get('hooks'), dict)):
        raise ValueError('Unknown runtime requirements record; inspect retained state')
    desktop = validate(record.get('desktop'), system, True)
    runtime = dict(record['runtime'])
    if desktop.pop('packages') != runtime.pop('packages', []):
        raise ValueError('Inconsistent runtime package record')
    # Host preparation does not run in the VM. Never re-read scripts from an old checkout.
    declarations = runtime.pop('hooks', {})
    if (not isinstance(declarations, dict) or set(declarations) - {'guest_setup', 'host_prepare'}
            or set(record['hooks']) != {'guest_setup', 'host_prepare'}):
        raise ValueError('Unknown setup hooks record')
    hooks = declarations.get('guest_setup', [])
    if (not isinstance(hooks, list) or not isinstance(record['hooks']['guest_setup'], list)
            or len(hooks) != len(record['hooks']['guest_setup'])):
        raise ValueError('Inconsistent guest setup record')
    return {'runtime': runtime, 'desktop': desktop, 'guest_setup': hooks,
            'guest_scripts_v2': record.get('guest_scripts_v2')}


def required_packages(home, requested, system):
    """Return runtime checks, not a new installation receipt."""
    try:
        recorded = json.loads((home / 'runtime-requirements.json').read_text())
    except FileNotFoundError:
        raise ValueError('Guest was not initialized with desktop requirements; use a separate state_dir') from None
    before = _initialization(recorded, system)
    after = _initialization(requested, system)
    if recorded['sha256'] == requested['sha256']:
        if recorded['desktop'] != requested['desktop']:
            raise ValueError('Runtime package record conflicts with the original fingerprint')
        # Older snapshots lack the per-script inventory but v2 already hashes script bytes.
        if 'guest_scripts_v2' not in recorded:
            after['guest_scripts_v2'] = None
    elif before['guest_setup'] and not before['guest_scripts_v2']:
        raise ValueError('Legacy guest setup cannot be verified after a change; use a separate state_dir')
    changed = differences(before.pop('runtime'), after.pop('runtime'))
    changed.extend(differences(before, after))
    if changed:
        raise ValueError(f'Incompatible initialization ({", ".join(changed)}); use a separate state_dir')
    return tuple(requested['desktop']['packages'])


def reserve_guest(owner, config):
    """Keep admission and every guest operation inside the caller's lease."""
    home = Path(config['state_dir'])
    if owner.path is None:
        owner.acquire_lease(home)
    elif owner.path != home / 'test-environment.lock':
        raise RuntimeError('Test reservation belongs to a different guest')
    owner.checkpoint()
    # The active borrower still needs ready_record() for report collection.
    if (home / 'session.lock/draining').exists():
        raise RuntimeError('Guest supervisor is draining; refusing a new test')
    return ready_record(config)


def ready_record(config):
    """Recheck the registered, supervised listener while holding the test lease."""
    home = Path(config['state_dir'])
    check_scope(home)
    item = registered(home)
    phase, record = state(item) if item else ('unknown', None)
    ports = {config['ssh_port']}
    if config['os'] == 'macos':
        # Desktop recovery also sends console input through QMP.
        ports.add(config['qmp_port'])
    if (phase != 'ready' or item['os'] != config['os'] or item['ssh_port'] != config['ssh_port']
            or item['graphical'] != config['graphical']
            or (config['os'] == 'macos' and item.get('qmp_port') != config['qmp_port'])
            or any(home.glob('stop-*.json'))
            or not owns_listeners(record['pid'], ports)
            or state(item) != (phase, record)):
        raise RuntimeError('The configured work guest must be ready and own its SSH listener')
    check_installation(config, home)
    if not (home / 'installed.json').is_file() or not (home / 'known_hosts').is_file():
        raise RuntimeError('Missing installation receipt or pinned SSH host key')
    return record
