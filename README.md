# BOUNTY-BROKER

[![tests](https://github.com/digitopia376-sketch/bounty-board/actions/workflows/tests.yml/badge.svg)](https://github.com/digitopia376-sketch/bounty-board/actions/workflows/tests.yml)
[![bounty-scan](https://github.com/digitopia376-sketch/bounty-board/actions/workflows/bounty.yml/badge.svg)](https://github.com/digitopia376-sketch/bounty-board/actions/workflows/bounty.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Automated open-source bounty board. It scans GitHub for fresh bounties in Python, Rust, Go, TypeScript and JavaScript, scores them, publishes the best ones as issues on this board, handles `/claim` comments and pull requests, and tracks the 10% broker fee until it is paid. Everything runs on GitHub Actions, no server.

## How it works

1. **Scan** (`bot.py`): searches open issues with the labels `bounty`, `💎 Bounty`, `bounty-available` and the extra queries in `config.json` (for example `org:tenstorrent label:bounty`). Filters by niche (`languages`), minimum amount (`min_amount`) and age (`max_age_days`), then scores `amount / (1 + competitors) × freshness × trust`.
2. **Publish**: opens an issue on this board (labels `bounty`, `lang:<x>`, `open`) and posts it to Telegram.
3. **Claim** (`claim.py`): on a `/claim` comment, or from a pull request body (`/claim #N`, event `pull_request_target`), assigns the developer, adds the `claimed` label and replies with the 10% fee and the payment details (USDT BEP20 address and Binance Pay ID). The first claimant owns the bounty. A reconcile mode (push or `workflow_dispatch`) catches missed claims and fixes wrong assignees.
4. **Settlement** (`sync_claimed` in `bot.py`): when the source issue is closed, checks the payment proof in its comments, adds `solved`, closes the board issue and marks the fee due.
5. **Fee tracking** (`sync_commissions` in `bot.py`): `due` → `declared` (transaction hash posted in a comment) → `verified` (USDT BEP20 transfer checked on-chain through BSC JSON-RPC, no API key). Reminder after 6 hours, then every 48 hours while the fee is due.
6. **Auto-merge** (`merge.py`): merges the claimant's pull request once it is non-draft, mergeable clean, with the `tests` workflow green and the fee settled. Comments on the board issue after the merge.
7. **Watchdog** (`watchdog.py`, run by `ticker`): Telegram alert when no `bounty-scan` run has succeeded for 25 minutes.
8. **Dedupe**: `state/seen.json` (source issue id to board issue number) and `state/repos.json` (language cache).

## Files

| File | Role |
|---|---|
| `bot.py` | scan, scoring, board and Telegram publishing, label repair, settlement sync, fee tracking |
| `claim.py` | `/claim` handling (comments and pull request bodies) |
| `merge.py` | auto-merge of the claimant's pull request |
| `watchdog.py` | Telegram alert when no scan succeeded for 25 minutes |
| `gh.py` | shared HTTP client (retry and backoff on 429/5xx, logging) |
| `solve.py` | patch draft through GitHub Models (free tier) |
| `CONTRIBUTING.md` | contributor guide (claim, pull request, fee) |
| `config.json` | queries, `min_amount`, `languages`, `commission_rate`, `payment_network`, `binance_pay_id`, `payment_url`, `board_url` |
| `state/` | persistent state committed by the workflow |
| `.github/workflows/bounty.yml` | `bounty-scan`: cron `7,37 * * * *`, `workflow_dispatch`, push on `state/**`, `bot.py`, `config.json` |
| `.github/workflows/claim.yml` | `bounty-claim`: `issue_comment`, `pull_request_target`, push on `claim.py`, dispatch |
| `.github/workflows/merge.yml` | `auto-merge`: `workflow_run` on `tests`, dispatch |
| `.github/workflows/tests.yml` | `tests`: `ruff` lint and `pytest` on push to main, pull requests and dispatch |
| `.github/workflows/ticker.yml` | `ticker`: watchdog, 5 minute sleep, dispatch of `bounty-scan` and `auto-merge`, then re-arms itself |
| `tests/` | pytest suite (bot, claim, merge, watchdog) |
| `ruff.toml` | lint configuration |

## Quality and monitoring

- **Lint**: `ruff check .` (configuration in `ruff.toml`), blocking in CI.
- **Tests**: `python -m pytest -q tests/test_bot.py tests/test_claim.py tests/test_merge.py tests/test_watchdog.py`, 42 tests covering scan, scoring, freshness filter, dedupe, `/claim` from comments and pull requests, first claimant, reconcile, payment proof, on-chain fee verification, auto-merge and watchdog.
- **Failure alerts**: each workflow (`bounty-scan`, `bounty-claim`, `tests`, `auto-merge`) posts to Telegram when a run fails.
- **Watchdog**: `ticker` checks every 5 minutes that the last successful `bounty-scan` run is less than 25 minutes old.
- **Security**: actions pinned to full commit SHAs, minimal permissions per job, `persist-credentials: false`, timeouts, concurrency groups, required SHA pinning, secret scanning, push protection, Dependabot alerts and security updates, CodeQL default setup, private vulnerability reporting.
- **Actions policy**: `pull_request_target` is blocked by default on public repositories, so the policy `Allow pull_request_target (bounty-claim)` (Settings, Actions, Policies) allows the 36 events used by the claim workflow.
- **Fork approval**: first-time contributors need approval; contributors with a merged pull request run without it.

## Required GitHub secrets

| Secret | Usage |
|---|---|
| `PAYMENT_LINK` | fee payment address (USDT BEP20) |
| `CLAIM_TOKEN` | classic token (public_repo) used by `auto_claim` to comment on source issues |

Fees can also be paid by card or crypto through `payment_url` (NOWPayments donation link, settled to the USDT BEP20 wallet).
| `TELEGRAM_BOT_TOKEN` | Telegram bot token |
| `TELEGRAM_CHAT_ID` | Telegram chat that receives the announcements |

## Run locally

```bash
pip install -r requirements.txt
export GITHUB_TOKEN=...        # token with issues:write on the board
export BOARD_REPO=digitopia376-sketch/bounty-board
python bot.py
```

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest -q tests/test_bot.py tests/test_claim.py tests/test_merge.py tests/test_watchdog.py
```

## Configuration

`config.json`:

```json
{
  "queries": ["label:bounty state:open is:issue", "..."],
  "min_amount": 50,
  "languages": ["Python", "Rust", "Go", "TypeScript", "JavaScript"],
  "commission_rate": 0.1,
  "payment_network": "USDT BEP20",
  "binance_pay_id": "747986613",
  "payment_url": "https://nowpayments.io/donation/bountybroker",
  "auto_claim": true,
  "auto_claim_min_amount": 300,
  "auto_claim_repos": ["tenstorrent/tt-metal", "bad-antics/lateralus-lang"],
  "board_url": "https://github.com/digitopia376-sketch/bounty-board"
}
```

## License

MIT, see [LICENSE](LICENSE).
