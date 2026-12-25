import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bewerbungs_agent import cli


class TokenStorageTests(unittest.TestCase):
    def test_create_and_replace_token_without_leaving_temp_files(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            token = folder / 'token.json'
            cli._save_gmail_token(token, 'first fixture')
            self.assertEqual(token.read_text(encoding='utf-8'), 'first fixture')
            cli._save_gmail_token(token, 'updated fixture')
            self.assertEqual(token.read_text(encoding='utf-8'), 'updated fixture')
            self.assertEqual(list(folder.iterdir()), [token])

    @unittest.skipUnless(os.name == 'posix', 'Unix permission bits')
    def test_token_is_private_on_creation_and_replacement(self):
        with tempfile.TemporaryDirectory() as name:
            token = Path(name) / 'token.json'
            previous = os.umask(0o022)
            try:
                cli._save_gmail_token(token, 'first fixture')
                self.assertEqual(stat.S_IMODE(token.stat().st_mode), 0o600)
                token.chmod(0o644)
                cli._save_gmail_token(token, 'updated fixture')
                self.assertEqual(stat.S_IMODE(token.stat().st_mode), 0o600)
            finally:
                os.umask(previous)

    @unittest.skipUnless(os.name == 'posix', 'POSIX atomic replacement')
    def test_replace_error_keeps_prior_token_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            token = folder / 'token.json'
            token.write_text('prior fixture', encoding='utf-8')
            with patch.object(cli.os, 'replace', side_effect=OSError('fixture error')):
                with self.assertRaises(OSError):
                    cli._save_gmail_token(token, 'new fixture')
            self.assertEqual(token.read_text(encoding='utf-8'), 'prior fixture')
            self.assertEqual(list(folder.iterdir()), [token])
