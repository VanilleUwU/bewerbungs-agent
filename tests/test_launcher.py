import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from textual.widgets import Input, Select, Static, Switch, TextArea
from bewerbungs_agent.launcher import RunLauncher, parse_locations
from bewerbungs_agent import cli


class LauncherTests(unittest.IsolatedAsyncioTestCase):
    async def test_settings_survive_close_and_are_restored(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); config=folder/'config.json'
            original=json.dumps({'berufsfelder':['Informatik']})
            config.write_text(original,encoding='utf-8')
            app=RunLauncher(folder)
            async with app.run_test(size=(120,45)) as pilot:
                app.query_one('#mode',Select).value='send'
                app.query_one('#backend',Select).value='codex'
                app.query_one('#search-mode',Select).value='all'
                app.query_one('#agents',Input).value='12'
                app.query_one('#salary',Input).value='50000'
                app.query_one('#remote',Switch).value=True
                app.query_one('#ego',Switch).value=True
                app.query_one('#offer-type',Select).value='1'
                app.query_one('#work-time',Select).value='vz'
                app.query_one('#locations',TextArea).load_text('Bonn | 30\nKöln | 20')
                app.query_one('#attachment-dirs',TextArea).load_text('C:\\Dateien')
                await pilot.click('#quit')
            self.assertEqual(config.read_text(encoding='utf-8'),original)
            app=RunLauncher(folder)
            async with app.run_test(size=(120,45)) as pilot:
                self.assertEqual(app.query_one('#mode',Select).value,'send')
                self.assertEqual(app.query_one('#backend',Select).value,'codex')
                self.assertEqual(app.query_one('#search-mode',Select).value,'all')
                self.assertEqual(app.query_one('#agents',Input).value,'12')
                self.assertEqual(app.query_one('#salary',Input).value,'50000')
                self.assertTrue(app.query_one('#remote',Switch).value)
                self.assertTrue(app.query_one('#ego',Switch).value)
                self.assertEqual(app.query_one('#offer-type',Select).value,'1')
                self.assertEqual(app.query_one('#work-time',Select).value,'vz')
                self.assertEqual(app.query_one('#locations',TextArea).text,'Bonn | 30\nKöln | 20')
                self.assertEqual(app.query_one('#attachment-dirs',TextArea).text,'C:\\Dateien')
                await pilot.click('#quit')

    async def test_settings_auto_save_while_open(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); (folder/'config.json').write_text('{}',encoding='utf-8')
            app=RunLauncher(folder)
            async with app.run_test(size=(120,45)) as pilot:
                app.query_one('#agents',Input).value='7'
                await pilot.pause(0.7)
                settings=json.loads((folder/'.launcher-settings.json').read_text(encoding='utf-8'))
                self.assertEqual(settings['agents'],'7')
                await pilot.click('#quit')

    async def test_configure_options_and_start(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'berufsfelder':['Informatik']}),encoding='utf-8')
            app=RunLauncher(folder)
            async with app.run_test(size=(120,45)) as pilot:
                app.query_one('#mode',Select).value='send'
                app.query_one('#backend',Select).value='codex'
                app.query_one('#mail',Select).value='gmail-api'
                app.query_one('#agents',Input).value='8'
                app.query_one('#salary',Input).value='45000'
                app.query_one('#fields',Input).value='Informatik, Technik'
                app.query_one('#remote',Switch).value=True
                app.query_one('#career-extra',Switch).value=True
                app.query_one('#offer-type',Select).value='4'
                app.query_one('#work-time',Select).value='vz;tz'
                app.query_one('#contract',Select).value='2'
                app.query_one('#agency',Select).value='false'
                app.query_one('#employer',Input).value='Beispiel GmbH'
                app.query_one('#published-days',Input).value='30'
                app.query_one('#score',Input).value='5,5'
                app.query_one('#locations',TextArea).load_text('Bonn | 30\nKöln | 20')
                app.query_one('#company-research',Switch).value=True
                app.query_one('#ego',Switch).value=True
                app.query_one('#check-sent',Switch).value=True
                app.query_one('#plain',Switch).value=True
                app.query_one('#attachment-dirs',TextArea).load_text('C:\\Dokumente\nC:\\Weitere')
                await pilot.click('#start')
            result=app.return_value
            self.assertEqual(result['mode'],'send')
            self.assertEqual(result['backend_override'],'codex')
            self.assertEqual(result['mail_via'],'gmail-api')
            self.assertEqual(result['agents'],8)
            self.assertEqual(result['min_gehalt'],45000)
            self.assertEqual(result['berufsfelder'],['Informatik','Technik'])
            self.assertEqual(result['attachment_dirs'],['C:\\Dokumente','C:\\Weitere'])
            self.assertEqual(result['search_locations'],[{'wo':'Bonn','umkreis':30},{'wo':'Köln','umkreis':20}])
            self.assertEqual(result['search_filters'],{'angebotsart':4,'arbeitszeit':'vz;tz','befristung':2,
                'zeitarbeit':False,'arbeitgeber':'Beispiel GmbH','veroeffentlichtseit':30})
            self.assertEqual(result['min_score'],5.5)
            for key in ('remote_only','quereinstieg','ego','check_sent_preview','plain','company_research'):
                self.assertTrue(result[key],key)

    async def test_old_training_setting_is_migrated(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); (folder/'config.json').write_text('{}',encoding='utf-8')
            (folder/'.launcher-settings.json').write_text('{"training":true}',encoding='utf-8')
            app=RunLauncher(folder)
            async with app.run_test(size=(120,45)) as pilot:
                self.assertEqual(app.query_one('#offer-type',Select).value,'4')
                await pilot.click('#quit')

    async def test_invalid_values_do_not_start(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); (folder/'config.json').write_text('{}',encoding='utf-8')
            app=RunLauncher(folder)
            async with app.run_test(size=(120,45)) as pilot:
                app.query_one('#agents',Input).value='0'
                await pilot.click('#start')
                self.assertIn('Agentenzahl',str(app.query_one('#message',Static).render()))
                self.assertIsNone(app.return_value)
                await pilot.click('#quit')

    async def test_career_search_selects_matching_mode(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); (folder/'config.json').write_text('{}',encoding='utf-8')
            app=RunLauncher(folder)
            async with app.run_test(size=(120,45)) as pilot:
                app.query_one('#search-mode',Select).value='career'
                await pilot.click('#start')
            self.assertTrue(app.return_value['nur_quereinstieg'])


