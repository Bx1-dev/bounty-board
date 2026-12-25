# BOUNTY-BROKER

[![tests](https://github.com/Bx1-dev/bounty-board/actions/workflows/tests.yml/badge.svg)](https://github.com/Bx1-dev/bounty-board/actions/workflows/tests.yml)
[![bounty-scan](https://github.com/Bx1-dev/bounty-board/actions/workflows/bounty.yml/badge.svg)](https://github.com/Bx1-dev/bounty-board/actions/workflows/bounty.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

An autonomous open‑source bounty board. It scans GitHub for fresh bounties in
Python, Rust, Go, TypeScript and JavaScript, scores them, publishes the best ones
as issues on this board, handles `/claim` comments and pull requests, tracks the
10% broker fee and auto‑merges the claimant's pull request once the fee is
settled. Everything runs on GitHub Actions — no server.

## Getting Started

The project is written in **Python 3.11** and uses a few helper scripts written
in JavaScript for CI utilities. You can install the required dependencies with
your favourite JavaScript package manager. The original documentation only
mentioned `npm`, but the Fastify community (see issue #7475) requests that we
also document **pnpm** and **bun**.

### Prerequisites

- **Python 3.11+** (the CI runs on 3.11, but any recent 3.x version works)
- **Git**
- A **GitHub token** with `repo` scope (set as `GITHUB_TOKEN` in the workflow
  environment)
- One of the following JavaScript package managers:
  - `npm` (bundled with Node.js)
  - `pnpm` – fast, disk‑space efficient
  - `bun` – all‑in‑one runtime & package manager

### Installing Node.js (if you don't have it yet)

| OS | Command |
|----|---------|
| macOS (Homebrew) | `brew install node` |
| Ubuntu/Debian | `sudo apt-get update && sudo apt-get install -y nodejs npm` |
| Windows (Chocolatey) | `choco install nodejs` |

### Installing the JavaScript dependencies

#### Using npm (default)

```bash
# Install dependencies
npm ci
```

#### Using pnpm

First, install pnpm globally (if you haven't already):

```bash
# Install pnpm globally
npm i -g pnpm
```

Then install the project dependencies:

```bash
pnpm install --frozen-lockfile
```

#### Using bun

Install bun (it includes its own runtime, so you don't need a separate Node.js
installation):

```bash
# macOS / Linux
curl -fsSL https://bun.sh/install | bash
# Windows (PowerShell)
irm https://bun.sh/install | iex
```

After the installer finishes, restart your terminal or run `source ~/.bashrc`
(or the appropriate profile) to add `bun` to your `PATH`.

Then install the dependencies:

```bash
bun install
```

### Verifying the installation

Regardless of the package manager you chose, you can run the test suite to
ensure everything is wired correctly:

```bash
# Using npm
npm test
# Using pnpm
pnpm test
# Using bun
bun test
```

All commands should complete without errors. If you encounter permission
issues on Linux/macOS, you may need to prefix the install commands with `sudo`
or adjust your npm/pnpm global directory permissions.

### Running the bot locally

```bash
# Set required environment variables (example)
export GITHUB_TOKEN=your_token_here
export BOARD_REPO=your_user/bounty-board

# Start the bot
python3 -m bot
```

You can now interact with the bounty board locally, claim issues, and watch the
GitHub Actions pipelines trigger as they would in production.

## Pipeline

1. **Scan** (`bot.py`) — searches open issues labelled `bounty`, `💎 Bounty`,
   `bounty-available`, plus the extra queries in `config.json`
   (e.g. `org:tenstorrent label:bounty`). Filters by niche (`languages`),
   `min_amount` and `max_age_days`, then scores
   `amount / (1 + competitors) × freshness × trust`.
2. **Publish** — opens an issue on this board (`bounty`, `lang:<x>`, `open`)
   ...
