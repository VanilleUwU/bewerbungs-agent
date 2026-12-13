"""Concurrent discovery and preparation; Gmail and history operations are serialized."""
import concurrent.futures
import json
import threading
from urllib.parse import quote

from . import cli


def process_parallel(directory, mode, config, profile, client, db, remote_only, quereinstieg,
                     min_gehalt, provider, stack, check_sent_preview, agents, event=None,
                     stop_event=None, pause_event=None):
    stop = stop_event or threading.Event()
    paused = pause_event or threading.Event()
    gate = threading.RLock()
    output_lock = threading.Lock()
    browser_lock = threading.Lock()
    ref_guard = threading.Lock()
    ref_locks = {}
    company_locks = {}
    company_cache = {}
    finalized = set()
    sent_cache = {}
    service = None
    errors = []
    fatal = []
    check_sent = mode != 'preview' or check_sent_preview

    def emit(item):
        if event:
            event(item)
        else:
            with output_lock:
                if item.get('type') == 'info':
                    print(item.get('message',''), flush=True)
                elif item.get('type') == 'job':
                    line=f"{item.get('ref','?')}: {item.get('stage','')}"
                    if item.get('message'): line += f" – {item['message']}"
                    print(line, flush=True)
                    if item.get('body'):
                        print(f"Betreff: {item.get('subject','')}\n{item['body']}\n", flush=True)

    def status(ref, stage, **kwargs):
        emit({'type':'job','ref':ref,'stage':stage,**kwargs})

    def wait_ready():
        while paused.is_set() and not stop.wait(0.15):
            pass
        return not stop.is_set()

    def service_locked():
        nonlocal service
        if service is None:
            if provider == 'codex':
                from .codex_gmail import CodexGmail
                service = stack.enter_context(CodexGmail(directory))
                service.account(config.get('email'))
            else:
                service = cli.gmail_service(directory, config)
                if config.get('email'): cli.gmail_account(service, config['email'])
        return service

    def sent_locked(address):
        from .sent_history import plugin_previous_application, api_previous_application
        key=address.casefold()
        if key not in sent_cache:
            try:
                svc=service_locked()
                sent_cache[key]=(plugin_previous_application(svc,address) if provider == 'codex'
                                 else api_previous_application(svc,address))
            except Exception as exc:
                raise RuntimeError(f'Gmail-Versandhistorie konnte nicht geprüft werden: {exc}') from exc
        return sent_cache[key]

    def fail_global(ref, exc):
        with gate:
            if not fatal: fatal.append(exc)
            stop.set()
        status(ref,'Fehler',message=str(exc))

    def enrich(job, ref):
        if not config.get('company_research', False):
            return job, []
        from .company_research import research
        from .contact_research import company_name
        company=company_name(job)
        if not company:
            return job, []
        key=(company.casefold(),json.dumps(job.get('stellenlokationen',[]),sort_keys=True,ensure_ascii=True))
        with ref_guard:
            company_lock=company_locks.setdefault(key,threading.Lock())
        status(ref,'Firmenrecherche',message=company)
        with company_lock:
            if key not in company_cache:
                try:
                    company_cache[key]=research(job,config['backend'],client,config,directory)
                except Exception as exc:
                    company_cache[key]=[]
                    status(ref,'Firmenrecherche',message=f'Nicht verfügbar: {exc}')
            facts=company_cache[key]
        enriched=dict(job)
        if facts:
            enriched['firmenrecherche']=facts
        info='\n\n'.join(f"{fact['excerpt']}\nQuelle: {fact['url']}" for fact in facts)
        status(ref,'Firmenrecherche',message=f'{len(facts)} belegte Textstellen' if facts else 'Keine eindeutig belegten Informationen gefunden',company_info=info)
        return enriched,facts

    def work(kind, listing):
        ref = listing.get('refnr') or listing.get('referenznummer')
        if not ref or not wait_ready(): return
        with ref_guard:
            lock=ref_locks.setdefault(ref,threading.Lock())
        with lock:
            if not wait_ready(): return
            with gate:
                if ref in finalized or db.execute('SELECT 1 FROM applications WHERE ref=?',(ref,)).fetchone():
                    return
            title=listing.get('stellenangebotsTitel') or listing.get('titel') or listing.get('beruf') or ''
            company=listing.get('firma') or listing.get('arbeitgeber') or ''
            status(ref,'Stelle prüfen',title=str(title),company=str(company))
            try:
                job=cli.detail(ref)
            except Exception as exc:
                with gate: errors.append(ref)
                status(ref,'Fehler',message=f'Detailabruf: {exc}')
                return
            if kind in ('remote','remote_quereinstieg') and not cli.nationwide_remote(job):
                status(ref,'Übersprungen',message='Nicht eindeutig vollständig remote')
                return
            if kind in ('quereinstieg','remote_quereinstieg') and not cli.career_change(job,min_gehalt):
                status(ref,'Übersprungen',message='Quereinstieg oder Gehalt nicht passend')
                return
            if not wait_ready(): return
            initial_draft = None
            if config.get('alle_berufe') or config.get('field_search'):
                status(ref,'KI prüft Passung')
                try:
                    initial_draft=cli.generate(client,config,profile,job,directory)
                except Exception as exc:
                    with gate: errors.append(ref); finalized.add(ref)
                    status(ref,'Fehler',message=f'KI: {exc}')
                    return
                if initial_draft['score'] < float(config.get('min_score',4)):
                    with gate: finalized.add(ref)
                    status(ref,'Übersprungen',message=f"{initial_draft['score']}/10: {initial_draft['reason']}",score=initial_draft['score'])
                    return
            if not wait_ready(): return
            from .ego_portal import supported_url, prepare
            portal_url = supported_url(job) if config.get('ego_portals') else None
            if portal_url:
                job,company_facts=enrich(job,ref)
                if not wait_ready(): return
                status(ref,'KI erstellt Text',message='Bewerbungsportal prüfen')
                try:
                    draft = initial_draft if initial_draft and not company_facts else cli.generate(client,config,profile,job,directory)
                except Exception as exc:
                    with gate: errors.append(ref); finalized.add(ref)
                    status(ref,'Fehler',message=f'KI: {exc}')
                    return
                with gate: finalized.add(ref)
                score = draft['score']
                if score < float(config.get('min_score',4)):
                    status(ref,'Übersprungen',message=f"{score}/10: {draft['reason']}",score=score,source=portal_url)
                    return
                if mode == 'preview':
                    status(ref,'Vorschau',message=f'{score}/10 · Ego-Formular',score=score,source=portal_url,
                           subject=draft['subject'],body=draft['body'])
                    return
                if not wait_ready(): return
                try:
                    with browser_lock:
                        if not wait_ready(): return
                        with gate:
                            db.execute('INSERT INTO applications(ref,status,recipient,subject,body,action,source,company_sources) VALUES(?,?,?,?,?,?,?,?)',
                                (ref,'pending',None,draft['subject'],draft['body'],'portal',portal_url,json.dumps(company_facts,ensure_ascii=False)))
                            db.commit()
                        status(ref,'Formular vorbereiten',message=portal_url,source=portal_url)
                        result=prepare(job,config,profile,send=(mode == 'send'))
                        state='sent' if mode == 'send' else 'portal_prepared'
                        with gate:
                            db.execute("UPDATE applications SET status=?,updated=CURRENT_TIMESTAMP WHERE ref=?",(state,ref))
                            db.commit()
                    status(ref,'Gesendet' if mode == 'send' else 'Formular bereit',message='Portal bestätigt' if mode == 'send' else 'In Ego Lite geöffnet; nicht abgesendet',source=portal_url,
                           score=score,subject=draft['subject'],body=draft['body'])
                except Exception as exc:
                    with gate: errors.append(ref)
                    status(ref,'Fehler',message=f'Formular: {exc} · Browser und Verlauf prüfen',source=portal_url)
                return
            address=cli.contact_address(job)
            source='https://www.arbeitsagentur.de/jobsuche/jobdetail/'+quote(ref,safe='')
            if not address:
                status(ref,'Adresse suchen')
                try:
                    from .contact_research import research
                    found=research(job,config['backend'],client,config,directory)
                    if found: address,source=found
                except Exception as exc:
                    status(ref,'Adresse suchen',message=f'Recherche: {exc}')
                if not address:
                    with gate: finalized.add(ref)
                    external=job.get('externeURL','')
                    status(ref,'Übersprungen',message='Keine überprüfbare E-Mail-Adresse' + (' · Externe Seite vorhanden' if external else ''),source=external)
                    return
            if not wait_ready(): return
            if check_sent:
                status(ref,'Gmail prüfen',message=address)
                try:
                    with gate:
                        if stop.is_set(): return
                        already=sent_locked(address)
                    if already:
                        with gate: finalized.add(ref)
                        status(ref,'Bereits beworben',message=address)
                        return
                except Exception as exc:
                    fail_global(ref,exc); return
            if not wait_ready(): return
            job,company_facts=enrich(job,ref)
            if not wait_ready(): return
            status(ref,'KI erstellt Text',message=address)
            try:
                draft=initial_draft if initial_draft and not company_facts else cli.generate(client,config,profile,job,directory)
                score=draft['score']
            except Exception as exc:
                with gate: errors.append(ref); finalized.add(ref)
                status(ref,'Fehler',message=f'KI: {exc}')
                return
            with gate: finalized.add(ref)
            if score < float(config.get('min_score',4)):
                status(ref,'Übersprungen',message=f"{score}/10: {draft['reason']}",score=score,source=source)
                return
            if not wait_ready(): return
            if mode == 'preview':
                status(ref,'Vorschau',message=f"{score}/10 · {address}",score=score,
                       subject=draft['subject'],body=draft['body'],source=source,address=address)
                return
            try:
                payload=cli.message(address,draft['subject'],draft['body'],config.get('attachments',[]),directory)
                if not wait_ready(): return
                with gate:
                    if stop.is_set(): return
                    # Another agent may have sent to this address while AI ran.
                    if sent_cache.get(address.casefold()):
                        status(ref,'Bereits beworben',message=address)
                        return
                    if db.execute('SELECT 1 FROM applications WHERE ref=?',(ref,)).fetchone(): return
                    db.execute('INSERT INTO applications(ref,status,recipient,subject,body,action,source,company_sources) VALUES(?,?,?,?,?,?,?,?)',
                               (ref,'pending',address,draft['subject'],draft['body'],mode,source,json.dumps(company_facts,ensure_ascii=False)))
                    db.commit()
                    status(ref,'Versand' if mode=='send' else 'Entwurf erstellen',message=address)
                    try:
                        if provider == 'codex':
                            result=service.deliver(mode,address,draft['subject'],draft['body'],config.get('attachments',[]))
                        elif mode == 'send':
                            result=service.users().messages().send(userId='me',body=payload).execute()
                        else:
                            result=service.users().drafts().create(userId='me',body={'message':payload}).execute()
                        if not isinstance(result,dict) or not result.get('id'):
                            raise ValueError('Gmail hat keine Nachrichten- oder Entwurfs-ID zurückgegeben.')
                    except Exception as exc:
                        raise RuntimeError(f'{ref}: Gmail-Ergebnis unklar; Status bleibt pending. Bitte Gmail prüfen. Ursache: {exc}') from exc
                    state='sent' if mode=='send' else 'draft'
                    db.execute('UPDATE applications SET status=?,gmail_id=?,updated=CURRENT_TIMESTAMP WHERE ref=?',
                               (state,str(result['id']),ref)); db.commit()
                    if mode=='send': sent_cache[address.casefold()]=True
                status(ref,'Gesendet' if mode=='send' else 'Entwurf erstellt',message=address,
                       score=score,subject=draft['subject'],body=draft['body'],source=source,address=address)
            except Exception as exc:
                fail_global(ref,exc)

    if not check_sent:
        emit({'type':'info','message':'Vorschau ohne Gmail-Abgleich; mit --check-sent aktivierbar.'})
    plan=cli.build_search_plan(config,remote_only,quereinstieg)
    if (config.get('alle_berufe') or config.get('field_search')) and remote_only:
        emit({'type':'info','message':'Bundesweite Suche ohne Berufsfilter: API begrenzt eine Abfrage auf 100 Seiten; nicht alle Stellen erreichbar.'})
    source=iter(cli.search_candidates(plan,config,notify=emit))
    futures={}
    pending_refs=set()
    deferred={}
    exhausted=False
    with concurrent.futures.ThreadPoolExecutor(max_workers=agents,thread_name_prefix='bewerbung') as pool:
        def submit(kind, listing, ref):
            pending_refs.add(ref)
            status(ref,'Gefunden',title=str(listing.get('stellenangebotsTitel') or listing.get('titel') or ''),
                   company=str(listing.get('firma') or listing.get('arbeitgeber') or ''))
            futures[pool.submit(work,kind,listing)] = ref
        try:
            while (not exhausted or futures) and not stop.is_set():
                if not wait_ready(): break
                while len(futures)<agents*2 and not exhausted and not stop.is_set() and not paused.is_set():
                    try: kind,listing=next(source)
                    except StopIteration: exhausted=True; break
                    except Exception as exc: fail_global('Suche',exc); exhausted=True; break
                    ref=listing.get('refnr') or listing.get('referenznummer')
                    if not ref: continue
                    with gate:
                        if ref in finalized or db.execute('SELECT 1 FROM applications WHERE ref=?',(ref,)).fetchone():
                            continue
                    if ref in pending_refs:
                        deferred.setdefault(ref,{})[kind]=listing
                        continue
                    submit(kind,listing,ref)
                if futures:
                    done,_=concurrent.futures.wait(futures,timeout=0.2,return_when=concurrent.futures.FIRST_COMPLETED)
                    for future in done:
                        ref=futures.pop(future)
                        pending_refs.discard(ref)
                        try: future.result()
                        except Exception as exc: fail_global('Agent',exc)
                        alternatives=deferred.pop(ref,{})
                        if alternatives and not stop.is_set():
                            with gate:
                                already_done=ref in finalized or bool(db.execute('SELECT 1 FROM applications WHERE ref=?',(ref,)).fetchone())
                            if not already_done:
                                next_kind,next_listing=alternatives.popitem()
                                if alternatives: deferred[ref]=alternatives
                                submit(next_kind,next_listing,ref)
                elif exhausted: break
        except KeyboardInterrupt:
            stop.set()
            emit({'type':'info','message':'Anhalten angefordert; laufende Aufgaben werden beendet.'})
        finally:
            if stop.is_set():
                for future in futures: future.cancel()
    if fatal: raise ValueError(str(fatal[0]))
    if errors: raise ValueError(f'{len(errors)} Stellen konnten nicht verarbeitet werden.')
    emit({'type':'info','message':'Angehalten.' if stop.is_set() else 'Suche abgeschlossen.'})
