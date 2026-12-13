# Plan 11, Phase 11.3 — Localhost Security & Accessibility Audit Report

- **Phase:** Plan 11, Phase `11.3` (`[VERIFICATION]`)
- **Evidence Tier:** `mechanism_test`
- **Verification Suite:** `tests/test_plan11_security_and_a11y_audit.py` (paired with `tests/test_v085_phase3_web_studio_security.py`, `tests/test_plan11_proof_ui_api.py`, and `tests/test_plan11_proof_ui_frontend.py`)
- **Production Files Modified:** `crsi_kit/ui_assets/index.html`, `crsi_kit/ui_assets/proof_ui.js` (`2 / <=3` cap; `crsi_kit/ui_server.py` at `800/804` and `crsi_kit/ui_proof.py` at `446/450` passed untouched)

---

## 1. Localhost Security Audit Matrix

| # | Control | Target | Result | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Strict `127.0.0.1` loopback bind | `crsi_kit/ui_server.py` (`CRSIStudioServer`, `create_server`) | **PASS** | Rejects `0.0.0.0`, `::`, `""`, `localhost`, and LAN IPs with `ValueError`; CLI exposes no `--host` flag. |
| 2 | High-entropy per-session token & `HttpOnly; SameSite=Strict` cookie | `crsi_kit/ui_server.py` | **PASS** | `session_token` & `cookie_token` are distinct `secrets.token_urlsafe(24)` (>= 32 chars / 192 bits). `GET /?token=` mints `303` redirect + `HttpOnly; SameSite=Strict; Path=/` cookie. |
| 3 | Proof GET/POST route auth & CSRF | `crsi_kit/ui_server.py` + `crsi_kit/ui_proof.py` | **PASS** | All 7 `/api/proof/*` GET routes reject unauthenticated & `?token=` query auth (`401`). All 3 `/api/proof/*` POST routes reject unauthenticated & cookie-only POSTs (`403`, zero mutation). |
| 4 | DNS rebinding (`Host`), `Origin`, & Fetch-Metadata (`Sec-Fetch-Site`/`Mode`) | `crsi_kit/ui_server.py` (`_validate_host_and_origin`) | **PASS** | Invalid `Host`, mismatched/`null` `Origin`, and `cross-site`/`same-site` Fetch-Metadata (`cors`/`no-cors`) return `403` across Proof GET and POST routes. Oversized POST bodies (`Content-Length: 999999`) return `413`. |
| 5 | Security & export download headers | `/api/proof/scorecard.{json,csv,md}`, `/api/proof/ownership/export`, `/` | **PASS** | Every Proof JSON & attachment download endpoint returns `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and zero `Access-Control-Allow-Origin`. HTML responses enforce `Content-Security-Policy` (`default-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`, `base-uri 'none'`, `form-action 'self'`). |
| 6 | Path traversal & non-observer store allowlist | `crsi_kit/ui_proof.py` (`_resolve_allowed_observer_logs`) | **PASS** | Rejects `../outside.jsonl`, `conversations.jsonl`, and `crsi_rules.jsonl` with `400`. |
| 7 | Zero-CDN & XSS escaping | `crsi_kit/ui_assets/*` | **PASS** | Zero external `http(s)://` script/link/`@import`/`fetch()` URLs across all assets. All dynamic Proof-tab interpolations route through `escHtml(...)` or `.textContent`. |

---

## 2. Accessibility Audit & Remediations

Four concrete accessibility defects were found during the static + dynamic audit and fixed cleanly in `crsi_kit/ui_assets/index.html` and `crsi_kit/ui_assets/proof_ui.js`:

1. **`tabpanel` ARIA pairing:** Added `role="tabpanel"` and `aria-labelledby="tab-btn-*"` to `#tab-pane-executive`, `#tab-pane-convo`, `#tab-pane-arch`, and `#tab-pane-classic` so all 5 `role="tab"` controls pair 1:1 with their panels.
2. **Accessible names & live/toggle semantics:** Added `aria-label` to all 8 previously unlabeled visible `<input>` fields (`#story-filter-search`, `#gist-filter-search`, `#convo-filter-search`, `#arch-filter-search`, `#risk-target`, `#risk-rationale`, `#risk-problem`, `#diary-search`), `role="status" aria-live="polite"` to `#action-toast`, and `aria-pressed` state toggling to `#proof-own-scope-project` / `#proof-own-scope-global`. Verified dynamically rendered Proof-tab inputs (`.proof-note-input` with `aria-label="Review note for ..."`) and buttons (`type="button"` with visible labels).
3. **Keyboard focusability & navigation:** Added `:focus-visible` outline styling (`2px solid var(--blue)`), WAI-ARIA `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard navigation on `[role="tablist"]`, and `role="button" tabindex="0"` + `Enter`/`Space` activation on pipeline `.node` cards.
4. **WCAG 2.1 AA contrast (>= 4.5:1) across light/dark surfaces and alpha-composited pills:**
   - Before fix (failing pairs): Light `--muted` on `#f4f7fb` (`4.43:1`), light `--green` on `--green-soft`/`#ffffff` (`2.85:1`), light `--amber` on `--amber-soft`/`#ffffff` (`2.74:1`), light `--red` on `--red-soft`/`#ffffff` (`4.01:1`), light `--blue` on `--blue-soft`/`#ffffff` (`4.37:1`), dark `--blue` on `--blue-soft`/`#1b2840` (`4.21:1`), dark `--red` on `--red-soft`/`#1b2840` (`4.25:1`), and dark primary button `#ffffff` on `#60a5fa` (`2.50:1`).
   - After fix: Every text token, primary button, and alpha-composited tinted pill clears **>= 5.14:1** across all light and dark surfaces.

---

## 3. Exact Computed WCAG 2.1 Contrast Ratios (Post-Fix)

Computed deterministically by `tests/test_plan11_security_and_a11y_audit.py` from `crsi_kit/ui_assets/index.html`:

### Light Theme (`:root`)

| Token / Pair | Hex / Alpha | On `#ffffff` (`--card`) | On `#f8fafc` (`--card-alt`) | On `#f4f7fb` (`--bg`) | WCAG AA (>= 4.5:1) |
| --- | --- | --- | --- | --- | --- |
| `--ink` | `#0f172a` | `17.85:1` | `17.06:1` | `16.61:1` | PASS |
| `--muted` | `#475569` | `7.58:1` | `7.24:1` | `7.05:1` | PASS |
| `--blue` | `#1d4ed8` | `6.70:1` | `6.41:1` | `6.24:1` | PASS |
| `--green` | `#166534` | `7.13:1` | `6.81:1` | `6.64:1` | PASS |
| `--red` | `#b91c1c` | `6.47:1` | `6.18:1` | `6.02:1` | PASS |
| `--amber` | `#92400e` | `7.09:1` | `6.78:1` | `6.60:1` | PASS |
| `--purple` | `#6d28d9` | `7.10:1` | `6.79:1` | `6.61:1` | PASS |
| `--blue` on `--blue-soft` (pill) | `rgba(29,78,216,0.11)` | `5.65:1` | `5.41:1` | — | PASS |
| `--green` on `--green-soft` (pill) | `rgba(22,101,52,0.12)` | `5.93:1` | `5.69:1` | — | PASS |
| `--red` on `--red-soft` (pill) | `rgba(185,28,28,0.11)` | `5.37:1` | `5.14:1` | — | PASS |
| `--amber` on `--amber-soft` (pill) | `rgba(146,64,14,0.12)` | `5.88:1` | `5.64:1` | — | PASS |
| `--purple` on `--purple-soft` (pill) | `rgba(109,40,217,0.12)` | `5.83:1` | `5.59:1` | — | PASS |
| Primary button (`--btn-primary-ink` / `--btn-primary-bg`) | `#ffffff` / `#1d4ed8` | `6.70:1` | `6.70:1` | `6.70:1` | PASS |

### Dark Theme (`html[data-theme="dark"]`)

| Token / Pair | Hex / Alpha | On `#0b1120` (`--bg`) | On `#151f32` (`--card`) | On `#1b2840` (`--card-alt`) | WCAG AA (>= 4.5:1) |
| --- | --- | --- | --- | --- | --- |
| `--ink` | `#e2e8f0` | `15.27:1` | `13.37:1` | `11.96:1` | PASS |
| `--muted` | `#94a3b8` | `7.34:1` | `6.43:1` | `5.75:1` | PASS |
| `--blue` | `#93c5fd` | `10.44:1` | `9.14:1` | `8.18:1` | PASS |
| `--green` | `#4ade80` | `10.81:1` | `9.46:1` | `8.46:1` | PASS |
| `--red` | `#fca5a5` | `9.92:1` | `8.69:1` | `7.77:1` | PASS |
| `--amber` | `#fbbf24` | `11.28:1` | `9.87:1` | `8.83:1` | PASS |
| `--purple` | `#c4b5fd` | `10.20:1` | `8.93:1` | `7.99:1` | PASS |
| `--blue` on `--blue-soft` (pill) | `rgba(147,197,253,0.16)` | — | `6.42:1` | `5.71:1` | PASS |
| `--green` on `--green-soft` (pill) | `rgba(74,222,128,0.16)` | — | `6.68:1` | `5.96:1` | PASS |
| `--red` on `--red-soft` (pill) | `rgba(252,165,165,0.15)` | — | `6.42:1` | `5.73:1` | PASS |
| `--amber` on `--amber-soft` (pill) | `rgba(251,191,36,0.16)` | — | `7.00:1` | `6.25:1` | PASS |
| `--purple` on `--purple-soft` (pill) | `rgba(196,181,253,0.16)` | — | `6.32:1` | `5.63:1` | PASS |
| Primary button (`--btn-primary-ink` / `--btn-primary-bg`) | `#ffffff` / `#1d4ed8` | `6.70:1` | `6.70:1` | `6.70:1` | PASS |

---

## 4. Offline Behavior & CI Portability

- `IS_OFFLINE_STATIC` disables live `/api/proof/*` requests and displays `#proof-offline-banner` cleanly without throwing network errors.
- `node --check` on assembled `index.html` + injected JS assets is guarded via `shutil.which("node")` -> `self.skipTest(...)` in Python-only CI environments so it never falsely reports a pass when `node` is absent.
