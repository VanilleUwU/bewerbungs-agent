"""Locate the Codex command, including the runtime bundled in Codex Desktop."""
import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_codex():
    configured = os.environ.get('CODEX_CLI_PATH')
    if configured and Path(configured).is_file():
        return str(Path(configured))
    existing = shutil.which('codex')
    if existing:
        return existing
    if sys.platform == 'win32':
        # Query the installed MSIX package rather than hard-coding its version.
        script = ("$p = Get-AppxPackage -Name OpenAI.Codex | "
                  "Sort-Object Version -Descending | Select-Object -First 1; "
                  "if ($p) { Join-Path $p.InstallLocation 'app\\resources\\codex.exe' }")
        try:
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                                    capture_output=True, text=True, encoding='utf-8', timeout=15, check=False)
            candidate = result.stdout.strip()
            if result.returncode == 0 and candidate and Path(candidate).is_file():
                return candidate
        except (OSError, subprocess.TimeoutExpired):
            pass
        local = os.environ.get('LOCALAPPDATA')
        if local:
            for relative in ('Programs/Codex/resources/codex.exe', 'Programs/Codex/app/resources/codex.exe'):
                candidate = Path(local) / relative
                if candidate.is_file():
                    return str(candidate)
    raise ValueError('Codex wurde nicht gefunden. Bitte Codex Desktop oder die Codex-CLI installieren und anmelden.')
