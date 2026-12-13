"""Read-only duplicate check for previously sent application emails."""
import base64
import html
import re
from email.utils import getaddresses


def search_query(address):
    # Addresses come from the validated job-contact extractor; keep the query
    # limited to sent mail and common German/English application terminology.
    if not isinstance(address, str) or not address or any(c.isspace() or c in '"{}()' for c in address):
        raise ValueError('Ungültige Empfängeradresse für Gmail-Suche.')
    return (f'in:sent {{to:{address} cc:{address} bcc:{address}}} '
            '{bewerbung bewerbungsunterlagen initiativbewerbung bewerbe bewerber anschreiben lebenslauf application applying}')


def exact_recipient(address, fields):
    values=[]
    for field in fields:
        if isinstance(field,str):
            values.append(field)
        elif isinstance(field,list):
            values.extend(x for x in field if isinstance(x,str))
    return address.casefold() in {mail.casefold() for _,mail in getaddresses(values) if mail}


def message_text(message):
    payload=message.get('payload') if isinstance(message,dict) else None
    if not isinstance(payload,dict):
        raise ValueError('Gmail-Nachrichteninhalt ist nicht verfügbar.')
    headers=payload.get('headers') or []
    if not isinstance(headers,list):
        raise ValueError('Gmail-Nachrichtenkopf ist ungültig.')
    subjects=[h.get('value','') for h in headers if isinstance(h,dict) and str(h.get('name','')).casefold()=='subject']
    subject=' '.join(s for s in subjects if isinstance(s,str))
    parts=[]
    def collect(part):
        if not isinstance(part,dict): return
        mime=str(part.get('mime_type') or part.get('mimeType') or '').lower()
        body=part.get('body') or {}
        if isinstance(body,dict) and (not mime or mime.startswith('text/')) and not part.get('filename'):
            content=body.get('content')
            if not isinstance(content,str):
                encoded=body.get('base64_url_content') or body.get('data')
                if isinstance(encoded,str):
                    try:
                        content=base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4)).decode('utf-8',errors='replace')
                    except (ValueError,TypeError):
                        content=None
            if isinstance(content,str) and content.strip():
                if mime == 'text/html':
                    content=html.unescape(re.sub(r'<[^>]+>',' ',content))
                parts.append(content)
        children=part.get('parts') or []
        if isinstance(children,list):
            for child in children: collect(child)
    collect(payload)
    if not subject and not parts:
        raise ValueError('Gmail-Nachricht lässt sich für den Bewerbungsabgleich nicht lesen.')
    return subject, '\n'.join(parts)


def is_application(message):
    subject, body=message_text(message)
    # Ignore quoted conversations and explicit denials (such as our test mail).
    body=re.split(r'(?im)^\s*(?:am .{0,160}schrieb|on .{0,160}wrote:|-----original message-----)',body,maxsplit=1)[0]
    body='\n'.join(line for line in body.splitlines() if not line.lstrip().startswith('>'))
    denial=r'\b(?:keine?|nicht\s+(?:eine?\s+)?)\s+(?:echte?\s+)?bewerbung\w*\b'
    subject=re.sub(denial,' ',subject,flags=re.I)
    body=re.sub(denial,' ',body,flags=re.I)
    is_question = bool(re.match(r'^\s*(?:rückfrage|nachfrage|frage)\b',subject,re.I))
    if not is_question and re.search(r'\b(?:initiativbewerbung|bewerbung|bewerbungsunterlagen|application)\b',subject,re.I):
        return True
    patterns=(r'\b(?:ich|hiermit)\s+bewerbe\s+(?:ich\s+)?mich\b',
              r'\b(?:meine|meiner|unsere)\s+(?:initiativ)?bewerbung\b',
              r'\b(?:bewerbung|bewerbungsunterlagen)\s+(?:als|für|auf|um|anbei|im\s+anhang)\b',
              r'\b(?:anbei|im\s+anhang|übersende|sende|schicke)\b.{0,100}\b(?:bewerbung\w*|lebenslauf|anschreiben)\b',
              r'\b(?:apply|applying|application)\s+for\b')
    return any(re.search(p,body,re.I|re.S) for p in patterns)


def plugin_previous_application(service, address):
    query=search_query(address)
    token=None
    seen=set()
    while True:
        args={'query':query,'max_results':100}
        if token: args['next_page_token']=token
        data=service.call('gmail.search_emails',args)
        messages=data.get('emails')
        if not isinstance(messages,list):
            raise ValueError('Gmail-Plugin lieferte kein gültiges Suchergebnis.')
        for item in messages:
            if not isinstance(item,dict):
                raise ValueError('Gmail-Plugin lieferte eine ungültige Nachricht.')
            fields=[item.get('to'),item.get('cc'),item.get('bcc')]
            if not any(fields):
                raise ValueError('Gmail-Plugin lieferte keinen Empfänger für eine gefundene Nachricht.')
            if exact_recipient(address,fields):
                if not isinstance(item.get('id'),str):
                    raise ValueError('Gmail-Plugin lieferte keine Nachrichten-ID.')
                message=service.call('gmail.read_email',{'message_id':item['id'],'format':'full'})
                if is_application(message): return True
        token=data.get('next_page_token')
        if not token:
            return False
        if not isinstance(token,str) or token in seen:
            raise ValueError('Gmail-Plugin lieferte eine ungültige Seitennummer.')
        seen.add(token)


def api_previous_application(service, address):
    query=search_query(address)
    token=None
    seen=set()
    while True:
        args={'userId':'me','q':query,'maxResults':100}
        if token: args['pageToken']=token
        data=service.users().messages().list(**args).execute()
        if not isinstance(data,dict) or not isinstance(data.get('messages',[]),list):
            raise ValueError('Gmail-API lieferte kein gültiges Suchergebnis.')
        for item in data.get('messages',[]):
            if not isinstance(item,dict) or not isinstance(item.get('id'),str):
                raise ValueError('Gmail-API lieferte eine ungültige Nachrichten-ID.')
            message=service.users().messages().get(userId='me',id=item['id'],format='full').execute()
            headers=message.get('payload',{}).get('headers',[]) if isinstance(message,dict) else None
            if not isinstance(headers,list):
                raise ValueError('Gmail-API lieferte ungültige Nachrichtenkopfzeilen.')
            fields=[h.get('value','') for h in headers if isinstance(h,dict) and h.get('name','').lower() in ('to','cc','bcc')]
            if not fields:
                raise ValueError('Gmail-API lieferte keinen Empfänger für eine gefundene Nachricht.')
            if exact_recipient(address,fields) and is_application(message):
                return True
        token=data.get('nextPageToken')
        if not token:
            return False
        if not isinstance(token,str) or token in seen:
            raise ValueError('Gmail-API lieferte eine ungültige Seitennummer.')
        seen.add(token)
