import os
import unittest
from unittest.mock import patch, MagicMock
from bewerbungs_agent import codex_runtime


class CodexRuntimeTest(unittest.TestCase):
    def test_existing_command_is_preferred(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(codex_runtime.shutil, 'which', return_value='codex-command'), patch.object(codex_runtime.subprocess, 'run') as command:
            self.assertEqual(codex_runtime.find_codex(), 'codex-command')
            command.assert_not_called()

    def test_windows_desktop_is_found_when_not_in_path(self):
        response=MagicMock(returncode=0, stdout='C:\\Example\\Codex\\codex.exe\n')
        with patch.dict(os.environ, {}, clear=True), patch.object(codex_runtime.sys, 'platform', 'win32'), \
             patch.object(codex_runtime.shutil, 'which', return_value=None), \
             patch.object(codex_runtime.subprocess, 'run', return_value=response) as command, \
             patch.object(codex_runtime.Path, 'is_file', return_value=True):
            self.assertEqual(codex_runtime.find_codex(), 'C:\\Example\\Codex\\codex.exe')
            self.assertIn('Get-AppxPackage', command.call_args.args[0][-1])
