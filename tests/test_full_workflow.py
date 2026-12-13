import base64
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

import httplib2
import requests
import openai
from googleapiclient.discovery import build
from bewerbungs_agent import cli

from openai import _base_client
http_client = getattr(_base_client, 'httpx2', None) or getattr(_base_client, 'httpx')


class GmailHTTP:
    def __init__(self):
        self.calls=[]
    def request(self, uri, method='GET', body=None, headers=None, **kwargs):
        self.calls.append((uri,method,body))
        data={'emailAddress':'applicant@example.org'} if method=='GET' else {'id':'sent-in-test'}
        return httplib2.Response({'status':'200','content-type':'application/json'}), json.dumps(data).encode()


class FullWorkflowTest(unittest.TestCase):
    def test_cli_pipeline_uses_api_outputs_and_prevents_duplicate_send(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder/'cv.txt').write_text('Erfahrung im IT-Support.',encoding='utf-8')
            (folder/'cv.pdf').write_bytes(b'%PDF-test-document')
            config={'backend':'openai','name':'Testperson','email':'applicant@example.org',
                    'profile':'cv.txt','model':'test-model','searches':[{'was':'IT','wo':'Bonn'}],
                    'attachments':['cv.pdf'],'min_score':7,'max_applications':5}
            (folder/'config.json').write_text(json.dumps(config),encoding='utf-8')
            search_calls=[]
            def jobs_http(url, headers, params=None, timeout=None):
                search_calls.append((url,params))
                response=requests.Response(); response.status_code=200; response.url=url
                if url.endswith('/pc/v6/jobs'):
                    data={'ergebnisliste':[{'referenznummer':'10000-test-S'}]}
                elif '/pc/v4/jobdetails/' in url:
                    data={'stellenangebotsTitel':'IT Support', 'stellenangebotsBeschreibung':'Bewerbung an jobs@example.org.'}
                else:
                    raise AssertionError('Unexpected URL')
                response._content=json.dumps(data,ensure_ascii=False).encode('utf-8')
                return response
            openai_calls=[]
            def completions_http(request):
                openai_calls.append(json.loads(request.content))
                answer={'score':8,'reason':'Passend','subject':'Bewerbung IT Support','body':'Guten Tag, ich bewerbe mich.'}
                return http_client.Response(200, json={'id':'chat-test','object':'chat.completion','created':1,'model':'test-model',
                    'choices':[{'index':0,'finish_reason':'stop','message':{'role':'assistant','content':json.dumps(answer)}}]})
            ai=openai.OpenAI(api_key='synthetic',max_retries=0,http_client=http_client.Client(transport=http_client.MockTransport(completions_http)))
            gmail_http=GmailHTTP()
            gmail=build('gmail','v1',http=gmail_http,cache_discovery=False,static_discovery=True)
            argv=['bewerbungs-agent','--dir',str(folder),'run','--send']
            try:
                with patch.dict(os.environ, {'OPENAI_API_KEY':'synthetic'}), patch('requests.get',side_effect=jobs_http), \
                     patch('openai.OpenAI',return_value=ai), patch.object(cli,'gmail_service',return_value=gmail), patch.object(sys,'argv',argv):
                    self.assertEqual(cli.main(),0)
                    self.assertEqual(cli.main(),0)
            finally:
                ai.close()
            self.assertEqual(len(openai_calls),1)
            content=json.loads(openai_calls[0]['messages'][1]['content'])
            self.assertIn('IT-Support',content['profil'])
            self.assertEqual(content['stelle']['stellenangebotsTitel'],'IT Support')
            posts=[call for call in gmail_http.calls if call[1]=='POST']
            self.assertEqual(len(posts),1)
            self.assertTrue(urlparse(posts[0][0]).path.endswith('/gmail/v1/users/me/messages/send'))
            raw=json.loads(posts[0][2])['raw']
            email=BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
            self.assertEqual(email['To'],'jobs@example.org')
            self.assertEqual(email['Subject'],'Bewerbung IT Support')
            self.assertEqual(list(email.iter_attachments())[0].get_payload(decode=True),b'%PDF-test-document')
            db=sqlite3.connect(folder/'history.sqlite3')
            try:
                self.assertEqual(db.execute('SELECT status,action,gmail_id FROM applications').fetchall(), [('sent','send','sent-in-test')])
            finally:
                db.close()
