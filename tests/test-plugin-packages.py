#!/usr/bin/env python3
"""Independent distribution integrity, regeneration and output safety contracts."""
import importlib.util
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('validation', ROOT / 'scripts/validate-plugin-packages.py')
validation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validation)
build = validation.builder.build


class PackageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def source_fixture(self):
        fixture = self.root / 'source'
        shutil.copytree(ROOT / 'plugins', fixture / 'plugins')
        shutil.copytree(ROOT / 'scripts/templates', fixture / 'scripts/templates')
        return fixture

    def test_utf8_documentation_survives_generation_without_locale_defaults(self):
        if not sys.flags.warn_default_encoding:
            subprocess.run([sys.executable, '-X', 'warn_default_encoding', __file__,
                            'PackageTests.test_utf8_documentation_survives_generation_without_locale_defaults'],
                           check=True)
            return
        for client in ('claude', 'codex'):
            with self.subTest(client=client):
                output = self.root / ('me.' + client)
                with warnings.catch_warnings():
                    warnings.simplefilter('error', EncodingWarning)
                    build(client, output)
                    validation.validate(client, output)
                expected_readme = ROOT / 'scripts/templates' / f'{client}-readme.md.template'
                self.assertEqual((output / 'README.md').read_text(encoding='utf-8'),
                                 expected_readme.read_text(encoding='utf-8'))
                source_skill = ROOT / 'plugins/general-coding-practices/skills/project-docs-and-rules/SKILL.md'
                bundled_skill = output / 'plugins/general-coding-practices/skills/project-docs-and-rules/SKILL.md'
                source_body = source_skill.read_text(encoding='utf-8').split('---', 2)[2]
                self.assertEqual(bundled_skill.read_text(encoding='utf-8').split('---', 2)[2], source_body)

    def test_distribution_integrity_and_runtime_resources(self):
        for client in ('claude', 'codex'):
            with self.subTest(client=client):
                output = self.root / ('me.' + client)
                build(client, output)
                validation.validate(client, output)
                plugin = output / 'plugins/test-environments'
                manifest = json.loads((plugin / f'.{client}-plugin/plugin.json').read_text(encoding='utf-8'))
                self.assertEqual(manifest['mcpServers'], './.mcp.json')
                servers = json.loads((plugin / '.mcp.json').read_text(encoding='utf-8'))['mcpServers']
                components = {
                    'qemu-docker-status': 'qemu-guests',
                    'android-emulator-profile-status': 'android-emulator-profile',
                    'android-device-lock-status': 'android-device-lock',
                }
                self.assertEqual(servers.keys(), components.keys())
                for key, component in components.items():
                    if component.startswith('android-'):
                        entry = 'android-tools.mjs'
                        self.assertEqual(servers[key], {'command': 'node', 'args': [entry, component, 'serve'], 'cwd': '.'})
                        self.assertFalse(list((plugin / component).rglob('*.py')))
                        self.assertFalse(list((plugin / component).rglob('*.exe')))
                    else:
                        entry = f'{component}/scripts/status-server.py'
                        self.assertEqual(servers[key], {'command': 'uv', 'args': ['run', '--script', entry], 'cwd': '.'})
                    for resource in (entry, f'{component}/templates/status-panel.html', f'skills/{component}/SKILL.md'):
                        self.assertTrue((plugin / resource).is_file(), str(plugin / resource))
                self.assertTrue((output / 'plugins/test-environments/qemu-guests/container/Dockerfile').is_file())
                self.assertTrue((output / 'plugins/test-environments/skills/qemu-guests/references/configuration-and-recovery.md').is_file())

    def test_report_generators_run_from_standalone_installs(self):
        for client in ('claude', 'codex'):
            output = self.root / ('me.' + client)
            build(client, output)
            installed = self.root / client / 'report-sharing'
            shutil.copytree(output / 'plugins/report-sharing', installed)
            for name, entries in {
                'diff-sharing': ('generate-diff-report.py', 'generate-diff-site.py'),
                'test-report-sharing': ('collect-test-results.py', 'generate-report-site.py'),
            }.items():
                with self.subTest(client=client, plugin=name):
                    scripts = installed / name / 'scripts'
                    for entry in (*entries, 'start-ngrok.py'):
                        subprocess.run([sys.executable, '-E', '-S', scripts / entry, '--help'],
                                       cwd=self.root, stdout=subprocess.DEVNULL, check=True, timeout=15)

    def test_missing_report_runtime_preserves_existing_output(self):
        fixture = self.source_fixture()
        (fixture / 'plugins/report-sharing/scripts/report_runtime.py').unlink()
        output = self.root / 'me.codex'
        marker = output / 'plugins/previous.txt'
        marker.parent.mkdir(parents=True)
        marker.write_bytes(b'keep')
        with patch.object(validation.builder, 'ROOT', fixture):
            with self.assertRaisesRegex(ValueError, 'missing report runtime'):
                build('codex', output)
        self.assertEqual(marker.read_bytes(), b'keep')

    def test_regeneration_removes_stale_content_and_preserves_unrelated_files(self):
        for client in ('claude', 'codex'):
            with self.subTest(client=client):
                output = self.root / ('me.' + client)
                output.mkdir()
                (output / 'unrelated.txt').write_text('keep', encoding="utf-8")
                build(client, output)
                before = {p.relative_to(output): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in output.rglob('*') if p.is_file()}
                marketplace = output / ('.agents/plugins' if client == 'codex' else '.claude-plugin')
                (marketplace / 'stale.txt').write_text('stale', encoding="utf-8")
                stale = output / 'plugins/stale'
                stale.mkdir()
                (stale / 'stale.txt').write_text('stale', encoding="utf-8")
                build(client, output)
                after = {p.relative_to(output): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in output.rglob('*') if p.is_file()}
                self.assertEqual(before, after)
                self.assertEqual((output / 'unrelated.txt').read_text(encoding="utf-8"), 'keep')

    def test_unsafe_output_paths_are_rejected(self):
        for client in ('codex', 'claude'):
            for unsafe in (ROOT, ROOT.parent, ROOT / ('me.' + client)):
                with self.subTest(client=client, path=str(unsafe)):
                    with self.assertRaises(ValueError):
                        build(client, unsafe)

    def test_invalid_agent_route_preserves_existing_output(self):
        fixture = self.source_fixture()
        output = self.root / 'me.claude'
        output.mkdir()
        (output / 'README.md').write_text('preserve before validation', encoding="utf-8")
        manifest_path = fixture / 'plugins/test-environments/plugin.json'
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest['extensions']['com.anthropic.claude']['skillFrontmatter']['android-device-lock']['agent'] = 'missing-agent'
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with patch.object(validation.builder, 'ROOT', fixture):
            with self.assertRaisesRegex(ValueError, 'missing Claude agent'):
                build('claude', output)
        self.assertEqual((output / 'README.md').read_text(encoding="utf-8"), 'preserve before validation')

    def test_development_artifacts_are_excluded_from_bundled_resources(self):
        fixture = self.source_fixture()
        for relative in ('qemu-guests/ui/node_modules/dependency/index.js', 'qemu-guests/scripts/__pycache__/status.pyc',
                         'skills/qemu-guests/node_modules/dependency/index.js'):
            artifact = fixture / 'plugins/test-environments' / relative
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_text('development artifact', encoding="utf-8")
        with patch.object(validation.builder, 'ROOT', fixture):
            for client in ('codex', 'claude'):
                with self.subTest(client=client):
                    output = self.root / ('me.' + client)
                    build(client, output)
                    self.assertEqual(list(output.rglob('node_modules')), [])
                    self.assertEqual(list(output.rglob('__pycache__')), [])
                    self.assertTrue((output / 'plugins/test-environments/qemu-guests/templates/status-panel.html').is_file())


if __name__ == '__main__':
    unittest.main()
