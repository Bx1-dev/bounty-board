import os

import pytest


@pytest.fixture(autouse=True)
def set_env():
    os.environ.setdefault("GITHUB_TOKEN", "test-token")
    os.environ.setdefault("BOARD_REPO", "test/board")
    os.environ.setdefault("PAYMENT_LINK", "https://example.com/pay")
