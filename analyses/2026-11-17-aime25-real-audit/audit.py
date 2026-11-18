#!/usr/bin/env python3
"""A 档审计：aime25-real 数据的三个可判读数 + anchor 编码无效性证明。

复算命令（逐字，从仓库根运行）:
    PYTHONPATH=tools python3 analyses/2026-11-17-aime25-real-audit/audit.py

输出: analyses/2026-11-17-aime25-real-audit/audit.json（全量数字）
      + stdout 的 Markdown 表（保存到同目录 audit.log）
"""
import json, re, collections, statistics, hashlib, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path("data/aime25-real")
OUT = HERE / "audit.json"
BOX = re.compile(r"\\boxed\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}")

def boxed(ans: str):
    """取最后一个 \\boxed{} 里的数值；非数值则返回归一文本。"""
    m = BOX.findall(ans or "")
    if not m:
        return None
    raw = m[-1]
    nums = re.findall(r"\d+", raw)
    return nums[-1] if nums else raw.strip()

def load(name):
    return [json.loads(l) for l in (DATA/name).read_text().splitlines() if l.strip()]

trajs, steprows, anchor_rows = load("trajectories.jsonl"), load("steprows.jsonl"), load("anchor_rows.jsonl")

# ---------- 读数 1：每题 8 样本的答案分布（自一致性） ----------
by_q = collections.defaultdict(list)
for t in trajs:
    by_q[t["q"]].append(t)
per_q = []
for q, ts in by_q.items():
    vals = [boxed(t["a"]) for t in ts]
    c = collections.Counter(vals)
    top, topn = c.most_common(1)[0]
    per_q.append({
        "question": q,
        "n_samples": len(vals),
        "n_unique": len(c),
        "majority_answer": top,
        "majority_share": round(topn/len(vals), 4),
        "distribution": dict(c),
    })
per_q.sort(key=lambda r: (r["n_unique"], r["majority_share"]))
shares = [r["majority_share"] for r in per_q]
consistency = {
    "n_questions": len(per_q),
    "unanimous_questions": sum(1 for r in per_q if r["n_unique"] == 1),
    "questions_with_full_split": sum(1 for r in per_q if r["n_unique"] == r["n_samples"]),
    "majority_share_mean": round(statistics.mean(shares), 4),
    "majority_share_median": round(statistics.median(shares), 4),
    "majority_share_min": round(min(shares), 4),
    "n_unique_hist": dict(sorted(collections.Counter(r["n_unique"] for r in per_q).items())),
}

# ---------- 读数 2：is_correct 的语义 ----------
by_id = collections.defaultdict(list)
for s in steprows:
    by_id[str(s["trajectory_id"])].append(s)
corr_steps = [s for s in steprows if s["is_correct"]]
traj_has_true = sum(1 for k, v in by_id.items() if any(s["is_correct"] for s in v))
corr_with_boxed = sum(1 for s in corr_steps if "\\boxed" in (s["step_text"] or ""))
# 分叉题：每条轨迹是否都有 is_correct=True（若都有 → 不随答案对错变化）
divergent_all_true = []
for q, ts in by_q.items():
    vals = [boxed(t["a"]) for t in ts]
    if len(set(vals)) == 1:
        continue
    for t in ts:
        ss = by_id[f"aime25-t{t['convo_idx']}"]
        divergent_all_true.append(sum(1 for s in ss if s["is_correct"]) >= 1)
is_correct_semantics = {
    "n_steps": len(steprows),
    "n_is_correct_true": len(corr_steps),
    "is_correct_true_rate": round(len(corr_steps)/len(steprows), 6),
    "n_trajectories": len(by_id),
    "trajectories_with_at_least_one_true": traj_has_true,
    "is_correct_steps_containing_boxed": corr_with_boxed,
    "is_correct_steps_containing_boxed_share": round(corr_with_boxed/max(len(corr_steps),1), 4),
    "divergent_question_trajectories_with_true": f"{sum(divergent_all_true)}/{len(divergent_all_true)}",
}

