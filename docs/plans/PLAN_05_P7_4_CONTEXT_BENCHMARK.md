# Plan 7 Phase 7.4 — Recall & Context Efficiency Benchmark Report

- **Schema:** `crsi.plan7_context_benchmark.v1` (`v1.0`)
- **Evidence tier:** `mechanism_test` _(synthetic labeled fixtures — NOT held-out real-repo or live LLM evidence)_
- **Mode:** `top_k=10`, `show_all=False`, `max_depth=2`
- **Telemetry honesty:** `actual_tokens=null`, `actual_cost_usd=null`, `live_task_success_rate=null`; estimated tokens via `ceil(bytes / 4)`
- **Reproduce command:** `python -m crsi_kit.context_benchmark --markdown` (or `--json`)

## 1. False Negatives Audit (Inspected First)

- **Total false negatives:** `1` (Static cases: `0`, Dynamic-risk cases: `1`)
- **Dynamic-risk warning recall:** `2/2` (100.0%); false-positive warning flags on static cases: `0/4`

| Case | Repo | Missing Necessary File | Role | Dynamic Dep? | Dynamic Risk Flagged? | Detected Mechanisms |
| --- | --- | --- | --- | --- | --- | --- |
| `P7-C04` | `repo_03_dynamic_plugins` | `pipeline/plugins/normalize.py` | `dynamic_dependency` | `True` | `True` | `getattr`, `importlib.import_module` |

## 2. Aggregate Summary (Ranked `/how` vs. Full-Tree Exploration)

| Slice | Cases | Necessary Recall (Ranked) | Necessary Recall (Full-Tree) | Distractor Rate (Ranked vs. Full-Tree) | Non-Necessary Rate (Ranked vs. Full-Tree) | Quarantined Leaks | Bytes Read (Ranked vs. Full-Tree / Saved) | Est. Tokens (Ranked vs. Full-Tree / Saved) | Zero-FN Cases (Proxy) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Static-only | 4 | `18/18` (100.0%) | `18/18` (100.0%) | `1/25` (4.0%) vs. `21/47` (44.7%) | `7/25` (28.0%) vs. `29/47` (61.7%) | `0` | `8763` vs. `12472` (-29.7%) | `2200` vs. `3137` (-29.9%) | `4/4` (100.0%) |
| Dynamic-risk | 2 | `9/10` (90.0%) | `10/10` (100.0%) | `1/10` (10.0%) vs. `8/22` (36.4%) | `1/10` (10.0%) vs. `12/22` (54.5%) | `0` | `2887` vs. `4746` (-39.2%) | `727` vs. `1196` (-39.2%) | `1/2` (50.0%) |
| **Overall** | 6 | `27/28` (96.4%) | `28/28` (100.0%) | `2/35` (5.7%) vs. `29/69` (42.0%) | `8/35` (22.9%) vs. `41/69` (59.4%) | `0` | `11650` vs. `17218` (-32.3%) | `2927` vs. `4333` (-32.4%) | `5/6` (83.3%) |

## 3. Per-Case Breakdown

| Case | Dynamic? | Recall (Ranked) | FNs | Selected / Full-Tree Files | Distractors (Ranked) | Non-Necessary (Ranked) | Bytes Ranked / Full-Tree (Saved) | Est. Tokens Ranked / Full-Tree | Dynamic Warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `P7-C01` | `False` | `5/5` (100.0%) | `0` | `8/13` | `1/8` (12.5%) | `3/8` (37.5%) | `2916` / `3492` (-16.5%) | `732` / `878` | `False` |
| `P7-C02` | `False` | `4/4` (100.0%) | `0` | `6/13` | `0/6` (0.0%) | `2/6` (33.3%) | `2372` / `3492` (-32.1%) | `595` / `878` | `False` |
| `P7-C03` | `False` | `6/6` (100.0%) | `0` | `7/10` | `0/7` (0.0%) | `1/7` (14.3%) | `2288` / `2563` (-10.7%) | `575` / `645` | `False` |
| `P7-C04` | `True` | `5/6` (83.3%) | `1` | `5/11` | `0/5` (0.0%) | `0/5` (0.0%) | `1285` / `1821` (-29.4%) | `324` / `460` | `True` |
| `P7-C05` | `False` | `3/3` (100.0%) | `0` | `4/11` | `0/4` (0.0%) | `1/4` (25.0%) | `1187` / `2925` (-59.4%) | `298` / `736` | `False` |
| `P7-C06` | `True` | `4/4` (100.0%) | `0` | `5/11` | `1/5` (20.0%) | `1/5` (20.0%) | `1602` / `2925` (-45.2%) | `403` / `736` | `True` |

## 4. Truncation Sensitivity (`top_k=10` vs. `--all`)

- **`top_k=10`:** recall `27/28` (96.4%), false negatives `1`, selected `35` files, `11650` bytes.
- **`--all` (`top_k=None`):** recall `27/28` (96.4%), false negatives `1`, selected `35` files, `11650` bytes.

## 5. Evidence Tier & Phase 7.5 Human Gate Notes

- **Caveat:** Synthetic mechanism_test benchmark on labeled Phase 7.1 fixture repositories; measures deterministic static retrieval mechanics only and does NOT constitute held-out real-repo recall or live LLM task-solve evidence.
- **Task success boundary:** `zero_fn_cases` is a deterministic context-completeness proxy only; `live_task_success_rate` remains `null`.
- **Phase 7.5 (`[HUMAN GATE]`):** No constraint-gate decision is made in Phase 7.4; `/how` remains strictly advisory-only pending human review in Phase 7.5.
