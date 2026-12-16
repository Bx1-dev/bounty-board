#!/usr/bin/env python3
"""CLI décisions Telegram : ask (question + boutons), poll (réponses), list (état)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import notify  # noqa: E402


def main():
    args = sys.argv[1:]
    if not args or args[0] == "list":
        print(json.dumps(notify._load_decisions(), indent=2, ensure_ascii=False))
        return
    if args[0] == "ask" and len(args) >= 3:
        print(notify.ask(args[1], args[2:]))
        return
    if args[0] == "poll":
        resolved = notify.poll()
        decisions = notify._load_decisions()
        print(json.dumps({key: decisions[key] for key in resolved}, indent=2, ensure_ascii=False))
        return
    print("usage: tg_decisions.py ask <question> <option1> <option2>... | poll | list")


if __name__ == "__main__":
    main()
