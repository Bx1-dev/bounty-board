# Contributing to BOUNTY-BROKER

## Claim a bounty

1. Pick an issue on the board with the `bounty` label that is not `claimed` yet.
2. Comment `/claim` on the issue, or open a pull request whose body contains `/claim #<number>` and `Closes #<number>`.
3. The bot replies with the broker fee (10%) and the payment details (USDT BEP20 address and Binance Pay ID).

One bounty per claimant at a time: the first claimant keeps ownership of the bounty.

## Open a pull request

- The pull request body must contain `Closes #<number>` (closes the issue on merge) and `/claim #<number>`.
- The pull request must be mergeable clean and the `tests` workflow must be green.
- The bot merges the claimant's pull request automatically once both conditions are met.

## Quality

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -m pytest -q tests/test_bot.py tests/test_claim.py tests/test_merge.py tests/test_watchdog.py
```

- Lint: `ruff` (configuration in `ruff.toml`), blocking in CI.
- Tests: pytest, board tests only (tests of the source repositories may need torch or ttnn).

## Pay the broker fee

- 10% of the bounty, in USDT BEP20 (address in the bot reply to `/claim`) or through Binance Pay (Pay ID in the same reply).
- Post the transaction hash (`0x...`, 64 hex characters) as a comment on the board issue: the bot checks the transfer on-chain (BSC) and marks the fee `verified`.
- Without payment after 6 hours, the bot posts a reminder, then every 48 hours.
