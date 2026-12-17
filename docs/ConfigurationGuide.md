# Configuration Guide

> This guide explains how to configure the Bounty‑Broker system. It is available in **English** and **Simplified Chinese**.

---

## 1. Overview

The Bounty‑Broker is a fully serverless solution that runs on GitHub Actions. It requires a few environment variables and a minimal `config.json` file to operate.

---

## 2. Environment Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `GITHUB_TOKEN` | Personal access token with **repo** scope. | `ghp_XXXXXXXXXXXXXXXXXXXX` |
| `BOARD_REPO` | Repository where the bounty board issues are created (e.g., `digitopia376-sketch/bounty-board`). | `digitopia376-sketch/bounty-board` |
| `TELEGRAM_BOT_TOKEN` *(optional)* | Bot token for Telegram notifications. | `123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11` |
| `TELEGRAM_CHAT_ID` *(optional)* | Chat ID to send notifications to. | `-1001234567890` |
| `PAYMENT_LINK` *(optional)* | Base URL for the payment portal. | `https://pay.example.com` |
| `CLAIM_TOKEN` *(optional)* | Token used by the claim workflow; defaults to `GITHUB_TOKEN` if omitted. | `ghp_XXXXXXXXXXXXXXXXXXXX` |
| `BINANCE_PAY_ID` *(optional)* | Binance Pay ID for USDT payments. | `1234567890` |
| `PAYMENT_URL` *(optional)* | Full URL for the payment page. | `https://pay.example.com/checkout` |

> **Tip:** Store these variables in the *Repository secrets* section of GitHub.

---

## 3. `config.json`

The `config.json` file controls the scanning behaviour. Below is a minimal example:

```json
{
  "orgs": ["NoFxAiOS"],
  "languages": ["Go", "Python"],
  "min_amount": 50,
  "max_age_days": 30,
  "binance_pay_id": "1234567890",
  "payment_url": "https://pay.example.com/checkout"
}
```

### Field Descriptions

| Key | Type | Description |
|-----|------|-------------|
| `orgs` | array of strings | GitHub organizations to scan. |
| `languages` | array of strings | Programming languages to filter by. |
| `min_amount` | integer | Minimum bounty amount to consider. |
| `max_age_days` | integer | Maximum age of an issue (in days) to be eligible. |
| `binance_pay_id` | string | Binance Pay identifier for USDT transactions. |
| `payment_url` | string | URL that users will be redirected to for payment. |

---

## 4. Running the Bot Locally

The bot can be executed locally for debugging:

```bash
# Install dependencies
pip install -r requirements.txt

# Export required environment variables
export GITHUB_TOKEN=ghp_XXXXXXXXXXXXXXXXXXXX
export BOARD_REPO=digitopia376-sketch/bounty-board

# Run the bot
python bot.py
```

The bot will output logs to stdout and create/update the `state/` directory.

---

## 5. Claim Workflow

When a user comments `/claim #<issue_number>` on a bounty board issue, the claim workflow will:

1. Verify the bounty is still available.
2. Assign the issue to the claimant.
3. Post a confirmation comment.
4. Create a pull request template for the bounty solution.

The claim process is fully automated via GitHub Actions (`.github/workflows/claim.yml`).

---

## 6. FAQ

**Q:** *How do I add a new language to scan?*
**A:** Add the language name to the `languages` array in `config.json`.

**Q:** *Where can I see the broker fee?*
**A:** The fee is tracked in the `state/seen.json` file and reported in the `bounty.yml` workflow.

---

## 7. Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|--------------|-----|
| Bot fails to run | Missing `GITHUB_TOKEN` | Add the token to repo secrets. |
| No issues are published | `config.json` filters too strict | Relax `min_amount` or `max_age_days`. |
| Claims are not assigned | Claim workflow not triggered | Ensure `.github/workflows/claim.yml` is present and enabled. |

---

## 8. Contributing

Feel free to open an issue or pull request to improve this guide. All contributions are welcome!

---

## 9. 中文说明

以下内容为中文版本，供不熟悉英文的用户参考。

---

### 1. 概述

