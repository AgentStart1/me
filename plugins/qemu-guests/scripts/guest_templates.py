"""Versioned, generalized work disks. Private migration bases are never clone inputs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

import guest_layers as layers
import guest_lease as lease
from guest_hardware import check_layout
import guest_registry as registry
from guest_reuse import check_endpoints, installation_record, required_packages
from guest_seed import public_access_key, write_iso
from process_identity import write_record


def _adapter(script):
    if not script or not script.is_file() or script.suffix != '.py':
        raise ValueError('Provide a reviewed offline Python adapter for this platform')
    return script.resolve()


def _apply(script, system, disk, *, instance=None):
    # Adapters are trusted operator code. Never take commands from templates,
    # project requirements or copied state. Only the disposable disk is passed.
    command = [sys.executable, '-B', script, system, disk]
    expected = {'version': 1, 'generalized': True, 'os': system}
    if instance is not None:
        request = disk.parent / 'instance.json'
        write_record(request, instance)
        command.append(request)
        expected = {'version': 1, 'instance-id': instance['instance-id'], 'os': system}
    result = subprocess.run(command, check=True, cwd=disk.parent, timeout=3600, stdout=subprocess.PIPE)
    if json.loads(result.stdout) != expected:
        raise ValueError('Offline adapter did not confirm image preparation')


def publish(config, root, prepare, private_home):
    """Flatten the installed guest into a separate copy and generalize that copy offline."""
    adapter = _adapter(prepare)
    if not root:
        raise ValueError('Choose a private --base-dir for the template store')
    with layers.offline(config) as home:
        if lease.check_scope(home) is not None:
            raise ValueError('Do not publish dedicated guest state into the shared template store')
        if not layers.check_disk(config, home, full=True):
            layers.info(config, home / layers.DISK)
        installed = json.loads((home / 'installation.json').read_text(encoding='utf-8'))
        for field in ('media_sha256', 'appium_sha256'):
            if isinstance(installed.get(field), str):
                installed[field] = installed[field].lower()
        requirements = home / 'runtime-requirements.json'
        initialization = json.loads(requirements.read_text(encoding='utf-8')) if requirements.exists() else None
        if installed != installation_record(config, initialization):
            raise ValueError('Template requires a complete installation receipt, including the original runtime')
        destination = root.expanduser().resolve() / uuid.uuid4().hex
        private_home(destination, exclusive=True)
        base = destination / 'base.qcow2'
        source = home / layers.DISK
        initial = layers.fingerprint(source)
        layers._image(config, 'convert', '-f', 'qcow2', '-O', 'qcow2', source, base)
        layers._image(config, 'compare', '-q', source, base)
        if layers.fingerprint(source) != initial:
            raise RuntimeError('Source disk changed before capture')
        _apply(adapter, config['os'], base)
        size = layers.info(config, base)
        layers._image(config, 'check', '-q', '-f', 'qcow2', base)
        layers.readonly(base)
        record = {'version': 1, 'mode': 'template', 'base': str(base),
                  'virtual_size': size, 'fingerprint': layers.fingerprint(base),
                  'sha256': layers.digest(base), 'installation': installed,
                  'user': config['ssh_user'], 'source_name': config['name'],
                  'source_ports': sorted(registry.ports(config))}
        layers.check_base(record, template=True)
        if initialization is not None:
            record['requirements'] = initialization
        if lease.check_scope(home) is not None:
            raise RuntimeError('Dedicated scope changed before template publication')
        write_record(destination / 'template.json', record)
        return record


def _distinct(config, template):
    if config['name'] == template['source_name'] or registry.ports(config).intersection(template['source_ports']):
        raise ValueError('Give the clone a new name and independent ports')
    registry.check_available(config, Path(config['state_dir']), clone=True, new=True)
    check_endpoints(config)
    if 'appium' in config:
        check_endpoints({'ssh_port': config['appium']['host_port']})


def _provision(config, home, specialize):
    instance = {'instance-id': uuid.uuid4().hex, 'local-hostname': config['name']}
    user = {'name': config['ssh_user'], 'ssh_authorized_keys': [public_access_key(config)]}
    if config['os'] == 'ubuntu':
        # The template generalizer must remove old credentials and cloud-init
        # instance state. This seed never reruns installation or project hooks.
        seed = home / 'seed'
        seed.mkdir(mode=0o700)
        (seed / 'meta-data').write_text(json.dumps(instance), encoding='utf-8')
        settings = {'users': [user], 'ssh_pwauth': False, 'ssh_deletekeys': True}
        (seed / 'user-data').write_text('#cloud-config\n' + json.dumps(settings), encoding='utf-8')
        write_iso(seed, 'cidata')
    if specialize:
        _apply(specialize, config['os'], home / layers.DISK, instance={**instance, 'user': user})
    return instance['instance-id']


def clone(config, template, specialize, private_home):
    """Prepare an independent leaf. Only the subsequent launch can issue installed.json."""
    if not template:
        raise ValueError('Select a published --template directory')
    if config['os'] == 'ubuntu' and config.get('acceptance'):
        raise ValueError('Ubuntu clones require the built-in instance identity check')
    if specialize or config['os'] != 'ubuntu':
        specialize = _adapter(specialize)
    # A platform adapter can create device configuration and firmware inside
    # the new state directory. Validate those files before publishing it.
    check_layout(config, require_config=False)
    template = template.expanduser().resolve()
    path = template / 'template.json'
    layers._file(path)
    source = json.loads(path.read_text(encoding='utf-8'))
    base = layers.check_base(source, template=True, full=True)
    if (base.parent != template or source['installation'] != installation_record(config, source.get('requirements'))
            or source['user'] != config['ssh_user']):
        raise ValueError('Template does not match this installation, platform or test account')
    size = config['disk_size']
    expected = int(size[:-1]) * (1024**3 if size.endswith('G') else 1024**2)
    if source['virtual_size'] != expected or layers.info(config, base) != expected:
        raise ValueError('Match the template disk size before cloning')
    home = Path(config['state_dir'])
    if os.path.lexists(home) or not Path(config['access_key']).is_file():
        raise ValueError('Clone requires a new state directory and a prepared access key')
    public_access_key(config)
    _distinct(config, source)
    # Build out of sight. Neither a partial seed nor a failed adapter reserves
    # the final name, port or state directory. Keep failed copies private.
    staged = home.with_name('.clone-' + uuid.uuid4().hex)
    private_home(staged, exclusive=True)
    disk = staged / layers.DISK
    layers.overlay(config, base, disk)
    record = {key: source[key] for key in ('version', 'base', 'virtual_size', 'fingerprint', 'sha256')}
    record['binding'] = registry.instance_binding(config)
    record['instance'] = _provision(config, staged, specialize)
    check_layout(dict(config, state_dir=str(staged)), require_files=True)
    if config['os'] == 'ubuntu':
        record['seed_sha256'] = layers.digest(staged / 'seed.iso')
    record.update(mode='clone', guest=str(staged.resolve()), leaf=layers.fingerprint(disk)[:2])
    write_record(staged / layers.LAYER, record)
    layers.check_disk(config, staged)
    if 'requirements' in source:
        write_record(staged / 'runtime-requirements.json', source['requirements'])
        required_packages(staged, source['requirements'], config['os'])
    record['guest'] = str(home.resolve())
    write_record(staged / layers.LAYER, record)
    write_record(staged / 'installation.json', source['installation'])
    _distinct(config, source)
    registry.register(config, home, clone=True, staged=staged)
    return record
