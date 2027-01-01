# LocalCortex (`crsi-kit`) Integration Guide: Serena MCP, Context7 & Domain Tools

> **Scope & Guarantee:** This is an **optional companion guide** for pairing LocalCortex (`crsi-mcp`) with **Serena MCP**, **Context7**, and other domain-specific MCP tools (such as `godot-bridge`, `chrome-devtools`, or cloud plugins).
> - **Zero changes to `crsi-kit` core:** LocalCortex remains 100% Python 3.11+ stdlib and works completely standalone without Serena or Context7.
> - **100% aligned with `STEP_BY_STEP_PLAYBOOK.md` and `START_PROMPT.md`:** Your 4-step CRSI loop (`crsi_orient`/`crsi_retrieve` -> `crsi_advise` -> `crsi-run` -> `sim_ledger.json`) stays identical.

---

## 1. The Power-Strip Architecture (With vs. Without Matrix)

Think of your IDE as a **power strip** and each MCP server as an independent appliance plugged into its own outlet. Wiring Serena and Context7 globally once on your PC lets **every project folder/repo** use them automatically — without touching `Learning_RSI` code or re-wiring per project.

| Setup Level | What You & Your Agents Can Do | Best For |
| :--- | :--- | :--- |
| **LocalCortex Only (`crsi-mcp` + `crsi-run`)** | Sparse memory (`crsi_orient` / `crsi_retrieve`), pre-edit risk advisor (`crsi_advise`), snapshot/worktree auto-revert, Verified Memory Scoreboard, living skills, Layer C Conversation Journal, and all Work Types A–F in `STEP_BY_STEP_PLAYBOOK.md`. | Any project, zero-dependency environments, non-coder workflows, small scripts. |
| **+ Context7** *(Recommended for all repos)* | Pulls live, version-exact library and framework docs (Next.js, React, Firebase, Godot 4.x, Python SDKs) before writing code — prevents outdated API hallucinations and wasted `crsi-run` retries. | Every coding project using third-party libraries or frameworks. |
| **+ Serena MCP** *(Recommended for multi-file codebases)* | Symbol-level navigation, reference search, and targeted edits via language servers instead of dumping 1,000+ line files into context — prevents `API_SIGNATURE_MISUSE` and saves tokens. | Growing Python, TypeScript/JS, Go, Rust, C#, Java, or C++ repos (~15+ files). |
| **+ Domain MCPs** *(e.g. `godot-bridge`, `chrome-devtools`, `firebase`, `gdrive`)* | Live engine/browser/cloud inspection (e.g., Godot scene trees, LSP diagnostics, headless smoke gates, live DOM/network inspection) while `crsi-mcp` still governs memory and verification gates. | Game engines, web debugging, cloud apps, Google Workspace automation. |

---

## 2. Automatic Language-Aware Routing & Silent Fallbacks

To keep human intervention under ~5% and prevent unexpected failures on unsupported languages (like GDScript or Apps Script), route tools by file type and **always fall back silently** if an optional MCP is unavailable:

| Repo / File Type | Primary Code Hands | Live Docs | Memory & Safety Gate | Automatic Fail-Safe Fallback |
| :--- | :--- | :--- | :--- | :--- |
| **Python, TS/JS, Go, Rust, C#, Java, C++** | **Serena MCP** *(calls `activate_project(<workspace>)` once if unbound)* | **Context7** | **`crsi-mcp` + `crsi-run`** | If Serena is missing, errors, or times out (>10s) -> silently use built-in `read_file` / `edit_file`. |
| **Godot (`.gd`, `.tscn`, `.tres`, `project.godot`)** | **`godot-bridge` MCP** *(skip Serena)* | **Context7** | **`crsi-mcp` + `crsi-run`** | Built-in file tools + headless `godot_run_smoke_gate`. |
| **Apps Script (`.gs`), Markdown, JSON, YAML, Config, Unknown** | **Built-in file tools** *(skip Serena)* | **Context7** *(when library-specific)* | **`crsi-mcp` + `crsi-run`** | Always native; zero LSP overhead. |

**Core Automation Rule:** Never stop the developer to fix optional MCP plumbing. Only interrupt the human for architectural decisions, trade-offs, high-risk approvals, or genuine test/evaluator failures.

---

## 3. One-Time Global PC Setup (Never Repeated Per Project)

### Step A — Register `crsi-mcp` + `serena` Once in `~/.gemini/config/mcp_config.json`
1. Ensure `crsi-mcp` is configured (`crsi-setup --install-mcp`) and `uvx` is installed (`uv --version`).
2. Add the `"serena"` entry alongside `"crsi-mcp"` in `~/.gemini/config/mcp_config.json` (on Windows: `$env:USERPROFILE\.gemini\config\mcp_config.json`):

