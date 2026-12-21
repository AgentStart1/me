#!/usr/bin/env python3
"""Offline adapter for a clean, never-used Ubuntu cloud-init installation."""
import json
from pathlib import Path
import subprocess
import sys


def prepare(system, disk):
    if system != 'ubuntu' or disk.resolve() != Path.cwd() / 'base.qcow2' or disk.stat().st_nlink != 1:
        raise ValueError('Only prepare a separate Ubuntu template copy')
    # Use on pristine, operator-reviewed installations only. sysprep cannot
    # discover project-specific secrets in an arbitrary previously used disk.
    operations = ['customize', 'bash-history', 'logfiles', 'ssh-hostkeys', 'ssh-userdir', 'tmp-files']
    subprocess.run(['virt-sysprep', '--format', 'qcow2', '-a', disk, '--no-network',
                    '--operations', ','.join(operations),
                    '--run-command', 'cloud-init clean --logs --machine-id --seed'],
                   stdout=sys.stderr, check=True, timeout=3300)
    print(json.dumps({'version': 1, 'os': system, 'generalized': True}))


if __name__ == '__main__':
    prepare(sys.argv[1], Path(sys.argv[2]))
