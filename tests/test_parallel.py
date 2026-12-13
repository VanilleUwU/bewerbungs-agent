import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from bewerbungs_agent import cli


class ParallelPipelineTest(unittest.TestCase):
    def config(self, folder):
        (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT',
            'searches':[{'was':'IT'}]}),encoding='utf-8')

    def test_two_agents_prepare_jobs_concurrently(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); self.config(folder)
            barrier=threading.Barrier(2,timeout=5); events=[]
            def detail(ref):
                barrier.wait()
                return {'kontakt':{'email':ref+'@example.org'}}
            draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch.object(cli,'jobs',return_value=[{'refnr':'one'},{'refnr':'two'}]), \
                 patch.object(cli,'detail',side_effect=detail),patch.object(cli,'generate',return_value=draft):
                cli.run(folder,'preview',agents=2,event=events.append)
            previews=[e for e in events if e.get('stage')=='Vorschau']
            self.assertEqual({e['ref'] for e in previews},{'one','two'})

    def test_same_recipient_is_sent_only_once_in_parallel(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); self.config(folder)
            barrier=threading.Barrier(2,timeout=5)
            def generate(*args):
                barrier.wait()
                return {'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.return_value={'id':'gmail-1'}
            context=MagicMock(); context.__enter__.return_value=service
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli,'jobs',return_value=[{'refnr':'one'},{'refnr':'two'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate',side_effect=generate):
                cli.run(folder,'send',agents=2,event=lambda e:None)
            self.assertEqual(service.deliver.call_count,1)
            db=sqlite3.connect(folder/'history.sqlite3')
            try: self.assertEqual(db.execute('SELECT status FROM applications').fetchall(),[('sent',)])
            finally: db.close()

    def test_gmail_failure_stops_parallel_sends(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); self.config(folder)
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.side_effect=TimeoutError('offline')
            context=MagicMock(); context.__enter__.return_value=service
            draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli,'jobs',return_value=[{'refnr':'one'},{'refnr':'two'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate',return_value=draft):
                with self.assertRaisesRegex(ValueError,'pending'):
                    cli.run(folder,'send',agents=2,event=lambda e:None)
            self.assertEqual(service.deliver.call_count,1)
            db=sqlite3.connect(folder/'history.sqlite3')
            try: self.assertEqual(db.execute('SELECT status FROM applications').fetchall(),[('pending',)])
            finally: db.close()
