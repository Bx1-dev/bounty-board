#!/usr/bin/env python3
"""Résout un conflit de rebase sur state/*.json : union des clés, la version rejouée gagne.

Appelé par le workflow bounty-scan quand `git pull --rebase origin main` bute sur un conflit
(scan et réveil manuel ont écrit dans state/seen.json au même moment). Pendant un rebase,
l'index porte deux blobs par fichier en conflit : :2: = la branche distante (main), :3: = le
commit local qu'on rejoue. On fusionne les deux dictionnaires de premier niveau (union des
clés, la version locale gagne à clé égale) puis on ré-écrit le fichier résolu.

Code de sortie 1 si un fichier n'est pas un JSON exploitable (le workflow échouera alors
comme avant : pas de perte silencieuse).
"""

import json
import subprocess
from pathlib import Path


def stage_blob(stage, path):
    res = subprocess.run(["git", "show", f":{stage}:{path}"], capture_output=True, text=True)
    return res.stdout if res.returncode == 0 and res.stdout.strip() else None


def merge(remote, local):
    """Union de deux états ; `local` (commit rejoué) gagne à clé égale.

    À clé égale dont les deux valeurs sont des dicts, on fusionne champ par champ : un champ
    présent seulement côté distant (ex. `verdict` posé à la main) n'est pas écrasé par le
    snapshot plus ancien du scan.
    """
    if isinstance(remote, dict) and isinstance(local, dict):
        merged = dict(remote)
        for key, value in local.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                sub = dict(merged[key])
                sub.update(value)
                merged[key] = sub
            else:
                merged[key] = value
        return merged
    return local if local is not None else remote


def conflicted_state_files():
    out = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=U"], capture_output=True, text=True
    ).stdout
    return [line for line in out.splitlines() if line.startswith("state/") and line.endswith(".json")]


def main():
    files = conflicted_state_files()
    for path in files:
        remote_raw = stage_blob(2, path)
        local_raw = stage_blob(3, path)
        try:
            remote = json.loads(remote_raw) if remote_raw else {}
            local = json.loads(local_raw) if local_raw else {}
        except json.JSONDecodeError as exc:
            print(f"merge_state: {path} illisible — {exc}")
            return 1
        Path(path).write_text(json.dumps(merge(remote, local), indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"merge_state: {path} fusionné (union des clés)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
