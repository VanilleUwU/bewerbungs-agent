import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from bewerbungs_agent import cli, company_research


class CompanyResearchTests(unittest.TestCase):
    def test_only_exact_verified_company_excerpt_is_used(self):
        excerpt='Beispiel GmbH betreut Netzwerke für regionale Unternehmen.'
        candidates={'facts':[{'excerpt':excerpt,'url':'https://beispiel.de'},
                             {'excerpt':'Falsche unbelegte Behauptung über das Unternehmen.','url':'https://beispiel.de'}]}
        client=SimpleNamespace(responses=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(output_text=json.dumps(candidates))))
        with patch.object(company_research,'fetch_page',return_value=('https://beispiel.de','<p>'+excerpt+'</p>')):
            facts=company_research.research({'firma':'Beispiel GmbH'},'openai',client,{'model':'test'},Path.cwd())
        self.assertEqual(facts,[{'excerpt':excerpt,'url':'https://beispiel.de'}])

    def test_rejects_wrong_company_and_private_profile_not_in_search_prompt(self):
        excerpt='Anderes Unternehmen entwickelt seit vielen Jahren hochwertige Software.'
        result=SimpleNamespace(output_text=json.dumps({'facts':[{'excerpt':excerpt,'url':'https://anderes.de'}]}))
        with patch.object(company_research,'fetch_page',return_value=('https://anderes.de','<p>'+excerpt+'</p>')):
            from unittest.mock import MagicMock
            client=MagicMock(); client.responses.create.return_value=result
            facts=company_research.research({'firma':'Beispiel GmbH'},'openai',client,{'model':'test'},Path.cwd())
        self.assertEqual(facts,[])
        self.assertNotIn('PRIVATER LEBENSLAUF',client.responses.create.call_args.kwargs['input'])

    def test_pipeline_passes_and_stores_facts_and_survives_failure(self):
        fact={'excerpt':'Beispiel GmbH betreut Netzwerke für regionale Unternehmen.','url':'https://beispiel.de'}
        draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Text'}
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'Profil',
                'company_research':True,'searches':[{'was':'IT'}]}),encoding='utf-8')
            def generate(client,config,profile,job,directory):
                self.assertEqual(job['firmenrecherche'],[fact]); return draft
            from unittest.mock import MagicMock
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.return_value={'id':'draft-id'}
            context=MagicMock();context.__enter__.return_value=service
            with patch.object(cli,'jobs',return_value=[{'refnr':'1'}]), \
                 patch.object(cli,'detail',return_value={'firma':'Beispiel GmbH','kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(company_research,'research',return_value=[fact]), \
                 patch.object(cli,'generate',side_effect=generate), \
                 patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context):
                cli.run(folder,'draft',agents=2,event=lambda _:None)
            db=sqlite3.connect(folder/'history.sqlite3')
            try: self.assertEqual(json.loads(db.execute('select company_sources from applications').fetchone()[0]),[fact])
            finally: db.close()

    def test_research_error_does_not_stop_preview(self):
        draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Text'}
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name); (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT',
                'company_research':True,'searches':[{'was':'IT'}]}),encoding='utf-8')
            events=[]
            with patch.object(cli,'jobs',return_value=[{'refnr':'1'}]), \
                 patch.object(cli,'detail',return_value={'firma':'Beispiel GmbH','kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(company_research,'research',side_effect=RuntimeError('offline')), \
                 patch.object(cli,'generate',return_value=draft):
                cli.run(folder,'preview',agents=2,event=events.append)
            self.assertTrue(any(event.get('stage')=='Vorschau' for event in events))
