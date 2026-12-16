# TOOLING — les 15 outils du BOUNTY-BROKER

Tout est installé dans `D:\CHERRY STUDIO\tools` (jamais dans `C:`).
Les serveurs MCP sont enregistrés dans Cherry Studio et liés à l'agent BOUNTY-BROKER.
Les skills sont dans `Data\Skills` (Cherry) et activées pour l'agent.

## 1. Serveurs MCP (Cherry Studio)

| Nom | Commande | Rôle | Quand l'utiliser |
|---|---|---|---|
| `github-mcp` | `tools\bin\gh-mcp\github-mcp-server.exe stdio` | MCP GitHub officiel (46 outils) | Lire/écrire issues, PR, reviews, Actions sans curl |
| `playwright-mcp` | `node D:\npm\node_modules\@playwright\mcp\cli.js` | Navigateur piloté | Actions UI GitHub (commenter, créer une PR) |
| `context7` | `node ...\@upstash\context7-mcp\dist\index.js` | Docs à jour des librairies | Vérifier une API ttnn / pytest / GitHub |
| `serena` | `tools\venv\Scripts\serena.exe start-mcp-server --context ide-assistant --agent-interface tools --project D:\BOUNTY-BROKER` | Recherche sémantique de code (21 outils) | Trouver le symbole/fichier à patcher dans tt-metal |
| `git-mcp` | `tools\venv-mcp\Scripts\mcp-server-git.exe --repository D:\BOUNTY-BROKER` | Git (status, diff, log, commit) | Inspecter l'état du dépôt |
| `fetch-mcp` | `tools\venv-mcp\Scripts\mcp-server-fetch.exe` | Page web → markdown | Lire une page de doc ou une issue |
| `time-mcp` | `tools\venv-mcp\Scripts\mcp-server-time.exe` | Heure, conversions | Calculer les délais (rappels 6 h/48 h) |
| `memory-mcp` | `node ...\@modelcontextprotocol\server-memory\dist\index.js` | Graphe de connaissances | Mémoriser des faits entre sessions |
| `sequential-thinking` | `node ...\@modelcontextprotocol\server-sequential-thinking\dist\index.js` | Raisonnement étape par étape | Débogage complexe |

## 2. Skills (Cherry)

- `systematic-debugging` — méthode de débogage avant de proposer un fix.
- `test-driven-development` — écrire le test avant le code.
- `verification-before-completion` — vérifier avant de dire « c'est fini ».
- `requesting-code-review` / `receiving-code-review` — demander et traiter une review.
- `writing-plans` / `executing-plans` — planifier puis exécuter.
- `finishing-a-development-branch` — finir proprement une branche.
- `mcp-builder` — construire un serveur MCP.
- `webapp-testing` — tester une webapp avec Playwright.

## 3. Outils en ligne de commande

| Outil | Chemin | Rôle |
|---|---|---|
| `pr-agent` | `tools\venv\Scripts\pr-agent.exe` | Relit notre PR avant publication (`pr-agent --pr_url=<url> review`) |
| `sweagent` | `tools\venv\Scripts\sweagent.exe` | Résout une issue seul (premier jet) |
| `swebench` | `tools\venv\Scripts\swebench.exe` | Benchmark de résolution d'issues |
| `serena` | `tools\venv\Scripts\serena.exe` | CLI + MCP de recherche sémantique |
| `reviewdog` | `tools\bin\reviewdog\reviewdog.exe` | Review automatique via linters |
| `danger` | `D:\npm\danger` | Règles de PR (« tu as oublié… ») |
| `ast-grep` | `D:\npm\ast-grep` (alias `sg`) | Recherche/remplacement structurel de code |
| `bounty-radar` | `node D:\CHERRY STUDIO\tools\repos\bounty-radar\dist\cli.js --min 50 --json` | Agrège les primes GitHub (Algora, labels, titres) ; ses requêtes sont aussi dans `config.json` → tournent toutes les 5 min via le ticker |
| `tg_decisions.py` | `python tools/tg_decisions.py ask "question" "opt1" "opt2"` / `poll` / `list` | Questions à boutons à Dima sur Telegram ; `poll` lit la réponse (bouton ou texte) et la stocke dans `state/decisions.json` |

## 4. GitHub Actions

- `actions/stale` — `.github/workflows/stale.yml` : marque `stale` après 45 j, ferme après 59 j, exempte `claimed`.
- `kodiak` — app GitHub (auto-merge) : déjà couvert par `merge.py` + `auto-merge`.
- `claude-code-action` — nécessite un secret `ANTHROPIC_API_KEY` (non configuré).

## 5. Ordre d'utilisation dans le travail

1. **Trouver** : `bounty-radar` + `bounty-scan` (workflow).
2. **Comprendre** : `serena` (symboles) + `context7` (docs) + `github-mcp` (issue, PR liées).
3. **Coder** : `ast-grep` pour un patch ciblé, `test-driven-development` pour le test.
4. **Vérifier** : `systematic-debugging`, `verification-before-completion`, `pr-agent review`.
5. **Publier** : `playwright-mcp` (UI GitHub) ou `github-mcp`.
6. **Suivre** : `github-mcp` (reviews, CI), `time-mcp` (délais), `memory-mcp` (faits).
