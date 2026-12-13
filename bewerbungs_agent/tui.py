"""Interactive terminal dashboard for the concurrent application pipeline."""
import threading
from collections import Counter, OrderedDict
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.coordinate import Coordinate
from textual.widgets import Button, DataTable, Footer, Header, Static


class OrderedText(Text):
    """Display text with an invisible sort key for the table."""
    def __init__(self, value, order):
        super().__init__(value)
        self.order=order


class ApplicationDashboard(App):
    TITLE = 'Bewerbungs-Agent'
    SUB_TITLE = 'Stellensuche · Recherche · Bewerbung'
    CSS = '''
    Screen { background: #0c1421; color: #dce8f8; }
    Header { background: #14283b; color: #d9efff; }
    #summary { height: 3; background: #122335; }
    #run-state { width: auto; height: 3; padding: 1; color: #b7d8f6; }
    #summary Button { min-width: 0; width: auto; height: 3; padding: 0 1; border: none; background: #122335; color: #b7d8f6; }
    #summary Button:hover, #summary Button:focus { background: #244960; }
    #summary Button.selected { background: #315e7a; color: white; text-style: bold; }
    #main { height: 1fr; }
    #tables { width: 65%; height: 1fr; }
    #completed, #active { width: 100%; height: 1fr; border: round #315e7a; background: #0e1c2a; }
    #side { width: 35%; height: 1fr; border: round #315e7a; background: #101f2d; padding: 1 2; }
    #details { width: 100%; color: #dce8f8; }
    #notice { height: 3; padding: 1 2; background: #14283b; color: #97c5dd; }
    Footer { background: #14283b; }
    '''
    BINDINGS = [Binding('p','pause_resume','Pause / Weiter'),
                Binding('q','stop_or_quit','Anhalten / Schließen'),
                Binding('ctrl+c','stop_or_quit','Anhalten',show=False)]

    def __init__(self, runner, agents, mode):
        super().__init__()
        self.runner=runner
        self.agents=agents
        self.mode=mode
        self.stop_event=threading.Event()
        self.pause_event=threading.Event()
        self.rows={}
        self.row_tables={}
        self.counts=Counter()
        self.filter_name="all"
        self.finished=False
        self.exit_code=0
        self.failure=None
        self._pending=OrderedDict()
        self._pending_lock=threading.Lock()
        self._worker_done=False
        self._sequence=0
        self._emit_sequence=0
        self._emit_stages={}
        self._dirty_tables=set()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with HorizontalScroll(id='summary'):
            yield Static('',id='run-state')
            for name in ('all','preview','draft','portal','sent','skipped','error'):
                yield Button('',id='filter-'+name,classes='selected' if name=='all' else '')
        with Horizontal(id='main'):
            with Vertical(id='tables'):
                yield DataTable(id='completed',cursor_type='row',zebra_stripes=True)
                yield DataTable(id='active',cursor_type='row',zebra_stripes=True)
            with VerticalScroll(id='side'):
                yield Static('Wähle eine Stelle in der Tabelle aus, um Details zu sehen.',id='details')
        yield Static('Starte Suche …',id='notice')
        yield Footer()

    def on_mount(self):
        for table_id, title in [('completed','Fertig'),('active','In Bearbeitung')]:
            table=self.query_one('#'+table_id,DataTable)
            table.border_title=title
            for name,key,width in [('Unternehmen','company',24),('Stelle','title',34),('Status','stage',22),('Information','message',42)]:
                table.add_column(name,key=key,width=width)
        self._refresh_summary()
        self.set_interval(0.05,self._drain_pending)
        self.run_worker(self._execute,thread=True,exclusive=True,exit_on_error=False)

    def _execute(self):
        try:
            self.runner(self._emit,self.stop_event,self.pause_event)
        except Exception as exc:
            self.exit_code=1
            self.failure=str(exc)
            self._emit({'type':'info','message':f'Fehler: {exc}'})
        finally:
            self.call_from_thread(self._mark_worker_done)

    def _emit(self, item):
        key=('job',str(item.get('ref','?'))) if item.get('type')=='job' else ('info',)
        with self._pending_lock:
            if key[0]=='job' and item.get('stage'):
                previous_stage=self._emit_stages.get(key[1])
                stage=item['stage']
                if previous_stage is None or (previous_stage in self.COMPLETED) != (stage in self.COMPLETED):
                    self._emit_sequence+=1
                    item={**item,'_order':self._emit_sequence}
                self._emit_stages[key[1]]=stage
            previous=self._pending.get(key,{})
            # Keep useful details when intermediate status events omit them.
            previous.update({k:v for k,v in item.items() if v is not None and v != ''})
            self._pending[key]=previous

    def _mark_worker_done(self):
        self._worker_done=True
        self._drain_pending()

    def _drain_pending(self):
        batch=[]
        with self._pending_lock:
            while self._pending and len(batch)<75:
                batch.append(self._pending.popitem(last=False)[1])
            empty=not self._pending
        for item in batch:
            self._apply_event(item, refresh_summary=False)
        if batch:
            self._sort_dirty_tables()
            self._refresh_summary()
        if self._worker_done and empty and not self.finished:
            self._finished()

    def _finished(self):
        self.finished=True
        if self.exit_code:
            self.query_one('#notice',Static).update(Text(f'Fehler: {self.failure} · Q zum Schließen'))
        elif self.stop_event.is_set():
            self.query_one('#notice',Static).update('Lauf angehalten · Q zum Schließen')
        else:
            self.query_one('#notice',Static).update('Suche abgeschlossen · Tab: Tabelle wechseln · Q: Schließen')
        self._refresh_summary()

    def _apply_event(self, item, refresh_summary=True):
        if item.get('type')=='info':
            self.query_one('#notice',Static).update(Text(str(item.get('message',''))))
            return
        if item.get('type')!='job': return
        ref=str(item.get('ref','?'))
        row=self.rows.get(ref)
        if row is None:
            row={}; self.rows[ref]=row
        old=row.get('stage')
        for key,value in item.items():
            if value is not None and value != '': row[key]=value
        stage=row.get('stage','')
        if '_order' not in item and (old is None or (old in self.COMPLETED) != (stage in self.COMPLETED)):
            self._sequence+=1
            row['_order']=self._sequence
        if old != stage:
            if old: self.counts[old]-=1
            self.counts[stage]+=1
        table=self._sync_row(ref)
        if refresh_summary:
            self._sort_dirty_tables()
            self._refresh_summary()
        if table is not None and table.has_focus and table.cursor_row is not None:
            try:
                selected=table.coordinate_to_cell_key(Coordinate(table.cursor_row,0)).row_key.value
                if selected == ref: self._show_details(ref)
            except Exception:
                pass

    FILTER_STAGES = {
        'preview': {'Vorschau'}, 'draft': {'Entwurf erstellt'},
        'portal': {'Formular bereit'}, 'sent': {'Gesendet'}, 'skipped': {'Übersprungen', 'Bereits beworben'},
        'error': {'Fehler'},
    }
    COMPLETED = set().union(*FILTER_STAGES.values())

    def _cells(self,row):
        return (OrderedText(str(row.get('company','')),row.get('_order',0)),
                *(Text(str(row.get(key,''))) for key in ('title','stage','message')))

    def _sort_dirty_tables(self):
        for table_id in self._dirty_tables:
            table=self.query_one('#'+table_id,DataTable)
            selected=None
            if table.has_focus and table.row_count:
                try: selected=table.coordinate_to_cell_key(Coordinate(table.cursor_row,0)).row_key
                except Exception: pass
            table.sort('company',key=lambda value:value.order,reverse=True)
            if selected is not None:
                try: table.move_cursor(row=table.get_row_index(selected),animate=False,scroll=True)
                except Exception: pass
        self._dirty_tables.clear()

    def _sync_row(self, ref):
        row=self.rows[ref]
        stage=row.get('stage','')
        if stage not in self.COMPLETED:
            target='active'
        elif self.filter_name == 'all' or stage in self.FILTER_STAGES[self.filter_name]:
            target='completed'
        else:
            target=None
        previous=self.row_tables.get(ref)
        if previous != target:
            if previous:
                self.query_one('#'+previous,DataTable).remove_row(ref)
            if target:
                table=self.query_one('#'+target,DataTable)
                table.add_row(*self._cells(row),key=ref)
                self.row_tables[ref]=target
                self._dirty_tables.add(target)
                return table
            else:
                self.row_tables.pop(ref,None)
        if not target:
            return None
        table=self.query_one('#'+target,DataTable)
        for key in ('company','title','stage','message'):
            value=OrderedText(str(row.get(key,'')),row.get('_order',0)) if key=='company' else Text(str(row.get(key,'')))
            table.update_cell(ref,key,value)
        return table

    def on_button_pressed(self, event: Button.Pressed):
        button_id=event.button.id or ''
        if not button_id.startswith('filter-'):
            return
        self.filter_name=button_id[len('filter-'):]
        # Removing each row separately shifts every later index (quadratic).
        # Rebuild the completed table in one pass instead.
        table=self.query_one('#completed',DataTable)
        table.clear()
        self.row_tables={ref:table_id for ref,table_id in self.row_tables.items() if table_id != 'completed'}
        for ref,row in sorted(self.rows.items(),key=lambda item:item[1].get('_order',0),reverse=True):
            stage=row.get('stage','')
            if stage in self.COMPLETED and (self.filter_name=='all' or stage in self.FILTER_STAGES[self.filter_name]):
                table.add_row(*self._cells(row),key=ref)
                self.row_tables[ref]='completed'
        self._refresh_summary()
        self.query_one('#completed',DataTable).border_title=(
            'Fertig · '+{'all':'Alle','preview':'Vorschau','draft':'Entwürfe','portal':'Formulare',
                        'sent':'Gesendet','skipped':'Übersprungen','error':'Fehler'}[self.filter_name])

    def _refresh_summary(self):
        states=self.counts
        mode={'preview':'VORSCHAU','draft':'ENTWÜRFE','send':'VERSAND'}.get(self.mode,self.mode)
        state='PAUSIERT' if self.pause_event.is_set() else 'FERTIG' if self.finished else 'LÄUFT'
        self.query_one('#run-state',Static).update(Text(f'{mode} · {state} · {self.agents} AGENTEN'))
        values={
            'all': f'Stellen {len(self.rows)}', 'preview': f'Vorschau {states["Vorschau"]}',
            'draft': f'Entwürfe {states["Entwurf erstellt"]}', 'portal': f'Formulare {states["Formular bereit"]}', 'sent': f'Gesendet {states["Gesendet"]}',
            'skipped': f'Übersprungen {states["Übersprungen"]+states["Bereits beworben"]}',
            'error': f'Fehler {states["Fehler"]}',
        }
        for name,label in values.items():
            button=self.query_one('#filter-'+name,Button)
            button.label=label
            button.set_class(name==self.filter_name,'selected')

    def _show_details(self,ref):
        row=self.rows.get(ref,{})
        lines=[str(row.get('title') or 'Stelle'),str(row.get('company') or ''),'',
               'Status: '+str(row.get('stage') or ''),str(row.get('message') or '')]
        for key,label in [('score','Bewertung'),('address','Empfänger'),('source','Quelle'),('subject','Betreff')]:
            if row.get(key) is not None and row.get(key) != '':
                lines += ['',f'{label}: {row[key]}']
        if row.get('company_info'): lines += ['','Firmenrecherche:',str(row['company_info'])]
        if row.get('body'): lines += ['','Bewerbungstext:',str(row['body'])]
        self.query_one('#details',Static).update(Text('\n'.join(lines)))

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        if event.row_key is not None:
            self._show_details(str(event.row_key.value))

    def action_pause_resume(self):
        if self.finished or self.stop_event.is_set(): return
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.query_one('#notice',Static).update('Suche fortgesetzt.')
        else:
            self.pause_event.set()
            self.query_one('#notice',Static).update('Pausiert: laufende Schritte können noch abgeschlossen werden.')
        self._refresh_summary()

    def action_stop_or_quit(self):
        if self.finished:
            self.exit(self.exit_code)
        else:
            self.stop_event.set()
            self.pause_event.clear()
            self.query_one('#notice',Static).update('Halte an … laufende Anfragen werden abgeschlossen.')


def run_dashboard(runner, agents, mode):
    result=ApplicationDashboard(runner,agents,mode).run()
    return int(result or 0)
