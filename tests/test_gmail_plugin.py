import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch
from bewerbungs_agent import cli
from bewerbungs_agent.codex_gmail import CodexGmail


class GmailPluginDiagnosticTest(unittest.TestCase):
    def test_diagnostic_uses_same_read_only_profile_call_as_run(self):
        service=MagicMock(); context=MagicMock(); context.__enter__.return_value=service
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            with patch('bewerbungs_agent.codex_gmail.CodexGmail', return_value=context) as constructor:
                cli.codex_gmail_diagnostic(folder)
            constructor.assert_called_once_with(folder)
        service.account.assert_called_once_with(None)
        service.deliver.assert_not_called()
        context.__exit__.assert_called_once()

    def test_self_test_sends_only_to_authenticated_account(self):
        service=MagicMock(); service.account.return_value='self@example.org'; service.deliver.return_value={'id':'test-1'}
        context=MagicMock(); context.__enter__.return_value=service
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'email':'self@example.org'}),encoding='utf-8')
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context):
                cli.codex_gmail_diagnostic(folder,send_test=True)
        service.account.assert_called_once_with('self@example.org')
        args=service.deliver.call_args.args
        self.assertEqual(args[0:2],('send','self@example.org'))
        self.assertEqual(args[-1],[])

    def test_unknown_send_result_does_not_claim_success(self):
        service=MagicMock(); service.account.return_value='self@example.org'; service.deliver.return_value={}
        context=MagicMock(); context.__enter__.return_value=service
        with tempfile.TemporaryDirectory() as name, patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context):
            with self.assertRaisesRegex(ValueError, 'Testversand unklar'):
                cli.codex_gmail_diagnostic(Path(name),send_test=True)

    def test_profile_requires_actual_email(self):
        gmail=CodexGmail(Path.cwd())
        with patch.object(gmail, 'call', return_value={}):
            with self.assertRaisesRegex(ValueError, 'keine Kontoadresse'):
                gmail.account()

    def test_plugin_error_is_reported(self):
        gmail=CodexGmail(Path.cwd())
        with patch.object(gmail, '_request', return_value={'isError':True,'content':[{'type':'text','text':'Nicht verbunden'}]}):
            with self.assertRaisesRegex(ValueError, 'Nicht verbunden'):
                gmail.call('gmail.get_profile', {})
