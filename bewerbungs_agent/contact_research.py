"""Find employer application addresses from job-linked pages and web search."""
import html
import ipaddress
import json
import re
import socket
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import requests
from .codex_runtime import find_codex

EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}(?![\w-])")
SCHEMA = {'type':'object', 'properties':{'candidates':{'type':'array','items':{
    'type':'object', 'properties':{'email':{'type':'string'}, 'source_url':{'type':'string'}},
    'required':['email','source_url'], 'additionalProperties':False}}},
    'required':['candidates'], 'additionalProperties':False}


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links=[]
        self.current=None
    def handle_starttag(self, tag, attrs):
        if tag.lower() == 'a':
            value=dict(attrs).get('href')
            if value: self.current=[value, '']
    def handle_data(self, data):
        if self.current is not None: self.current[1] += data
    def handle_endtag(self, tag):
        if tag.lower() == 'a' and self.current is not None:
            self.links.append(tuple(self.current)); self.current=None


def public_url(url):
    parsed=urlsplit(url)
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
        return False
    try:
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
        if port not in (80,443): return False
        addresses=socket.getaddrinfo(parsed.hostname,port,type=socket.SOCK_STREAM)
        return bool(addresses) and all(ipaddress.ip_address(row[4][0]).is_global for row in addresses)
    except (OSError,ValueError):
        return False


def fetch_page(url):
    """Fetch only public HTTP(S), checking each redirect and limiting content."""
    for _ in range(4):
        if not public_url(url): raise ValueError('Keine öffentliche Webseitenadresse')
        with requests.get(url, headers={'User-Agent':'BewerbungsAgent/0.1'}, timeout=12,
                          allow_redirects=False, stream=True) as response:
            if response.status_code in (301,302,303,307,308):
                location=response.headers.get('Location')
                if not location: raise ValueError('Weiterleitung ohne Ziel')
                url=urljoin(url,location)
                continue
            response.raise_for_status()
            kind=response.headers.get('Content-Type','').lower()
            if kind and not any(x in kind for x in ('text/html','text/plain','application/xhtml')):
                raise ValueError('Kein HTML- oder Textdokument')
            chunks=[]; total=0
            for chunk in response.iter_content(chunk_size=65536):
                total+=len(chunk)
                if total>1_000_000: raise ValueError('Webseite zu groß')
                chunks.append(chunk)
            return url, b''.join(chunks).decode(response.encoding or 'utf-8',errors='replace')
    raise ValueError('Zu viele Weiterleitungen')


def company_name(job):
    value=job.get('firma') or job.get('arbeitgeber') or ''
    return value.strip() if isinstance(value,str) else ''


def company_present(company, page):
    # Ignore common legal forms; require distinctive employer words on source.
    words=re.findall(r'[\wäöüß]+',company.casefold())
    words=[x for x in words if x not in {'gmbh','ag','kg','mbh','co','und','company','gruppe','unternehmensgruppe','the','der','die','das','e','v'} and len(x)>=3]
    content=html.unescape(page).casefold()
    return bool(words) and all(re.search(r'(?<!\w)'+re.escape(word)+r'(?!\w)',content) for word in words)


def same_domain(email,url):
    host=(urlsplit(url).hostname or '').lower().rstrip('.')
    domain=email.rsplit('@',1)[-1].lower().rstrip('.')
    return host==domain or host.endswith('.'+domain) or domain.endswith('.'+host)


def visible_text(page):
    # Keep a readable context for explicit statements about the email address.
    page=re.sub(r'<(?:script|style)\b[^>]*>.*?</(?:script|style)>',' ',page,flags=re.I|re.S)
    # Mail addresses are often present only in a mailto link, whose visible
    # label may be "Bewerben"; preserve the target before removing HTML tags.
    page=re.sub(r'<a\b[^>]*href\s*=\s*["\']mailto:([^?"\']+)[^"\']*["\'][^>]*>',
                lambda m: ' '+unquote(html.unescape(m.group(1)))+' ', page, flags=re.I)
    return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',page)))


