# Contributing to BOUNTY-BROKER

## Claim a bounty

1. Pick an issue on the board with the `bounty` label that is not `claimed` yet.
2. Comment `/claim` on the issue, or open a pull request whose body contains `/claim #<number>` and `Closes #<number>`.
3. The bot replies with the broker fee (10%) and the accepted payment methods
   (Binance UID and/or PayPal link, as configured in `config.json`).

One bounty per claimant at a time: the first claimant keeps ownership of the bounty.

## Open a pull request

- The pull request body must contain `Closes #<number>` (closes the issue on merge) and `/claim #<number>`.
- The pull request must be mergeable clean and the `tests` workflow must be green.
- The bot merges the claimant's pull request automatically once both conditions are met.

## Quality

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -m pytest -q
```

- Lint: `ruff` (configuration in `ruff.toml`), blocking in CI.
- Tests: pytest, board tests only (tests of the source repositories may need torch or ttnn).

## Pay the broker fee

- 10% of the bounty, through one of the methods shown in the bot reply to `/claim`:
  Binance (UID) or PayPal (payment link, amount of your choice).
- Comment the payment reference (Binance order ID or PayPal transaction ID) on the
  board issue: the fee moves to `declared`. The broker then confirms with `/paid`
  and the fee becomes `verified`.
- Without payment after 6 hours, the bot posts a reminder, then every 48 hours.
