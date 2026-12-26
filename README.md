# BOUNTY-BROKER

[![tests](https://github.com/Bx1-dev/bounty-board/actions/workflows/tests.yml/badge.svg)](https://github.com/Bx1-dev/bounty-board/actions/workflows/tests.yml)
[![bounty-scan](https://github.com/Bx1-dev/bounty-board/actions/workflows/bounty.yml/badge.svg)](https://github.com/Bx1-dev/bounty-board/actions/workflows/bounty.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

An autonomous open-source bounty board. It scans GitHub for fresh bounties in
Python, Rust, Go, TypeScript and JavaScript, scores them, publishes the best ones
as issues on this board, handles `/claim` comments and pull requests, tracks the
10% broker fee and auto-merges the claimant's pull request once the fee is
settled. Everything runs on GitHub Actions — no server.

## Pipeline

1. **Scan** (`bot.py`) — searches open issues labelled `bounty`, `💎 Bounty`,
   `bounty-available`, plus the extra queries in `config.json`
   (e.g. `org:tenstorrent label:bounty`). Filters by niche (`languages`),
   `min_amount` and `max_age_days`, then scores
   `amount / (1 + competitors) × freshness × trust`.
2. **Publish** — opens an issue on this board (`bounty`, `lang:<x>`, `open`) and
   notifies Telegram.
3. **Claim** (`claim.py`) — on a `/claim` comment on a board issue, checks that the
   claimant has a pull request on the **source** repository referencing the source
   issue, then assigns the developer, adds `claimed`, and replies with the 10% fee and
   the accepted payment methods. No source pull request → claim refused. Pull requests
   opened on this board repo never create a claim (they touch the broker, not the
   project). First claimant owns the bounty. A reconcile mode fixes missed claims and
   wrong assignees.
4. **Settlement** (`sync_claimed`) — when the source issue closes, checks the
   payment proof in its comments, labels `solved`, closes the board issue and
   marks the fee due.
5. **Fee tracking** (`sync_commissions`) — `due` → `declared` (payment reference
   posted in a comment) → `verified` (confirmed with `/paid`). Reminder after
   6 hours, then every 48 hours while the fee is due.
6. **Auto-merge** (`merge.py`) — merges a pull request once it is non-draft,
   mergeable clean, with the `tests` workflow green, the fee settled, no protected
   file touched (broker code, workflows, Python startup hooks) — and only if its
author is an owner, member or collaborator. External PRs are never merged
automatically: a single unreviewed file (e.g. `sitecustomize.py`) would run inside
the next workflow with the repository secrets.
7. **Watchdog** (`watchdog.py`, run by `ticker`) — Telegram alert when no
   `bounty-scan` run has succeeded for 25 minutes.
8. **Dedupe** — `state/seen.json` (source issue id → board issue number) and
   `state/repos.json` (language cache).

## Payments

`config.json` carries two keys, rendered by `payments.py`:

| Key | Meaning |
| --- | --- |
| `binance_uid` | Binance Pay ID shown to the claimant |
| `paypal` | PayPal payment link (amount chosen by the payer) |

A key that is empty drops that method from the message. No other method is shown.
The developer comments a payment reference (Binance order ID, PayPal transaction
ID), then the broker confirms with `/paid`.

## Files

| File | Role |
| --- | --- |
| `bot.py` | scan, scoring, publishing, settlement sync, fee tracking |
| `claim.py` | `/claim` handling on board issues (source PR check) |
| `merge.py` | auto-merge of the claimant's PR |
| `payments.py` | payment methods and payment-reference parsing |
| `watchdog.py` | Telegram alert when no scan succeeded for 25 minutes |
| `gh.py` | shared HTTP client (retry/backoff on 429/5xx, logging) |
| `notify.py` | Telegram notifications and decision prompts |
| `solve.py` | patch draft through GitHub Models (free tier) |
| `config.json` | queries, `min_amount`, `languages`, `commission_rate`, payment keys, `board_url` |
| `state/` | persistent state committed by the workflow |
| `tools/` | `stale_bounties.py`, `tg_decisions.py` (CLI helpers) |
| `docs/PLAYBOOK.md` | operating notes |

## Workflows

| Workflow | Trigger |
| --- | --- |
| `bounty.yml` — `bounty-scan` | cron `7,37 * * * *`, `workflow_dispatch`, push on `state/**` |
| `claim.yml` — `bounty-claim` | `issue_comment`, `pull_request_target`, push on `claim.py` |
| `merge.yml` — `auto-merge` | `workflow_run` on `tests`, dispatch |
| `tests.yml` — `tests` | push to main, pull requests, dispatch |
| `ticker.yml` — `ticker` | watchdog, dispatch of `bounty-scan` and `auto-merge`, re-arms itself |
| `stale.yml` — `stale` | daily `actions/stale` sweep |

## Quality

- **Lint**: `ruff check .` (configuration in `ruff.toml`), blocking in CI.
- **Tests**: `python -m pytest -q` — 63 tests covering scan, scoring, freshness,
  dedupe, `/claim` from comments and PRs, first claimant, reconcile, settlement,
  fee tracking, auto-merge and watchdog.
- **Failure alerts**: every workflow posts to Telegram when a run fails.
- **Security**: actions pinned to full commit SHAs, minimal permissions per job,
  `persist-credentials: false`, timeouts, concurrency groups, secret scanning,
  push protection, Dependabot alerts, CodeQL default setup, private vulnerability
  reporting.

## Secrets

| Secret | Usage |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Telegram bot token |
| `TELEGRAM_CHAT_ID` | chat that receives announcements |
| `CLAIM_TOKEN` | classic token (`public_repo`) used by `auto_claim` to comment on source issues |
| `PAYMENT_LINK` | optional — kept for older configurations |

## Run locally

```bash
pip install -r requirements.txt
export GITHUB_TOKEN=...        # token with issues:write on the board
export BOARD_REPO=Bx1-dev/bounty-board
python bot.py
```

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest -q
```

## Configuration

```json
{
  "queries": ["label:bounty state:open is:issue", "..."],
  "min_amount": 50,
  "languages": ["Python", "Rust", "Go", "TypeScript", "JavaScript"],
  "commission_rate": 0.1,
  "binance_uid": "747986613",
  "paypal": "https://www.paypal.com/ncp/payment/FB54J5R88RWFQ",
  "auto_claim": true,
  "auto_claim_min_amount": 300,
  "auto_claim_repos": ["tenstorrent/tt-metal", "bad-antics/lateralus-lang"],
  "board_url": "https://github.com/Bx1-dev/bounty-board"
}
```

## License

MIT, see [LICENSE](LICENSE).
