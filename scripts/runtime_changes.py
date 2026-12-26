"""Select plugin runtime tests. Package validation always runs independently."""
import json
import os
from pathlib import Path
import re
import subprocess


def git(*args):
    return subprocess.check_output(['git', *args]).decode('utf-8')


def version_only(base, head, path):
    # An added or removed manifest is never a version bump.
    old = json.loads(git('show', f'{base}:{path}'))
    new = json.loads(git('show', f'{head}:{path}'))
    if not isinstance(old, dict) or not isinstance(new, dict):
        return False
    if old['version'] == new['version']:
        return False
    old['version'] = new['version']
    return json.dumps(old, sort_keys=True) == json.dumps(new, sort_keys=True)


def docs_only(base, head):
    # Inspect both paths of renames, including moves out of executable code.
    paths = git('diff', '--name-only', '--no-renames', '-z', base, head, '--')
    found_docs = False
    for path in paths.split('\0')[:-1]:
        if re.fullmatch(r'(?:docs/.*|plugins/[^/]+/(?:skills|agents)/.*|'
                        r'(?:.*/)?(?:README|DEVELOPMENT|AGENTS))\.md', path):
            found_docs = True
        elif not (re.fullmatch(r'plugins/[^/]+/plugin\.json', path) and version_only(base, head, path)):
            return False
    return found_docs


def needs_runtime(event, payload):
    try:
        if event == 'pull_request':
            pr = payload['pull_request']
            head = pr['head']['sha']
            base = git('merge-base', pr['base']['sha'], head).strip()
        elif event == 'push':
            base, head = payload['before'], payload['after']
        else:
            return True
        return not docs_only(base, head)
    except (KeyError, ValueError, subprocess.CalledProcessError):
        # A force push may leave the old commit unreachable.
        return True


if __name__ == '__main__':
    data = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text(encoding='utf-8'))
    run = needs_runtime(os.environ['GITHUB_EVENT_NAME'], data)
    print('runtime=' + str(run).lower())
