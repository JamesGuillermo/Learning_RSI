# Proposed Plan — Automated Evidence-Gated Learning

> **Status:** Proposal only; not the active plan and not authorization to implement.
> **Baseline observed:** `Learning_RSI` at `c0e1a94` (`2026-12-20`). The Horizon-1 snapshot reports `478` tests, `8/8` remote CI jobs green on run `50567972536` / commit `38e09c8`, and zero Ruff findings at that checkpoint.
> **Current execution gate:** `docs/plans/ACTIVE_PLAN.json` points to Plan 10 Phase 10.4 (blind human audit scoring), followed by Plan 11.6 (Horizon-1 Go/No-Go). Plan 11.4 remains partial (`2/8` human sessions); Plan 12 remains locked pending the Go decision.
> **Sequencing rule:** Do not change `ACTIVE_PLAN.json`, unlock Plan 12, claim this proposal is active, or start its implementation until the required current human gates have been resolved. At the 11.6 decision, maintainers must decide whether to schedule this as a successor to Plan 12 or explicitly re-scope/re-sequence it. This proposal does not silently replace the existing Plan 12.

## 1. Purpose

Add a bounded, reproducible loop that can automatically turn verified task experience into **candidate** SIM memories, test whether those candidates improve coding-agent outcomes on independent tasks, and promote or reject them using predeclared gates. No person should need to approve every task or every experiment.

This is an engineering-memory improvement, not recursive self-modification, model-weight training, or a claim that the system reproduces human cognition. The system may update versioned memory and retrieval configuration only after the evidence gate passes. Changes to executable code, evaluation policy, sandbox policy, permissions, or benchmark truth remain outside autonomous promotion.

## 2. Evidence Boundary and Current Baseline

Existing capabilities that can be reused:

- Episodic SIM ledger, Conditional Rules with provenance and exceptions, generalized Gists, and unified retrieval are described in [Cognitive Memory Architecture](../COGNITIVE_MEMORY_ARCHITECTURE.md).
- The repository has an existing passive observer, matched-trial work, metrics, and trial-comparison components; inspect and reuse them rather than creating duplicate frameworks.
- [Cognitive Transfer Benchmark Results](../../examples/cognitive_transfer_bench/RESULTS.md) contain useful retrieval experiments and AI-orchestrated pilot runs. They are **not human trials** and do not establish general real-world coding improvement.
- The scripted [SIM A/B mechanism benchmark](../../examples/sim_ab_benchmark/run_ab_benchmark.py) tests CRSI loop mechanics, not live model behavior.
- [Horizon-1 Progress Snapshot](../HORIZON1_PROGRESS_SNAPSHOT.md) and [ACTIVE_PLAN.json](ACTIVE_PLAN.json) are separate records and currently describe different aspects of the status. Read both; do not reconcile or overwrite them without an explicit decision.

Keep evidence tiers distinct in every report:

| Tier | What it establishes | What it does not establish |
| --- | --- | --- |
| `mechanism_test` | A deterministic component or harness behaves as specified. | Agent effectiveness. |
| `retrieval_diagnostic` | Relevant memories are ranked/surfaced on a fixed query set. | Better task completion. |
| `agent_dev_signal` | An agent performed on a development task set. | Generalization to held-out work. |
| `held_out_agent_trial` | Paired agent outcomes on frozen, unseen tasks. | Universal benefit across models, domains, or users. |
| `human_trial` | Observed performance in a human workflow. | Broad population-level effects unless adequately sampled. |

Never promote a claim to a higher tier merely because a lower-tier test is large or passes perfectly.

## 3. Research References and Proper Use

These primary sources motivate design choices; their results do not prove this repository will improve. Re-check publication metadata, methods, task licenses, and benchmark access during Phase 0 before implementation.

