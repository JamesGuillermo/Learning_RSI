# ADR 0004: Plan 7 Context Constraint Gate (`/how` Advisory-Only Decision)

- **Status:** Accepted (Ratified by Human — Plan 7, Phase `7.5` `[HUMAN GATE]`)
- **Date:** 2026-12-13
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Plan 7, Phase `7.5`)
- **Evidence Reference:** `docs/plans/PLAN_05_P7_4_CONTEXT_BENCHMARK.md` (`crsi.plan7_context_benchmark.v1`, evidence tier: `mechanism_test`)
- **Scope:** Horizon 1 (`crsi_kit/repository_context.py`, `crsi_kit/how_map.py`, `crsi-status --how`)

---

## 1. Context

Plan 7 built a deterministic, zero-dependency repository context ranker (`crsi_kit/repository_context.py`), an advisory `/how` suggestion formatter (`crsi_kit/how_map.py`), and a benchmark harness (`crsi_kit/context_benchmark.py`) evaluated across six labeled synthetic fixture cases (`P7-C01`–`P7-C06`).

### Phase 7.4 Benchmark Evidence (`mechanism_test` Tier — Synthetic Fixtures Only)

- **False negatives (inspected first):** `1/28` total necessary-file FN — `P7-C04` (`repo_03_dynamic_plugins`) missed `pipeline/plugins/normalize.py` (`role=dynamic_dependency`).
  - **Static-only slice (4 cases):** `18/18` (`100.0%`) recall, `0` FNs, `4/4` zero-FN cases.
  - **Dynamic-risk slice (2 cases):** `9/10` (`90.0%`) recall, `1` FN. The FN persists identically under `--all` (`top_k=None`), proving static AST blindness to dynamic dispatch (`getattr` + `importlib.import_module`) rather than `top_k` truncation.
- **Dynamic-risk warning accuracy:** `2/2` (`100.0%`) warning recall on dynamic-risk cases; `0/4` (`0.0%`) false-positive warnings on static cases.
- **Ranked `/how` vs. Full-Tree Exploration (Synthetic Estimates Only):**
  - Overall recall: `27/28` (`96.4%`) vs. `28/28` (`100.0%`)
  - Strict distractor rate: `2/35` (`5.7%`) vs. `29/69` (`42.0%`)
  - Synthetic byte/token estimates: `11,650` vs. `17,218` bytes (`-32.3%`, synthetic estimate) and `2,927` vs. `4,333` estimated tokens (`-32.4%`, synthetic estimate via `ceil(bytes / 4)`)
  - Quarantined leaks: `0`
- **Telemetry honesty boundary:** `actual_tokens=null`, `actual_cost_usd=null`, `live_task_success_rate=null`. The `-32.3%` bytes and `-32.4%` token figures are **synthetic estimates on `mechanism_test` fixtures only** and MUST NEVER be cited as live LLM cost savings or task-solve improvements.

---

## 2. Decision

**Ratified Decision: Keep `/how` strictly `ADVISORY-ONLY`. Do NOT promote `/how` into a hard context constraint or silent file-suppression filter.**

### Mandatory Invariants Retained

1. **Zero Silent File Suppression:** `/how` (`crsi_kit/repository_context.py`, `crsi_kit/how_map.py`, `crsi-status --how`) remains an opt-in reading recommendation. No agent or runtime check may silently hide repository files using `/how` rankings.
2. **Explicit Dynamic-Risk Warnings:** Whenever dynamic dispatch patterns (`importlib.import_module`, `getattr`, etc.) are detected, `/how` MUST emit the explicit **"untraced / dynamic dependency risk"** warning.
3. **Always-Visible Expand Command:** `/how` output MUST include a copyable `--all` expand command so humans and agents can inspect the full untruncated candidate list.
4. **Scope Quarantine Compliance:** Frozen directories (`experiments/latent_bridge/`, `non_coder_pack/`, `workflows/`) remain excluded from context ranking per `ADR 0003`.

---

## 3. Rationale

- **Insufficient evidence tier for hard gating:** Phase 7.4 provides `mechanism_test` evidence on synthetic fixtures only (`live_task_success_rate=null`, `actual_tokens=null`).
- **Structural AST blindness to dynamic dispatch:** Even with `100.0%` static recall, dynamic dispatch (`P7-C04`) produced an unavoidable static false negative that `--all` could not recover. Enforcing `/how` as a hard allowlist would silently break real tasks relying on dynamic imports, registries, or plugin hooks.

---

## 4. Future Re-Evaluation Bar (Promotion Gate)

Any proposal to revisit or tighten `/how` beyond strictly advisory output (e.g., in Plan 10/11 or Horizon 2) MUST clear all four conditions:

1. **Held-out real-repository recall:** `>= 99%` necessary-file recall on held-out real repositories (not synthetic `mechanism_test` fixtures).
2. **Zero unflagged dynamic-dependency false negatives:** `0` unflagged dynamic-dependency FNs across the held-out suite.
3. **Live task-success verification:** Paired live-task evidence (`held_out_repeated_runs` or `paired_human_trial`) demonstrating no live task-success regression.
4. **Explicit human ratification:** A new `[HUMAN GATE]` ADR explicitly superseding `ADR 0004`.

**Design preference under any future promotion:** Even if the re-evaluation bar above is cleared, any future promotion SHOULD still prefer **default advisory context with logged expansion** rather than hard blocking whenever dynamic-dispatch risk is detected.

---

## 5. Consequences

- **Positive:** Preserves fail-safe developer and agent visibility on dynamic codebases, avoids silent task breakage, and keeps Plan 7 claims strictly honest to the `mechanism_test` evidence tier.
- **Trade-offs:** Context narrowing remains opt-in rather than enforced; actual token and latency savings remain unmeasured (`null`) until live paired trials in later plans.