class LauncherCliTests(unittest.TestCase):
    def test_parse_locations_and_invalid_radius(self):
        self.assertEqual(parse_locations(''),[{}])
        self.assertEqual(parse_locations('*\nBonn | 25\nBonn | 25'),[{}, {'wo':'Bonn','umkreis':25}])
        with self.assertRaisesRegex(ValueError,'Umkreis'):
            parse_locations('Bonn | zu weit')
        with self.assertRaisesRegex(ValueError,'Umkreis'):
            parse_locations('Bonn | 201')

    def test_no_command_launches_and_passes_options_to_dashboard(self):
        with tempfile.TemporaryDirectory() as name:
            options={'directory':Path(name),'mode':'preview','plain':False,'agents':2,'remote_only':True}
            with patch('sys.argv',['bewerbungs-agent','--dir',name]), \
                 patch('sys.stdin.isatty',return_value=True),patch('sys.stdout.isatty',return_value=True), \
                 patch('bewerbungs_agent.launcher.run_launcher',return_value=options), \
                 patch('bewerbungs_agent.tui.run_dashboard') as dashboard, patch.object(cli,'run') as run:
                dashboard.side_effect=lambda runner, agents, mode: runner(lambda _:None,None,None)
                cli.main()
            self.assertEqual(run.call_args.args[:2],(Path(name),'preview'))
            self.assertTrue(run.call_args.kwargs['remote_only'])
            self.assertEqual(run.call_args.kwargs['agents'],2)
