# BOUNTY-BROKER

Courtier de primes open-source automatisé : scanne GitHub, score les primes, publie les meilleures sur le board et sur Discord, gère les `/claim` et réclame une commission de 10 %.

## Fonctionnement

1. **Scan** (`bot.py`) — recherche les issues ouvertes avec les labels `bounty`, `💎 Bounty`, `bounty-available`, filtre par niche (`languages`) et montant (`min_amount`), score `montant / (1 + concurrence) × fraîcheur`.
2. **Publication** — crée une issue sur le board `digitopia376-sketch/bounty-board` (labels `bounty`, `lang:<x>`, `open`) et poste sur Discord (webhook).
3. **Réclamation** (`claim.py`) — sur commentaire `/claim` : assigne le dev, pose le label `claimed`, poste le montant de la commission et l'adresse de paiement crypto (USDT BEP20).
4. **Règlement** (`sync_claimed` dans `bot.py`) — quand l'issue d'origine est fermée : label `solved`, clôture, commission due.
5. **Dédup** — `state/seen.json` (id d'issue source → n° du board), `state/repos.json` (cache langage).

## Fichiers

| Fichier | Rôle |
|---|---|
| `bot.py` | scan, scoring, publication board + Discord, réparation des labels, sync des primes réglées |
| `claim.py` | traitement des `/claim` |
| `solve.py` | brouillon de patch via GitHub Models (gratuit) |
| `config.json` | queries, `min_amount`, `languages`, `commission_rate`, `payment_network`, `board_url` |
| `state/` | état persistant commité par le workflow |
| `.github/workflows/bounty.yml` | `bounty-scan` : cron `*/30 * * * *` + `workflow_dispatch` |
| `.github/workflows/claim.yml` | `bounty-claim` : `issue_comment` `/claim` |
| `tests/` | tests pytest (bot + claim) |

## Secrets GitHub requis

| Secret | Usage |
|---|---|
| `PAYMENT_LINK` | adresse de paiement de la commission (USDT BEP20) |
| `DISCORD_WEBHOOK_URL` | webhook Discord pour les nouvelles primes |

## Lancer en local

```bash
pip install -r requirements.txt
export GITHUB_TOKEN=...        # token avec droits issues:write sur le board
export BOARD_REPO=digitopia376-sketch/bounty-board
python bot.py
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Configuration

`config.json` :

```json
{
  "queries": ["label:bounty state:open is:issue", "..."],
  "min_amount": 50,
  "languages": ["Python", "Rust", "Go", "TypeScript", "JavaScript"],
  "commission_rate": 0.1,
  "board_url": "https://github.com/digitopia376-sketch/bounty-board"
}
```
