import json
import sqlite3
import tempfile
import unittest
import subprocess
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from bewerbungs_agent import cli, ego_portal

URL='https://bewerbung.jobs/4e882b91-2fcc-49db-bae7-59c55f26ab2d'
DRAFT={'score':8,'reason':'passend','subject':'Bewerbung','body':'Text'}


class EgoPortalTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js ist für den isolierten Browsertest nötig')
    def test_captcha_checkbox_is_attempted_without_submitting_if_unsolved(self):
        harness = r'''
const calls=[];
const data={space:'test',url:'https://bewerbung.jobs/x',first:'A',last:'B',phone:'123',email:'a@b.de',files:[],send:true};
let evaluations=0;
globalThis.taskSpace=async()=>({page:()=>({
 goto:async()=>{}, url:async()=>data.url,
 evaluate:async()=>{evaluations++;return evaluations===1},
 snapshot:async()=> 'checkbox "Ich bin kein Roboter" [ref=21]',
 click:async target=>{calls.push(target)},
 waitForFunction:async()=>{throw new Error('not solved')}
}),finish:async()=>{}});
try { await (async()=>{
''' + ego_portal._SCRIPT + r'''
})() } catch (_) {}
console.log(JSON.stringify(calls));
'''
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)/'test.mjs'; path.write_text(harness,encoding='utf-8')
            result=subprocess.run([shutil.which('node'),str(path)],capture_output=True,text=True,check=True)
        self.assertEqual(json.loads(result.stdout.strip()),['@21'])

    def test_only_known_portal_url(self):
        self.assertEqual(ego_portal.supported_url({'externeURL':URL}),URL)
        for value in (URL.replace('https:', 'http:'), URL.replace('bewerbung.jobs','bewerbung.jobs.evil.test'),
                      'https://bewerbung.jobs:wrong/4e882b91-2fcc-49db-bae7-59c55f26ab2d'):
            self.assertIsNone(ego_portal.supported_url({'externeURL':value}))

    def test_ego_result_on_stderr(self):
        result=SimpleNamespace(returncode=0,stdout='',stderr='EGO_RESULT:  {"valid":true,"files":[]}\n')
        with patch.object(ego_portal,'ego_command',return_value='ego'), patch.object(ego_portal.subprocess,'run',return_value=result) as run:
            data=ego_portal.prepare({'externeURL':URL},{'name':'Test Person','email':'t@example.org','phone':'123456789'},'')
        self.assertTrue(data['valid'])
        self.assertNotIn('t@example.org',repr(run.call_args.args[0]))
        self.assertIn('if (data.send)',ego_portal._SCRIPT)

    def test_preview_never_opens_browser_and_draft_is_recorded(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test Person','email':'t@example.org',
                'phone':'123456789','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            events=[]
            with patch.object(cli,'jobs',return_value=[{'refnr':'test'}]), \
                 patch.object(cli,'detail',return_value={'externeURL':URL}), \
                 patch.object(cli,'generate',return_value=DRAFT), \
                 patch.object(ego_portal,'prepare',return_value={'valid':True}) as prepare:
                cli.run(folder,'preview',agents=2,event=events.append,ego=True)
                prepare.assert_not_called()
                self.assertEqual([x['stage'] for x in events if x.get('stage')=='Vorschau'],['Vorschau'])
                cli.run(folder,'draft',agents=2,event=events.append,ego=True)
                prepare.assert_called_once()
                self.assertFalse(prepare.call_args.kwargs['send'])
            db=sqlite3.connect(folder/'history.sqlite3')
            try:
                self.assertEqual(db.execute('select status,action,source from applications').fetchone(),('portal_prepared','portal',URL))
            finally:
                db.close()

    def test_send_uses_portal_and_keeps_unknown_result_pending(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test Person','email':'t@example.org',
                'phone':'123456789','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            with patch.object(cli,'jobs',return_value=[{'refnr':'test'}]), \
                 patch.object(cli,'detail',return_value={'externeURL':URL}), \
                 patch.object(cli,'generate',return_value=DRAFT), \
                 patch.object(ego_portal,'prepare',side_effect=RuntimeError('Versand unklar')) as prepare:
                with self.assertRaises(ValueError):
                    cli.run(folder,'send',agents=2,event=lambda _:None,ego=True)
                self.assertTrue(prepare.call_args.kwargs['send'])
            db=sqlite3.connect(folder/'history.sqlite3')
            try:
                self.assertEqual(db.execute('select status,action from applications').fetchone(),('pending','portal'))
            finally:
                db.close()

    def test_send_requires_confirmation(self):
        result=SimpleNamespace(returncode=0,stdout='',stderr='EGO_RESULT:  {"valid":true,"files":[]}\n')
        with patch.object(ego_portal,'ego_command',return_value='ego'), patch.object(ego_portal.subprocess,'run',return_value=result):
            with self.assertRaisesRegex(RuntimeError,'Versandbestätigung'):
                ego_portal.prepare({'externeURL':URL},{'name':'Test Person','email':'t@example.org','phone':'123456789'},'',send=True)
