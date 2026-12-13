import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from bewerbungs_agent import cli, contact_research

class CodexModelTests(unittest.TestCase):
    def test_application_generation_passes_model(self):
        config={'backend':'codex','name':'Test','codex_model':'gpt-6-luna'}
        answer={'score':8,'reason':'passend','subject':'Bewerbung','body':'Text'}
        with patch.object(cli,'codex_generate',return_value=answer) as generate:
            cli.generate(None,config,'Profil',{'refnr':'test'},Path.cwd())
        self.assertEqual(generate.call_args.args[2],'gpt-6-luna')

    def test_contact_search_passes_model(self):
        def fake_run(cmd,**kwargs):
            Path(cmd[cmd.index('--output-last-message')+1]).write_text(json.dumps({'candidates':[]}),encoding='utf-8')
            self.assertEqual(cmd[cmd.index('--model')+1],'gpt-6-luna')
            return SimpleNamespace(returncode=0)
        with tempfile.TemporaryDirectory() as temp, patch.object(contact_research,'find_codex',return_value='codex'), patch.object(contact_research.subprocess,'run',side_effect=fake_run) as run:
            contact_research.web_research({'arbeitgeber':'Test GmbH'},'codex',None,{'codex_model':'gpt-6-luna'},Path(temp))
            run.assert_called_once()
