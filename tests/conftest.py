import json
import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("GITHUB_TOKEN", "test-token")
os.environ.setdefault("BOARD_REPO", "test/board")
os.environ.setdefault("PAYMENT_LINK", "https://example.com/pay")
if not os.environ.get("GITHUB_EVENT_PATH"):
    _event = Path(tempfile.gettempdir()) / "bounty_broker_test_event.json"
    _event.write_text(json.dumps({"issue": {"number": 1}, "comment": {"body": ""}}))
    os.environ["GITHUB_EVENT_PATH"] = str(_event)


@pytest.fixture(autouse=True)
def set_env(monkeypatch):
    os.environ.setdefault("GITHUB_TOKEN", "test-token")
    os.environ.setdefault("BOARD_REPO", "test/board")
    os.environ.setdefault("PAYMENT_LINK", "https://example.com/pay")
    for name in ("BINANCE_UID", "BINANCE_PAY_ID", "PAYPAL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def pay_config(monkeypatch):
    """Moyens de paiement synthétiques : les tests ne dépendent ni de config.json ni du fichier privé."""
    import payments

    cfg = {"binance_uid": "999000111", "paypal": "paypal.me/test"}
    monkeypatch.setattr(payments, "load_config", lambda: dict(cfg))
    return cfg
