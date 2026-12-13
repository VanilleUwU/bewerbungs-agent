"""Interactive configuration screen shown when no command is supplied."""
import json
import os
import tempfile
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Grid, Horizontal, VerticalScroll
from textual.widgets import Button, Footer, Header, Input, Label, Select, Static, Switch, TextArea


def parse_locations(value):
    """One location per line as 'Ort | Umkreis'; blank means nationwide."""
    locations=[]
    for line in value.splitlines():
        line=line.strip()
        if not line: continue
        if line == '*':
            if {} not in locations: locations.append({})
            continue
        parts=line.rsplit('|',1)
        city=parts[0].strip()
        if not city: raise ValueError('Bitte für jeden Umkreis einen Ort angeben.')
        location={'wo':city}
        if len(parts)>1:
            try: distance=int(parts[1].strip())
            except ValueError: raise ValueError(f'Ungültiger Umkreis für {city}; bitte Ort | Kilometer verwenden.') from None
            if not 0 <= distance <= 200: raise ValueError('Der Umkreis muss zwischen 0 und 200 km liegen.')
            location['umkreis']=distance
        if location not in locations: locations.append(location)
    return locations or [{}]


class RunLauncher(App):
    TITLE = 'Bewerbungs-Agent'
    SUB_TITLE = 'Lauf einrichten'
    CSS = '''
    Screen { background: #0c1421; color: #dce8f8; }
    Header, Footer { background: #14283b; }
    #body { padding: 1 3; }
    #intro { height: auto; margin-bottom: 1; color: #9abbd1; }
    .section { height: auto; border: round #315e7a; background: #101f2d; padding: 0 2 1 2; margin-bottom: 1; }
    .section-title { color: #8ed8eb; text-style: bold; height: 2; padding-top: 1; }
    .grid { grid-size: 2; grid-gutter: 1 3; height: auto; }
    .field { height: auto; }
    .field Label { height: 1; color: #bbd0e1; }
    Input, Select { width: 100%; }
    .toggle-grid { grid-size: 2; grid-gutter: 0 2; height: auto; }
    .toggle { height: 3; align-vertical: middle; }
    .toggle Label { width: 1fr; }
    TextArea { height: 5; }
    #buttons { height: 3; padding-left: 3; }
    #start { margin-right: 2; }
    #message { height: 1; color: #ffbf9c; padding-left: 3; }
    '''
    BINDINGS = [('ctrl+q','quit','Beenden')]

    def __init__(self, directory):
        super().__init__()
        self.directory=Path(directory)
        self.settings_path=self.directory/'.launcher-settings.json'
        self._settings_ready=False
        self._save_timer=None
        try:
            data=json.loads((self.directory/'config.json').read_text(encoding='utf-8-sig'))
            self.config=data if isinstance(data,dict) else {}
        except (OSError,ValueError):
            self.config={}
        try:
            data=json.loads(self.settings_path.read_text(encoding='utf-8-sig'))
            self.settings=data if isinstance(data,dict) else {}
        except (OSError,ValueError):
            self.settings={}

    def saved(self, key, default):
        value=self.settings.get(key,default)
        return value if type(value) is type(default) else default

    def choice(self, key, default, values):
        value=self.saved(key,default)
        return value if value in values else default

    def on_mount(self):
        self._settings_ready=True

    def default_locations(self):
        locations=[]
        for search in self.config.get('searches',[]):
            if not isinstance(search,dict): continue
            city=search.get('wo','')
            if not isinstance(city,str) or not city.strip():
                if '*' not in locations: locations.append('*')
                continue
            value=city.strip()
            if isinstance(search.get('umkreis'),int): value+=f" | {search['umkreis']}"
            if value not in locations: locations.append(value)
        return '\n'.join(locations)

    def config_filter(self, key, values, default='all'):
        searches=self.config.get('searches',[])
        search=searches[0] if isinstance(searches,list) and searches and isinstance(searches[0],dict) else {}
        value=str(search.get(key,default)).lower()
        return value if value in values else default

    def config_text(self,key):
        searches=self.config.get('searches',[])
        search=searches[0] if isinstance(searches,list) and searches and isinstance(searches[0],dict) else {}
        value=search.get(key,'')
        return str(value) if value is not None else ''

    def _schedule_save(self):
        if not self._settings_ready: return
        if self._save_timer is not None: self._save_timer.stop()
        self._save_timer=self.set_timer(0.35,self._save_settings)

    def on_input_changed(self, event: Input.Changed):
        self._schedule_save()

    def on_select_changed(self, event: Select.Changed):
        self._schedule_save()

    def on_switch_changed(self, event: Switch.Changed):
        self._schedule_save()

    def on_text_area_changed(self, event: TextArea.Changed):
        self._schedule_save()

    def _save_settings(self):
        if not self._settings_ready: return
        data={}
        for key in ('mode','backend','mail','search-mode','offer-type','work-time','contract','agency'):
            data[key]=self.query_one('#'+key,Select).value
        for key in ('agents','directory','fields','salary','score','employer','published-days'):
            data[key]=self.query_one('#'+key,Input).value
        for key in ('remote','career-extra','company-research','ego','check-sent','plain'):
            data[key]=self.query_one('#'+key,Switch).value
        data['attachment-dirs']=self.query_one('#attachment-dirs',TextArea).text
        data['locations']=self.query_one('#locations',TextArea).text
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=self.directory,
                                             prefix='.launcher-settings-',suffix='.tmp',delete=False) as handle:
                tmp=Path(handle.name)
                json.dump(data,handle,ensure_ascii=False,indent=2)
                handle.write('\n')
            os.replace(tmp,self.settings_path)
        except OSError as exc:
            if tmp is not None:
                try: tmp.unlink(missing_ok=True)
                except OSError: pass
            self.query_one('#message',Static).update(Text(f'Einstellungen konnten nicht gespeichert werden: {exc}'))
            return False
        return True

    def action_quit(self):
        self._save_settings()
        self.exit(None)

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with VerticalScroll(id='body'):
            yield Static('Lege fest, wie gesucht und beworben wird. Deine Auswahl wird gespeichert.',id='intro')
            with VerticalScroll(classes='section'):
                yield Static('01  ·  LAUF & VERBINDUNGEN',classes='section-title')
                with Grid(classes='grid'):
                    with VerticalScroll(classes='field'):
                        yield Label('Modus')
                        yield Select([('Vorschau – nichts erstellen oder senden','preview'),('Entwürfe erstellen','draft'),('Versenden – Bewerbungen abschicken','send')],value=self.choice('mode','preview',('preview','draft','send')),allow_blank=False,id='mode')
                    with VerticalScroll(classes='field'):
                        yield Label('KI-Anbieter')
                        yield Select([('Aus Konfiguration','auto'),('Codex','codex'),('OpenAI API','openai')],value=self.choice('backend','auto',('auto','codex','openai')),allow_blank=False,id='backend')
                    with VerticalScroll(classes='field'):
                        yield Label('Gmail-Verbindung')
                        yield Select([('Automatisch','auto'),('Codex Gmail-Plugin','codex'),('Gmail API','gmail-api')],value=self.choice('mail','auto',('auto','codex','gmail-api')),allow_blank=False,id='mail')
                    with VerticalScroll(classes='field'):
                        yield Label('Gleichzeitige Agenten (1–32)')
                        yield Input(self.saved('agents','4'),type='integer',id='agents')
                yield Label('Profilverzeichnis')
                yield Input(self.saved('directory',str(self.directory)),id='directory')
            with VerticalScroll(classes='section'):
                yield Static('02  ·  STELLENSUCHE',classes='section-title')
                with Grid(classes='grid'):
                    with VerticalScroll(classes='field'):
                        yield Label('Suchart')
                        yield Select([('Berufsfelder','fields'),('Gespeicherte Titel','titles'),('Alle Berufe','all'),('Nur Quereinstieg ab Mindestgehalt','career')],
                            value=self.choice('search-mode','fields' if self.config.get('berufsfelder') else 'titles',('fields','titles','all','career')),allow_blank=False,id='search-mode')
                    with VerticalScroll(classes='field'):
                        yield Label('Berufsfelder (durch Komma getrennt)')
                        fields=self.config.get('berufsfelder',[])
                        default=', '.join(x for x in fields if isinstance(x,str)) if isinstance(fields,list) else ''
                        yield Input(self.saved('fields',default),placeholder='z. B. Informatik',id='fields')
                    with VerticalScroll(classes='field'):
                        yield Label('Mindestgehalt Quereinstieg · € brutto/Jahr')
                        yield Input(self.saved('salary','40000'),type='integer',id='salary')
                    with VerticalScroll(classes='field'):
                        yield Label('Mindestbewertung der KI (0–10)')
                        yield Input(self.saved('score',str(self.config.get('min_score',4))),id='score')
                yield Label('Suchorte – ein Ort pro Zeile, optional mit | Umkreis in km')
                yield TextArea(self.saved('locations',self.default_locations()),id='locations')
                yield Static('Beispiel: Altenkirchen(Westerwald) | 25  ·  * oder leer: deutschlandweit')
                with Grid(classes='toggle-grid'):
                    with Horizontal(classes='toggle'):
                        yield Label('Remote-Stellen bundesweit ergänzen')
                        yield Switch(self.saved('remote',False),id='remote')
                    with Horizontal(classes='toggle'):
                        yield Label('Quereinstieg zusätzlich suchen')
                        yield Switch(self.saved('career-extra',False),id='career-extra')
            with VerticalScroll(classes='section'):
                yield Static('03  ·  STELLENFILTER',classes='section-title')
                with Grid(classes='grid'):
                    with VerticalScroll(classes='field'):
                        yield Label('Angebotsart')
                        offer_default='4' if self.settings.get('training') is True else self.config_filter('angebotsart',('all','1','2','4','34'))
                        yield Select([('Alle Angebotsarten','all'),('Arbeit','1'),('Ausbildung / Duales Studium','4'),('Praktikum / Trainee','34'),('Selbstständigkeit','2')],value=self.choice('offer-type',offer_default,('all','1','2','4','34')),allow_blank=False,id='offer-type')
                    with VerticalScroll(classes='field'):
                        yield Label('Arbeitszeit')
                        yield Select([('Alle Arbeitszeiten','all'),('Vollzeit','vz'),('Teilzeit','tz'),('Vollzeit oder Teilzeit','vz;tz'),('Schicht / Nacht / Wochenende','snw'),('Minijob','mj'),('Heim- / Telearbeit (API-Filter)','ho')],value=self.choice('work-time',self.config_filter('arbeitszeit',('all','vz','tz','vz;tz','snw','mj','ho')),('all','vz','tz','vz;tz','snw','mj','ho')),allow_blank=False,id='work-time')
                    with VerticalScroll(classes='field'):
                        yield Label('Befristung')
                        yield Select([('Alle Verträge','all'),('Unbefristet','2'),('Befristet','1')],value=self.choice('contract',self.config_filter('befristung',('all','1','2')),('all','1','2')),allow_blank=False,id='contract')
                    with VerticalScroll(classes='field'):
                        yield Label('Zeitarbeit')
                        yield Select([('API-Standard','all'),('Nur Zeitarbeit','true'),('Keine Zeitarbeit','false')],value=self.choice('agency',self.config_filter('zeitarbeit',('all','true','false')),('all','true','false')),allow_blank=False,id='agency')
                    with VerticalScroll(classes='field'):
                        yield Label('Arbeitgeber (optional)')
                        yield Input(self.saved('employer',self.config_text('arbeitgeber')),placeholder='Alle Arbeitgeber',id='employer')
                    with VerticalScroll(classes='field'):
                        yield Label('Veröffentlicht innerhalb von Tagen (0–100)')
                        yield Input(self.saved('published-days',self.config_text('veroeffentlichtseit')),type='integer',placeholder='Ohne Zeitfilter',id='published-days')
                yield Static('Heim-/Telearbeit als API-Filter kann Treffer auslassen. Remote oben prüft Anzeigen zusätzlich.')
            with VerticalScroll(classes='section'):
                yield Static('04  ·  BEWERBUNG & AUSGABE',classes='section-title')
                with Grid(classes='toggle-grid'):
                    with Horizontal(classes='toggle'):
                        yield Label('Ego Lite für unterstützte Formulare')
                        yield Switch(self.saved('ego',False),id='ego')
                    with Horizontal(classes='toggle'):
                        yield Label('Gesendete Mails auch in Vorschau prüfen')
                        yield Switch(self.saved('check-sent',False),id='check-sent')
                    with Horizontal(classes='toggle'):
                        yield Label('Einfache Ausgabe statt Live-Tabelle')
                        yield Switch(self.saved('plain',False),id='plain')
                    with Horizontal(classes='toggle'):
                        yield Label('Firmenrecherche vor Bewerbungstext')
                        yield Switch(self.saved('company-research',bool(self.config.get('company_research',False))),id='company-research')
                yield Label('Zusätzliche Anhangsordner – einer pro Zeile')
                yield TextArea(self.saved('attachment-dirs',''),id='attachment-dirs')
                yield Static('Gespeicherte Anhangsordner bleiben aktiv. Bei Versand werden E-Mails und unterstützte Formulare abgeschickt.')
        yield Static('',id='message')
        with Horizontal(id='buttons'):
            yield Button('▶  Lauf starten',variant='primary',id='start')
            yield Button('Beenden',id='quit')
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == 'quit':
            self.action_quit()
            return
        if event.button.id != 'start': return
        get=lambda name:self.query_one('#'+name,Input).value.strip()
        active=lambda name:self.query_one('#'+name,Switch).value
        select=lambda name:self.query_one('#'+name,Select).value
        try:
            directory=Path(get('directory')).expanduser().resolve()
            if not (directory/'config.json').is_file():
                raise ValueError('Im Profilverzeichnis fehlt config.json. Bitte zuerst init ausführen.')
            agents=int(get('agents'))
            if not 1 <= agents <= 32: raise ValueError('Die Agentenzahl muss zwischen 1 und 32 liegen.')
            salary=int(get('salary'))
            if salary <= 0: raise ValueError('Das Mindestgehalt muss größer als 0 sein.')
            try: score=float(get('score').replace(',','.'))
            except ValueError: raise ValueError('Bitte eine Mindestbewertung zwischen 0 und 10 eingeben.') from None
            if not 0 <= score <= 10: raise ValueError('Die Mindestbewertung muss zwischen 0 und 10 liegen.')
            locations=parse_locations(self.query_one('#locations',TextArea).text)
            filters={}
            for widget,key in [('offer-type','angebotsart'),('work-time','arbeitszeit'),('contract','befristung'),('agency','zeitarbeit')]:
                value=select(widget)
                if value != 'all':
                    filters[key]=int(value) if key in ('angebotsart','befristung') else (value=='true' if key=='zeitarbeit' else value)
            if get('employer'): filters['arbeitgeber']=get('employer')
            if get('published-days'):
                days=int(get('published-days'))
                if not 0 <= days <= 100: raise ValueError('Der Veröffentlichungszeitraum muss zwischen 0 und 100 Tagen liegen.')
                filters['veroeffentlichtseit']=days
            search=select('search-mode')
            fields=[x.strip() for x in get('fields').split(',') if x.strip()]
            if search == 'fields' and not fields:
                raise ValueError('Bitte mindestens ein Berufsfeld eintragen.')
            attachments=[x.strip().strip('"') for x in self.query_one('#attachment-dirs',TextArea).text.splitlines() if x.strip()]
            backend=select('backend'); mail=select('mail')
            if self._save_settings() is False: return
            self.exit({'directory':directory,'mode':select('mode'),'backend_override':None if backend=='auto' else backend,
                'mail_via':None if mail=='auto' else mail,'agents':agents,'min_gehalt':salary,
                'remote_only':active('remote'),'quereinstieg':active('career-extra'),
                'ausbildung':False,'ego':active('ego'),'check_sent_preview':active('check-sent'),
                'plain':active('plain'),'attachment_dirs':attachments or None,
                'alle_berufe':search=='all','titel_suche':search=='titles',
                'nur_quereinstieg':search=='career','berufsfelder':fields if search=='fields' else None,
                'search_locations':locations,'search_filters':filters,'min_score':score,
                'company_research':active('company-research')})
        except (ValueError,OSError) as exc:
            self.query_one('#message',Static).update(Text(str(exc) or 'Bitte gültige Zahlen eingeben.'))
            self.query_one('#message',Static).scroll_visible()


def run_launcher(directory):
    return RunLauncher(directory).run()