1. Shinn et al., **“Reflexion: Language Agents with Verbal Reinforcement Learning”** ([arXiv:2303.11366](https://arxiv.org/abs/2303.11366)). Use as precedent for recording textual feedback and prior failures as agent context. Do not equate reported benchmark performance with evidence for CRSI.
2. Madaan et al., **“Self-Refine: Iterative Refinement with Self-Feedback”** ([arXiv:2303.17651](https://arxiv.org/abs/2303.17651)). Use as precedent for proposing a revision, evaluating it, and iterating. A model's self-critique is not an independent correctness oracle.
3. Park et al., **“Generative Agents: Interactive Simulacra of Human Behavior”** ([arXiv:2304.03442](https://arxiv.org/abs/2304.03442)). Use only as inspiration for separating event memories, retrieval, and higher-level summaries. Its simulated social setting is not a coding-agent efficacy trial.
4. Jimenez et al., **“SWE-bench: Can Language Models Resolve Real-World GitHub Issues?”** ([arXiv:2310.06770](https://arxiv.org/abs/2310.06770), [benchmark repository](https://github.com/SWE-bench/SWE-bench)). Consider for independent software-engineering tasks with executable tests, subject to resource, reproducibility, licensing, and contamination review.
5. OpenAI, **“Introducing SWE-bench Verified”** ([primary announcement and methodology](https://openai.com/index/introducing-swe-bench-verified/)). Consider the human-validated 500-task subset as an external reference set, not as a guarantee of contamination-free or universally representative evaluation.

If a reference cannot be reached or its method cannot be checked, record that limitation; do not invent or repeat unverified numerical claims from it.

## 4. Non-Negotiable Invariants

1. **Independent correctness:** A candidate memory is judged by pinned task tests/oracles independent of the model that proposed the memory. LLM-generated explanations never count as ground truth.
2. **No leakage:** Split data by task and, where possible, repository and time. No task, answer, hidden test, task-specific identifier, or derived candidate rule may cross from candidate construction into the final holdout.
3. **Paired comparison:** Compare no-memory control, current memory, and candidate memory on the same eligible tasks, model/provider version, tools, prompts, and resource limits. Randomize arm order and isolate memory, home, and controller state.
4. **No false certainty:** Pre-register primary outcomes, practical effect threshold, exclusions, sample-size rationale, stopping rule, and analysis before unblinding. Small or underpowered results are descriptive/inconclusive, not proof.
5. **No composite masking:** Report task success, regression/safety failures, attempts, elapsed time, and provider-reported cost/tokens separately. Unknown telemetry stays `null`; estimates must be labeled estimates.
6. **Quarantine before promotion:** Automatically generated rules remain candidates until validation passes. Conflicting evidence must be retained and can contest or retire a rule.
7. **Bounded autonomy:** No silent self-editing of source code, evaluators, trust policy, permissions, shell commands, sandbox configuration, or benchmark data. No automatic release/tag/push.
8. **Privacy and isolation:** Keep provider traces and personal data local by default; store only the minimum required structured evidence. Redaction is best-effort, not proof of privacy. Preserve `CRSI_HOME` and `CRSI_CONTROLLER_DIR` test isolation.
9. **Dependencies and licensing:** No new mandatory dependency or benchmark data import until its license, provenance, resource requirements, and existing project dependency rules are reviewed and explicitly approved.
10. **Existing gates remain authoritative:** Follow repository `AGENTS.md`, the active master backlog's one-phase-per-session and approval requirements, current Plan 10.4/11.6 gates, and all existing CI/privacy/safety checks.

## 5. Proposed Phases

Execute one phase per agent session. Do not advance automatically. Before each phase, agents must read `AGENTS.md`, `ACTIVE_PLAN.json`, the relevant section here, and only the directly implicated code/docs. Post the exact file/change/test plan and wait for the required approval. Stop and report if the requested phase conflicts with the active roadmap or needs a new data source, model/API, dependency, license decision, or security boundary.

### Phase 0 — Scope, evidence inventory, and preregistration (read-only)

- Reconcile the current plan status with the active pointer and Horizon-1 snapshot; identify contradictions without changing either.
- Inventory existing observer, benchmark, control, trial, scorecard, and memory-rule paths. Record what can be reused and what is missing.
- Select one primary target claim, for example: “Adding validated Conditional Rules improves held-out task success without increasing critical regressions under a fixed agent budget.”
- Specify eligible task population, arms, model/tool versions, outcome definition, practical effect threshold, run count/sample-size rationale, uncertainty method, exclusions, stopping rule, compute budget, and evidence tier before running comparisons.
- Decide with maintainers whether the benchmark will be an approved SWE-bench subset, another externally maintained task suite, or a separately authored holdout. Do not download/import benchmark data before its license and execution requirements are approved.
- **Exit:** A checked-in preregistration/protocol approved under repository process; no product behavior changed.

### Phase 1 — Freeze and audit an independent benchmark

- Create a versioned manifest of task IDs, upstream commit/version, test command, oracle provenance, license, checksums, and split membership. Keep private holdout contents out of model-visible prompts and candidate-generation data.
- Audit whether each task's tests actually distinguish the intended correct behavior; identify flaky, ambiguous, unbuildable, or environment-dependent cases before including them.
- Create immutable train/development/holdout splits grouped to prevent near-duplicate or same-repository leakage. Preserve an untouched final holdout.
- Keep existing synthetic suites labeled as mechanism/retrieval tests.
- **Exit:** Reproducible task manifest and audit report; stable baseline run; all excluded tasks and reasons listed; zero task/answer leakage found by automated checks.

### Phase 2 — Establish the paired live-agent baseline

- Run the same pinned agent on the frozen development set under three arms: no SIM, current SIM, and (initially) a sham/no-op candidate arm to validate orchestration.
- Isolate each arm's ledger, rules, gist store, controller state, worktree, and cache. Use consistent prompts, model/provider versions, tool access, timeouts, retry limits, and cost caps.
- Record raw evaluator outputs, patch/test result, failure category, attempts, wall time, token/cost fields only where actually exposed, and run metadata. Do not infer missing values.
- Repeat runs where agent nondeterminism makes single-run results unstable. Keep automated and human-run records strictly separate.
- **Exit:** A deterministic, replayable control/treatment pipeline; complete raw artifacts and pairing audit; results reported at the correct evidence tier.

### Phase 3 — Automatically propose candidate memories (no auto-promotion)

- After a completed evaluated task, generate a candidate rule only from recorded task outcomes and diffs. The proposer may use the configured external agent/model; do not add an autonomous cloud call or mandatory model dependency.
- Require each candidate to specify: trigger/`when`, action, rationale, scope, explicit exceptions, supporting SIM IDs, contradictory SIM IDs, and a falsifiable expected behavior.
- Keep the candidate in a quarantined, versioned candidate store or existing candidate lifecycle. Do not mark it active/global or inject unvalidated candidates into ordinary user context.
- Add deduplication, provenance checks, sanitization, size limits, conflict reporting, and expiry/retest behavior. A single success or a self-generated rationale is insufficient support.
- **Exit:** Adversarial tests show malformed, unsupported, contradictory, private, duplicate, or overbroad candidates cannot become active or leak into unrelated projects.

### Phase 4 — Replay candidates and gate promotion

- Evaluate the candidate arm against current-memory and no-memory controls on the development set first. Run the untouched holdout only after the promotion policy and candidate are frozen.
- Use task-level paired analysis; report effect sizes and uncertainty, not just averages or pass counts. Select methods in Phase 0 based on sample size and outcome type; do not emit inferential claims when assumptions or sample size are inadequate.
- Promote only if the pre-registered practical-success criterion is met on the holdout, critical regression guardrails pass, provenance/privacy checks pass, and cost/time trade-offs are within the pre-registered limits.
- Otherwise retain the candidate as rejected/inconclusive with reason, or revise it and use a new version/split. Never repeatedly tune against the final holdout.
- **Exit:** Machine-readable gate verdict with inputs, calculations, task-level artifacts, split hashes, and reproducible replay command. Any non-passing or incomplete evidence fails closed.

### Phase 5 — Watchable evidence feed and rollback

- Extend the existing local Studio/scorecard surfaces rather than adding a second dashboard.
- Show current versus candidate version; experiment status; model/tool/dataset versions; arm/task counts; solve and regression results; uncertainty; time/cost; exclusions; candidate rule diffs; supporting/contradicting SIM IDs; gate decision; and rollback action.
- Clearly label evidence tier, unmeasured fields, small-sample limitations, and whether results are synthetic, automated live-agent, or human-run.
- Promotion must be atomic, versioned, reversible, and logged. A later safety regression automatically disables/reverts the promoted memory/ranking version and records the trigger.
- **Exit:** Dashboard values match exported artifacts exactly; tests cover incomplete, failed, stale, and rollback states; no success-shaped fallback for missing evidence.

### Phase 6 — Replication and bounded rollout

- Re-run the frozen protocol from a clean environment and fresh isolated state. Prefer an independent agent/model configuration or independently checked execution to detect harness/author bias, clearly separating this from human-trial evidence.
- Run a limited, opt-in shadow/canary period where candidate retrieval is observed but cannot affect task execution; compare expected and actual gate outcomes.
- Enable automatic memory-only promotion only after preregistered replication and maintainers explicitly approve that capability. Preserve an immediate disable/rollback switch.
- Keep human workflow studies and human Go/No-Go decisions separate; automation cannot fabricate, infer, or substitute human-trial records.
- **Exit:** Replication report, privacy/safety audit, rollback drill, explicit approval record, and updated roadmap. No release or Plan unlock is implied.

## 6. Required Per-Phase Agent Report

```text
Phase / objective:
Current roadmap gate checked:
Evidence tier:
Files planned / changed:
Benchmark and split version:
Agent/model/tools/budget:
Tests and exact commands:
Paired results and uncertainty:
Success / regressions / time / cost:
Missing or null telemetry:
Privacy, isolation, and provenance audit:
Known limitations:
Promotion decision (must be fail-closed):
Human decision still required:
SIM ID / commit (only if actually recorded):
```

## 7. Definition of “Improving”

Do not call the system improved merely because it has more memories, retrieves more items, passes its own tests, or has a higher score on tasks used to write its rules.

The narrow claim supported by this plan is:

> On a specified, frozen, independently tested task population and specified agent configuration, a versioned memory treatment changed measured outcomes versus paired controls by the preregistered amount, without breaching declared regression, privacy, safety, or cost limits.

Every result remains bounded by its task set, agent/model version, tool permissions, and sample size. Generalization beyond those conditions requires new evidence.
