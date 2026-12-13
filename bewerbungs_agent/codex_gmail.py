"""Deterministic Gmail plugin calls through the local Codex app-server."""
import base64
import json
import mimetypes
import queue
import subprocess
import threading
from pathlib import Path
from .codex_runtime import find_codex


class CodexGmail:
    def __init__(self, directory, timeout=90):
        self.directory = Path(directory).resolve()
        self.timeout = timeout
        self.process = None
        self.messages = queue.Queue()
        self.request_id = 0
        self.thread_id = None
        self.reader = None

    def __enter__(self):
        try:
            self.process = subprocess.Popen([find_codex(), 'app-server'], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', bufsize=1)
        except FileNotFoundError as exc:
            raise ValueError('Codex CLI nicht gefunden. Bitte Codex installieren und anmelden.') from exc
        def read_output():
            try:
                for line in self.process.stdout:
                    try:
                        self.messages.put(json.loads(line))
                    except json.JSONDecodeError:
                        continue
            finally:
                self.messages.put(None)
        self.reader = threading.Thread(target=read_output, daemon=True)
        self.reader.start()
        try:
            self._request('initialize', {'clientInfo': {'name':'bewerbungs-agent', 'version':'0.1.0'},
                                        'capabilities': {'experimentalApi': True}})
            self._write({'method':'initialized'})
            result = self._request('thread/start', {'cwd':str(self.directory), 'ephemeral':True,
                                                     'sandbox':'read-only'})
            self.thread_id = result['thread']['id']
            return self
        except Exception:
            self.close()
            raise

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def close(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
            if self.reader:
                self.reader.join(timeout=5)
            if self.process.stdin: self.process.stdin.close()
            if self.process.stdout: self.process.stdout.close()
            self.process = None

    def _write(self, data):
        try:
            self.process.stdin.write(json.dumps(data, ensure_ascii=False) + '\n')
            self.process.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise ValueError('Verbindung zum Codex-Server abgebrochen.') from exc

    def _request(self, method, params):
        self.request_id += 1
        current = self.request_id
        self._write({'id':current, 'method':method, 'params':params})
        # Requests are sequential; notifications do not reset the deadline.
        import time
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                item = self.messages.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty as exc:
                raise TimeoutError(f'Codex-Server antwortet nicht auf {method}.') from exc
            if item is None:
                raise ValueError('Codex-Server wurde unerwartet beendet.')
            if isinstance(item, dict) and 'method' in item and 'id' in item:
                self._write({'id':item['id'], 'error':{'code':-32601, 'message':'Interaktive Serveranfragen werden nicht unterstützt.'}})
                continue
            if not isinstance(item, dict) or item.get('id') != current:
                continue
            if 'error' in item:
                raise ValueError(f'Codex-Server: {item["error"].get("message", "Anfrage fehlgeschlagen")}')
            result = item.get('result')
            if not isinstance(result, dict):
                raise ValueError('Ungültige Antwort vom Codex-Server.')
            return result

    def call(self, tool, arguments):
        response = self._request('mcpServer/tool/call', {'threadId':self.thread_id,
            'server':'codex_apps', 'tool':tool, 'arguments':arguments})
        if response.get('isError'):
            content = response.get('content') or []
            detail = next((x.get('text') for x in content if isinstance(x,dict) and x.get('text')), 'Plugin-Aufruf fehlgeschlagen')
            raise ValueError(f'Gmail-Plugin: {detail}')
        result = response.get('structuredContent')
        if not isinstance(result, dict):
            raise ValueError('Gmail-Plugin lieferte keine strukturierte Antwort.')
        return result

    def account(self, expected_email=None):
        profile = self.call('gmail.get_profile', {})
        address = profile.get('email')
        if not isinstance(address, str) or not address.strip():
            raise ValueError('Das Gmail-Plugin hat keine Kontoadresse zurückgegeben.')
        if expected_email and address.strip().casefold() != expected_email.strip().casefold():
            raise ValueError(f'Gmail-Plugin verwendet {address}, in config.json steht aber {expected_email}.')
        return address

    def deliver(self, mode, to, subject, body, attachments):
        if mode not in ('send', 'draft'):
            raise ValueError('Gmail-Modus muss send oder draft sein.')
        parts = [{'mime_type':'text/plain', 'charset':'utf-8', 'body':{'content':body}}]
        for name in attachments:
            path = self.directory / name
            if not path.is_file():
                raise ValueError(f'Anhang fehlt: {path}')
            mime = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
            parts.append({'mime_type':mime, 'filename':path.name, 'content_disposition':'attachment',
                          'body':{'base64_url_content':base64.urlsafe_b64encode(path.read_bytes()).decode('ascii')}})
        payload = parts[0] if len(parts) == 1 else {'mime_type':'multipart/mixed', 'parts':parts}
        tool = 'gmail.send_email' if mode == 'send' else 'gmail.create_draft'
        arguments = {'to':to, 'subject':subject, 'payload':payload}
        return self.call(tool, arguments)
