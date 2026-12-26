#!/usr/bin/env python3
"""Alertes et décisions Telegram : assignations, travail livré, questions à l'opérateur."""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ENV_FILE = Path(__file__).with_name(".env")
DECISIONS_FILE = Path("state/decisions.json")
OFFSET_FILE = Path("state/tg_offset.json")


def _env(name):
    """Variable d'environnement, sinon valeur du fichier .env local (non suivi)."""
    value = os.environ.get(name, "")
    if value:
        return value
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip()
    return ""


def _api(method, payload=None):
    token = _env("TELEGRAM_BOT_TOKEN")
    if not token:
        return None
    try:
        response = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload or {}, timeout=30)
        try:
            return response.json()
        except (ValueError, AttributeError):
            return None
    except requests.RequestException:
        return None


def telegram(text):
    """Envoie un message Telegram court ; silencieux si le bot n'est pas configuré."""
    chat_id = _env("TELEGRAM_CHAT_ID")
    if not chat_id:
        return False
    result = _api("sendMessage", {"chat_id": chat_id, "text": text, "disable_web_page_preview": True})
    return bool(result and result.get("ok"))


def _load_decisions():
    if DECISIONS_FILE.exists():
        try:
            return json.loads(DECISIONS_FILE.read_text())
        except ValueError:
            return {}
    return {}


def _save_decisions(decisions):
    DECISIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    DECISIONS_FILE.write_text(json.dumps(decisions, indent=2, ensure_ascii=False))


def ask(question, options):
    """Envoie une question avec boutons Telegram et enregistre la décision en attente."""
    decisions = _load_decisions()
    did = str(int(time.time()))
    decisions[did] = {
        "question": question,
        "options": list(options),
        "status": "pending",
        "at": datetime.now(timezone.utc).isoformat(),
    }
    _save_decisions(decisions)
    keyboard = [[{"text": option, "callback_data": f"dec:{did}:{index}"}] for index, option in enumerate(options)]
    _api(
        "sendMessage",
        {
            "chat_id": _env("TELEGRAM_CHAT_ID"),
            "text": question,
            "reply_markup": {"inline_keyboard": keyboard},
        },
    )
    return did


def _from_operator(update):
    """Vrai si la mise à jour vient du chat opérateur (TELEGRAM_CHAT_ID).

    Un bot Telegram reçoit les messages de n'importe quel compte qui lui écrit : sans ce
    filtre, un tiers pourrait trancher une décision en attente (bouton ou texte).
    """
    expected = _env("TELEGRAM_CHAT_ID")
    if not expected:
        return False
    callback = update.get("callback_query") or {}
    message = update.get("message") or callback.get("message") or {}
    origin = (message.get("chat") or {}).get("id")
    return origin is not None and str(origin) == str(expected)


def poll():
    """Lit les réponses Telegram (boutons ou texte) et tranche les décisions en attente."""
    offset = 0
    if OFFSET_FILE.exists():
        try:
            offset = int(json.loads(OFFSET_FILE.read_text()).get("offset", 0))
        except ValueError:
            offset = 0
    data = _api("getUpdates", {"offset": offset, "timeout": 0})
    if not data or not data.get("ok"):
        return []
    decisions = _load_decisions()
    resolved = []
    last_update = offset
    for update in data.get("result", []):
        last_update = max(last_update, update["update_id"] + 1)
        if not _from_operator(update):
            continue
        callback = update.get("callback_query")
        if callback:
            _api("answerCallbackQuery", {"callback_query_id": callback["id"]})
            parts = (callback.get("data") or "").split(":")
            if len(parts) == 3 and parts[0] == "dec" and parts[1] in decisions:
                entry = decisions[parts[1]]
                index = int(parts[2])
                if 0 <= index < len(entry["options"]):
                    entry["choice"] = entry["options"][index]
                    entry["status"] = "resolved"
                    entry["resolved_at"] = datetime.now(timezone.utc).isoformat()
                    resolved.append(parts[1])
            continue
        message = update.get("message") or {}
        text = (message.get("text") or "").strip()
        if text:
            pending = [key for key, entry in decisions.items() if entry.get("status") == "pending"]
            if pending:
                key = pending[-1]
                decisions[key]["choice"] = text
                decisions[key]["status"] = "resolved"
                decisions[key]["resolved_at"] = datetime.now(timezone.utc).isoformat()
                resolved.append(key)
    _save_decisions(decisions)
    OFFSET_FILE.parent.mkdir(parents=True, exist_ok=True)
    OFFSET_FILE.write_text(json.dumps({"offset": last_update}))
    return resolved