def source_emails(page):
    decoded=html.unescape(page)
    found={m.group().lower() for m in EMAIL.finditer(decoded)}
    for match in re.finditer(r'mailto:([^?"\'\s<>]+)',decoded,re.I):
        candidate=unquote(match.group(1)).strip().lower()
        if EMAIL.fullmatch(candidate):
            found.add(candidate)
    return found


def email_context(email,page):
    text=visible_text(page)
    return [text[max(0,m.start()-200):min(len(text),m.end()+200)]
            for m in re.finditer(re.escape(email),text,re.I)]


def denies_applications(context):
    negative=r'(?:nicht|kein(?:e|en|er|es)?|unerwünscht|ausgeschlossen)'
    application=r'(?:bewerbung|bewerbungsunterlagen|unterlagen|bewerben)'
    return bool(re.search(rf'{negative}.{{0,100}}{application}|{application}.{{0,100}}{negative}',context,re.I))


def related_email_domain(company,email):
    # Different career and email domains occur; require a recognisable part of
    # the employer's name in the email domain before accepting that case.
    domain=email.rsplit('@',1)[-1].split('.')[0].casefold()
    words=[w for w in re.findall(r'[a-z0-9]+',company.casefold())
           if len(w)>=3 and w not in {'gmbh','company','gruppe','unternehmensgruppe','the','und','die','der','das'}]
    compact=''.join(words)
    return any((len(w)>=4 and w in domain) or (len(w)==3 and domain==w) for w in words) or bool(len(compact)>=5 and compact in domain)


def confirmed(company, email, url, page):
    # An address must be present in the retrieved page and not be explicitly
    # excluded for applications. Different domains require stronger context.
    if not EMAIL.fullmatch(email) or not company_present(company,page):
        return False
    found=source_emails(page)
    if email.lower() not in found:
        return False
    contexts=email_context(email,page)
    if any(denies_applications(context) for context in contexts):
        return False
    explicit_application=any(
        re.search(r'bewerb(?:ung|ungen|en|t|e|ungsunterlagen)|unterlagen',context,re.I)
        and not re.search(r'\b(?:rückfragen|fragen|auskünfte)\b',context,re.I)
        for context in contexts)
    if same_domain(email,url):
        # A news or job-board page can mention the employer alongside the
        # publisher's general contact. Avoid treating that as the recipient.
        return related_email_domain(company,email) or bool(explicit_application and application_mailbox(email))
    return bool(related_email_domain(company,email) and explicit_application)


def pick_email(company,url,page):
    found=source_emails(page)
    found={e for e in found if confirmed(company,e,url,page) and not re.search(r'(?:noreply|no-reply|datenschutz|privacy|webmaster)',e.split('@')[0],re.I)}
    if len(found)==1: return next(iter(found))
    preferred={e for e in found if application_mailbox(e)}
    return next(iter(preferred)) if len(preferred)==1 else None


def application_mailbox(email):
    return bool(re.search(r'(?:bewerb|karriere|career|jobs?|recruit|personal|humanresources|^hr(?:[._+-]|$))',email.split('@')[0],re.I))


def is_job_board(job, url):
    partner_url=str(job.get('allianzpartnerUrl') or '').strip().lower()
    partner_host=urlsplit(partner_url if '://' in partner_url else 'https://'+partner_url).hostname or ''
    partner=partner_host.removeprefix('www.')
    host=(urlsplit(url).hostname or '').lower().removeprefix('www.')
    return bool(partner and (host==partner or host.endswith('.'+partner)))


