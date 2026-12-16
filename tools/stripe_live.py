"""Bascule le dashboard Stripe (Chromium Playwright, CDP [::1]:9222) du mode test au mode live."""
import json
import sys
import time

sys.path.insert(0, "tools")
from cdp import CDP, find_page  # noqa: E402

p = find_page("stripe")
c = CDP(p["webSocketDebuggerUrl"])


def find_rect(expr: str):
    code = (
        "(() => { const el = " + expr + "; if(!el) return ''; const b = el.getBoundingClientRect();"
        " return JSON.stringify({x: b.x + b.width/2, y: b.y + b.height/2,"
        " t: (el.innerText||el.getAttribute('aria-label')||'').slice(0,50)}); })()"
    )
    r = c.eval(code)
    return json.loads(r) if r else None


def click(expr: str):
    o = find_rect(expr)
    if not o:
        print("not found:", expr[:80])
        return False
    print("click", o)
    for typ in ["mousePressed", "mouseReleased"]:
        c.send("Input.dispatchMouseEvent", {"type": typ, "x": o["x"], "y": o["y"], "button": "left", "clickCount": 1})
    return True


SWITCHER = (
    "Array.from(document.querySelectorAll('a,button'))"
    ".find(e => (e.getAttribute('aria-label')||'').includes('commutateur'))"
)
LEAVE = (
    "Array.from(document.querySelectorAll('button,a,[role=menuitem]'))"
    ".find(e => (e.innerText||'').trim().includes('Quitter l'))"
)

click(SWITCHER)
time.sleep(1.5)
click(LEAVE)
time.sleep(6)
print(c.eval(
    "document.title + ' || ' + location.href + ' || ' + document.body.innerText.slice(0,500).split('\\n').join(' | ')"
))
c.close()
