"""Ouvre un Chromium Playwright (profil persistant + CDP 9222) sur l'URL donnée et le garde ouvert.

Usage: python tools/pw_open.py [url]
Défaut: https://discord.com/channels/@me
Le profil persistant (%LOCALAPPDATA%/bounty-broker-pw-profile) conserve les sessions
(Discord, Stripe, ...) entre les lancements.
Options anti-détection : sans --enable-automation et navigator.webdriver masqué,
pour que « Sign in with Google » ne bloque pas (« navigateur peut-être pas sécurisé »).
"""
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "https://discord.com/channels/@me"
PROFILE = Path(os.environ.get("LOCALAPPDATA", ".")) / "bounty-broker-pw-profile"
PROFILE.mkdir(parents=True, exist_ok=True)

STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
"""

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        str(PROFILE),
        headless=False,
        args=[
            "--remote-debugging-port=9222",
            "--start-maximized",
            "--disable-blink-features=AutomationControlled",
        ],
        ignore_default_args=["--enable-automation"],
        no_viewport=True,
    )
    ctx.add_init_script(STEALTH_JS)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded")
    print("READY", page.url, flush=True)
    while True:
        time.sleep(3600)