def linked_pages(job, company):
    start=job.get('externeURL') or job.get('arbeitgeberdarstellungUrl')
    if not isinstance(start,str) or not start.startswith(('http://','https://')):
        return None
    # Job-board contacts can belong to the intermediary, not the employer.
    if is_job_board(job,start):
        return None
    try:
        source,page=fetch_page(start)
        address=pick_email(company,source,page)
        if address and application_mailbox(address): return address,source
        general=(address,source) if address else None
        parser=Links(); parser.feed(page)
        host=(urlsplit(source).hostname or '').lower().removeprefix('www.')
        candidates=[]
        for href,label in parser.links:
            link=urljoin(source,href)
            target=(urlsplit(link).hostname or '').lower().removeprefix('www.')
            if target == host and re.search(r'kontakt|impressum|karriere|career|jobs|bewerb',href+' '+label,re.I):
                if link not in candidates: candidates.append(link)
        for link in candidates[:4]:
            try:
                dest,content=fetch_page(link)
                address=pick_email(company,dest,content)
                if address and application_mailbox(address): return address,dest
                if address and general is None: general=(address,dest)
            except (requests.RequestException,ValueError,OSError):
                continue
        return general
    except (requests.RequestException,ValueError,OSError):
        return None
    return None


def web_research(job, backend, client, config, directory):
    company=company_name(job)
    if not company: return None
    prompt=('Finde eine öffentlich genannte E-Mail-Adresse für Bewerbungen oder den Arbeitgeberkontakt '
            'dieses konkreten Unternehmens. Suche im Web, bevorzuge die offizielle Unternehmenswebsite. '
            'Verwende keine Adresse, die ausdrücklich nicht für Bewerbungen vorgesehen ist. '
            'Erfinde keine Adressen. Gib bis zu fünf verschiedene Kandidaten mit jeweils einer konkreten '
            'Quellseite an; bei keinem Treffer gib eine leere Liste zurück. '
            'Die Quelle muss die exakte Adresse enthalten. Antworte als JSON mit candidates, '
            'einer Liste von Objekten mit email und source_url.\n'
            +json.dumps({'arbeitgeber':company,'titel':job.get('stellenangebotsTitel',''),
                         'ort':job.get('stellenlokationen',[])},ensure_ascii=False))
    if backend=='codex':
        with tempfile.TemporaryDirectory(prefix='bewerbung-contacts-') as name:
            schema=Path(name)/'schema.json'; output=Path(name)/'answer.json'
            schema.write_text(json.dumps(SCHEMA),encoding='utf-8')
            cmd=[find_codex(),'exec','-c','web_search="live"','--skip-git-repo-check','--ephemeral',
                 '--sandbox','read-only','--cd',str(directory),'--output-schema',str(schema),'--output-last-message',str(output),'-']
            if config.get('codex_model'):
                cmd[2:2]=['--model',config['codex_model']]
            try:
                process=subprocess.run(cmd,input=prompt,encoding='utf-8',text=True,capture_output=True,timeout=120,check=False)
            except (OSError,subprocess.TimeoutExpired) as exc:
                raise ValueError('Codex-Websuche nicht verfügbar') from exc
            if process.returncode or not output.is_file():
                raise ValueError('Codex-Websuche fehlgeschlagen')
            result=json.loads(output.read_text(encoding='utf-8'))
    else:
        response=client.responses.create(model=config['model'], tools=[{'type':'web_search'}], input=prompt,
            text={'format':{'type':'json_schema','name':'contact','schema':SCHEMA,'strict':True}})
        result=json.loads(response.output_text)
    candidates=result.get('candidates',[]) if isinstance(result,dict) else []
    if not isinstance(candidates,list): return None
    for candidate in candidates[:5]:
        if not isinstance(candidate,dict): continue
        email=candidate.get('email',''); source=candidate.get('source_url','')
        if not isinstance(email,str) or not isinstance(source,str) or not email or not source:
            continue
        try:
            final,page=fetch_page(source)
            if not is_job_board(job,final) and confirmed(company,email.strip(),final,page):
                return email.strip().lower(),final
        except (requests.RequestException,ValueError,OSError):
            continue
    return None


def research(job, backend, client, config, directory):
    company=company_name(job)
    if not company: return None
    found=linked_pages(job,company)
    if found: return found
    return web_research(job,backend,client,config,directory)
