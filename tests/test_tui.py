import asyncio
import unittest
from textual.widgets import DataTable, Static
from bewerbungs_agent.tui import ApplicationDashboard

class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def test_newest_rows_first_and_filter_preserves_order(self):
        def runner(emit, stop, pause):
            emit({'type':'job','ref':'old','title':'Alte Stelle','stage':'Gefunden'})
            emit({'type':'job','ref':'new','title':'Neue Stelle','stage':'Gefunden'})
            emit({'type':'job','ref':'new','stage':'Gesendet'})
            emit({'type':'job','ref':'old','stage':'Gesendet'})
            emit({'type':'job','ref':'active-old','title':'Aktiv alt','stage':'Gefunden'})
            emit({'type':'job','ref':'active-new','title':'Aktiv neu','stage':'Gefunden'})
        app=ApplicationDashboard(runner,2,'preview')
        async with app.run_test(size=(150,35)) as pilot:
            for _ in range(50):
                if app.finished: break
                await pilot.pause(0.02)
            done=app.query_one('#completed',DataTable)
            active=app.query_one('#active',DataTable)
            self.assertEqual(str(done.get_row_at(0)[1]),'Alte Stelle')
            self.assertEqual(str(done.get_row_at(1)[1]),'Neue Stelle')
            self.assertEqual(str(active.get_row_at(0)[1]),'Aktiv neu')
            await pilot.pause()
            await pilot.click('#filter-sent')
            self.assertEqual(str(done.get_row_at(0)[1]),'Alte Stelle')
            await pilot.click('#filter-all')
            self.assertEqual(str(done.get_row_at(0)[1]),'Alte Stelle')
            await pilot.press('q')

    async def test_table_and_details(self):
        def runner(emit, stop, pause):
            emit({'type':'job','ref':'123','company':'Beispiel GmbH','title':'IT Support','stage':'Vorschau','body':'Guten Tag, Bewerbungstext','address':'jobs@example.de'})
        app=ApplicationDashboard(runner,4,'preview')
        async with app.run_test(size=(130,35)) as pilot:
            for _ in range(50):
                if app.finished: break
                await pilot.pause(0.02)
            self.assertTrue(app.finished)
            self.assertEqual(app.query_one('#completed',DataTable).row_count,1)
            self.assertNotIn('ref', [column.value for column in app.query_one('#completed',DataTable).columns])
            app.query_one('#completed',DataTable).focus()
            await pilot.pause()
            self.assertIn('Bewerbungstext',str(app.query_one('#details',Static).render()))
            await pilot.press('q')

    async def test_active_moves_to_completed(self):
        import threading
        started, finish = threading.Event(), threading.Event()
        def runner(emit, stop, pause):
            emit({'type':'job','ref':'123','stage':'KI erstellt Text','title':'Support'})
            started.set()
            finish.wait(3)
            emit({'type':'job','ref':'123','stage':'Vorschau','body':'Text'})
        app=ApplicationDashboard(runner,2,'preview')
        async with app.run_test(size=(130,35)) as pilot:
            for _ in range(50):
                if started.is_set() and app.query_one('#active',DataTable).row_count: break
                await pilot.pause(0.02)
            self.assertEqual(app.query_one('#active',DataTable).row_count,1)
            self.assertEqual(app.query_one('#completed',DataTable).row_count,0)
            finish.set()
            for _ in range(50):
                if app.finished: break
                await pilot.pause(0.02)
            active=app.query_one('#active',DataTable)
            self.assertEqual(active.row_count,0)
            active.post_message(DataTable.RowHighlighted(active,-1,None))
            await pilot.pause()
            self.assertEqual(app.query_one('#completed',DataTable).row_count,1)
            await pilot.press('q')

    async def test_many_rows_and_filters_preserve_data(self):
        def runner(emit, stop, pause):
            for i in range(1000):
                emit({'type':'job','ref':str(i),'company':'Firma','stage':'Stelle prüfen','title':f'Stelle {i}'})
                emit({'type':'job','ref':str(i),'stage':'Gesendet' if i%2 else 'Übersprungen'})
        app=ApplicationDashboard(runner,4,'preview')
        async with app.run_test(size=(150,35)) as pilot:
            for _ in range(250):
                if app.finished: break
                await pilot.pause(0.05)
            self.assertTrue(app.finished)
            self.assertEqual(len(app.rows),1000)
            self.assertEqual(app.query_one('#completed',DataTable).row_count,1000)
            self.assertEqual(app.rows['17']['title'],'Stelle 17')
            await pilot.click('#filter-sent')
            self.assertEqual(app.query_one('#completed',DataTable).row_count,500)
            await pilot.click('#filter-all')
            self.assertEqual(app.query_one('#completed',DataTable).row_count,1000)
            await pilot.press('q')

    async def test_click_status_filters_and_restore(self):
        def runner(emit, stop, pause):
            emit({'type':'job','ref':'a','stage':'Vorschau','title':'Vorschau'})
            emit({'type':'job','ref':'b','stage':'Gesendet','title':'Gesendet'})
            emit({'type':'job','ref':'c','stage':'Übersprungen','title':'Übersprungen'})
            emit({'type':'job','ref':'d','stage':'Bereits beworben','title':'Schon beworben'})
            emit({'type':'job','ref':'e','stage':'KI erstellt Text','title':'Aktiv'})
        app=ApplicationDashboard(runner,2,'preview')
        async with app.run_test(size=(180,40)) as pilot:
            for _ in range(50):
                if app.finished: break
                await pilot.pause(0.02)
            completed=app.query_one('#completed',DataTable)
            active=app.query_one('#active',DataTable)
            self.assertEqual(completed.row_count,4)
            await pilot.pause()
            await pilot.click('#filter-sent')
            self.assertEqual(completed.row_count,1)
            self.assertEqual(str(completed.get_row('b')[2]),'Gesendet')
            self.assertEqual(active.row_count,1)
            await pilot.click('#filter-skipped')
            self.assertEqual(completed.row_count,2)
            await pilot.click('#filter-all')
            self.assertEqual(completed.row_count,4)
            await pilot.press('q')

    async def test_pause_resume_and_stop(self):
        def runner(emit, stop, pause):
            stop.wait(3)
        app=ApplicationDashboard(runner,2,'preview')
        async with app.run_test(size=(130,35)) as pilot:
            await pilot.press('p')
            self.assertTrue(app.pause_event.is_set())
            await pilot.press('p')
            self.assertFalse(app.pause_event.is_set())
            await pilot.press('q')
            for _ in range(50):
                if app.finished: break
                await pilot.pause(0.02)
            self.assertTrue(app.stop_event.is_set())
            self.assertTrue(app.finished)
            await pilot.press('q')

    async def test_error_remains_visible(self):
        def runner(emit, stop, pause):
            raise ValueError('Verbindung fehlgeschlagen')
        app=ApplicationDashboard(runner,2,'preview')
        async with app.run_test(size=(130,35)) as pilot:
            for _ in range(50):
                if app.finished: break
                await pilot.pause(0.02)
            self.assertIn('Verbindung fehlgeschlagen',str(app.query_one('#notice',Static).render()))
            await pilot.press('q')
