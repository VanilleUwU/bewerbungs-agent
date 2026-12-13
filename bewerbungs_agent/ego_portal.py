"""Prepare and optionally submit supported application forms in Ego Lite."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlsplit


def supported_url(job):
    value = job.get('externeURL', '')
    if not isinstance(value, str):
        return None
    try:
        u = urlsplit(value)
        if (u.scheme == 'https' and u.hostname == 'bewerbung.jobs' and not u.username
                and not u.password and u.port in (None, 443)
                and re.fullmatch(r'/[0-9a-fA-F-]{36}', u.path)):
            return value
    except ValueError:
        pass
    return None


def ego_command():
    found = shutil.which('ego-browser')
    candidate = Path.home() / '.local/share/ego/active_version_dir/ego-browser.exe'
    if found:
        return found
    if os.name == 'nt' and candidate.is_file():
        return str(candidate)
    raise ValueError('Ego Lite wurde nicht gefunden; bitte Ego Lite öffnen und einrichten.')


def form_data(config, profile, url):
    name = config.get('name', '').strip().split(maxsplit=1)
    phone = config.get('phone', '').strip()
    if not phone:
        match = re.search(r'(?:telefon|mobil|handy)\s*[:\-]?\s*(\+?\d[\d /()\-]{7,}\d)', profile, re.I)
        phone = match.group(1).strip() if match else ''
    if len(name) != 2 or not phone or not config.get('email'):
        raise ValueError('Für das Portal werden Vorname, Nachname, E-Mail und Telefonnummer benötigt; ergänze phone in config.json.')
    return {'url':url, 'space':'Bewerbung '+uuid.uuid4().hex, 'first':name[0], 'last':name[1], 'phone':phone,
            'email':config['email'], 'files':[str(Path(p).resolve()) for p in config.get('attachments', [])]}


def prepare(job, config, profile, send=False):
    url = supported_url(job)
    if not url:
        raise ValueError('Dieses Bewerbungsportal wird noch nicht automatisch unterstützt.')
    data = form_data(config, profile, url)
    data['send'] = bool(send)
    # Data is embedded as JSON in a private, short-lived script, never in the command line.
    with tempfile.TemporaryDirectory(prefix='bewerbung-ego-') as directory:
        script = Path(directory) / 'prepare.mjs'
        script.write_text('const data = ' + json.dumps(data, ensure_ascii=True) + ';\n' + _SCRIPT, encoding='utf-8')
        command = [ego_command(), 'nodejs', '-e', f'await import({json.dumps(script.as_uri())})']
        try:
            result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=180, check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError('Ego Lite hat nicht rechtzeitig geantwortet; offenes Formular prüfen.') from exc
        if result.returncode:
            raise RuntimeError('Ego Lite konnte das Formular nicht vollständig vorbereiten: ' + result.stderr[-700:])
        marker = next((line[13:] for line in (result.stdout+'\n'+result.stderr).splitlines() if line.startswith('EGO_RESULT:  ')), None)
        if marker is None:
            raise RuntimeError('Ego Lite lieferte keine Bestätigung; offenes Formular prüfen.')
        result_data = json.loads(marker)
        if not result_data.get('valid'):
            raise RuntimeError('Das Portal meldet noch unvollständige Pflichtfelder; Formular prüfen.')
        if send and not result_data.get('submitted'):
            raise RuntimeError('Keine eindeutige Versandbestätigung; Formular im Browser prüfen.')
        return result_data


_SCRIPT = r'''
const task = await taskSpace(data.space);
const page = task.page('p1');
try {
  await page.goto(data.url);
  const actual = new URL(await page.url());
  if (actual.protocol !== 'https:' || actual.hostname !== 'bewerbung.jobs') throw new Error('Unbekanntes Weiterleitungsziel');
  const captcha = await page.evaluate(() => !!document.querySelector('iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="turnstile"], .g-recaptcha, .h-captcha, .cf-turnstile'));
  if (captcha) {
    // Try the accessible verification checkbox when the provider exposes one.
    // More complex challenges remain open for the user rather than being guessed.
    let ref = null;
    for (let attempt=0; attempt<16; attempt++) {
      const solved = await page.evaluate(() => [...document.querySelectorAll('textarea[name="g-recaptcha-response"], textarea[name="h-captcha-response"], input[name="cf-turnstile-response"], input[name="g-recaptcha-response"], input[name="h-captcha-response"]')].some(e => e.value.trim().length > 0));
      if (solved) break;
      const lines = (await page.snapshot({scope:'full_page'})).split('\n');
      const line = lines.find((entry, index) => /checkbox/i.test(entry) &&
        /(?:kein roboter|not a robot|not a bot|mensch(?:lich)?|verify you are human)/i.test(lines.slice(index,index+3).join(' ')));
      ref = line && line.match(/\[ref=(\d+)/);
      if (ref) break;
      await page.waitForTimeout(500);
    }
    if (ref) await page.click('@'+ref[1], {label:'CAPTCHA Checkbox prüfen'});
    try {
      await page.waitForFunction(() => [...document.querySelectorAll('textarea[name="g-recaptcha-response"], textarea[name="h-captcha-response"], input[name="cf-turnstile-response"], input[name="g-recaptcha-response"], input[name="h-captcha-response"]')].some(e => e.value.trim().length > 0), undefined, {timeout:8000});
    } catch (_) {
      throw new Error('CAPTCHA versucht; weitere Bestätigung im Browser erforderlich');
    }
  }
  const shape = await page.evaluate(() => ['salutationD','firstName','lastName','telephone','email','privacyChecked','termsOfUseChecked'].every(id => !!document.getElementById(id)) && !!document.querySelector('input[type=file]'));
  if (!shape) throw new Error('Unbekanntes oder verändertes Formular');
  await page.click('label[for="salutationD"]');
  await page.fill('#firstName',data.first);
  await page.fill('#lastName',data.last);
  await page.fill('#telephone',data.phone);
  await page.fill('#email',data.email);
  if (data.files.length) await page.setInputFiles('input[type=file]',data.files);
  for (const id of ['privacyChecked','termsOfUseChecked']) {
    const checked = await page.evaluate(id => document.getElementById(id).checked,id);
    if (!checked) { await page.focus('#'+id); await page.press('#'+id,'Space'); }
  }
  const result = await page.evaluate(() => ({valid:document.querySelector('form').checkValidity(),files:[...document.querySelectorAll('.dz-filename')].map(e=>e.innerText).filter(Boolean)}));
  if (data.files.length && result.files.length !== data.files.length) throw new Error('Nicht alle Dokumente sind sichtbar');
  if (!result.valid) throw new Error('Pflichtfelder sind nicht vollständig');
  if (data.send) {
    await page.click('loc=role:button[name="Abschicken"]', {label:'Bewerbung absenden'});
    try {
      await page.waitForFunction(() => {
        const text = (document.body?.innerText || '').toLowerCase();
        const form = document.querySelector('input[name="firstName"]');
        return !form && /(?:vielen dank|danke).{0,180}bewerbung|bewerbung.{0,180}(?:eingegangen|erfolgreich (?:versendet|übermittelt|abgeschickt))/.test(text.replace(/\s+/g,' '));
      }, undefined, {timeout:20000});
    } catch (_) {
      throw new Error('Versand angefordert, aber keine eindeutige Bestätigung; bitte im Browser prüfen');
    }
    result.submitted = true;
  }
  console.log('EGO_RESULT:  '+JSON.stringify(result));
  await task.finish({keep:['p1']});
} catch (error) {
  try { await task.finish({keep:['p1']}); } catch (_) {}
  throw error;
}
'''
