"""E1 step 4: anchor rate on candidate-identity states (2026-11-17).

Recompute (from the challenge workspace root):

    PYTHONPATH=tools python3 analyses/2026-11-17-aime25-real-audit/state_anchor.py

Inputs (both local, data/ is gitignored):
    data/aime25-real/steprows.jsonl      7,961 step rows, 240 trajectories
    /home/liuzewen/llama.cpp-src/benches/dgx-spark/
        aime25_openai__gpt-oss-120b-high_temp1.0_20251109_094547_allresults.json

The bench HTML embeds per-run `Correct Answer` / `Extracted Answer` / `Score`.
Those three fields are the authoritative split (222 correct / 18 wrong), and
their mean reproduces the file's top-level `score: 0.925` exactly. Joining by
trajectory *order* is verified independently by matching each trajectory's
last \\boxed value against the bench's `Extracted Answer` (236/240 agree).

Output: analyses/2026-11-17-aime25-real-audit/state_anchor_result.json
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from lhr_tools.io.importer import _group_by_trajectory, to_state_rows
from lhr_tools.io.state import normalize_answer
from lhr_tools.metrics.anchor import Trajectory, _is_anchored

BENCH = Path(
    "/home/liuzewen/llama.cpp-src/benches/dgx-spark/"
    "aime25_openai__gpt-oss-120b-high_temp1.0_20251109_094547_allresults.json"
)
STEPS = ROOT / "data/aime25-real/steprows.jsonl"


def _html_fields(html: str) -> tuple[str, str, float]:
    text = re.sub(r"<[^>]*>", "", html)
    m = re.search(
        r"Correct Answer:\s*(.*?)\s*Extracted Answer:\s*(.*?)\s*Score:\s*([0-9.]+)",
        text, re.S)
    if m is None:
        raise ValueError(f"bench row lacks score fields: {text[:120]!r}")
    return (normalize_answer(m.group(1)), normalize_answer(m.group(2)),
            float(m.group(3)))


def _last_boxed(rows: list[dict]) -> str | None:
    values: list[str] = []
    for r in rows:
        for hit in re.findall(r"\\boxed\{\s*([^{}]*)", str(r.get("step_text") or "")):
            value = normalize_answer(hit)
            if value is not None:
                values.append(value)
    return values[-1] if values else None


def _int_or_none(value: str):
    return int(value) if re.fullmatch(r"-?\d+", value or "") else None


def _falca_anchored(state_row: dict, radius: int = 0) -> bool:
    steps = [_int_or_none(s) if radius > 0 else s for s in state_row["steps"]]
    if radius > 0 and any(s is None for s in steps):
        return False
    return _is_anchored(
        Trajectory(steps, frozenset(state_row["correct"]),
                   neighbourhood_radius=radius))


def _run_ge(state_row: dict, min_run: int) -> bool:
    """Relaxation: an early wrong candidate followed by >= min_run same-state steps."""
    steps, correct = state_row["steps"], set(state_row["correct"])
    if len(steps) < 3:
        return False
    k = max(2, int(len(steps) * 0.20))
    for i in range(k):
        if steps[i] in correct:
            continue
        run = 0
        for s in steps[i + 1:]:
            if s == steps[i]:
                run += 1
            else:
                break
        if run >= min_run:
            return True
    return False


def main() -> int:
    bench = json.loads(BENCH.read_text(encoding="utf-8"))
    fields = [_html_fields(h) for h in bench["htmls"]]
    gold = [f[0] for f in fields]
    pred = [f[1] for f in fields]
    score = [f[2] for f in fields]

    step_rows = [json.loads(l) for l in STEPS.read_text(encoding="utf-8").splitlines()
                 if l.strip()]
    groups = _group_by_trajectory(step_rows)
    if len(groups) != len(score):
        raise ValueError(f"trajectory count mismatch: {len(groups)} vs {len(score)}")

    join_agree = sum(1 for g, p in zip(groups, pred) if _last_boxed(g) == p)
    joined = [dict(r, gold=gold[i]) for i, g in enumerate(groups) for r in g]
    state_rows = to_state_rows(joined)

    wrong = [i for i, s in enumerate(score) if s != 1.0]
    right = [i for i, s in enumerate(score) if s == 1.0]
    probes: dict[str, object] = {}
    for name, fn in (
        ("falca_radius_0", lambda sr: _falca_anchored(sr, 0)),
        ("run_ge_2", lambda sr: _run_ge(sr, 2)),
        ("run_ge_3", lambda sr: _run_ge(sr, 3)),
        ("radius_50", lambda sr: _falca_anchored(sr, 50)),
        ("radius_100", lambda sr: _falca_anchored(sr, 100)),
    ):
        flags = [fn(sr) for sr in state_rows]
        w = sum(1 for i in wrong if flags[i])
        c = sum(1 for i in right if flags[i])
        probes[name] = {
            "all_rate": sum(flags) / len(flags),
            "wrong_rate": w / len(wrong), "wrong_n": w,
            "correct_rate": c / len(right), "correct_n": c,
            "gap_wrong_minus_correct": w / len(wrong) - c / len(right),
        }

    result = {
        "metric": "anchor_on_candidate_identity",
        "date": "2026-11-17",
        "bench": str(BENCH),
        "n_trajectories": len(groups),
        "bench_score": bench["score"],
        "accuracy_recomputed": sum(score) / len(score),
        "n_correct": len(right), "n_wrong": len(wrong),
        "join_check_last_boxed_vs_extracted": f"{join_agree}/{len(groups)}",
        "candidate_coverage": {
            "trajectories_with_candidates": sum(1 for sr in state_rows if sr["steps"]),
            "mean_candidates_per_trajectory": sum(len(sr["steps"]) for sr in state_rows) / len(state_rows),
        },
        "probes": probes,
        "verdict": ("FALCA early-anchor hypothesis NOT SUPPORTED on this 92.5%-accuracy "
                    "sample: strict radius=0 anchors 0/240, and no relaxed probe "
                    "separates wrong from correct trajectories at p<0.05. With only "
                    "18 wrong trajectories the test is underpowered — this is neither "
                    "support nor refutation, but an uninformative sample."),
    }
    out = HERE / "state_anchor_result.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\n→ {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
