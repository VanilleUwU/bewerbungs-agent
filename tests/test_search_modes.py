import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from bewerbungs_agent import cli

class SearchModesTest(unittest.TestCase):
    def test_run_applies_launcher_filters_and_ai_threshold(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT',
                'berufsfelder':['Informatik'],'searches':[{'was':'IT','wo':'Alter Ort'}]}),encoding='utf-8')
            events=[]
            def generate(client,config,profile,job,directory):
                self.assertEqual(config['min_score'],6.5)
                self.assertFalse(config['company_research'])
                return {'score':6,'reason':'zu niedrig','subject':'Bewerbung','body':'Text'}
            with patch.object(cli,'jobs',return_value=[{'refnr':'x'}]) as jobs, \
                 patch.object(cli,'detail',return_value={'firma':'Test'}), \
                 patch.object(cli,'generate',side_effect=generate):
                cli.run(folder,'preview',agents=2,event=events.append,search_locations=[{'wo':'Bonn','umkreis':20}],
                        search_filters={'angebotsart':1,'arbeitszeit':'vz','zeitarbeit':False},
                        min_score=6.5,company_research=False)
            self.assertEqual(jobs.call_args.args[0],{'wo':'Bonn','umkreis':20,'berufsfeld':'Informatik',
                                                   'angebotsart':1,'arbeitszeit':'vz','zeitarbeit':False})
            self.assertTrue(any(event.get('stage')=='Übersprungen' for event in events))

    def test_launcher_locations_and_filters_apply_to_all_search_modes(self):
        original={'searches':[{'was':'IT','wo':'Alter Ort','umkreis':25},
                              {'was':'Netzwerk','wo':'Alter Ort','umkreis':25}],
                  'field_search':True,'berufsfelder':['Informatik']}
        places=[{'wo':'Bonn','umkreis':20},{'wo':'Köln','umkreis':30}]
        filters={'angebotsart':1,'arbeitszeit':'vz','befristung':2,'zeitarbeit':False,
                 'veroeffentlichtseit':30,'arbeitgeber':'Beispiel'}
        cli.apply_search_options(original,places,filters)
        plan=cli.build_search_plan(original,remote_only=True,quereinstieg=True)
        normal=[q for kind,q in plan if kind=='normal']
        self.assertEqual(len(normal),2)
        self.assertEqual({q['wo'] for q in normal},{'Bonn','Köln'})
        self.assertTrue(all(q['berufsfeld']=='Informatik' for q in normal))
        self.assertTrue(all(all(q.get(k)==v for k,v in filters.items()) for _,q in plan))
        self.assertTrue(all('was' not in q for _,q in plan))
        self.assertTrue(all('wo' not in q for kind,q in plan if kind=='remote'))
        original['field_search']=False;original['alle_berufe']=True
        broad=cli.build_search_plan(original,remote_only=True)
        self.assertTrue(all(all(q.get(k)==v for k,v in filters.items()) for _,q in broad))

    def test_location_blank_means_nationwide_and_filter_overrides_old_values(self):
        config={'searches':[{'was':'IT','wo':'Bonn','umkreis':25,'arbeitszeit':'vz'}]}
        cli.apply_search_options(config,[{}],{})
        self.assertEqual(config['searches'],[{'was':'IT'}])

    def test_field_search_is_not_a_title_search_and_preserves_remote_and_career(self):
        config={'field_search':True,'berufsfelder':['Informatik'],'searches':[
            {'was':'Fachinformatiker','wo':'Bonn','umkreis':25},
            {'was':'Systemadministrator','wo':'Bonn','umkreis':25}]}
        plan=cli.build_search_plan(config,remote_only=True,quereinstieg=True)
        self.assertEqual(plan,[('normal',{'wo':'Bonn','umkreis':25,'berufsfeld':'Informatik'}),
                               ('remote',{'berufsfeld':'Informatik'}),('remote',{}),
                               ('quereinstieg',{'wo':'Bonn','umkreis':25})])
        self.assertTrue(all('was' not in search for _,search in plan))
        self.assertTrue(all(search.get('arbeitszeit') != 'ho' for _,search in plan))

    def test_cli_field_mode_checks_fit_before_address(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT',
                'berufsfelder':['Informatik'],'searches':[{'was':'IT','wo':'Bonn'}]}),encoding='utf-8')
            draft={'score':1,'reason':'nicht passend','subject':'Bewerbung','body':'Text'}
            with patch.object(cli,'jobs',return_value=[{'refnr':'x'}]) as jobs, \
                 patch.object(cli,'detail',return_value={'firma':'Beispiel'}), \
                 patch.object(cli,'generate',return_value=draft), \
                 patch('bewerbungs_agent.contact_research.research') as contact:
                cli.run(folder,'preview',agents=2,event=lambda _:None)
            self.assertEqual(jobs.call_args.args[0],{'wo':'Bonn','berufsfeld':'Informatik'})
            contact.assert_not_called()

    def test_all_occupations_remove_job_title_and_deduplicate_locations(self):
        config={'alle_berufe':True,'searches':[{'was':'IT','wo':'Bonn','umkreis':25},
                {'was':'Elektriker','wo':'Bonn','umkreis':25}]}
        plan=cli.build_search_plan(config,remote_only=True,quereinstieg=True)
        self.assertEqual(plan,[('normal',{'wo':'Bonn','umkreis':25}),('remote',{})])
        self.assertTrue(all('was' not in search for _,search in plan))

    def test_apprenticeship_restricts_api_offer_type(self):
        config={'alle_berufe':True,'ausbildung':True,'searches':[{'was':'IT','wo':'Bonn'}]}
        self.assertEqual(cli.build_search_plan(config,remote_only=True),
                         [('normal',{'wo':'Bonn','angebotsart':4}),('remote',{'angebotsart':4})])

    def test_only_career_change_combines_remote_and_career_filters(self):
        config={'alle_berufe':True,'nur_quereinstieg':True,'searches':[{'was':'IT','wo':'Bonn'}]}
        self.assertEqual(cli.build_search_plan(config,remote_only=True),
                         [('quereinstieg',{'wo':'Bonn'}),('remote_quereinstieg',{})])

    def test_all_occupations_checks_fit_before_address_research(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            config={'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT','wo':'Bonn'}]}
            (folder/'config.json').write_text(json.dumps(config),encoding='utf-8')
            events=[]
            draft={'score':1,'reason':'nicht passend','subject':'Bewerbung','body':'Text'}
            with patch.object(cli,'jobs',return_value=[{'refnr':'x'}]), \
                 patch.object(cli,'detail',return_value={'firma':'Beispiel'}), \
                 patch.object(cli,'generate',return_value=draft) as ai, \
                 patch('bewerbungs_agent.contact_research.research') as contact:
                cli.run(folder,'preview',agents=2,event=events.append,alle_berufe=True)
            ai.assert_called_once(); contact.assert_not_called()
            self.assertTrue(any(x.get('stage')=='Übersprungen' for x in events))

    def test_api_page_cap_reports_incomplete_results(self):
        def result(path, params):
            start=(params['page']-1)*100
            return {'maxErgebnisse':12000,'ergebnisliste':[{'referenznummer':str(start+i)} for i in range(100)]}
        with patch.object(cli,'api_get',side_effect=result) as api:
            with self.assertRaisesRegex(ValueError,'weitere Stellen wurden nicht geprüft'):
                list(cli.jobs({'wo':'Bonn'}))
            self.assertEqual(api.call_count,100)

    def test_remote_requires_explicit_full_remote_and_no_hybrid(self):
        def job(text, country='DEUTSCHLAND'):
            return {'stellenangebotsBeschreibung': text, 'stellenlokationen':[{'adresse':{'land':country}}]}
        self.assertTrue(cli.nationwide_remote(job('Diese Stelle ist 100% remote.')))
        self.assertTrue(cli.nationwide_remote(job('Wir arbeiten vollständig im Homeoffice.')))
        self.assertFalse(cli.nationwide_remote(job('Homeoffice möglich.')))
        self.assertFalse(cli.nationwide_remote(job('100% remote, hybrid.')))
        self.assertFalse(cli.nationwide_remote(job('100% remote, 1 Tag im Monat vor Ort.')))
        self.assertFalse(cli.nationwide_remote(job('Remote only mit zwei Tagen pro Woche im Büro.')))
        self.assertFalse(cli.nationwide_remote(job('Remote only.', 'FRANKREICH')))

    def test_salary_floor_uses_lower_bound_and_converts_units(self):
        self.assertEqual(cli.annual_salary_floor({'verguetungsangabe':'STUNDENLOHN', 'artDerVerguetung':'GEHALTSSPANNE', 'gehaltsspanneVon':20, 'gehaltsspanneBis':30}), 41600)
        self.assertEqual(cli.annual_salary_floor({'stellenangebotsBeschreibung':'Jahresgehalt 40.000 bis 55.000 € brutto jährlich'}), 40000)
        self.assertEqual(cli.annual_salary_floor({'stellenangebotsBeschreibung':'Gehalt zwischen 35.000 und 45.000 € brutto jährlich'}), 35000)
        self.assertEqual(cli.annual_salary_floor({'stellenangebotsBeschreibung':'Gehalt von 35.000 bis zu 45.000 € brutto im Jahr'}), 35000)
        self.assertIsNone(cli.annual_salary_floor({'stellenangebotsBeschreibung':'40 und 45.000 € im Jahr'}))
        self.assertEqual(cli.annual_salary_floor({'stellenangebotsBeschreibung':'4.000 € brutto monatlich'}), 48000)
        self.assertIsNone(cli.annual_salary_floor({'stellenangebotsBeschreibung':'bis 55.000 € im Jahr'}))
        self.assertIsNone(cli.annual_salary_floor({'stellenangebotsBeschreibung':'Gehalt nach Vereinbarung'}))

    def test_career_change_requires_salary_and_eligibility(self):
        job = {'quereinstiegGeeignet':True, 'verguetungsangabe':'JAHRESGEHALT', 'artDerVerguetung':'FESTGEHALT', 'festgehalt':40000}
        self.assertTrue(cli.career_change(job,40000))
        self.assertFalse(cli.career_change(job,45000))
        self.assertFalse(cli.career_change({'quereinstiegGeeignet':True},40000))
        self.assertFalse(cli.career_change({**job,'quereinstiegGeeignet':False},40000))
        self.assertTrue(cli.career_change({**job,'quereinstiegGeeignet':False,'stellenangebotsBeschreibung':'Quereinstieg möglich.'},40000))
        self.assertFalse(cli.career_change({**job,'stellenangebotsBeschreibung':'Quereinstieg ist nicht möglich.'},40000))
        self.assertFalse(cli.career_change({**job,'stellenangebotsBeschreibung':'Quereinsteiger sind nicht geeignet.'},40000))
        self.assertFalse(cli.career_change({'quereinstiegGeeignet':True, 'stellenangebotsBeschreibung':'Gehalt zwischen 35.000 und 45.000 € brutto jährlich'},40000))

    def test_search_plan_round_robin(self):
        plan = [('normal', {'was':'IT','wo':'Bonn'}), ('remote', {'was':'IT'}), ('quereinstieg', {'was':'Quereinsteiger','wo':'Bonn'})]
        with patch.object(cli, 'jobs', side_effect=lambda search: [{'refnr':search['was']+str(i)} for i in range(2)]):
            results=list(cli.search_candidates(plan, {}))
        self.assertEqual([x[0] for x in results], ['normal','remote','quereinstieg']*2)

    def test_flags_add_nationwide_and_regional_queries(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            config={'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT','wo':'Bonn','umkreis':25}]}
            (folder/'config.json').write_text(json.dumps(config), encoding='utf-8')
            with patch.object(cli, 'jobs', return_value=[]) as search:
                cli.run(folder, 'preview', remote_only=True, quereinstieg=True)
            queries=[c.args[0] for c in search.call_args_list]
            self.assertIn({'was':'IT','wo':'Bonn','umkreis':25}, queries)
            self.assertIn({'was':'IT'}, queries)
            self.assertIn({'was':'remote','angebotsart':1}, queries)
            self.assertIn({'was':'Quereinsteiger','wo':'Bonn','umkreis':25}, queries)

    def test_preview_applies_special_filters_before_generation(self):
        offers = {
            'remote-ok': {'stellenangebotsBeschreibung':'100% remote. Bewerbung an jobs@example.org', 'kontakt':{'email':'jobs@example.org'}},
            'remote-hybrid': {'stellenangebotsBeschreibung':'100% remote, hybrid.', 'kontakt':{'email':'jobs@example.org'}},
            'career-ok': {'quereinstiegGeeignet':True, 'verguetungsangabe':'JAHRESGEHALT', 'artDerVerguetung':'FESTGEHALT', 'festgehalt':40000, 'kontakt':{'email':'jobs@example.org'}},
            'career-low': {'quereinstiegGeeignet':True, 'verguetungsangabe':'JAHRESGEHALT', 'artDerVerguetung':'FESTGEHALT', 'festgehalt':39000, 'kontakt':{'email':'jobs@example.org'}},
        }
        def find(search):
            if search.get('was') == 'remote':
                return [{'refnr':'remote-ok'}, {'refnr':'remote-hybrid'}]
            if search.get('was') == 'Quereinsteiger':
                return [{'refnr':'career-ok'}, {'refnr':'career-low'}]
            return []
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            config={'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT','wo':'Bonn'}], 'max_applications':5}
            (folder/'config.json').write_text(json.dumps(config), encoding='utf-8')
            draft={'score':8, 'reason':'passend', 'subject':'Bewerbung', 'body':'Guten Tag'}
            with patch.object(cli, 'jobs', side_effect=find), patch.object(cli, 'detail', side_effect=lambda ref: offers[ref]), patch.object(cli, 'generate', return_value=draft) as generate:
                cli.run(folder, 'preview', remote_only=True, quereinstieg=True)
            submitted=[call.args[3] for call in generate.call_args_list]
            self.assertEqual(len(submitted), 2)
            self.assertIn(offers['remote-ok'], submitted)
            self.assertIn(offers['career-ok'], submitted)
