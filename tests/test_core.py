import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from bewerbungs_agent import cli

class Tests(unittest.TestCase):
    def test_empty_search_result_without_list(self):
        with patch.object(cli, 'api_get', return_value={'maxErgebnisse': 0, 'page': 1, 'size': 100}):
            self.assertEqual(list(cli.jobs({'was':'FISI'})), [])

    def test_missing_result_with_positive_count_is_error(self):
        with patch.object(cli, 'api_get', return_value={'maxErgebnisse': 3}):
            with self.assertRaisesRegex(ValueError, 'ergebnisliste fehlt'):
                list(cli.jobs({'was':'test'}))

    def test_address_must_be_unambiguous_and_in_contact_field(self):
        self.assertEqual(cli.contact_address({'bewerbung': {'email': 'jobs@example.org'}}), 'jobs@example.org')
        self.assertIsNone(cli.contact_address({'beschreibung': 'jobs@example.org'}))
        self.assertIsNone(cli.contact_address({'kontakt': 'a@example.org b@example.org'}))
        self.assertEqual(cli.contact_address({'kontakt': 'info@example.org bewerbung@example.org'}), 'bewerbung@example.org')

    def test_application_address_in_description(self):
        self.assertEqual(cli.contact_address({'stellenangebotsBeschreibung':
            'Ihre Bewerbungsunterlagen senden Sie an [jobs@example.org](mailto:jobs@example.org).'}), 'jobs@example.org')
        self.assertIsNone(cli.contact_address({'stellenangebotsBeschreibung': 'Weitere Informationen: info@example.org'}))
        self.assertIsNone(cli.contact_address({'stellenangebotsBeschreibung':
            'Bewerbung an jobs@example.org oder jobs2@example.org'}))
        self.assertEqual(cli.contact_address({'stellenangebotsBeschreibung':
            'Ihre Bewerbung senden Sie an jobs@example.org.'}), 'jobs@example.org')
        self.assertEqual(cli.contact_address({'stellenangebotsBeschreibung':
            'Bewerbung per E-Mail:\njobs@example.org'}), 'jobs@example.org')
        self.assertIsNone(cli.contact_address({'stellenangebotsBeschreibung':
            'Bitte bewerben Sie sich über unser Portal. Für Rückfragen: info@example.org'}))
        self.assertIsNone(cli.contact_address({'stellenangebotsBeschreibung':
            'Bei Fragen zur Bewerbung: info@example.org'}))
        self.assertIsNone(cli.contact_address({'stellenangebotsBeschreibung':
            'Keine Bewerbungen an info@example.org'}))

    def test_v6_search_response(self):
        with patch.object(cli, 'api_get', return_value={'ergebnisliste': [{'referenznummer': '123'}]}) as get:
            self.assertEqual(cli.jobs({'was': 'IT'}, 2)[0]['referenznummer'], '123')
            self.assertEqual(get.call_args.args[0], '/pc/v6/jobs')

    def test_paginated_search_keeps_page_size_and_honors_limit(self):
        first = [{'referenznummer': str(i)} for i in range(100)]
        second = [{'referenznummer': str(i)} for i in range(100, 200)]
        with patch.object(cli, 'api_get', side_effect=[{'ergebnisliste': first}, {'ergebnisliste': second}]) as get:
            found = cli.jobs({'was': 'IT'}, 125)
        self.assertEqual(len(found), 125)
        self.assertEqual([call.args[1]['page'] for call in get.call_args_list], [1, 2])
        self.assertEqual([call.args[1]['size'] for call in get.call_args_list], [100, 100])
        self.assertEqual(found[-1]['referenznummer'], '124')

    def test_unlimited_search_is_lazy_and_can_pass_one_thousand(self):
        def page(_path, params):
            page_number=params['page']
            count=100 if page_number <= 12 else 50
            start=(page_number-1)*100
            return {'ergebnisliste':[{'referenznummer':str(start+i)} for i in range(count)]}
        with patch.object(cli, 'api_get', side_effect=page) as api:
            result=cli.jobs({'was':'IT'})
            self.assertEqual(api.call_count,0)
            self.assertEqual(next(result)['referenznummer'],'0')
            self.assertEqual(api.call_count,1)
            self.assertEqual(1+len(list(result)),1250)
            self.assertEqual(api.call_count,13)

    def test_repeated_api_page_stops_with_error(self):
        page={'ergebnisliste':[{'referenznummer':str(i)} for i in range(100)]}
        with patch.object(cli, 'api_get',return_value=page):
            with self.assertRaisesRegex(ValueError, 'wiederholt'):
                list(cli.jobs({'was':'IT'}))

    def test_detail_encodes_reference(self):
        with patch.object(cli, 'api_get', return_value={}) as get:
            cli.detail('10000-123/S')
            encoded = base64.b64encode(b'10000-123/S').decode()
            self.assertEqual(get.call_args.args[0], '/pc/v4/jobdetails/' + cli.quote(encoded, safe=''))

    def test_message_attachments(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d); (p / 'cv.pdf').write_bytes(b'PDF')
            raw = cli.message('a@example.org', 'Bewerbung', 'Hallo', ['cv.pdf'], p)['raw']
            self.assertIn(b'cv.pdf', base64.urlsafe_b64decode(raw))
            with self.assertRaises(ValueError):
                cli.message('a@example.org', 'x', 'x', ['missing.pdf'], p)

    def test_unknown_search_schema_fails(self):
        with patch.object(cli, 'api_get', return_value={}):
            with self.assertRaises(ValueError): cli.jobs({'was': 'IT'}, 5)

if __name__ == '__main__': unittest.main()
