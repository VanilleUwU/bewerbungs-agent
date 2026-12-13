import contextlib, io, json, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from bewerbungs_agent import cli
from bewerbungs_agent import contact_research as research


class ContactResearchTests(unittest.TestCase):
    def test_selects_application_address_when_multiple(self):
        page='Beispiel GmbH: info@beispiel.de und bewerbung@beispiel.de'
        self.assertEqual(research.pick_email('Beispiel GmbH','https://beispiel.de/kontakt',page),'bewerbung@beispiel.de')
        self.assertFalse(research.confirmed('Andere GmbH','bewerbung@beispiel.de','https://beispiel.de',page))
        self.assertFalse(research.confirmed('Beispiel GmbH','bewerbung@fake.de','https://beispiel.de',page+' bewerbung@fake.de'))
        news='Ein Artikel über Beispiel GmbH. Kontakt zur Redaktion: info@zeitung.de'
        self.assertFalse(research.confirmed('Beispiel GmbH','info@zeitung.de','https://zeitung.de/artikel',news))

    def test_explicit_no_applications_is_not_a_recipient(self):
        page=('Beispiel GmbH. Kontakt karriere@beispiel.de. '
              'Bitte nutzen Sie diese E-Mail-Adresse nicht für Bewerbungen.')
        self.assertFalse(research.confirmed('Beispiel GmbH','karriere@beispiel.de','https://beispiel.de/impressum',page))

    def test_encoded_mailto_link_is_found_and_restrictions_are_respected(self):
        page='Beispiel GmbH. Bewerbung senden: <a href="mailto:jobs%40beispiel.de?subject=Job">Bewerben</a>'
        self.assertEqual(research.pick_email('Beispiel GmbH','https://beispiel.de/jobs',page),'jobs@beispiel.de')
        denied=page+' Bitte nutzen Sie diese E-Mail-Adresse nicht für Bewerbungen.'
        self.assertIsNone(research.pick_email('Beispiel GmbH','https://beispiel.de/jobs',denied))

    def test_career_portal_can_use_distinct_but_employer_related_email_domain(self):
        page='Deutsche Bahn AG: Bitte senden Sie Ihre Bewerbungsunterlagen an bewerbung@deutschebahn.com.'
        self.assertTrue(research.confirmed('Deutsche Bahn AG','bewerbung@deutschebahn.com','https://db.jobs/karriere',page))
        self.assertFalse(research.confirmed('Deutsche Bahn AG','bewerbung@anderedomain.com','https://db.jobs/karriere',page+' bewerbung@anderedomain.com'))
        only_questions='Deutsche Bahn AG: Bei Fragen erreichen Sie fragen@deutschebahn.com.'
        self.assertFalse(research.confirmed('Deutsche Bahn AG','fragen@deutschebahn.com','https://db.jobs',only_questions))

    def test_follows_company_contact_link(self):
        job={'firma':'Beispiel GmbH','externeURL':'https://beispiel.de/jobs'}
        pages={'https://beispiel.de/jobs':'Beispiel GmbH <a href="/kontakt">Kontakt</a>',
               'https://beispiel.de/kontakt':'Beispiel GmbH: jobs@beispiel.de'}
        with patch.object(research,'fetch_page',side_effect=lambda u:(u,pages[u])):
            self.assertEqual(research.linked_pages(job,'Beispiel GmbH'),('jobs@beispiel.de','https://beispiel.de/kontakt'))

    def test_does_not_confuse_job_board_with_employer(self):
        job={'firma':'Beispiel GmbH','externeURL':'https://jobs.example/jobs','allianzpartnerUrl':'https://www.jobs.example/'}
        with patch.object(research,'fetch_page') as fetch:
            self.assertIsNone(research.linked_pages(job,'Beispiel GmbH')); fetch.assert_not_called()

    def test_web_result_must_appear_on_employer_source(self):
        client=MagicMock(); client.responses.create.return_value.output_text=json.dumps({'candidates':[{'email':'jobs@beispiel.de','source_url':'https://beispiel.de/jobs'}]})
        job={'firma':'Beispiel GmbH','stellenangebotsTitel':'Support'}
        with patch.object(research,'fetch_page',return_value=('https://beispiel.de/jobs','Beispiel GmbH jobs@beispiel.de')):
            self.assertEqual(research.web_research(job,'openai',client,{'model':'test'},Path.cwd()),('jobs@beispiel.de','https://beispiel.de/jobs'))
        with patch.object(research,'fetch_page',return_value=('https://beispiel.de/jobs','Beispiel GmbH keine Adresse')):
            self.assertIsNone(research.web_research(job,'openai',client,{'model':'test'},Path.cwd()))

    def test_web_search_checks_multiple_candidates(self):
        client=MagicMock(); client.responses.create.return_value.output_text=json.dumps({'candidates':[
            {'email':'wrong@beispiel.de','source_url':'https://beispiel.de/old'},
            {'email':'jobs@beispiel.de','source_url':'https://beispiel.de/jobs'}]})
        job={'firma':'Beispiel GmbH'}
        pages={'https://beispiel.de/old':'Beispiel GmbH keine Adresse',
               'https://beispiel.de/jobs':'Beispiel GmbH jobs@beispiel.de'}
        with patch.object(research,'fetch_page',side_effect=lambda u:(u,pages[u])):
            self.assertEqual(research.web_research(job,'openai',client,{'model':'test'},Path.cwd()),('jobs@beispiel.de','https://beispiel.de/jobs'))

    def test_rejects_private_or_local_network_addresses(self):
        self.assertFalse(research.public_url('file:///etc/passwd'))
        self.assertFalse(research.public_url('http://127.0.0.1/'))
        self.assertFalse(research.public_url('http://localhost/'))
        self.assertFalse(research.public_url('http://example.org:8080/'))

    def test_preview_uses_researched_address_without_sending(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            job={'firma':'Beispiel GmbH','stellenangebotsBeschreibung':'IT-Support'}
            draft={'score':4,'reason':'teilweise passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch.object(cli,'jobs',return_value=[{'refnr':'123'}]),patch.object(cli,'detail',return_value=job), \
                 patch.object(research,'research',return_value=('jobs@beispiel.de','https://beispiel.de/karriere')) as lookup, \
                 patch.object(cli,'generate',return_value=draft),contextlib.redirect_stdout(io.StringIO()) as out:
                cli.run(folder,'preview')
            lookup.assert_called_once()
            self.assertIn('jobs@beispiel.de',out.getvalue())
            self.assertIn('https://beispiel.de/karriere',out.getvalue())
            self.assertIn('Betreff: Bewerbung',out.getvalue())

    def test_researched_source_is_saved_in_history(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            (folder/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT','searches':[{'was':'IT'}]}),encoding='utf-8')
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.return_value={'id':'draft-id'}
            context=MagicMock(); context.__enter__.return_value=service
            draft={'score':4,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch.object(cli,'jobs',return_value=[{'refnr':'123'}]), \
                 patch.object(cli,'detail',return_value={'firma':'Beispiel GmbH'}), \
                 patch.object(research,'research',return_value=('jobs@beispiel.de','https://beispiel.de/karriere')), \
                 patch.object(cli,'generate',return_value=draft), \
                 patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context):
                cli.run(folder,'draft')
            db=sqlite3.connect(folder/'history.sqlite3')
            try:
                self.assertEqual(db.execute('SELECT recipient,source FROM applications').fetchone(),('jobs@beispiel.de','https://beispiel.de/karriere'))
            finally:
                db.close()