```json
{
  "mcpServers": {
    "crsi-mcp": {
      "command": "crsi-mcp",
      "args": []
    },
    "serena": {
      "command": "uvx",
      "args": [
        "--from", "git+https://github.com/oraios/serena",
        "serena", "start-mcp-server",
        "--context", "ide-assistant",
        "--project-from-cwd"
      ]
    }
  }
}
```
*(Note: Future `crsi-setup --install-mcp` runs safely merge `"crsi-mcp"` and preserve `"serena"` and any other servers in `mcpServers`.)*

### Step B — Install Context7 Once (IDE Marketplace)
Install the **Context7** plugin once from the Antigravity Agent Marketplace (or add Context7 to your IDE's global MCP config). It automatically serves every repository on your machine.

### Step C — Keep the Router Rule in a *Separate* Global File (Upgrade-Safe!)
`crsi-setup --install-antigravity` manages `~/.gemini/config/rules/crsi-sim-protocol.md` and overwrites it on refresh. To make your tool router **100% upgrade-safe**, save it as a separate `always_on` rule at `~/.gemini/config/rules/mcp-tool-router.md`:

```markdown
---
trigger: always_on
description: Upgrade-safe global MCP tool router pairing LocalCortex (crsi-mcp) with Serena MCP, Context7, and domain-specific MCPs with silent fallback.
---

# Global MCP Tool Router (LocalCortex + Serena + Context7 + Domain Tools)

1. Memory, Risk, Skills & Verification Gate -> `crsi-mcp` + `crsi-run` (ALWAYS when `sim_ledger.json` exists).
2. External Library/SDK Docs -> `Context7` before guessing non-trivial APIs (fallback: official docs / web search).
3. Code Hands:
   - Python/TS/JS/Go/Rust/C#/Java/C++ -> prefer Serena MCP (call `activate_project(<workspace>)` if unbound).
   - Godot (`.gd`/`.tscn`/`project.godot`) -> skip Serena; use `godot-bridge` MCP.
   - `.gs`/Markdown/JSON/YAML/Config/Other -> skip Serena; use built-in file tools.
4. Silent Fallback: If Serena or Context7 is missing, errors, or times out (>10s), silently fall back to built-in file tools without blocking the user. Still honor `crsi_orient` / `crsi_retrieve` and `crsi-run`.
```

---

## 4. User Workflow in Every Project You Build (Zero Special Syntax)

> **Key Clarification:** You do **NOT** need any special command or syntax to trigger Serena or Context7. Once the global setup (Section 3) is done, `mcp-tool-router.md` runs automatically in **every** project folder on your PC. You simply speak in plain English.

### Step 1 — Once Per New Project Folder (~10 Seconds)
Inside any new or existing repository:
```bash
crsi-init . --hooks-strict
```
- Creates `sim_ledger.json`, `SIM_LEDGER.md`, `AGENTS.md`, `eval_suite/eval.py`, and `START_PROMPT.md`.
- Installs `.git/hooks/pre-commit` (`crsi-sim log-check --staged --strict`) so Git **hard-blocks** code commits that bypass `crsi-run` (use `--hooks` for warn-only, or `git commit --no-verify` for trivial typos).
- *(Optional Git hygiene tip)* Add `.serena/` to your project's `.gitignore` so Serena's local index cache stays untracked.
- Open a **fresh chat** in that repo so your IDE loads the new `AGENTS.md` and `sim_ledger.json` triggers.

### Step 2 — Day-to-Day: How to Propose Changes, Tasks, or Phase Plans
Pick whichever fits your task size — **everything else (`crsi_orient` / `crsi_retrieve`, `crsi_advise`, Context7 docs, Serena symbol edits or `godot-bridge` or native fallback, `crsi-run` verification, and ledger logging) runs automatically behind the scenes:**

#### A. Proposing a Single Task or Code Change
```text
My goal: <what you want changed>.
Give me a short plan first (5W1H + risk check). Do not edit until I say "Go".
```
- **Your only action:** Review the plan and reply **"Go"**.

#### B. Proposing a Multi-Phase Plan (Bigger Feature)
Use `/plan` or `/grill-me`, or paste:
```text
Goal: <bigger feature>.
Create a short phased plan (Phase 1, Phase 2, ...), grill me on ambiguities first, and do NOT edit yet.
Once I approve, track it with `crsi-sim plan set` and execute 1 phase at a time.
```
- **Your only action:** Answer any clarifying questions, then say **"Go on Phase 1."**

### Step 3 — End of Task / Session
- Review the agent's **Proof Block** and commit/push when ready (`sim_ledger.json` + `SIM_LEDGER.md` travel with your code).
- You never re-wire `crsi-mcp`, Context7, or Serena for that project again.

---

## 5. Copy-Paste Prompt Boxes (Companion to `START_PROMPT.md`)

In Antigravity on this PC, your global `always_on` rules run automatically with **0 pasting needed** day-to-day. Use these boxes when bootstrapping a new repo, switching to another IDE (Cursor / VS Code Copilot / OpenCode), or plugging in a brand-new MCP tool later.

### Box M0 — One-Time New Project Auto-Bootstrap Prompt

```text
Bootstrap LocalCortex + MCP routing in this workspace (do not modify any global Learning_RSI source code):
1. Check if `sim_ledger.json` exists; if not, run `crsi-init . --hooks-strict`.
2. Detect this repository's primary stack/languages and tell me which code hands apply:
   - Python/TS/JS/Go/Rust/C#/Java -> Serena MCP (call `activate_project` for this workspace if needed)
   - Godot (`.gd`/`.tscn`) -> `godot-bridge` MCP (skip Serena)
   - Apps Script/Docs/Config/Other -> built-in file tools (skip Serena)
3. Call `crsi_orient` + `crsi_retrieve` via `crsi-mcp` and confirm `.crsi_local/retrieval_trace.jsonl` is written.
4. Summarize readiness, active hooks, and any missing optional MCPs in 5 short bullets. Do NOT edit project source files yet.
```

### Box M1 — Cross-IDE / Fresh-Window Tool-Aware Start Prompt

```text
Before doing anything in this repo:
1. Read `AGENTS.md` and call `crsi_orient` + `crsi_retrieve` via `crsi-mcp` (or run `crsi-status --query "<task>" --context-budget 800`).
2. Follow strict tool separation:
   - `crsi-mcp` + `crsi-run` for memory, risk (`crsi_advise`), skills, and verified edits.
   - `Context7` for external library/framework docs before writing non-trivial API calls.
   - Serena MCP for symbol reads/edits on Python/TS/Go/Rust/C#/Java; `godot-bridge` for Godot; built-in file tools for `.gs`/Markdown/JSON or silent fallback if any optional MCP fails.
3. Report pending snapshots/worktrees, open `Rejected` traps, and active rules in 5 bullets. Do NOT edit any files yet.
```

### Box M2 — Plug In Any Future MCP Tool Automatically

```text
I just installed a new MCP server / plugin: <TOOL_NAME> (purpose: <WHAT_IT_DOES>).
1. Inspect its available tools and verify it does NOT overlap with `crsi-mcp` (memory/risk/skills/crsi-run).
2. Add 1 concise routing + silent-fallback row for <TOOL_NAME> to `~/.gemini/config/rules/mcp-tool-router.md` (do NOT edit `Learning_RSI` core code or overwrite `crsi-sim-protocol.md`).
3. Run 1 read-only smoke check on <TOOL_NAME> and show me a short Proof Block + 2 verify commands.
```

---

## 6. Exact Trigger Path & Step-by-Step Verification Checklist

### Verified Trigger Path (How Memory Compounds)
```text
New chat / task
  -> Global `always_on` rules (`crsi-sim-protocol.md` + `mcp-tool-router.md`)
  -> Agent calls `crsi_orient` + `crsi_retrieve` via `crsi-mcp`
       writes `.crsi_local/retrieval_trace.jsonl`
  -> Agent checks `Context7` (docs) + `crsi_advise` (risk)
  -> Agent runs `crsi-run snapshot` or `crsi-run worktree start`
       edits via Serena / `godot-bridge` / built-in tools
  -> `crsi-run evaluate` attaches real pass/fail outcome
       writes `.crsi_local/memory_outcomes.jsonl` + `sim_ledger.json`
  -> Verified Memory Scoreboard updates automatically (no longer `Unscored (null)`)
```

> **Honest Limit to Know:** `--hooks-strict` hard-blocks unlogged commits (`sim_ledger.json`), while calling `crsi_retrieve` *before* `crsi-run` is rule-enforced (~95% automatic). If the Verified Memory Scoreboard ever shows `Unscored (null)`, check step 3 below to confirm `retrieval_trace.jsonl` was written before `crsi-run evaluate`.

### Manual Verification Commands (PowerShell / Bash)

1. **Check global MCP config (both `crsi-mcp` and `serena` present):**
   ```powershell
   Get-Content "$env:USERPROFILE\.gemini\config\mcp_config.json"
   ```
2. **Check upgrade-safe global router rule exists:**
   ```powershell
   Test-Path "$env:USERPROFILE\.gemini\config\rules\mcp-tool-router.md"
   ```
3. **Check CLI tools on `PATH`:**
   ```powershell
   Get-Command crsi-mcp, crsi-init, uvx -ErrorAction SilentlyContinue | Select-Object Name, Source
   ```
4. **In any project initialized with `crsi-init . --hooks-strict`, verify the Git pre-commit guard:**
   ```powershell
   Get-Content .\.git\hooks\pre-commit
   ```
5. **After one real agent task in that project, verify memory retrieval + outcome scoring fired:**
   ```powershell
   Get-Content .\.crsi_local\retrieval_trace.jsonl -Tail 3
   Get-Content .\.crsi_local\memory_outcomes.jsonl -Tail 3
   ```
