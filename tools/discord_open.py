"""Ouvre un Chromium Playwright (profil persistant + CDP 9222) sur Discord et le garde ouvert."""
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

PROFILE = Path(os.environ.get("LOCALAPPDATA", ".")) / "bounty-broker-pw-profile"
PROFILE.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        str(PROFILE),
        headless=False,
        args=["--remote-debugging-port=9222", "--start-maximized"],
        no_viewport=True,
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://discord.com/channels/@me", wait_until="domcontentloaded")
    print("READY", page.url, flush=True)
    while True:
        time.sleep(3600)
