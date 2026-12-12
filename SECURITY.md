# Security Policy

## Scope & Release Status

`crsi-kit` is currently a local-first V1 alpha developer/researcher workbench (`0.9.x`). Its security model prioritizes **honest OS isolation guarantees**, **fail-closed verification**, and **local-first privacy** with zero mandatory cloud dependencies.

For the full threat catalog (T1–T6), trust boundary, and `bwrap` mount specification, see [`docs/EXECUTION_THREAT_MODEL.md`](docs/EXECUTION_THREAT_MODEL.md) and [`docs/adr/0001-trust-boundary.md`](docs/adr/0001-trust-boundary.md).

---

## Evaluator Execution Trust Boundary

`crsi-kit` runs external evaluator commands against candidate code edited by autonomous coding agents. It enforces three explicit, mutually exclusive execution modes with **zero silent downgrade**:

| Mode | Selection | `shell=True` | OS FS / Net / Env Isolation | Behavior When Unavailable |
| --- | --- | --- | --- | --- |
| **`host-argv`** _(Default)_ | Default when no flag is passed | **No** (`shell=False`) | **None** (host user privileges; timeout, process-tree kill, and 4 MiB stream cap only) | Rejects shell metacharacters (`&&`, `;`, `\|`, `$(...)`, backticks, redirects) with `ExecutionPolicyError`. |
| **`--sandbox`** | Explicit `--sandbox` flag (or `[tool.crsi]` `execution_mode = "sandbox"`) | **No** (`shell=False`) | **Required** (Linux `bubblewrap` / `bwrap` only in V1) | **Fails closed** immediately with zero subprocess execution. Never downgrades to `host-argv` or `--trusted-exec`. |
| **`--trusted-exec`** | Explicit `--trusted-exec` CLI flag | Allowed when shell syntax is present | **None** (host user privileges; timeout, process-tree kill, and 4 MiB stream cap only) | N/A — emits mandatory visible `NO FS/net isolation` warning in CLI output, JSON state, and logs. |

### Non-Negotiable Policy Invariants

1. **No implicit `shell=True`:** Default execution always uses `argv` (`shell=False`).
2. **Zero silent downgrade:** Requesting `--sandbox` on Windows, macOS, or Linux without usable `bwrap` + unprivileged user namespaces always fails closed.
3. **Tighten-only repo config:** Repo-local `[tool.crsi]` in `pyproject.toml` may request `execution_mode = "sandbox"`, and can **never** enable `--trusted-exec` or `shell=True`.
4. **Deadlock-free bounded capture & process-tree cleanup:** Across all platforms and modes, stdout and stderr are capped independently (`MAX_EVAL_OUTPUT_BYTES = 4 MiB` default, drained to EOF to prevent pipe deadlock), and timeouts terminate the entire process tree (Win32 Job Objects with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` on Windows; process-group `SIGKILL` + `bwrap --die-with-parent` on POSIX).

---

## Platform Isolation Matrix (V1)

| Platform | Approved V1 Sandbox Backend | FS / Net / Env Isolation | Process-Tree Kill & Output Cap | `--sandbox` Behavior |
| --- | --- | --- | --- | --- |
| **Linux (`bwrap` + userns)** | `bubblewrap` (`bwrap >= 0.12.0` recommended; emits `CVE-2026-87766` warning if `< 0.12.0`) | **Yes** (`--unshare-all`, `--clearenv`, `--tmpfs /`, minimal RO system binds, single RW `<cwd>` bind, in-workspace `.venv` RO bind after `<cwd>`, no `--share-net`) | **Yes** | Active isolation |
| **Linux (no `bwrap` / userns blocked)** | None | **No** | **Yes** | **Fail closed** |
| **Windows** | None (Win32 Job Objects do **not** isolate FS/net/env) | **No** (honest non-guarantee) | **Yes** | **Fail closed** |
| **macOS / Other POSIX** | None in V1 (`sandbox-exec` is deprecated) | **No** | **Yes** | **Fail closed** |

---

## Privacy & Local Memory Boundary

- Controller state (`$CRSI_CONTROLLER_DIR`, default `~/.crsi`), HMAC keys, backups, and private conversation journals are local-only and must never be committed to Git.
- Base `crsi-kit` uses 100% Python 3.11+ stdlib with zero third-party runtime dependencies.
- `tests/test_hygiene.py` runs as a blocking gate in CI and self-evaluation to prevent accidental leakage of personal paths, credentials, or private IDs.

---

## Reporting a Vulnerability

If you discover a security issue in `crsi-kit` (such as a sandbox escape, policy bypass, shell injection, or secret-redaction bypass):

1. **Do not** open a public issue with exploit details or sensitive local logs.
2. Report privately via **GitHub Security Advisories** ("Report a vulnerability" in the repository's Security tab) with:
   - Affected version / commit SHA and host OS (`python --version`, `bwrap --version` if applicable)
   - Minimal reproduction steps in a disposable temporary directory
   - Expected fail-closed behavior vs. observed behavior
3. We will acknowledge reports promptly, validate fixes with a regression test in `tests/test_evaluator_execution_policy.py` or `tests/test_sandbox_adapter.py`, and coordinate disclosure once patched.
