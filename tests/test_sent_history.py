import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from bewerbungs_agent import cli
from bewerbungs_agent import sent_history as history


def message(subject, body, recipient='jobs@example.org'):
    return {'payload':{'mimeType':'text/plain', 'headers':[{'name':'To','value':recipient},
        {'name':'Subject','value':subject}], 'body':{'data':base64.urlsafe_b64encode(body.encode()).decode()}}}


class SentHistoryTest(unittest.TestCase):
    def test_application_intent_and_test_message_are_distinguished(self):
        self.assertTrue(history.is_application(message('Bewerbung als IT-Administrator','Guten Tag')))
        self.assertTrue(history.is_application(message('IT-Administrator','Hiermit bewerbe ich mich auf die Stelle.')))
        self.assertTrue(history.is_application(message('Unterlagen','Anbei mein Lebenslauf.')))
        self.assertFalse(history.is_application(message('Bewerbungs-Agent: Gmail-Plugin-Test','Es wurde keine Bewerbung versendet.')))
        self.assertFalse(history.is_application(message('Rückfrage','Danke für Ihre Informationen.')))
        self.assertFalse(history.is_application(message('Rückfrage zur Bewerbung','Ist die Stelle noch vakant?')))
        self.assertFalse(history.is_application(message('Rückfrage','Danke.\n> Meine Bewerbung als Administrator')))

    def test_plugin_paginates_and_requires_exact_recipient(self):
        service=MagicMock()
        service.call.side_effect=[
            {'emails':[{'id':'other','to':['otherjobs@example.org']}], 'next_page_token':'next'},
            {'emails':[{'id':'match','to':['Personal <JOBS@example.org>']}], 'next_page_token':None},
            message('Bewerbung','Hiermit bewerbe ich mich.')]
        self.assertTrue(history.plugin_previous_application(service,'jobs@example.org'))
        self.assertEqual(service.call.call_args_list[1].args[1]['next_page_token'],'next')
        self.assertEqual(service.call.call_args_list[2].args,('gmail.read_email',{'message_id':'match','format':'full'}))
        self.assertIn('in:sent',service.call.call_args_list[0].args[1]['query'])

    def test_plugin_ignores_non_application_and_fails_on_bad_results(self):
        service=MagicMock()
        service.call.side_effect=[{'emails':[{'id':'1','to':['jobs@example.org']}]},
                                  message('Bewerbungs-Agent: Gmail-Plugin-Test','Keine Bewerbung versendet.')]
        self.assertFalse(history.plugin_previous_application(service,'jobs@example.org'))
        service=MagicMock(); service.call.return_value={'unexpected':[]}
        with self.assertRaisesRegex(ValueError,'gültiges Suchergebnis'):
            history.plugin_previous_application(service,'jobs@example.org')

    def test_direct_gmail_api_reads_real_headers_and_body(self):
        service=MagicMock()
        service.users.return_value.messages.return_value.list.return_value.execute.return_value={'messages':[{'id':'m1'}]}
        service.users.return_value.messages.return_value.get.return_value.execute.return_value=message('Bewerbung','Anbei meine Unterlagen.')
        self.assertTrue(history.api_previous_application(service,'jobs@example.org'))
        call=service.users.return_value.messages.return_value.get.call_args.kwargs
        self.assertEqual(call['format'],'full')
        self.assertIn('in:sent',service.users.return_value.messages.return_value.list.call_args.kwargs['q'])

    def test_older_direct_api_token_requests_new_scope(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'credentials.json').write_text('{}',encoding='utf-8')
            (folder/'token.json').write_text(json.dumps({'refresh_token':'r','client_id':'c','client_secret':'s',
                'token':'x','expiry':'2099-01-01T00:00:00Z','scopes':cli.SCOPES[:2]}),encoding='utf-8')
            new_credentials=MagicMock(); new_credentials.valid=True; new_credentials.to_json.return_value='{}'
            flow=MagicMock(); flow.run_local_server.return_value=new_credentials
            with patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file',return_value=flow) as authorize, \
                 patch('googleapiclient.discovery.build',return_value=object()):
                cli.gmail_service(folder,{'gmail_credentials':'credentials.json'})
            authorize.assert_called_once()
            self.assertIn('https://www.googleapis.com/auth/gmail.readonly',authorize.call_args.args[1])

    def test_existing_sent_mail_skips_creation_and_generation(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            service=MagicMock(); context=MagicMock(); context.__enter__.return_value=service
            service.call.side_effect=[{'emails':[{'id':'old','to':['jobs@example.org']}]},message('Bewerbung als IT-Support','Guten Tag')]
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli,'jobs',return_value=[{'refnr':'123'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate') as generate:
                cli.run(folder,'send')
            generate.assert_not_called(); service.deliver.assert_not_called()

    def test_search_failure_stops_before_generation_or_send(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            service=MagicMock(); service.call.side_effect=TimeoutError('offline')
            context=MagicMock(); context.__enter__.return_value=service
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli,'jobs',return_value=[{'refnr':'123'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate') as generate:
                with self.assertRaisesRegex(ValueError,'Versandhistorie'):
                    cli.run(folder,'send')
            generate.assert_not_called(); service.deliver.assert_not_called()

    def test_successful_send_is_remembered_for_same_address_in_run(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.return_value={'id':'new'}
            context=MagicMock(); context.__enter__.return_value=service
            draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli,'jobs',return_value=[{'refnr':'123'},{'refnr':'456'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate',return_value=draft):
                cli.run(folder,'send')
            self.assertEqual(service.deliver.call_count,1)
            self.assertEqual(service.call.call_count,1)

    def test_preview_can_opt_in_to_sent_mail_check_without_sending(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            service=MagicMock(); service.call.side_effect=[{'emails':[{'id':'old','to':['jobs@example.org']}]},message('Bewerbung','Anbei meine Unterlagen.')]
            context=MagicMock(); context.__enter__.return_value=service
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli,'jobs',return_value=[{'refnr':'123'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate') as generate:
                cli.run(folder,'preview',check_sent_preview=True)
            service.deliver.assert_not_called(); generate.assert_not_called()