# ---------- 读数 3：anchor 恒 0 的结构性证明 ----------
def is_anchored(steps, correct, frac=0.20, radius=0):
    if len(steps) < 3:
        return False
    k = max(2, int(len(steps)*frac))
    for i in range(min(k, len(steps)-1)):
        if steps[i] in correct:
            continue
        if all(abs(s-steps[i]) <= radius for s in steps[i+1:]):
            return True
    return False

keep = [r for r in anchor_rows if len(r["steps"]) >= 3]
n_anch = sum(is_anchored(r["steps"], set(r["correct"])) for r in keep)
n_anch_inv = sum(is_anchored([1-s for s in r["steps"]], {1-s for s in r["correct"]}) for r in keep)
one_after_k = sum(
    1 for r in keep
    if any(x == 1 for x in r["steps"][max(2, int(len(r["steps"])*0.20)):])
)
anchor_proof = {
    "n_rows": len(anchor_rows),
    "n_effective_len_ge_3": len(keep),
    "n_anchored": n_anch,
    "anchor_rate": round(n_anch/len(keep), 6),
    "n_anchored_with_inverted_bits": n_anch_inv,
    "rows_with_1_after_first_20pct": f"{one_after_k}/{len(keep)}",
    "state_alphabet": sorted({s for r in anchor_rows for s in r["steps"]}),
    "correct_field_values": sorted({c for r in anchor_rows for c in r["correct"]}),
    "len_hist_head": dict(sorted(collections.Counter(len(r["steps"]) for r in anchor_rows).items())[:6]),
}

# ---------- 读数 4：trajectory 三项指标的语义方向 ----------
import importlib
sys.path.insert(0, "tools")
from lhr_tools.metrics.trajectory import per_step_reliability, snowball_rate, context_drag
seqs = [r["steps"] for r in anchor_rows]
inv = [[1-s for s in seq] for seq in seqs]
traj_semantics = {
    "as_is": {
        "mean_per_step_reliability": round(statistics.mean(per_step_reliability(s) for s in seqs), 6),
        "snowball_rate": round(snowball_rate(seqs), 6),
        "context_drag": round(context_drag(seqs), 6),
    },
    "inverted_1_means_error": {
        "mean_per_step_reliability": round(statistics.mean(per_step_reliability(s) for s in inv), 6),
        "snowball_rate": round(snowball_rate(inv), 6),
        "context_drag": round(context_drag(inv), 6),
    },
    "recorded_in_file": json.loads((DATA/"trajectory_result.json").read_text()),
}

out = {
    "input_sha256": {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        for p in sorted(DATA.glob("*.jsonl"))
    },
    "consistency": consistency,
    "is_correct_semantics": is_correct_semantics,
    "anchor_proof": anchor_proof,
    "trajectory_semantics": traj_semantics,
    "per_question": per_q,
}
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2))

print("== 输入指纹 (sha256[:16]) ==")
for k, v in out["input_sha256"].items():
    print(f"  {k:<24} {v}")
print("\n== 读数1 自一致性 ==")
for k, v in consistency.items():
    print(f"  {k:<28} {v}")
print("\n== 读数2 is_correct 语义 ==")
for k, v in is_correct_semantics.items():
    print(f"  {k:<44} {v}")
print("\n== 读数3 anchor 结构性证明 ==")
for k, v in anchor_proof.items():
    print(f"  {k:<32} {v}")
print("\n== 读数4 trajectory 语义方向 ==")
for grp, d in traj_semantics.items():
    print(f"  [{grp}]")
    for k, v in d.items():
        print(f"    {k:<32} {v}")
print("\n== 每题答案分布（按唯一数升序）==")
print("| 唯一/样本 | 多数票占比 | 多数答案 |")
print("|---|---|---|")
for r in per_q:
    print(f"| {r['n_unique']}/{r['n_samples']} | {r['majority_share']:.3f} | {str(r['majority_answer'])[:12]} |")
print(f"\nJSON → {OUT}")
