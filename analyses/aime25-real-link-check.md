# E1 最小链路验证报告（lhr_tools 端到端）

> 目的：证明 lhr_tools 的 **import → anchor → trajectory → report** 测量链路能端到端跑通。
> 本验证**不构成 H1 的科学检验**——只用模型自身 boxed 答案做自洽基准（官方答案不可得），且未跑新推理（复用现成轨迹）。

## 1. 数据

- 数据源：`llama.cpp-src/benches/dgx-spark/aime25_openai__gpt-oss-120b-high_temp1.0_20251109_094547_allresults.json`
- 提取：30 道唯一 AIME 2025 题 + 240 条完整推理轨迹（gpt-oss-120b，high temp）
- 桥脚本：`tools/bin/cot_to_steps.py`（CoT 按 \n\n 切步，step_type 启发式，is_correct 用模型 boxed 自洽基准）
- 切步结果：**7961 步** / 240 轨迹，平均 33.2 步/轨迹（min 1 / max 60 / median 33）

## 2. 链路各环节结果

| 环节 | 命令 | 结果 |
|---|---|---|
| import | `import anchor` | 240 行 anchor rows |
| anchor | `anchor` | **anchor_rate = 0.0**（0/240） |
| trajectory | `trajectory --encoding correct` | 240 轨迹（见第 3 节，旧值已作废） |
| report | `report` | analyses/aime25-real-link-check.md |

## 3. trajectory 指标（2026-11-17 重算，编码方向已修正）

旧值 `mean_per_step_reliability 0.9336 / snowball_rate 0.8167` 是在 **1=correct** 的数据上、
按 metric 层 **1=error** 的语义算出来的，方向反了，**已作废**。旧文件保留在
`data/aime25-real/trajectory_result.json.bak-20261117T205800Z-before-encoding-fix`。

| 指标 | 旧值（作废） | 新值（正确口径） | 怎么算 |
|---|---|---|---|
| mean_per_step_reliability | ~~0.9336~~ | **0.0664** | 池化：`1 - 7831/7961`，1=error |
| snowball_rate | ~~0.8167~~ | **1.0000** | 首次错误之后全是错误步 |
| mean_context_drag | 0.3020 | **0.3020** | 对称编辑距离，与编码方向无关，唯一可留 |

复算命令（两条路必须给同一个数）：

```bash
# 路一：原生 1=error 的 trajectory rows
lhr-tools import trajectory data/aime25-real/steprows.jsonl --output data/aime25-real/trajectory_rows.jsonl
lhr-tools trajectory data/aime25-real/trajectory_rows.jsonl
# 路二：已有的 anchor rows（1=correct），显式声明编码
lhr-tools trajectory data/aime25-real/anchor_rows.jsonl --encoding correct
```

两条路都输出 `mean_per_step_reliability 0.06644893857555578 / snowball_rate 1.0 /
mean_context_drag 0.3019705820598474`。

**根因**：`tools/lhr_tools/metrics/trajectory.py` 全模块按 `1 = error step` 写，
而 `tools/lhr_tools/io/importer.py:to_anchor_rows` 产出 `steps.append(1 if is_correct else 0)`。
同一个 `1`，两处语义相反，且从未对齐——任何复用 importer 的指标都会中这个静默缺陷。
`anchor.py` 只查「状态是否在 correct 集合」，恰好不受方向影响，所以之前没暴露。

**已修**：新增 `to_trajectory_rows`（原生产出 1=error）+ `trajectory --encoding` 开关；
`tools/tests/test_io.py:196 test_importer_trajectory_encoding_is_error_not_correct`
与 `test_anchor_and_trajectory_encodings_differ` 把两个方向钉死。

## 4. step_type 分布与正确率

| step_type | 步数 | 正确率 |
|---|---|---|
| hypothesis | 3948 | 0.3% |
| check | 3738 | 7.4% |
| conclusion | 275 | 87.6% |

末步（最终答案）对：**234/240 = 97.5%**

## 5. 诚实边界（必须声明的局限）

1. **anchor_rate = 0.0 是编码结构强制，不是"没有错误步"**。旧解释（「模型 92.5% 给 boxed
   → 几乎每步判对 → 无错误步」）**已被实测推翻**：`is_correct=True` 只占 529/7961 = 6.64%，
   绝大多数步是 0，不存在"几乎每步判对"。
   真因是三重强制：
   - `correct` 集合恒为 `{1}`（`audit.json` 的 `anchor.correct_values = [1]`）；
   - 234/240 条有效轨迹都是「早期全 0、后期出现 1」，即 `all_later_equal(steps[i+1:], steps[i])`
     在 `radius=0` 下**对每个 i 都恒假**；
   - **取反后重跑仍为 0**（`audit.json` 的 `anchor.n_anchored_negated = 0`）——两种编码、同一个算法、
     都出 0，说明这个 0 与数据方向无关，只由结构决定。
   已证伪的补充：`tools/tests/test_io.py:172` 的 GREEN 断言把 `[0,0,1]` 判为「不该锚定」，
   但真实数据 234/240 条早期全 0、收尾出 1，正是这个形状——测试通过 ≠ 数据可测。
   复算：`PYTHONPATH=tools python3 analyses/2026-11-17-aime25-real-audit/audit.py`。
2. **未跑新推理**：复用 gpt-oss 现成轨迹，未调用 ollama/GPU 生成，不构成"模型扫描曲面"的完整 E1。
3. **官方答案不可得**：HF 网络不通（AIME 题目下载失败），只能用模型自洽基准，不能对齐 TTSPM Table 1 的绝对准确率。
4. **is_correct 判据粗糙**：`extract_boxed` 只取最后一个 \boxed，步级正确性 = 该步是否含最终答案（非步级数学正确性）。

## 6. 结论

**链路能跑通**：import → anchor → trajectory → report 全部端到端执行，指标可复算。
**但 H1 仍未检验**，且本轮额外查出两处编码契约缺陷：

| 数 | 状态 |
|---|---|
| `anchor_rate = 0.0` | **无效**（编码结构性强制，取反反证仍 0） |
| `mean_per_step_reliability 0.9336` | **无效**（把 1=correct 当 1=error 读，正确值 0.0664） |
| `snowball_rate 0.8167` | **无效**（同上，正确值 1.0） |
| `mean_context_drag 0.3020` | 有效（对称距离，不受方向影响） |

要出科学结论，须：① 修掉的编码契约配 E04 那样的 RED 测试（已完成）；
② 补 AIME 2025 官方答案（`questions.jsonl` 只有 `q` 没有 `a` 的规范字段）；
③ 重写 importer 从 `step_text` 抽真实候选身份（`b=21`、等式右手、`\boxed{}`），
让 anchor 在真实错误候选上第一次能非零。

## 7. 下一步（若要推进 H1）

1. 获取 AIME 2025 官方答案 —— **进行中**：`data/aime25-real/questions.jsonl` 现有字段为
   `{"q": 题面, "a": 参考CoT}`，`a` 是参考解法全文**不是金标答案**；须补规范 `answer` 字段
   （0–999 整数）才能算真 accuracy。
2. 用 ollama qwen2.5 在 CPU 上跑小规模 N∈{1,4} 初步扫描（非 GPU 完整版）
3. 对齐 TTSPM Table 1 的绝对准确率验证校准
