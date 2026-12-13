import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from bewerbungs_agent import cli

class ProfileTest(unittest.TestCase):
    def test_profile_notes_are_appended_without_modifying_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp); path=folder/'cv.txt'
            path.write_text('IT-Support', encoding='utf-8')
            text=cli.profile_text({'profile':'cv.txt','profile_notes':'Ich habe keinen Führerschein.'},folder)
            self.assertIn('IT-Support',text)
            self.assertIn('Ich habe keinen Führerschein.',text)
            self.assertEqual(path.read_text(encoding='utf-8'),'IT-Support')

    def test_reads_real_pdf_text(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp); path=folder/'Lebenslauf.pdf'
            writer=PdfWriter(); page=writer.add_blank_page(width=612,height=792)
            font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
            page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
            stream=DecodedStreamObject(); stream.set_data(b'BT /F1 14 Tf 50 700 Td (Testperson IT-Support) Tj ET')
            page[NameObject('/Contents')]=writer._add_object(stream)
            with path.open('wb') as file: writer.write(file)
            self.assertIn('Testperson IT-Support', cli.profile_text({'profile':'Lebenslauf.pdf'}, folder))

    def test_reads_docx_paragraphs_and_table_cells(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp); doc=Document()
            doc.add_paragraph('Testperson')
            table=doc.add_table(rows=1, cols=2); table.cell(0,0).text='Beruf'; table.cell(0,1).text='IT-Support'
            doc.save(folder/'cv.docx')
            text=cli.profile_text({'profile':'cv.docx'},folder)
            self.assertIn('Testperson', text); self.assertIn('IT-Support', text)

    def test_empty_pdf_and_missing_file_are_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp); writer=PdfWriter(); writer.add_blank_page(width=612,height=792)
            with (folder/'leer.pdf').open('wb') as file: writer.write(file)
            with self.assertRaisesRegex(ValueError, 'OCR'):
                cli.profile_text({'profile':'leer.pdf'},folder)
            with self.assertRaisesRegex(ValueError, 'nicht gefunden'):
                cli.profile_text({'profile':'missing.pdf'},folder)

    def test_init_can_add_resume_attachment(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp); (folder/'cv.txt').write_text('IT-Support', encoding='utf-8')
            with patch('builtins.input', side_effect=['codex','Test','test@example.org','cv.txt','IT','Bonn','25','j','']):
                cli.init(folder)
            config=json.loads((folder/'config.json').read_text(encoding='utf-8'))
            self.assertEqual(config['profile'], 'cv.txt')
            self.assertEqual(config['attachments'], ['cv.txt'])
