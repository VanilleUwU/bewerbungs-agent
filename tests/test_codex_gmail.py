import base64
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from bewerbungs_agent import cli
from bewerbungs_agent.codex_gmail import CodexGmail


class CodexGmailTest(unittest.TestCase):
    def test_attachment_payload_and_tool_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp); (folder/'cv.pdf').write_bytes(b'PDF-test')
            gmail=CodexGmail(folder)
            with patch.object(gmail, 'call', return_value={'id':'123'}) as call:
                gmail.deliver('send','jobs@example.org','Bewerbung','Guten Tag',['cv.pdf'])
                tool, arguments=call.call_args.args
                self.assertEqual(tool,'gmail.send_email')
                self.assertEqual(arguments['to'],'jobs@example.org')
                parts=arguments['payload']['parts']
                self.assertEqual(parts[0]['body']['content'],'Guten Tag')
                self.assertEqual(parts[1]['filename'],'cv.pdf')
                self.assertEqual(base64.urlsafe_b64decode(parts[1]['body']['base64_url_content']),b'PDF-test')
                gmail.deliver('draft','jobs@example.org','Bewerbung','Guten Tag',[])
                self.assertEqual(call.call_args.args[0],'gmail.create_draft')

    def test_plugin_backend_is_default_for_codex_and_records_success(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder/'cv.pdf').write_bytes(b'PDF')
            config={'backend':'codex','name':'Test','email':'test@example.org','profile':'IT',
                    'searches':[{'was':'IT'}], 'attachments':['cv.pdf']}
            (folder/'config.json').write_text(json.dumps(config),encoding='utf-8')
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.return_value={'id':'plugin-1'}
            context=MagicMock(); context.__enter__.return_value=service
            draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli, 'gmail_service') as direct, patch.object(cli,'jobs',return_value=[{'refnr':'123'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate',return_value=draft):
                cli.run(folder,'send'); cli.run(folder,'send')
            direct.assert_not_called()
            service.account.assert_called_once_with('test@example.org')
            service.deliver.assert_called_once_with('send','jobs@example.org','Bewerbung','Guten Tag',[str((folder/'cv.pdf').resolve())])
            db=sqlite3.connect(folder/'history.sqlite3')
            try: self.assertEqual(db.execute('SELECT status,action,gmail_id FROM applications').fetchall(), [('sent','send','plugin-1')])
            finally: db.close()

    def test_plugin_failure_is_pending_and_not_retried(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.side_effect=TimeoutError('Timeout')
            context=MagicMock(); context.__enter__.return_value=service
            draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), patch.object(cli,'jobs',return_value=[{'refnr':'123'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}),patch.object(cli,'generate',return_value=draft):
                with self.assertRaisesRegex(ValueError,'pending'): cli.run(folder,'send')
                cli.run(folder,'send')
            self.assertEqual(service.deliver.call_count,1)
            db=sqlite3.connect(folder/'history.sqlite3')
            try: self.assertEqual(db.execute('SELECT status FROM applications').fetchall(), [('pending',)])
            finally: db.close()

    def test_openai_can_explicitly_use_plugin_for_drafts(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder/'config.json').write_text(json.dumps({'backend':'openai','model':'test','name':'Test','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.return_value={'id':'draft-id'}
            context=MagicMock(); context.__enter__.return_value=service
            draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch.dict(os.environ, {'OPENAI_API_KEY':'test'}), patch('openai.OpenAI'), \
                 patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), patch.object(cli, 'gmail_service') as direct, \
                 patch.object(cli,'jobs',return_value=[{'refnr':'123'}]), patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate',return_value=draft):
                cli.run(folder,'draft',mail_via='codex')
            direct.assert_not_called()
            service.deliver.assert_called_once_with('draft','jobs@example.org','Bewerbung','Guten Tag',[])
