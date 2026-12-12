#!/usr/bin/env python3
"""btop modify-template keeps the last proc_sorting/proc_reversed lines btop would accept."""
from pathlib import Path
import subprocess
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]
TEMPLATE = SOURCE / 'dot_config/btop/modify_btop.conf'


def render(current):
    with tempfile.TemporaryDirectory(prefix='btop-template-') as tmp:
        tmp = Path(tmp)
        config = tmp / 'chezmoi.toml'
        config.write_text('[data]\n')
        result = subprocess.run(['chezmoi', '--config', str(config), '--source', str(SOURCE),
                                 '--cache', str(tmp / 'cache'), '--persistent-state', str(tmp / 'state.db'),
                                 'execute-template', '--with-stdin', '--file', str(TEMPLATE)],
                                input=current, capture_output=True, text=True, check=True)
    return [line for line in result.stdout.splitlines()
            if line.lstrip().startswith(('proc_sorting', 'proc_reversed'))]


class BtopTemplateTests(unittest.TestCase):
    def test_lines_with_comments_are_kept_verbatim(self):
        self.assertEqual(render('proc_sorting = "memory" # desk\nproc_reversed = true # reverse\n'),
                         ['proc_sorting = "memory" # desk', 'proc_reversed = true # reverse'])

    def test_btop_bool_spellings(self):
        self.assertEqual(render('proc_reversed = True\n')[1], 'proc_reversed = True')
        self.assertEqual(render('proc_reversed = False\n')[1], 'proc_reversed = False')

    def test_rejected_values_do_not_override_earlier_valid_ones(self):
        lines = render('proc_sorting = "user"\nproc_sorting = memory#x\n'
                       'proc_reversed = True\nproc_reversed = true#comment\nproc_reversed = TRUE\n')
        self.assertEqual(lines, ['proc_sorting = "user"', 'proc_reversed = True'])

    def test_last_valid_wins_and_unquoted_token(self):
        self.assertEqual(render('proc_sorting = "cpu direct"\nproc_sorting = threads\n')[0], 'proc_sorting = threads')

    def test_name_with_tab_before_equals_is_not_btop_name(self):
        self.assertEqual(render('proc_sorting\t= "user"\n')[0], 'proc_sorting = "pid"')

    def test_defaults(self):
        self.assertEqual(render(''), ['proc_sorting = "pid"', 'proc_reversed = false'])


if __name__ == '__main__':
    unittest.main()
