"""Petit client CDP brut (websockets) pour piloter le Chromium Playwright sur [::1]:9222.

Usage:
  python tools/cdp.py list
  python tools/cdp.py eval "<js>" [--url-substr stripe]
  python tools/cdp.py goto "<url>" [--url-substr stripe]
"""
import json
import sys
import time

import requests
import websockets.sync.client as ws_client

BASE = "http://127.0.0.1:9222"


def list_pages():
    return [x for x in requests.get(BASE + "/json/list", timeout=10).json() if x.get("type") == "page"]


def find_page(substr: str):
    pages = list_pages()
    for p in pages:
        if substr in p.get("url", ""):
            return p
    return pages[0] if pages else None


class CDP:
    def __init__(self, ws_url: str):
        self.ws = ws_client.connect(ws_url, max_size=None, open_timeout=20)
        self.i = 0

    def send(self, method: str, params: dict | None = None, timeout: float = 30):
        self.i += 1
        mid = self.i
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = json.loads(self.ws.recv(timeout=max(0.1, end - time.time())))
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})
        raise TimeoutError(method)

    def eval(self, expr: str, await_promise: bool = True):
        r = self.send(
            "Runtime.evaluate",
            {"expression": expr, "awaitPromise": await_promise, "returnByValue": True},
        )
        if "exceptionDetails" in r:
            details = r["exceptionDetails"]
            raise RuntimeError(details.get("text", "js error") + " " + json.dumps(details)[:300])
        return r.get("result", {}).get("value")

    def goto(self, url: str, wait: float = 4.0):
        self.send("Page.enable")
        self.send("Page.navigate", {"url": url})
        time.sleep(wait)

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def main():
    args = sys.argv[1:]
    if not args or args[0] == "list":
        for p in list_pages():
            print(p["url"][:130], "|", p.get("title", "")[:60])
        return
    sub = "stripe"
    if "--url-substr" in args:
        i = args.index("--url-substr")
        sub = args[i + 1]
        args = args[:i] + args[i + 2:]
    page = find_page(sub)
    if not page:
        print("no page")
        return
    c = CDP(page["webSocketDebuggerUrl"])
    try:
        if args[0] == "eval":
            v = c.eval(args[1])
            print(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)[:4000])
        elif args[0] == "goto":
            c.goto(args[1])
            print("ok", args[1])
    finally:
        c.close()


if __name__ == "__main__":
    main()