Bounty‑Broker 是一个完全无服务器的解决方案，运行在 GitHub Actions 上。它需要几个环境变量和一个最小的 `config.json` 文件来运行。

---

### 2. 环境变量

| 变量 | 描述 | 示例 |
|------|------|------|
| `GITHUB_TOKEN` | 具有 **repo** 范围的个人访问令牌。 | `ghp_XXXXXXXXXXXXXXXXXXXX` |
| `BOARD_REPO` | 创建赏金板问题的仓库（例如 `digitopia376-sketch/bounty-board`）。 | `digitopia376-sketch/bounty-board` |
| `TELEGRAM_BOT_TOKEN` *(可选)* | Telegram 通知的机器人令牌。 | `123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11` |
| `TELEGRAM_CHAT_ID` *(可选)* | 发送通知的聊天 ID。 | `-1001234567890` |
| `PAYMENT_LINK` *(可选)* | 付款门户的基础 URL。 | `https://pay.example.com` |
| `CLAIM_TOKEN` *(可选)* | 申领工作流使用的令牌；如果省略则默认使用 `GITHUB_TOKEN`。 | `ghp_XXXXXXXXXXXXXXXXXXXX` |
| `BINANCE_PAY_ID` *(可选)* | Binance Pay 的 USDT 付款 ID。 | `1234567890` |
| `PAYMENT_URL` *(可选)* | 完整的付款页面 URL。 | `https://pay.example.com/checkout` |

> **提示：** 将这些变量存储在 GitHub 仓库的 *Repository secrets* 部分。

---

### 3. `config.json`

`config.json` 文件控制扫描行为。以下是一个最小示例：

```json
{
  "orgs": ["NoFxAiOS"],
  "languages": ["Go", "Python"],
  "min_amount": 50,
  "max_age_days": 30,
  "binance_pay_id": "1234567890",
  "payment_url": "https://pay.example.com/checkout"
}
```

#### 字段说明

| 键 | 类型 | 描述 |
|---|------|------|
| `orgs` | 字符串数组 | 要扫描的 GitHub 组织。 |
| `languages` | 字符串数组 | 按编程语言过滤。 |
| `min_amount` | 整数 | 最小赏金金额。 |
| `max_age_days` | 整数 | 赏金问题的最大年龄（天）。 |
| `binance_pay_id` | 字符串 | Binance Pay 的 USDT 付款 ID。 |
| `payment_url` | 字符串 | 用户将被重定向到的付款页面 URL。 |

---

### 4. 本地运行 Bot

可以在本地执行 Bot 进行调试：

```bash
# 安装依赖
pip install -r requirements.txt

# 导出必需的环境变量
export GITHUB_TOKEN=ghp_XXXXXXXXXXXXXXXXXXXX
export BOARD_REPO=digitopia376-sketch/bounty-board

# 运行 Bot
python bot.py
```

Bot 将把日志输出到 stdout，并创建/更新 `state/` 目录。

---

### 5. 申领工作流

当用户在赏金板问题上评论 `/claim #<issue_number>` 时，申领工作流将：

1. 验证赏金仍可用。
2. 将问题分配给申领者。
3. 发布确认评论。
4. 创建赏金解决方案的 PR 模板。

申领过程完全通过 GitHub Actions 自动化（`.github/workflows/claim.yml`）。

---

### 6. 常见问题

**问：** *如何添加新的语言进行扫描？*
**答：** 在 `config.json` 的 `languages` 数组中添加语言名称。

**问：** *在哪里可以看到经纪人费用？*
**答：** 费用在 `state/seen.json` 文件中跟踪，并在 `bounty.yml` 工作流中报告。

---

### 7. 故障排除

| 症状 | 可能原因 | 解决方案 |
|------|----------|----------|
| Bot 无法运行 | 缺少 `GITHUB_TOKEN` | 将令牌添加到仓库密钥。 |
| 没有发布问题 | `config.json` 过滤过于严格 | 放宽 `min_amount` 或 `max_age_days`。 |
| 申领未被分配 | 申领工作流未触发 | 确保 `.github/workflows/claim.yml` 存在并已启用。 |

---

### 8. 贡献

欢迎打开 issue 或 pull request 来改进此指南。所有贡献都受到欢迎！

---