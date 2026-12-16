#!/usr/bin/env python3
"""Alertes Telegram : uniquement les vraies assignations et le travail réellement pris."""

import os

import requests


def telegram(text):
    """Envoie un message Telegram court ; silencieux si le bot n'est pas configuré."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not (token and chat_id):
        return False
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            timeout=30,
        )
        return True
    except requests.RequestException:
        return False
