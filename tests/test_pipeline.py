import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from bewerbungs_agent import cli

class PipelineTest(unittest.TestCase):
    def test_legacy_limits_do_not_stop_applications(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            config={'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT'}],
                    'max_applications':1,'max_results':1,'special_max_results':1}
            (folder/'config.json').write_text(json.dumps(config),encoding='utf-8')
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.return_value={'id':'draft-id'}
            context=MagicMock(); context.__enter__.return_value=service
            listings=[{'refnr':str(i)} for i in range(8)]
            draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli,'jobs',return_value=listings), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate',return_value=draft):
                cli.run(folder,'draft')
            self.assertEqual(service.deliver.call_count,8)

    def test_send_only_once_across_runs(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'config.json').write_text(json.dumps({'name':'Test', 'profile':'IT', 'model':'test', 'searches':[{'was':'IT'}], 'min_score':7}), encoding='utf-8')
            service = MagicMock()
            service.users.return_value.messages.return_value.list.return_value.execute.return_value = {}
            service.users.return_value.messages.return_value.send.return_value.execute.return_value = {'id': 'gmail-1'}
            with patch.dict(os.environ, {'OPENAI_API_KEY':'test'}), patch('openai.OpenAI'), patch.object(cli, 'jobs', return_value=[{'refnr':'123'}]), patch.object(cli, 'detail', return_value={'kontakt':{'email':'jobs@example.org'}}), patch.object(cli, 'generate', return_value={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}), patch.object(cli, 'gmail_service', return_value=service):
                cli.run(folder, 'send')
                cli.run(folder, 'send')
            self.assertEqual(service.users.return_value.messages.return_value.send.call_count, 1)

    def test_ambiguous_gmail_error_stops_and_prevents_retry(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'config.json').write_text(json.dumps({'name':'Test', 'profile':'IT',
                'model':'test', 'searches':[{'was':'IT'}]}), encoding='utf-8')
            service = MagicMock()
            service.users.return_value.messages.return_value.list.return_value.execute.return_value = {}
            service.users.return_value.messages.return_value.send.return_value.execute.side_effect = TimeoutError('Zeitüberschreitung')
            with patch.dict(os.environ, {'OPENAI_API_KEY':'test'}), patch('openai.OpenAI'), \
                 patch.object(cli, 'jobs', return_value=[{'refnr':'123'}, {'refnr':'456'}]), \
                 patch.object(cli, 'detail', return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli, 'generate', return_value={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}), \
                 patch.object(cli, 'gmail_service', return_value=service):
                with self.assertRaisesRegex(ValueError, 'Status bleibt pending'):
                    cli.run(folder, 'send')
                db = sqlite3.connect(folder / 'history.sqlite3')
                try:
                    self.assertEqual(db.execute('SELECT ref,status FROM applications').fetchall(), [('123', 'pending')])
                finally:
                    db.close()
                self.assertEqual(service.users.return_value.messages.return_value.send.call_count, 1)

    def test_wrong_gmail_account_stops_before_generation_or_send(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder/'config.json').write_text(json.dumps({'name':'Test','email':'wanted@example.org', 'profile':'IT',
                'model':'test', 'searches':[{'was':'IT'}]}), encoding='utf-8')
            service=MagicMock()
            service.users.return_value.getProfile.return_value.execute.return_value={'emailAddress':'wrong@example.org'}
            with patch.dict(os.environ, {'OPENAI_API_KEY':'test'}), patch('openai.OpenAI'), \
                 patch.object(cli, 'jobs', return_value=[{'refnr':'123'}]), \
                 patch.object(cli, 'detail', return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli, 'generate') as generate, patch.object(cli, 'gmail_service', return_value=service):
                with self.assertRaisesRegex(ValueError, 'angemeldet'):
                    cli.run(folder, 'send')
                generate.assert_not_called()
                service.users.return_value.messages.assert_not_called()

    def test_codex_backend_does_not_require_api_key_and_closes_database(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'config.json').write_text(json.dumps({'name':'Test', 'profile':'IT',
                'backend':'codex', 'searches':[{'was':'IT'}]}), encoding='utf-8')
            with patch.dict(os.environ, {}, clear=True), patch.object(cli, 'jobs', return_value=[]):
                cli.run(folder, 'preview')
            (folder / 'history.sqlite3').unlink()

    def test_agent_passes_instruction_to_codex_without_shell(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'config.json').write_text('{}', encoding='utf-8')
            with patch.object(cli, 'find_codex', return_value='codex'), patch.object(cli.subprocess, 'run') as command:
                command.return_value.returncode = 0
                self.assertEqual(cli.codex_agent(folder, 'Prüfe Gmail'), 0)
                args = command.call_args.args[0]
                self.assertEqual(args[0], 'codex')
                self.assertIn('Prüfe Gmail', args[-1])
