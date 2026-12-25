#!/usr/bin/env python3
"""Moyens de paiement de la commission courtier : Binance UID et PayPal uniquement.

`payments-private.json` (non versionné, ignoré par git) porte les identifiants :

    "binance_uid": "<uid>",
    "paypal": "paypal.me/xxx ou email PayPal"

`config.json` reste lu en priorité s'il porte encore ces clés (rétro-compatibilité) ;
les autres clés du fichier privé (USDT on-chain, etc.) ne sont jamais exposées.
Une clé absente ou vide retire simplement le moyen correspondant des messages :
aucun autre moyen (USDT on-chain, NOWPayments, carte) n'est affiché.
"""

import json
import os
import re
from pathlib import Path

CONFIG_FILE = Path("config.json")
PRIVATE_FILE = Path("payments-private.json")

# Seules ces clés du stockage privé sont publiables dans les messages de commission.
PRIVATE_KEYS = ("binance_uid", "binance_pay_id", "paypal")

# Référence de paiement postée par le dev : identifiant de commande Binance,
# identifiant de transaction PayPal (17 caractères alphanumériques) ou txid crypto.
PAYMENT_REF_RX = re.compile(
    r"(?:"
    r"paypal[^\n]{0,80}?\b([A-Z0-9]{17})\b"
    r"|(?:binance|bpay|order|orderid)[^\n]{0,40}?\b(\d{8,})\b"
    r"|\b(0x[a-fA-F0-9]{64})\b"
    r"|txid[:\s]*([A-Za-z0-9]{16,})"
    r")",
    re.I,
)

# Texte d'instruction écrit par le broker : il cite l'UID Binance, donc il ne
# doit jamais être confondu avec une preuve de paiement du dev.
INSTRUCTION_RX = re.compile(
    r"(accepted methods|Binance UID|Broker fee|Commission courtier)",
    re.I,
)

PAID_RX = re.compile(r"(?:^|\s)/paid\b", re.I)


# En CI (GitHub Actions), `payments-private.json` n'existe pas : les secrets du
# dépôt passent par ces variables d'environnement. Le fichier local reste prioritaire.
ENV_KEYS = {
    "binance_uid": "BINANCE_UID",
    "binance_pay_id": "BINANCE_PAY_ID",
    "paypal": "PAYPAL",
}


def _private_payments():
    """Clés de paiement publiques lues dans `payments-private.json` (jamais les autres).

    Complétées par les variables d'environnement `BINANCE_UID`, `BINANCE_PAY_ID`,
    `PAYPAL` quand le fichier privé est absent (CI) ou incomplet.
    """
    try:
        data = json.loads(PRIVATE_FILE.read_text())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    found = {k: str(data.get(k) or "").strip() for k in PRIVATE_KEYS}
    for key, env_name in ENV_KEYS.items():
        if not found.get(key):
            found[key] = os.environ.get(env_name, "").strip()
    return {k: v for k, v in found.items() if v}


def load_config():
    """config.json + surcouche paiement privée (dict vide si absent ou invalide)."""
    try:
        cfg = json.loads(CONFIG_FILE.read_text())
    except (OSError, ValueError):
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    for key, value in _private_payments().items():
        cfg.setdefault(key, value)
    return cfg


def methods(cfg=None):
    """[(clé, libellé)] des moyens configurés, dans l'ordre d'affichage."""
    cfg = load_config() if cfg is None else cfg
    found = []
    binance = str(cfg.get("binance_uid") or cfg.get("binance_pay_id") or "").strip()
    if binance:
        found.append(("binance", f"Binance UID: `{binance}`"))
    paypal = str(cfg.get("paypal") or "").strip()
    if paypal:
        found.append(("paypal", f"PayPal (amount of your choice): {paypal}"))
    return found


def configured(cfg=None):
    """Vrai si au moins un moyen de paiement est renseigné."""
    return bool(methods(cfg))


REFERENCE_HINTS = {
    "binance": "Binance order ID",
    "paypal": "PayPal transaction ID",
}


def instructions(amount, cfg=None, lead="Broker fee"):
    """Bloc de paiement : le montant dû, puis un moyen par ligne."""
    cfg = load_config() if cfg is None else cfg
    options = methods(cfg)
    head = f"{lead}: **${amount:g}**"
    if not options:
        return f"{head} — aucun moyen de paiement configuré (Binance UID / PayPal)."
    lines = [f"{head} — accepted methods:"]
    lines += [f"- {label}" for _, label in options]
    hints = [REFERENCE_HINTS[key] for key, _ in options]
    lines.append(f"Then comment the payment reference ({' or '.join(hints)}).")
    return "\n".join(lines)


def is_instruction(body):
    """Vrai si le commentaire est une demande de paiement écrite par le broker."""
    return bool(INSTRUCTION_RX.search(body or ""))


def payment_reference(body):
    """Référence de paiement trouvée dans un commentaire du dev, sinon None.

    Le texte d'instruction du broker cite l'UID Binance : il n'est jamais une preuve.
    """
    if is_instruction(body):
        return None
    match = PAYMENT_REF_RX.search(body or "")
    if not match:
        return None
    return next(group for group in match.groups() if group)


def marked_paid(body):
    """Vrai si le commentaire porte la commande `/paid` (confirmation du broker)."""
    return bool(PAID_RX.search(body or ""))
