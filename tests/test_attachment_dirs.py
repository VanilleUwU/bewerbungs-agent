import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from bewerbungs_agent import cli


class AttachmentDirectoryTest(unittest.TestCase):
    def test_all_files_nested_deduped_and_updated_each_run(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name); docs=root/'Unterlagen'; docs.mkdir()
            (docs/'cv.pdf').write_bytes(b'CV')
            (docs/'Zeugnisse').mkdir(); (docs/'Zeugnisse'/'zeugnis.pdf').write_bytes(b'Zeugnis')
            config={'attachments':[str(docs/'cv.pdf')], 'attachment_dirs':[str(docs)]}
            result=cli.resolve_attachments(config,root)
            self.assertEqual(set(result),{str((docs/'cv.pdf').resolve()),str((docs/'Zeugnisse'/'zeugnis.pdf').resolve())})
            (docs/'neu.txt').write_text('Neuer Anhang',encoding='utf-8')
            self.assertIn(str((docs/'neu.txt').resolve()),cli.resolve_attachments(config,root))

    def test_directory_scan_ignores_file_symlinks(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / 'docs'
            folder.mkdir()
            outside = root / 'private.txt'
            outside.write_text('synthetic fixture', encoding='utf-8')
            try:
                (folder / 'link.txt').symlink_to(outside)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f'Symlinks not available: {exc}')
            cv = folder / 'cv.pdf'
            cv.write_bytes(b'CV')
            self.assertEqual(cli.resolve_attachments({'attachment_dirs': ['docs']}, root),
                             [str(cv.resolve())])
            cv.unlink()
            with self.assertRaisesRegex(ValueError, 'keine Dateien'):
                cli.resolve_attachments({'attachment_dirs': ['docs']}, root)

    def test_missing_and_empty_directories_fail(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name); (root/'leer').mkdir()
            with self.assertRaisesRegex(ValueError,'fehlt'):
                cli.resolve_attachments({'attachment_dirs':['nicht-da']},root)
            with self.assertRaisesRegex(ValueError,'keine Dateien'):
                cli.resolve_attachments({'attachment_dirs':['leer']},root)

    def test_extra_directory_can_be_supplied_for_one_run(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name); docs=root/'extra'; docs.mkdir(); (docs/'test.pdf').write_bytes(b'PDF')
            result=cli.resolve_attachments({},root,['extra'])
            self.assertEqual(result,[str((docs/'test.pdf').resolve())])

    def test_init_accepts_attachment_directory(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name); docs=root/'docs'; docs.mkdir(); (docs/'cv.pdf').write_bytes(b'PDF')
            with patch('builtins.input',side_effect=['codex','Test','test@example.org','IT-Erfahrung','IT','Bonn','25','docs']):
                cli.init(root)
            config=json.loads((root/'config.json').read_text(encoding='utf-8'))
            self.assertEqual(config['attachment_dirs'],['docs'])

    def test_folder_files_reach_gmail_plugin(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name); docs=root/'docs'; docs.mkdir()
            (docs/'cv.pdf').write_bytes(b'CV'); (docs/'zeugnis.pdf').write_bytes(b'Z')
            (root/'config.json').write_text(json.dumps({'backend':'codex','name':'Test','profile':'IT',
                'searches':[{'was':'IT'}], 'attachment_dirs':['docs']}),encoding='utf-8')
            service=MagicMock(); service.call.return_value={'emails':[]}; service.deliver.return_value={'id':'draft-id'}
            context=MagicMock(); context.__enter__.return_value=service
            draft={'score':8,'reason':'passend','subject':'Bewerbung','body':'Guten Tag'}
            with patch('bewerbungs_agent.codex_gmail.CodexGmail',return_value=context), \
                 patch.object(cli,'jobs',return_value=[{'refnr':'123'}]), \
                 patch.object(cli,'detail',return_value={'kontakt':{'email':'jobs@example.org'}}), \
                 patch.object(cli,'generate',return_value=draft):
                cli.run(root,'draft')
            paths=service.deliver.call_args.args[-1]
            self.assertEqual({Path(p).name for p in paths},{'cv.pdf','zeugnis.pdf'})
