import base64, json, os, tempfile, unittest
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse
import httplib2
from googleapiclient.discovery import build
from bewerbungs_agent import cli

class FakeHTTP:
    def __init__(self): self.calls = []
    def request(self, uri, method='GET', body=None, headers=None, **kwargs):
        self.calls.append((uri, method, body))
        return httplib2.Response({'status':'200', 'content-type':'application/json'}), b'{"id":"mock-gmail-id"}'

class GmailTransportTest(unittest.TestCase):
    def test_api_diagnostic_checks_real_sdk_profile_without_sending(self):
        class ProfileHTTP(FakeHTTP):
            def request(self, uri, method='GET', body=None, headers=None, **kwargs):
                self.calls.append((uri, method, body))
                return httplib2.Response({'status':'200', 'content-type':'application/json'}), b'{"emailAddress":"test@example.org"}'
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder/'config.json').write_text(json.dumps({'email':'TEST@example.org'}), encoding='utf-8')
            http=ProfileHTTP()
            gmail=build('gmail', 'v1', http=http, cache_discovery=False, static_discovery=True)
            with patch.object(cli, 'gmail_service', return_value=gmail):
                cli.gmail_api_diagnostic(folder)
            self.assertEqual(len(http.calls), 1)
            self.assertEqual(http.calls[0][1], 'GET')
            self.assertTrue(urlparse(http.calls[0][0]).path.endswith('/gmail/v1/users/me/profile'))
            with self.assertRaisesRegex(ValueError, 'angemeldet'):
                cli.gmail_account(gmail, 'wrong@example.org')

    def test_explicit_self_test_uses_profile_address_and_sends_only_one_message(self):
        class ProfileAndSendHTTP(FakeHTTP):
            def request(self, uri, method='GET', body=None, headers=None, **kwargs):
                self.calls.append((uri, method, body))
                content = b'{"emailAddress":"test@example.org"}' if method == 'GET' else b'{"id":"test-id"}'
                return httplib2.Response({'status':'200', 'content-type':'application/json'}), content
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder/'config.json').write_text(json.dumps({'email':'test@example.org'}), encoding='utf-8')
            http=ProfileAndSendHTTP()
            gmail=build('gmail', 'v1', http=http, cache_discovery=False, static_discovery=True)
            with patch.object(cli, 'gmail_service', return_value=gmail):
                cli.gmail_api_diagnostic(folder, send_test=True)
            self.assertEqual([call[1] for call in http.calls], ['GET','POST'])
            self.assertTrue(urlparse(http.calls[1][0]).path.endswith('/gmail/v1/users/me/messages/send'))
            msg=BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(json.loads(http.calls[1][2])['raw']))
            self.assertEqual(msg['To'], 'test@example.org')
            self.assertEqual(msg['Subject'], 'Bewerbungs-Agent: Gmail-Test')
            self.assertFalse((folder/'history.sqlite3').exists())

    def test_self_test_fails_closed_when_account_does_not_match(self):
        from unittest.mock import MagicMock
        service=MagicMock()
        service.users.return_value.getProfile.return_value.execute.return_value={'emailAddress':'other@example.org'}
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder/'config.json').write_text(json.dumps({'email':'test@example.org'}), encoding='utf-8')
            with patch.object(cli, 'gmail_service', return_value=service):
                with self.assertRaisesRegex(ValueError, 'angemeldet'):
                    cli.gmail_api_diagnostic(folder, send_test=True)
            service.users.return_value.messages.assert_not_called()

    def test_real_gmail_sdk_posts_mime_with_attachment(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder/'cv.pdf').write_bytes(b'%PDF-test')
            (folder/'config.json').write_text(json.dumps({'name':'Test','profile':'IT','model':'test', 'searches':[{'was':'IT'}], 'attachments':['cv.pdf']}), encoding='utf-8')
            http = FakeHTTP()
            gmail = build('gmail', 'v1', http=http, cache_discovery=False, static_discovery=True)
            draft = {'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch.dict(os.environ, {'OPENAI_API_KEY':'test'}), patch('openai.OpenAI'), patch.object(cli, 'jobs', return_value=[{'refnr':'123'}]), patch.object(cli, 'detail', return_value={'kontakt':{'email':'jobs@example.org'}}), patch.object(cli, 'generate', return_value=draft), patch.object(cli, 'gmail_service', return_value=gmail):
                cli.run(folder, 'send')
            posts = [call for call in http.calls if call[1] == 'POST']
            self.assertEqual(len(posts), 1)
            self.assertTrue(any('/messages?' in call[0] and call[1] == 'GET' for call in http.calls))
            uri, method, body = posts[0]
            self.assertEqual(method, 'POST')
            self.assertTrue(urlparse(uri).path.endswith('/gmail/v1/users/me/messages/send'))
            raw = json.loads(body)['raw']
            msg = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
            self.assertEqual(msg['To'], 'jobs@example.org')
            self.assertEqual(msg['Subject'], 'Bewerbung')
            self.assertEqual(list(msg.iter_attachments())[0].get_payload(decode=True), b'%PDF-test')
            import sqlite3
            db = sqlite3.connect(folder / 'history.sqlite3')
            try:
                self.assertEqual(db.execute('SELECT status,action,gmail_id FROM applications WHERE ref=?', ('123',)).fetchone(), ('sent', 'send', 'mock-gmail-id'))
            finally:
                db.close()
