#!/usr/bin/env python3
"""VS Code JSONC merge: targeted edits that keep comments, formatting and user rules."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]
TEMPLATE = (SOURCE / '.chezmoitemplates/vscode-merge.py').read_text()


def run(mode, values, text):
    script = (TEMPLATE.replace('{{ .mode | toJson }}', json.dumps(mode))
              .replace('{{ .values | toJson }}', json.dumps(values)))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'merge.py'
        path.write_text(script)
        result = subprocess.run([sys.executable, '-I', str(path)], input=text,
                                capture_output=True, text=True)
    return result


def parse(text):
    script = TEMPLATE.replace('{{ .mode | toJson }}', '"settings"').replace('{{ .values | toJson }}', '[]')
    namespace = {'__name__': 'vscode_merge'}
    exec(compile(script, 'merge', 'exec'), namespace)
    return namespace['Parser'](text).document().value


class VSCodeMergeTests(unittest.TestCase):
    def test_trailing_comma_then_comment_is_valid_and_unchanged(self):
        text = '{\n    "a": 1, // note\n    // tail\n}\n'
        result = run('settings', [{'a': 1}], text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, text)

    def test_changed_and_missing_settings_keep_comments_and_layout(self):
        text = ('{\n    // keep me\n    "a": 1, /* inline */\n    "url": "http://x//y",\n'
                '    "[python]": {\n        "x": 1\n    },\n}\n')
        wanted = [{'a': 2, '[python]': {'y': True}}, {'b': {'k': 'v'}}]
        result = run('settings', wanted, text)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        for kept in ('// keep me', '/* inline */', '"url": "http://x//y"'):
            self.assertIn(kept, out)
        self.assertEqual(parse(out), {'a': 2, 'url': 'http://x//y', '[python]': {'x': 1, 'y': True}, 'b': {'k': 'v'}})
        self.assertTrue(out.startswith('{\n    // keep me\n    "a": 2, /* inline */'))

    def test_shared_keybindings_go_first_so_user_rules_win(self):
        text = '// mine\n[\n    {\n        "key": "ctrl+f",\n        "command": "user.find"\n    }\n]\n'
        shared = {'key': 'ctrl+f', 'command': 'actions.find'}
        result = run('keybindings', [shared], text)
        self.assertEqual(result.returncode, 0, result.stderr)
        rules = parse(result.stdout)
        self.assertEqual(rules, [shared, {'key': 'ctrl+f', 'command': 'user.find'}])
        self.assertIn('// mine', result.stdout)
        again = run('keybindings', [shared], result.stdout)
        self.assertEqual(again.stdout, result.stdout)

    def test_empty_files_and_empty_containers(self):
        self.assertEqual(json.loads(run('settings', [{'a': 1}], '').stdout), {'a': 1})
        self.assertEqual(parse(run('settings', [{'a': 1}], '{}\n').stdout), {'a': 1})
        self.assertEqual(parse(run('keybindings', [{'key': 'k', 'command': 'c'}], '[]').stdout), [{'key': 'k', 'command': 'c'}])

    def test_invalid_input_fails_instead_of_rewriting(self):
        result = run('settings', [{'a': 1}], '{"a": }')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')


if __name__ == '__main__':
    unittest.main()
