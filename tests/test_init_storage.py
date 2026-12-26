"""Offline checks for the local interactive profile initializer."""
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from bewerbungs_agent import cli


class InitStorageTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'posix', 'POSIX permission bits')
    def test_new_config_is_private_even_in_existing_directory(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            folder.chmod(0o750)
            answers = ['', 'Fixture', 'fixture@example.invalid', 'Synthetic profile', 'Test', '', '', '']
            previous = os.umask(0o022)
            try:
                with patch('builtins.input', side_effect=answers), patch('builtins.print'):
                    cli.init(folder)
            finally:
                os.umask(previous)
            config = folder / 'config.json'
            self.assertEqual(json.loads(config.read_text(encoding='utf-8'))['name'], 'Fixture')
            self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o750)

    def test_existing_config_is_left_untouched(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            config = folder / 'config.json'
            config.write_text('existing fixture', encoding='utf-8')
            with patch('builtins.input', side_effect=AssertionError('unexpected prompt')):
                with self.assertRaisesRegex(ValueError, 'existiert bereits'):
                    cli.init(folder)
            self.assertEqual(config.read_text(encoding='utf-8'), 'existing fixture')
