# Bewerbungs-Agent

Eine Python-Terminalanwendung nach dem Pipeline-Prinzip von [ApplyPilot](https://github.com/Pickle-Pixel/ApplyPilot): Stellen der [Jobsuche-API](https://jobsuche.api.bund.dev/) suchen, per OpenAI oder Codex bewerten, persönliche Bewerbungs-E-Mails erstellen und Gmail-Entwürfe anlegen oder versenden. Die Adresssuche prüft die Anzeige, verlinkte Arbeitgeberseiten und bei Bedarf das Web. Portale und Bewerbungsformulare füllt der normale `run` nicht aus.

## Schnellstart

Für Python 3.10+; zunächst im Projektverzeichnis ausführen (Windows PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
bewerbungs-agent --dir "../bewerbungen-lokal" init
bewerbungs-agent --dir "../bewerbungen-lokal" run --preview --plain --agents 1
```

Verwende ein separates Profilverzeichnis für Lebenslauf, Anhänge, Konfiguration und Verlauf. Unter Linux und macOS sind eine von `init` neu angelegte `config.json` und eine von `run` neu angelegte Verlaufsdatenbank (`history.sqlite3`) nur für den Besitzer les- und schreibbar. Bestehende Dateien, Verzeichnisrechte und Windows-Zugriffsrechte werden dadurch nicht geändert. Für den gewählten KI-Anbieter muss die Anmeldung bereits eingerichtet sein (siehe Installation unten).

| Modus | Wirkung |
| --- | --- |
| `run --preview` | Stellensuche und KI-Textvorschläge, standardmäßig ohne Gmail-Zugriff |
| `run` | Gmail-Entwürfe anlegen |
| `run --send` | Bewerbungen ohne weitere Nachfrage tatsächlich versenden |

**Wichtig:** Die Vorschau ist kein Offline-Test: Sie kann Stellen- und Webanfragen ausführen, das Profil an den gewählten KI-Anbieter übermitteln und API-Kosten verursachen. Vor echten Bewerbungen Empfänger, Bewerbungstext und alle Anhänge prüfen. Für Änderungen am Code gibt es separate [lokale Tests und Entwicklungshinweise](CONTRIBUTING.md).

## Inhalt

- [Adresssuche und Passung](#adresssuche-und-passung)
- [Installation](#installation-windows-powershell)
- [Gmail einrichten](#gmail-einrichten)
- [Starten und Modi](#starten)
- [Interaktiver Codex-Agent](#interaktiver-codex-agent-und-gmail-plugin)
- [Tests](#tests)

## Adresssuche und Passung

Mit `"company_research": true` in `config.json` recherchiert der Agent vor dem Bewerbungstext öffentlich zugängliche Informationen zum Arbeitgeber. Er sucht kurze Originaltextstellen mit Quelle und übernimmt sie nur, wenn der Firmenname und der Wortlaut auf der abrufbaren Seite gefunden werden. Die KI kann daraus einen passenden Bezug formulieren; das ist keine Garantie für eine korrekte Firmenzuordnung oder fehlerfreie Aussage. Wenn die Recherche fehlschlägt oder nichts eindeutig belegt ist, wird der Text ohne externe Firmenangaben erstellt. Die Fundstellen erscheinen in der Detailansicht und werden bei Entwürfen und Sendungen im Verlauf gespeichert; `bewerbungs-agent status` zeigt sie an. Für die Suche werden Firmenname und Arbeitsorte übertragen, nicht das Bewerbungsprofil. Die Recherche verursacht zusätzliche Netzwerkanfragen und KI-Aufrufe; mit `"company_research": false` lässt sie sich abschalten.

Die Anwendung sucht zuerst in Kontakt- und Bewerbungsfeldern und anschließend in der Beschreibung. Bei mehreren Adressen bevorzugt sie eine eindeutig erkennbare Bewerbungsadresse. Fehlt diese, prüft sie die verlinkte Arbeitgeberseite und bis zu vier Kontakt-, Karriere- oder Impressumsseiten derselben Website. Danach sucht Codex oder OpenAI im Web nach einer Adresse des Arbeitgebers. Ein Web-Ergebnis wird nur verwendet, wenn die angegebene Seite abrufbar ist und den Firmennamen und die Adresse enthält. Bei verschiedenen Domains für Karriereportal und E-Mail sucht die Anwendung zusätzlich nach einem Bezug zum Firmennamen und einem Bewerbungshinweis. Ausdrücklich für Bewerbungen ausgeschlossene Adressen werden übersprungen. Als letzte Möglichkeit kann auch eine allgemeine Kontaktadresse verwendet werden. Die Quelle wird angezeigt und bei Entwürfen und Sendungen im Verlauf gespeichert. Die Prüfung ist eine technische Heuristik und kein Nachweis, dass eine Adresse Bewerbungen annimmt oder die Website tatsächlich zum Arbeitgeber gehört; sie kann Treffer übersehen oder falsch zuordnen. Ohne überprüfbare Adresse wird die Stelle übersprungen.

Die Mindestbewertung ist standardmäßig **4 von 10**. Einzelne fehlende Kenntnisse oder Wunschqualifikationen sollen nicht automatisch ausschließen; Codex beziehungsweise OpenAI berücksichtigt auch übertragbare Fähigkeiten und Quereinstieg. Die KI soll keine Fähigkeiten erfinden. `min_score` in `config.json` kann angepasst werden. Die zusätzliche Webrecherche benötigt Internet und kann zusätzliche API-Aufrufe, Kosten und Zeit verursachen. An die Websuche gehen Arbeitgebername, Stellentitel und Arbeitsort; der Lebenslauf wird nicht für die Adressrecherche übermittelt.

Nach der Installation kannst du `bewerbungs-agent init` im gewünschten Arbeitsverzeichnis ausführen. Dort werden die lokale Konfiguration und der Verlauf angelegt. Mit `bewerbungs-agent --dir PFAD ...` lässt sich ein anderes Profilverzeichnis wählen. Persönliche Konfigurationen, Unterlagen, Zugangsdaten und der Verlauf gehören nicht in ein öffentliches Repository.

## Installation (Windows PowerShell)

Python 3.10 oder neuer installieren und in diesem Ordner ausführen:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
bewerbungs-agent init
```

Das Setup erstellt `config.json` im aktuellen Verzeichnis. Wähle bei `KI-Anbieter` entweder `openai` oder `codex`. Das Profil kann direkt als Text oder als Pfad zu einem Lebenslauf als PDF, DOCX, TXT oder Markdown angegeben werden. `init` bietet an, die angegebene Datei gleichzeitig als Anhang einzutragen; weitere Anhänge kannst du unter `attachments` ergänzen, z. B. `["Lebenslauf.pdf", "Zeugnisse.pdf"]`. Pfade sind relativ zum Konfigurationsverzeichnis; absolute Pfade funktionieren ebenfalls. PDFs müssen durchsuchbaren Text enthalten: gescannte Dokumente benötigen vorher eine Texterkennung (OCR). Die Textextraktion kann komplexe Layouts unvollständig lesen; kontrolliere deshalb eine Vorschau. Ergänze bei Bedarf weitere Suchobjekte in `searches` und bearbeite `min_score`. Es gibt kein programminternes Limit für die Anzahl der Stellen oder Bewerbungen; die Ergebnisse werden seitenweise verarbeitet. Der OpenAI-Schlüssel wird nicht in der Konfiguration gespeichert:

Unter `profile_notes` lassen sich ergänzende Angaben hinterlegen, die bei der Bewertung und Texterstellung zusätzlich zum Lebenslauf berücksichtigt werden. Die Lebenslaufdatei selbst wird dadurch nicht verändert.

Unter `attachment_dirs` können Ordner mit Bewerbungsunterlagen als Liste eingetragen werden, zum Beispiel `"attachment_dirs": ["C:\\Unterlagen"]`. Bei jedem Lauf werden alle Dateien aus diesen Ordnern und ihren Unterordnern neu eingelesen und zusammen mit einzeln unter `attachments` eingetragenen Dateien angehängt. Dieselbe Datei wird nur einmal angehängt. Ein fehlender oder leerer Ordner bricht den Lauf mit einer Meldung ab. Die Dateinamen werden vor der Suche angezeigt. Die Ordnersuche überspringt symbolische Links auf Dateien und Unterordner. Zusätzlich lässt sich für einen einzelnen Lauf ein Ordner mit `run --attachments-dir "C:\Unterlagen"` angeben; die Option ist wiederholbar und ergänzt die gespeicherten Ordner.

```powershell
$env:OPENAI_API_KEY = "DEIN_API_SCHLUESSEL"
```

Der Schlüssel ist nur für den Anbieter `openai` erforderlich. Für `codex` reicht unter Windows eine installierte und angemeldete Codex-Desktop-App: Die Anwendung findet deren mitgelieferte Codex-Laufzeit automatisch. Alternativ kann eine separat installierte Codex-CLI verwendet werden. Die Ausführung erfolgt als eigener Hintergrundprozess und erscheint nicht als Chat im Codex-Desktop-Fenster. Die Angabe `model` in `config.json` betrifft den OpenAI-API-Modus; Codex verwendet seine eigene Modellkonfiguration, sofern `codex_model` in `config.json` kein Modell vorgibt. Das gilt für die Bewerbungserstellung und die Codex-Webrecherche.

## Gmail einrichten

Bei `--backend codex` verwendet der automatische Lauf standardmäßig das verbundene **Codex-Gmail-Plugin** für Entwürfe und Versand. Codex muss angemeldet sein und das Gmail-Plugin im gestarteten Codex-Prozess Zugriff auf das passende Konto haben. Prüfe die Verbindung mit `bewerbungs-agent doctor --gmail-plugin`. Für diesen Weg ist keine eigene `credentials.json` nötig. Die in `config.json` angegebene E-Mail-Adresse muss zum verbundenen Konto passen.

Zum Testen des tatsächlichen Plugin-Versands kannst du eine neutrale Nachricht ausschließlich an dein eigenes verbundenes Konto schicken:

```powershell
bewerbungs-agent doctor --gmail-plugin --send-test
```

Der Befehl versendet keine Bewerbung und keine Anhänge. Bei einem unklaren Netzwerkfehler prüfe vor einem erneuten Versuch deinen Posteingang und „Gesendet“.

Beim OpenAI-Backend wird standardmäßig die **direkte Gmail-API** verwendet. Dafür in der [Google Cloud Console](https://console.cloud.google.com/) ein Projekt erstellen, Gmail API aktivieren, OAuth-Zustimmungsbildschirm konfigurieren und eine OAuth-Client-ID vom Typ **Desktop-App** erstellen. Im Testmodus das verwendete Google-Konto als Testnutzer hinzufügen. Die heruntergeladene JSON-Datei als `credentials.json` neben `config.json` speichern. Beim ersten Gmail-Lauf öffnet sich die Google-Anmeldung im Browser; die Autorisierung wird lokal in `token.json` gespeichert. Diese Dateien und die SQLite-Datenbank enthalten vertrauliche Daten und gehören nicht in Git oder fremde Hände. Die Versandart kann unabhängig vom KI-Anbieter mit `--mail-via codex` oder `--mail-via gmail-api` gewählt werden.

Unter Linux/macOS wird `token.json` beim Speichern atomar durch eine Datei mit Lese- und Schreibrechten nur für den eigenen Benutzer ersetzt. Unter Windows bleiben die vorhandenen Dateiberechtigungen beim Aktualisieren unverändert. Verwende für dein Profil kein freigegebenes Verzeichnis.

```powershell
bewerbungs-agent doctor --gmail-api
```

Damit meldest du die direkte Gmail-API-Anbindung an und prüfst das Konto, ohne eine Nachricht zu erstellen oder zu senden. Die Adresse `email` in `config.json` muss der primären Adresse des angemeldeten Gmail-Kontos entsprechen; auch `run` prüft das vor der Erstellung oder dem Versand. Der Test bestätigt die Kontoanmeldung und den Profilabruf, aber keinen tatsächlichen Versand. `doctor --gmail-plugin` prüft dagegen die separate Codex-Plugin-Verbindung.

Für einen echten Versandtest kannst du anschließend eine feste Testnachricht an das eigene angemeldete Gmail-Konto senden:

```powershell
bewerbungs-agent doctor --gmail-api --send-test
```

Die Testmail enthält keine Bewerbung und wird nicht im Bewerbungsverlauf erfasst. Falls das Ergebnis wegen eines Netzwerkfehlers unklar bleibt, prüfe zuerst deinen Gmail-Posteingang und „Gesendet“, bevor du den Test wiederholst.

## Starten

Starte `bewerbungs-agent` ohne weiteren Befehl, um die interaktive Startansicht zu öffnen. Dort kannst du Modus, KI-Anbieter, Gmail-Weg, Suchart, Berufsfelder, Agentenzahl, Mindestgehalt, Remote, Quereinstieg, Ausbildung, Ego Lite, Gmail-Abgleich, Ausgabe und zusätzliche Anhangsordner für den Lauf wählen. **Lauf starten** übernimmt die Auswahl und öffnet die Live-Tabelle; im Modus „Versenden“ werden Bewerbungen tatsächlich verschickt. Mit Tab und Umschalt+Tab wechselst du zwischen Feldern, mit der Leertaste bedienst du Schalter. Die Auswahl wird automatisch in `.launcher-settings.json` neben dem ursprünglichen Profil gespeichert und beim nächsten Öffnen wiederhergestellt, auch wenn du „Beenden“ wählst. Die bestehende `config.json` bleibt davon getrennt. Auch der Versandmodus bleibt gespeichert; ein Lauf beginnt erst mit „Lauf starten“. Ohne interaktives Terminal zeigt der Aufruf ohne Befehl die Hilfe an.

Im Abschnitt **Stellensuche** kannst du Suchorte eingeben: ein Ort pro Zeile, optional mit `|` und Umkreis in Kilometern, zum Beispiel `Bonn | 25`. Leeres Feld oder eine Zeile `*` bedeutet deutschlandweit. Mehrere Orte werden einzeln abgefragt; Remote ergänzt weiterhin eine deutschlandweite Suche und ist kein Ersatz für die lokalen Orte. Im Abschnitt **Stellenfilter** lassen sich Angebotsart, Arbeitszeit, Befristung, Zeitarbeit, Arbeitgeber und Veröffentlichungszeitraum festlegen. Diese Filter gelten für alle ausgewählten Suchorte und die ergänzenden Remote- und Quereinstiegssuchen. Die Mindestbewertung der KI und die Firmenrecherche lassen sich ebenfalls einstellen. Ohne Eingrenzung gelten die jeweiligen API-Standards. Der Mindestlohn für Quereinstieg gilt nur für die entsprechende Quereinstiegssuche und filtert die regulären Ergebnisse nicht.

Im interaktiven Terminal öffnet `run` zwei Live-Tabellen: oben abgeschlossene Stellen, unten laufende Arbeiten, daneben Details zur ausgewählten Stelle. Die Statuszahlen oben filtern per Klick die fertigen Stellen; „Stellen“ zeigt alle. Mit Tab wechselst du die Tabelle, mit den Pfeiltasten die Stelle, mit **P** pausierst du beziehungsweise setzt du fort, und mit **Q** hältst du an oder schließt die fertige Ansicht. Laufende Anfragen werden beim Pausieren oder Anhalten noch abgeschlossen.

Standardmäßig arbeiten vier Agenten gleichzeitig an Stellensuche, Recherche und Bewerbungstexten. Die Suche läuft dabei weiter, während andere Agenten Stellen bearbeiten. Mit `--agents 8` kannst du die Anzahl ändern (1 bis 32 gleichzeitig); das ist kein Limit für die Gesamtzahl der Bewerbungen. Gmail-Abgleich und Versand werden koordiniert, um doppelte Sendungen an dieselbe Adresse zu vermeiden. Mehr Agenten können mehr gleichzeitige API-Aufrufe und Kosten verursachen. Mit `--plain` erhältst du eine einfache Textausgabe; ohne interaktives Terminal wird diese automatisch verwendet.


```powershell
bewerbungs-agent run --preview  # Anzeigen, ohne Gmail zu benutzen
bewerbungs-agent run --preview --agents 8  # Acht Agenten gleichzeitig
bewerbungs-agent run --preview --berufsfeld Informatik  # Statt Titel im Berufsfeld suchen
bewerbungs-agent run --preview --titel-suche  # Bisherige gespeicherte Titel suchen
bewerbungs-agent run --preview --alle-berufe  # Ohne Berufsbegriff suchen und KI bewerten lassen
bewerbungs-agent run --preview --alle-berufe --ausbildung  # Ausschließlich Ausbildungsangebote
bewerbungs-agent run --preview --nur-quereinstieg  # Nur Quereinstieg ab Mindestgehalt
bewerbungs-agent run --preview --ego  # Unterstützte Formulare erkennen, ohne sie zu öffnen
bewerbungs-agent run --ego  # Entwürfe und unterstützte Formulare vorbereiten
bewerbungs-agent run --preview --plain  # Ohne interaktive Oberfläche
bewerbungs-agent run            # Gmail-Entwürfe erstellen
bewerbungs-agent run --send     # Ohne weitere Nachfrage tatsächlich versenden
bewerbungs-agent run --preview --backend codex  # Für diesen Lauf Codex verwenden
bewerbungs-agent run --backend codex           # Entwürfe über das Gmail-Plugin
bewerbungs-agent run --backend codex --send    # Über das Gmail-Plugin versenden
bewerbungs-agent run --backend codex --preview --check-sent  # Vorschau mit Gmail-Abgleich
bewerbungs-agent run --preview --remote-only    # Zusätzlich bundesweite Remote-only-Suche
bewerbungs-agent run --preview --quereinstieg  # Zusätzlich gut bezahlte Quereinsteigerstellen
bewerbungs-agent run --send --remote-only --quereinstieg --min-gehalt 40000
```

Unter `"berufsfelder": ["Informatik"]` lässt sich die Standardsuche auf Berufsfelder einstellen. Sie verwendet `berufsfeld`, nicht `was`, und prüft die Passung der gefundenen Stellen zuerst mit der KI. Mehrere Berufsfelder können als Liste oder mit wiederholtem `--berufsfeld` angegeben werden; ihre Ergebnisse werden dedupliziert. `--titel-suche` nutzt die gespeicherten Titel, `--alle-berufe` sucht ohne Titel- oder Berufsfeldfilter. Berufsfelder können auch passende Stellen auslassen; in einem Vergleich lieferte `Informatik` andere Treffer als die bisherige Titelsuche, darunter auch einige weniger. Die Wahl ist daher eine Abwägung zwischen Breite und Anzahl der zu prüfenden Stellen.

Die dokumentierten Suchparameter umfassen `was` (Berufstitel), `berufsfeld`, `wo` und `umkreis`, `angebotsart` (Arbeit, Selbstständigkeit, Ausbildung oder Praktikum), `arbeitszeit`, `befristung`, `arbeitgeber`, `zeitarbeit`, `behinderung`, `corona`, `veroeffentlichtseit`, `page` und `size`; die README des API-Projekts nennt zusätzlich `pav`. Ohne ausdrückliche Einstellung schränkt der Agent Arbeitszeit, Befristung, Arbeitgeber, Zeitarbeit, Behinderung und Alter der Anzeige nicht ein. `--ausbildung` setzt die Angebotsart. Die API hat keinen dokumentierten Filter für Quereinstieg oder Mindestgehalt; diese Angaben werden nach dem Detailabruf geprüft. Obwohl `arbeitszeit=ho` für Heim-/Telearbeit dokumentiert ist, lieferte dieser Parameter bei einem Live-Test auch deutschlandweit null Treffer; der Agent setzt ihn deshalb nicht automatisch. Remote wird weiter anhand der Anzeige geprüft und kann dabei Stellen übersehen.

`--alle-berufe` entfernt Berufs- und Berufsbereichsbegriffe aus der API-Abfrage und fasst identische Suchregionen zusammen. Die KI prüft jede nicht anderweitig ausgeschlossene Stelle anhand des Profils, bevor sie Adressen oder Firmen recherchiert. Die Einstellung ändert das gespeicherte Profil nicht. `--ausbildung` beschränkt die Suche auf die Angebotsart Ausbildung/Duales Studium. `--nur-quereinstieg` sucht ebenfalls ohne Berufsbegriff und verlangt zusätzlich einen Hinweis auf Quereinstieg und das Mindestgehalt; Anzeigen ohne ausreichend eindeutige Gehaltsangabe fallen dabei heraus. Das bisherige `--quereinstieg` bleibt eine zusätzliche Suche; zusammen mit `--alle-berufe` ist sie bereits in der breiten Suche enthalten und erzeugt keine doppelte Abfrage. Mit `--remote-only` ergänzt der breite Modus eine bundesweite Abfrage ohne Berufsfilter; Remote wird anschließend anhand der Anzeige geprüft. Die Erkennung kann Treffer übersehen.

Ohne Berufsfilter entstehen erheblich mehr Treffer und KI-Aufrufe; `--preview` ist für den ersten Test sinnvoll. Die Jobsuche-API lehnt derzeit Seiten über Seite 100 ab. Enthält eine Abfrage mehr als 100 Seiten, meldet der Agent das als unvollständig; insbesondere bundesweit werden dadurch möglicherweise viele Stellen nicht erreicht. Es gibt weiterhin kein eigenes Bewerbungslimit.

`--ego` aktiviert Ego Lite für das beim Test geprüfte Formular auf `bewerbung.jobs`. Nach der Eignungsprüfung werden Name, Telefonnummer, E-Mail und die konfigurierten Anhänge eingefügt und die beiden Checkboxen markiert. Ohne `--send` bleibt das Formular ausgefüllt in Ego Lite geöffnet; mit `--send` wird einmal auf „Abschicken“ geklickt und eine eindeutige Bestätigung abgewartet. Ohne `--ego` ist dieser Formularweg ausgeschaltet. `--preview --ego` zeigt passende Formulare nur an und überträgt keine Daten an das Formular. Andere Portale werden noch nicht automatisch ausgefüllt; ein erkennbarer externer Link erscheint gegebenenfalls in den Stellendetails. Bei erkannten CAPTCHAs versucht das Programm, eine zugängliche „Ich bin kein Roboter“-Checkbox zu bedienen und prüft auf einen Bestätigungswert. Schlägt das fehl oder ist eine weitere Aufgabe nötig, hält es zur manuellen Bearbeitung an; komplexe Aufgaben löst es nicht selbst. Telefon wird aus dem Profil gelesen oder kann als `phone` in `config.json` hinterlegt werden. Eine vorbereitete Stelle erhält im Verlauf `portal_prepared`; eine bestätigte Sendung `sent`. Bei Fehlern oder unklarer Bestätigung bleibt `pending`, damit nicht erneut abgeschickt wird. Prüfe in diesem Fall Ego Lite und nutze gegebenenfalls `resolve REFERENZ --mark retry`, um sie wieder freizugeben. Vermeide parallele Programmläufe mit demselben Profil.

`--remote-only` ergänzt die lokale Suche um bundesweite Remote-Stellen. Bei der Berufsfeldsuche werden sowohl das Berufsfeld als auch eine breite Suche ohne Berufsfilter abgefragt; bei der Titelsuche kommen bundesweite Titel- und „remote“-Abfragen hinzu. Nur Hinweise auf vollständig ortsunabhängige Arbeit werden für den zusätzlichen Remote-Suchlauf berücksichtigt; „Homeoffice möglich“ allein reicht nicht. `--quereinstieg` ergänzt in den konfigurierten Suchregionen die Suche nach Quereinsteigerstellen: im Berufsfeldmodus ohne Berufsfilter und nachfolgender Prüfung, im Titelmodus mit dem Suchwort „Quereinsteiger“. Als gut bezahlt gelten standardmäßig mindestens 40.000 € brutto pro Jahr; `--min-gehalt` ändert die Schwelle. Bei Stundenlohn ist dies ein Vergleichswert auf Basis von 40 Stunden pro Woche und 52 Wochen, bei Monatslohn auf Basis von zwölf Monaten. Gehaltsspannen werden anhand ihrer Untergrenze geprüft. Anzeigen ohne ausreichend eindeutige Gehaltsangabe werden dabei übersprungen; die Angaben sind nicht unabhängig verifiziert. Die Erkennung anhand des Anzeigentextes kann passende Angebote übersehen oder missverstehen, daher empfiehlt sich zunächst `--preview`. Auch die Zusatzsuchen laufen ohne programminternes Ergebnis- oder Bewerbungslimit. Die Arbeitsagentur oder andere Dienste können eigene technische Grenzen vorgeben. Umfangreiche Läufe können lange dauern und viele API-Aufrufe oder Kosten verursachen; mit `Strg+C` kann der Lauf beendet werden. Alte Einträge `max_applications`, `max_results` und `special_max_results` werden nicht mehr verwendet.

`--dir PFAD` vor dem Befehl wählt ein anderes Konfigurationsverzeichnis. Beim Versand werden die konfigurierten Anhänge mitgeschickt. OpenAI erhält das Profil und den vollständigen Anzeigentext; dabei können API-Kosten entstehen. Es werden keine Bewerbungen durch die Installation oder Einrichtung versendet.

Die lokale `history.sqlite3` verhindert wiederholte Entwürfe oder Sendungen pro Referenznummer. Zusätzlich prüft die Anwendung vor Entwurf oder Versand die gesendeten Gmail-Nachrichten auf eine frühere Bewerbung an dieselbe E-Mail-Adresse. Dabei werden nur passende Suchtreffer gelesen; die Inhalte werden weder an die KI übergeben noch im Bewerbungsverlauf gespeichert. Die Prüfung verwendet typische deutsche und englische Bewerbungsformulierungen und kann ungewöhnlich formulierte Nachrichten übersehen oder falsch einordnen. Bewerbungen an eine andere Adresse desselben Arbeitgebers werden nicht automatisch erkannt. Wenn der Gmail-Abgleich fehlschlägt, wird der Lauf gestoppt. Eine normale `--preview` greift nicht auf Gmail zu; mit `--preview --check-sent` ist der lesende Abgleich auch in der Vorschau aktiv. Beim direkten Gmail-API-Weg erfordert die Suche zusätzlich die Berechtigung `gmail.readonly`; bei einem alten Token wird die Google-Anmeldung erneut geöffnet. Das verbundene Codex-Gmail-Plugin benötigt dafür keine separate OAuth-Datei.

`bewerbungs-agent status` zeigt den Verlauf mit Aktion, Empfänger, Betreff und gegebenenfalls Gmail-ID. Bei einem Netzwerkfehler während der Gmail-Übertragung bleibt der Eintrag auf `pending`: Prüfe zuerst in Gmail, ob die Nachricht gesendet oder ein Entwurf angelegt wurde. Danach kannst du den Eintrag mit `bewerbungs-agent resolve REFERENZ --mark sent` beziehungsweise `--mark draft` als erledigt markieren. Nur wenn weder Versand noch Entwurf stattgefunden hat, gibt `--mark retry` die Stelle für einen neuen Versuch beim nächsten `run` frei. `resolve` selbst sendet nichts und bearbeitet nur `pending`-Einträge. Für alte Einträge kann die Aktion als „unbekannt“ angezeigt werden. Stellen ohne eindeutige Adresse oder unterhalb des Mindestwerts werden übersprungen; sie können bei einem späteren Lauf erneut geprüft werden. Der KI-Text und die Eignungsbewertung können Fehler enthalten; mit `--preview` bzw. den Gmail-Entwürfen lassen sie sich vor dem Versand prüfen. `--send` ist der autonome Modus und trifft diese Prüfung nicht.

Die dokumentierte Jobsuche ist eine von bundesAPI dokumentierte Schnittstelle der Bundesagentur für Arbeit und kann sich ändern oder Anfragen ablehnen. Der erste Abruf setzt eine funktionierende Netzwerkverbindung voraus.

## Interaktiver Codex-Agent und Gmail-Plugin

```powershell
bewerbungs-agent doctor --gmail-plugin
bewerbungs-agent codex "Nutze Codex für meine Stellensuche und prüfe, ob das Gmail-Plugin verfügbar ist"
```

`doctor --gmail-plugin` prüft die Verbindung durch einen lesenden Profilabruf über Codex; es werden keine Profildaten ausgegeben und keine E-Mails erstellt oder gesendet. Der zweite Befehl öffnet optional die interaktive Codex CLI im Profilverzeichnis. Codex erhält den Auftrag, `config.json` zu verwenden, und kann seine dort verfügbaren Tools, Skills und Plugins nach deren eigenen Berechtigungen nutzen. Ob das Gmail-Plugin tatsächlich verfügbar und angemeldet ist, hängt von der Codex-Installation, dem Konto und der gestarteten Oberfläche ab. Eine Verbindung in der Codex-App wird nicht garantiert an jeden CLI-Prozess weitergereicht; bitte mit `doctor` prüfen. Für diesen interaktiven Weg gelten Codex' eigene Freigaben. Der automatische `run --backend codex` verwendet das Gmail-Plugin direkt über den lokalen Codex-App-Server und erfasst seine Entwürfe und Sendungen in `history.sqlite3`. Aktionen, die du im interaktiven Codex-Agenten separat ausführst, werden dort nicht automatisch erfasst; prüfe deshalb auf doppelte Bewerbungen, bevor du beide Wege kombinierst.

## Tests

```powershell
python -m unittest discover -s tests -v
```
