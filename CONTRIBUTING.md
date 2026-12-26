# Contributing to BOUNTY-BROKER

## Claim a bounty

1. Pick an issue on the board with the `bounty` label that is not `claimed` yet, and
   open the source issue it links to.
2. Open a pull request on the **source repository**, referencing the source issue
   (`Closes #<number>`).
3. Comment `/claim` on the board issue. The bot checks that your pull request exists
   on the source repository; without it the claim is refused.
4. The bot replies with the broker fee (10%) and the accepted payment methods
   (Binance UID and/or PayPal link, as configured in `config.json`).

Pull requests opened on this board repository never create a claim: they touch the
broker's own code, not the bounty project.

One bounty per claimant at a time: the first claimant keeps ownership of the bounty.

## Open a pull request

- The work pull request goes to the source repository, not to the board.
- Its body must reference the source issue (`Closes #<number>`).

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
