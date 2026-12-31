# SPDX-License-Identifier: AGPL-3.0-only
"""Границы сокращённой проверки и отказ при потере теста в отдельном процессе."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import ci_scope


class Scope(unittest.TestCase):
    def scope(self, *files, event='push', ref='branch', base='a' * 40, error=0):
        data = b''.join(name.encode() + b'\0' for name in files)
        with patch.object(ci_scope.subprocess, 'run',
                          return_value=subprocess.CompletedProcess([], error, data)):
            return ci_scope.needs_matrix(event, ref, base)

    def test_presentation_only(self):
        self.assertFalse(self.scope('README.ru.md', 'docs/index.html', 'docs/style.css',
                                    'docs/crypto/index.html', '.github/FUNDING.yml'))
        self.assertFalse(self.scope('docs/lab/lab.js', event='pull_request'))

    def test_code_data_and_mixed_changes(self):
        for name in ['docs/lab/record.py', 'docs/assets/behavior.json', 'tests/test_ci.py',
                     'versions.json', 'BOGOM-CORE/v2/local_core.py', '.github/workflows/check.yml',
                     'BOGOM-INTELLIGENCE/inner_memory.py', 'tools/ci_scope.py', 'unclassified']:
            with self.subTest(path=name):
                self.assertTrue(self.scope('README.md', name, 'docs/index.html'))

    def test_release_manual_and_unknown_base(self):
        for options in [dict(ref='tag'), dict(event='workflow_dispatch'), dict(base=''),
                        dict(base='0' * 40), dict(error=128)]:
            with self.subTest(options=options):
                self.assertTrue(self.scope('README.md', **options))
        self.assertTrue(self.scope())


class Workers(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.tests = root / 'tests'
        self.tests.mkdir()
        (root / 'tools').mkdir()
        self.runner = shutil.copy(TOOLS / 'run_tests.py', root / 'tools')

    def check_run(self):
        return subprocess.run([sys.executable, '-IB', self.runner, '--jobs', '2'],
                              capture_output=True, text=True, timeout=60)

    def test_empty_or_broken_suite_fails(self):
        self.assertNotEqual(self.check_run().returncode, 0)
        (self.tests / 'test_broken.py').write_text('raise RuntimeError("broken import")')
        run = self.check_run()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('broken import', run.stderr)

    def test_failure_does_not_hide_the_other_worker(self):
        for name, result in [('first', 'self.fail("deliberate")'), ('second', 'pass')]:
            (self.tests / f'test_{name}.py').write_text(
                'import unittest\nclass Case(unittest.TestCase):\n    def test_me(self): ' + result)
        run = self.check_run()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('deliberate', run.stdout)
        self.assertIn('test_second OK', run.stdout)

    def test_disappearing_test_fails(self):
        (self.tests / 'test_fewer.py').write_text(
            'import sys, unittest\nclass Case(unittest.TestCase):\n'
            '    def test_present(self): pass\n'
            '    if "--module" not in sys.argv:\n'
            '        def test_lost(self): pass\n')
        run = self.check_run()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('isolated discovery differs', run.stdout)
