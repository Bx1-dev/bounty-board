# BOUNTY-BROKER

Courtier de primes open-source, 100 % automatisé, coût 0 €.
Scanne les bounties GitHub, les score, les publie sur ton board + Discord, gère les `/claim` et réclame la commission de 10 %.

## Architecture

```
cron 30 min → bot.py → cherche bounties → crée issue sur le board + poste Discord
dev commente /claim → claim.py → assigne + label claimed + lien commission
cron → bot.py (sync) → issue d'origine fermée ? → label solved + clôture
```

## Fichiers

| Fichier | Rôle |
|---|---|
| `bot.py` | scan, scoring, publication, sync des primes réglées |
| `claim.py` | attribution d'une prime sur `/claim` |
| `solve.py` | brouillon de patch via GitHub Models (bonus, gratuit) |
| `config.json` | requêtes, montant minimum, langages, taux de commission |
| `.github/workflows/bounty.yml` | cron toutes les 30 min + commit de `state/` |
| `.github/workflows/claim.yml` | déclenché par les commentaires `/claim` |
| `AGENTS.md` | prompt master de l'agent BOUNTY-BROKER |
| `.ecc/` | mémoire projet ECC |

## Mise en route (5 minutes)

1. Crée un repo GitHub public `bounty-board` et pousse ce dossier dedans.
2. Settings → Secrets → Actions :
   - `DISCORD_WEBHOOK_URL` — webhook d'un salon Discord (gratuit)
   - `PAYMENT_LINK` — lien Stripe Payment Link ou Gumroad (gratuit à créer)
3. Actions → active les workflows. Le premier scan part dans les 30 min.
4. Teste : commente `/claim` sur une issue du board → elle s'assigne, se labelle, répond.
5. Ajuste la niche dans `config.json` (`languages`, `min_amount`, `queries`).

## Ce qui est automatisé

Collecte, scoring, publication, diffusion, attribution, détection de prime réglée, clôture.
Ce qui reste à toi : choisir la niche et encaisser.

## Lancer en local

```powershell
pip install -r requirements.txt
$env:GITHUB_TOKEN = "ghp_..."
$env:BOARD_REPO = "TON_USER/bounty-board"
python bot.py
```
