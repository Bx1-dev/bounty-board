# Contribuer à BOUNTY-BROKER

## Réclamer une prime

1. Choisis une issue du board avec le label `bounty` (et pas encore `claimed`).
2. Commente `/claim` sur l'issue — ou ouvre une PR dont le corps contient `/claim #<numéro>` (et `Closes #<numéro>`).
3. Le bot répond avec le montant de la commission (10 %) et l'adresse de paiement (USDT BEP20).

Une seule prime par réclamant à la fois : le **premier réclamant** reste propriétaire de la prime.

## Ouvrir une PR

- Le corps de la PR doit contenir `Closes #<numéro>` (ferme l'issue au merge) et `/claim #<numéro>`.
- La PR doit être **mergeable clean** et les tests CI (`tests`) **verts**.
- Le bot fusionne automatiquement la PR du réclamant dès que ces conditions sont réunies.

## Qualité

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -m pytest -q tests/test_bot.py tests/test_claim.py tests/test_merge.py tests/test_watchdog.py
```

- Lint : `ruff` (config `ruff.toml`), bloquant en CI.
- Tests : pytest — les tests du board uniquement (les tests des dépôts sources peuvent nécessiter torch/ttnn).

## Paiement de la commission

- 10 % de la prime, en **USDT BEP20** (adresse fournie par le bot dans le commentaire `/claim`).
- Poste le hash de la transaction (`0x…`, 64 caractères hex) en commentaire sur l'issue du board : le bot vérifie le paiement on-chain (BSC) et marque la commission `verified`.
- Sans paiement sous 24 h, le bot poste un rappel.
