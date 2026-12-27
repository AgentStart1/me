"""Ensure every plugin runtime suite remains connected to plugin test CI."""
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
workflow = ROOT / '.github/workflows/test-plugins.yml'
config = yaml.safe_load(workflow.read_text())
jobs = config['jobs']
package_config = yaml.safe_load((workflow.parent / 'validate-client-packages.yml').read_text())
assert config['name'] == 'Test plugins'
assert package_config['name'] == 'Validate client packages'
assert config['concurrency']['group'] != package_config['concurrency']['group']
# A later docs-only push may skip runtime tests and cannot replace an earlier run.
assert config['concurrency']['group'] == (
    'test-plugins-${{ github.event_name }}-${{ github.event.pull_request.number || github.run_id }}'
)
assert config['concurrency']['cancel-in-progress'] == "${{ github.event_name == 'pull_request' }}"
assert 'packages' not in jobs
assert jobs['coverage']['outputs']['runtime'] == '${{ steps.changes.outputs.runtime }}'
coverage_steps = jobs['coverage']['steps']
selector = next(step for step in coverage_steps if step.get('id') == 'changes')
assert selector['run'] == 'python scripts/runtime_changes.py >> "$GITHUB_OUTPUT"'
assert any(step.get('run') == 'python tests/test-runtime-changes.py' for step in coverage_steps)
for name, job in jobs.items():
    if name != 'coverage':
        assert job['needs'] == 'coverage', name
        assert job['if'] == "needs.coverage.outputs.runtime != 'false'", name
package_runs = '\n'.join(step.get('run', '') for job in package_config['jobs'].values()
                         for step in job['steps'])
for client in ['codex', 'claude']:
    assert f'build-{client}-plugin-package.sh' in package_runs
    assert f'validate-plugin-packages.py --client {client}' in package_runs
assert 'validate-generated-codex-skills.py' in package_runs
for test in ('test-plugin-packages.py', 'test-build-plugin-cli.py'):
    assert 'tests/' + test in package_runs, f'Package CI does not run {test}'
assert not (workflow.parent / 'validate-plugins.yml').exists()
assert jobs['sharing']['strategy']['fail-fast'] is False
sharing = jobs['sharing']['strategy']['matrix']['component']
runs = '\n'.join(step.get('run', '') for job in jobs.values() for step in job['steps'])
for test in ROOT.glob('tests/test-report-*.py'):
    assert test.relative_to(ROOT).as_posix() in runs, f'CI does not run {test}'
assert 'playwright install --with-deps chromium' in '\n'.join(
    step.get('run', '') for step in jobs['report-browser']['steps'])
for plugin in sharing:
    assert list((ROOT / 'plugins/report-sharing' / plugin / 'tests').glob('test-*.sh'))
    runs += '\n' + '\n'.join(str(p.relative_to(ROOT)).replace('\\', '/') for p in
                              (ROOT / 'plugins/report-sharing' / plugin / 'tests').glob('test-*.sh'))
for directory in [*ROOT.glob('plugins/**/tests'), ROOT / 'tests/android-status']:
    for test in directory.glob('test-*'):
        if test.suffix in {'.sh', '.py'}:
            assert test.relative_to(ROOT).as_posix() in runs, f'CI does not run {test}'
for package in [ROOT / 'plugins/test-environments/android-status', *ROOT.glob('plugins/**/ui')]:
    if (package / 'package.json').exists():
        relative = package.relative_to(ROOT).as_posix()
        assert f'npm test --prefix {relative}' in runs, f'CI does not test {relative}'
for module in ROOT.glob('plugins/**/go.mod'):
    relative = module.parent.relative_to(ROOT).as_posix()
    assert any(job.get('defaults', {}).get('run', {}).get('working-directory') == relative
               and any('go test' in step.get('run', '') for step in job['steps'])
               for job in jobs.values()), f'CI does not test {relative}'
assert not (workflow.parent / 'validate-android-status.yml').exists()
assert not (workflow.parent / 'validate-qemu-status.yml').exists()
windows_shell = '\n'.join(step.get('run', '') for step in jobs['windows-shell-contracts']['steps'])
for job in ('android-status', 'windows-android-tools'):
    assert any(step.get('run') == 'node --test tests/android-status/test-tools.mjs'
               for step in jobs[job]['steps']), f'{job} must test Android artifact updates'
for test in ('qemu-guests/tests/test-apk-mirror-selection.py',
             'qemu-guests/tests/test-port-ranges.py',
             'qemu-guests/tests/test-sync-workspace.py',
             'qemu-guests/tests/test-build-docker-proxy.py',
             'qemu-guests/tests/test-vm-utils.py'):
    assert 'plugins/test-environments/' + test in windows_shell, f'Windows CI does not run {test}'
print('All plugin runtime suites are included in plugin test CI.')
