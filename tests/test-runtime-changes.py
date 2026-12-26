"""Exercise CI selection with temporary Git history, including diverging branches."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from runtime_changes import needs_runtime


class RuntimeChanges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git('init', '-q')
        self.manifest = 'plugins/example/plugin.json'
        self.script = 'plugins/example/scripts/tool.py'
        self.base = self.commit({self.manifest: '{"version":"1","enabled":true}', self.script: 'pass'})

    def git(self, *args):
        return subprocess.check_output(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                                        '-c', 'commit.gpgsign=false', *args], cwd=self.root, text=True).strip()

    def commit(self, changes):
        for path, text in changes.items():
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding='utf-8')
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')
        return self.git('rev-parse', 'HEAD')

    def run_event(self, event, payload):
        from unittest.mock import patch
        with patch('runtime_changes.git', self.git):
            return needs_runtime(event, payload)

    def test_rules_with_version(self):
        head = self.commit({'AGENTS.md': 'rules', 'plugins/example/skills/a/SKILL.md': 'skill',
                            'plugins/example/agents/a.md': 'agent', self.manifest: '{"version":"2","enabled":true}'})
        self.assertFalse(self.run_event('push', {'before': self.base, 'after': head}))

    def test_consecutive_pushes_cover_distinct_changes(self):
        code = self.commit({self.script: 'implementation'})
        docs = self.commit({'AGENTS.md': 'rules'})
        self.assertTrue(self.run_event('push', {'before': self.base, 'after': code}))
        self.assertFalse(self.run_event('push', {'before': code, 'after': docs}))

    def test_manifest_setting_and_manual_run(self):
        head = self.commit({'README.md': 'doc', self.manifest: '{"version":"2","enabled":false}'})
        self.assertTrue(self.run_event('push', {'before': self.base, 'after': head}))
        self.assertTrue(self.run_event('workflow_dispatch', {}))

    def test_whole_pr_uses_merge_base(self):
        main = self.commit({self.script: 'new on main'})
        self.git('checkout', '-q', '--detach', self.base)
        docs = self.commit({'docs/example.md': 'doc'})
        pr = {'base': {'sha': main}, 'head': {'sha': docs}}
        self.assertFalse(self.run_event('pull_request', {'pull_request': pr}))
        self.commit({self.script: 'implementation'})
        pr['head']['sha'] = self.commit({'README.md': 'doc'})
        self.assertTrue(self.run_event('pull_request', {'pull_request': pr}))

    def test_move_script_to_docs(self):
        (self.root / self.script).rename(self.root / 'README.md')
        head = self.commit({})
        self.assertTrue(self.run_event('push', {'before': self.base, 'after': head}))


if __name__ == '__main__':
    unittest.main()
