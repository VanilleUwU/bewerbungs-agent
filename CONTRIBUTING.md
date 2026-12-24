# Entwicklung und Beiträge

## Lokale Einrichtung

Python 3.10 oder neuer. Im ausgecheckten Projektverzeichnis unter Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m unittest discover -s tests -v
```

Unter Linux und macOS stattdessen `source .venv/bin/activate` verwenden. Die Laufzeitabhängigkeiten sind in [pyproject.toml](pyproject.toml) deklariert.

## Projektstruktur

| Modul | Aufgabe |
| --- | --- |
| [cli.py](bewerbungs_agent/cli.py) | CLI, Konfiguration, Stellensuche, Bewertung, Anhangsauswahl und lokaler Verlauf |
| [pipeline.py](bewerbungs_agent/pipeline.py) | Parallele Verarbeitung der Stellen |
| [launcher.py](bewerbungs_agent/launcher.py), [tui.py](bewerbungs_agent/tui.py) | Interaktive Konfiguration und Live-Ansicht |
| [contact_research.py](bewerbungs_agent/contact_research.py), [company_research.py](bewerbungs_agent/company_research.py) | Recherche von Kontaktadressen und Arbeitgeberinformationen |
| [codex_runtime.py](bewerbungs_agent/codex_runtime.py), [codex_gmail.py](bewerbungs_agent/codex_gmail.py) | Codex-Laufzeit und Gmail-Plugin |
| [sent_history.py](bewerbungs_agent/sent_history.py) | Erkennung früherer Bewerbungen |
| [ego_portal.py](bewerbungs_agent/ego_portal.py) | Unterstützung ausgewählter Bewerbungsformulare |
| [tests/](tests/) | Automatisierte Regressionstests |

## Sicher entwickeln

- Teste mit künstlichen Profilen und temporären Verzeichnissen; weder echte Lebensläufe noch Zugangsdaten oder Bewerbungsverläufe gehören in das Repository.
- Verwende Mocks für Jobsuche, KI-Anbieter, Gmail und Formulare. Beispieltests: [Anhangsauswahl](tests/test_attachment_dirs.py), [Gmail-Transport](tests/test_gmail_transport.py) und [Pipeline](tests/test_pipeline.py).
- Ändere Versandverhalten nur zusammen mit einem Regressionstest. Teste einen unklaren Übertragungsstatus ohne einen echten zweiten Versand auszulösen.
- `run --preview` ist **kein** isolierter Test; er kann externe Dienste nutzen. `run --send` und `doctor --send-test` gehören nicht in automatisierte Tests mit echten Konten.
- Prüfe bei Änderungen an der CLI auch `bewerbungs-agent --help` und `bewerbungs-agent run --help`.

Bei einem Bugreport bitte Python-Version, Betriebssystem, Betriebsmodus, erwartetes und tatsächliches Verhalten sowie reproduzierbare Schritte angeben. Entferne persönliche Daten, Empfängeradressen, Dokumente, Tokens und Zugangsdaten aus Logs und Screenshots. Für einen Pull Request sollten die betroffenen Tests erfolgreich sein; erwähne ausdrücklich, falls Tests nicht ausgeführt werden konnten.
