import importlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def load_merge_state():
    import merge_state

    importlib.reload(merge_state)
    return merge_state


def test_merge_union_garde_les_deux_cotes_et_le_local_gagne():
    ms = load_merge_state()
    remote = {"1": {"board": 1, "notes": "remote"}, "2": {"board": 2}}
    local = {"1": {"board": 1, "notes": "local"}, "3": {"board": 3}}
    merged = ms.merge(remote, local)
    assert set(merged) == {"1", "2", "3"}
    assert merged["1"]["notes"] == "local"
    assert merged["2"] == {"board": 2}


def test_merge_tolere_une_partie_absente():
    ms = load_merge_state()
    assert ms.merge({}, None) == {}
    assert ms.merge(None, {"a": 1}) == {"a": 1}


def test_rearm_ticker_importe_gh_quand_lance_en_script():
    env = {**os.environ, "GITHUB_TOKEN": "x", "BOARD_REPO": "owner/board"}
    code = (
        "import sys; sys.path = [p for p in sys.path if p not in ('', '.')]; "
        "sys.path.insert(0, 'tools'); import rearm_ticker; print('IMPORT-OK')"
    )
    res = subprocess.run(
        [sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True, env=env, timeout=60
    )
    assert "IMPORT-OK" in res.stdout, res.stderr


def test_merge_union_imbriquee_preserve_le_champ_distant():
    ms = load_merge_state()
    remote = {"1": {"board": 133, "verdict": "rejected", "verdict_reason": "digest"}}
    local = {"1": {"board": 133, "commission": 10.0}}
    merged = ms.merge(remote, local)
    assert merged["1"] == {"board": 133, "verdict": "rejected", "verdict_reason": "digest", "commission": 10.0}
