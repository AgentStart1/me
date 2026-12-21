#!/usr/bin/env python3
"""Run a foreground Ubuntu test with prebuilt files in a private user service."""
import argparse
import hashlib
from pathlib import Path
import re
import shlex
import sys

from guest_config import load
from guest_packages import ensure_packages
import guest_reuse
from process_identity import write_record
from test_cleanup_diagnostics import report_cleanup
from test_cli_lifecycle import CliSignalScope
from test_environment_owner import TestEnvironmentOwner
from test_guest_transport import GuestTransport


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def validate_files(sources, reports):
    names = [source.name for source in sources] + reports + ['stdout.log', 'stderr.log', 'transport-error.log', 'exit-code.txt', 'runtime', 'recovery.json']
    if (any(not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9._+-]*', name) or name.endswith('.')
            or re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])', name.partition('.')[0])
            for name in names)
            or len({name.lower() for name in names}) != len(names)):
        raise ValueError('Use distinct simple file names for native artifacts and reports')
    if any(not source.is_file() for source in sources):
        raise ValueError('Provide prebuilt regular files')


def run(args, owner):
    config = load(args.profile)
    if config['os'] != 'ubuntu' or not args.command or not 1 <= args.timeout <= 86400:
        raise ValueError('An Ubuntu profile, test command and timeout in 1..86400 seconds are required')
    sources = args.input + args.executable
    validate_files(sources, args.report)
    output = args.output_dir.resolve()
    with owner:
        session = guest_reuse.reserve_guest(owner, config)
        output.mkdir(mode=0o700)
        transport = GuestTransport(config, output / 'transport')
        owner.own_transport(transport)

        def checked_command(command):
            if guest_reuse.ready_record(config) != session:
                raise RuntimeError('Guest session changed during native test')
            return [*transport.ssh(), transport.target, command]

        def shell(command, timeout=30):
            return transport.run(checked_command(command), timeout=timeout).strip()

        shell('systemctl --user show --property=Version >/dev/null && systemd-run --help | grep -q expand-environment')
        ensure_packages(transport, args.package, owner)
        owner.checkpoint()
        # Know the exact target even if SSH loses the mkdir acknowledgement.
        token = owner.token
        root = '/tmp/qemu-test.' + token
        unit = 'qemu-test-' + token + '.service'
        recovery = output / 'recovery.json'
        reports_pending = False

        def cleanup():
            active = f'systemctl --user list-units --all --no-legend --plain {unit}'
            if shell(active):
                shell(f'systemctl --user stop {unit}')
                if shell(active):
                    raise RuntimeError('Native test unit is still present')
            if reports_pending:
                raise RuntimeError('Report transfer incomplete; preserve the private guest directory')
            if not owner.cleanup_uncertain:
                owner.mark_work('native-cleanup')
            shell(f'rm -rf -- {root}')
            recovery.unlink(missing_ok=True)

        create = checked_command(f'mkdir -m 700 -- {root} && printf %s {root}')
        write_record(recovery, {'directory': root, 'unit': unit})
        owner.mark_work('native-staging')
        with owner.guest_mutation():
            if transport.run(create, timeout=30).strip() != root.encode():
                raise RuntimeError('Unconfirmed private guest directory')
            # A collision or ambiguous response never authorizes deletion.
            owner.callback(cleanup)
        for source in sources:
            target = root + '/' + source.name
            expected = digest(source)
            transport.upload(source.resolve(), target)
            if shell('sha256sum -- ' + target).split()[0].decode() != expected:
                raise RuntimeError('Prebuilt file checksum mismatch')
            if source in args.executable:
                shell('chmod u+x -- ' + target)

        # A transient per-test cgroup bounds descendants even on SSH interruption.
        # argv crosses SSH as quoted arguments. The service runs as the guest user.
        command = ['systemd-run', '--user', '--quiet', '--wait', '--pipe', '--collect',
                   '--expand-environment=no', '--unit=' + unit, '--working-directory=' + root,
                   '-p', 'RuntimeMaxSec=' + str(args.timeout), '-p', 'TimeoutStopSec=10',
                   '--', '/usr/bin/env', '-u', 'AT_SPI_BUS_ADDRESS', '-u', 'NO_AT_BRIDGE',
                   '-u', 'DISPLAY', '-u', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR=' + root + '/runtime',
                   *args.command]
        shell(f'mkdir -m 700 {root}/runtime')
        owner.mark_work('native')
        reports_pending = True
        raw_status = shell(f'cd {root} || exit 1\n' + shlex.join(command)
                           + ' </dev/null >stdout.log 2>stderr.log\nrc=$?\n'
                           + 'mkdir -m 700 -- .finished && printf "%d" "$rc"', args.timeout + 60)
        if not re.fullmatch(rb'[0-9]{1,3}', raw_status) or int(raw_status) > 255:
            raise RuntimeError('Invalid native test exit status')
        status = int(raw_status)
        (output / 'exit-code.txt').write_text(str(status) + '\n', encoding='ascii')
        missing = []
        for name in ['stdout.log', 'stderr.log', *args.report]:
            target = root + '/' + name
            checksum = shell(f'if test -f {target} && ! test -L {target}; then sha256sum -- {target}; fi')
            if not checksum:
                missing.append(name)
                continue
            transport.run([*transport.scp(), transport.target + ':' + target, str(output / name)],
                          operation='report download')
            if digest(output / name) != checksum.split()[0].decode():
                raise RuntimeError('Native report checksum mismatch')
        reports_pending = False
        if missing:
            print('Missing native reports: ' + ', '.join(missing), file=sys.stderr)
        return status or int(bool(missing))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', type=Path)
    parser.add_argument('--input', type=Path, action='append', default=[])
    parser.add_argument('--executable', type=Path, action='append', default=[])
    parser.add_argument('--package', action='append', default=[])
    parser.add_argument('--report', action='append', default=[])
    parser.add_argument('--output-dir', type=Path, required=True, help='New private directory for this run')
    parser.add_argument('--timeout', type=int, default=300)
    parser.add_argument('command', nargs='+')
    args = parser.parse_args(argv)
    with CliSignalScope() as cli:
        owner = TestEnvironmentOwner(cancellation=cli.cancellation)
        cli.execute(lambda: run(args, owner))
        result = cli.result(owner)
        report_cleanup(result.cleanup, sys.stderr)
        if result.status is None:
            raise result.error
        return result.status


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(f'Native guest operation failed: {error}')
