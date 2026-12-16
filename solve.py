#!/usr/bin/env python3
# bounty-broker/solve.py — brouillon de patch via GitHub Models (gratuit, rate-limité)
import os
import sys

import requests

API = "https://api.github.com"
TOKEN = os.environ["GITHUB_TOKEN"]
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"}


def main():
    issue_url = sys.argv[1]
    issue = requests.get(issue_url.replace("https://github.com/", f"{API}/repos/"), headers=HEADERS, timeout=30).json()
    prompt = (
        "Tu es un contributeur open-source. Propose un patch minimal pour cette issue.\n"
        f"Titre : {issue['title']}\n\n{issue.get('body') or ''}\n\n"
        "Réponds en Markdown : cause probable, puis diff unifié."
    )
    response = requests.post(
        "https://models.github.ai/inference/chat/completions",
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        json={"model": "openai/gpt-4o-mini", "messages": [{"role": "user", "content": prompt}]},
        timeout=60,
    )
    response.raise_for_status()
    patch = response.json()["choices"][0]["message"]["content"]
    print(patch)


if __name__ == "__main__":
    main()
