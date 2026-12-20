    /* === Proof & Governance Tab (Plan 11 Phase 11.2b + AEGL 1.1 — 100% Offline, Zero CDN) === */
    let proofScorecardData = null, proofQueueData = null, proofOwnershipData = null, proofAeglFeedData = null;
    let proofLogFilter = "", proofOwnershipStore = "all", proofOwnershipScope = "project";

    function proofHeaders(isJson) {
      const h = { "X-CRSI-Token": window.__CRSI_TOKEN__ };
      if (isJson) h["Content-Type"] = "application/json";
      return h;
    }

    async function proofFetchJson(url, opts) {
      const o = opts || {}, method = o.method || "GET";
      const fetchOpts = { method: method, headers: proofHeaders(method === "POST"), credentials: "same-origin" };
      if (o.body !== undefined) fetchOpts.body = JSON.stringify(o.body);
      const resp = await fetch(url, fetchOpts);
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.error || ("HTTP " + resp.status));
      return data;
    }

    function fmtNullable(val, opts) {
      const o = opts || {};
      if (val === null || val === undefined || val === "" || (typeof val === "number" && !Number.isFinite(val))) {
        return '<span class="pill nullable" data-null-state="not_assessable" title="null / not_assessable">Not Measurable Yet (null)</span>';
      }
      if (typeof val === "number") {
        const txt = o.pct ? (val * 100).toFixed(1) + "%" : (o.usd ? "$" + val.toFixed(4) : val.toFixed(o.digits != null ? o.digits : 3));
        return "<code>" + escHtml(txt) + "</code>";
      }
      return "<code>" + escHtml(String(val)) + "</code>";
    }

    function fmtCi(lo, hi) {
      if (typeof lo !== "number" || typeof hi !== "number" || !Number.isFinite(lo) || !Number.isFinite(hi)) return fmtNullable(null);
      return "<code>[" + escHtml(lo.toFixed(3)) + ", " + escHtml(hi.toFixed(3)) + "]</code>";
    }

    function fmtGateBadge(label, passed, techKey) {
      const ttl = techKey ? (' title="' + escHtml(techKey) + '"') : "";
      return '<span class="' + (passed ? "pill live" : "pill danger") + '"' + ttl + ">" + escHtml(label + ": " + (passed ? "PASS" : "BLOCKED")) + "</span>";
    }

    function proofScorecardUrl(basePath) {
      const logVal = (proofLogFilter || "").trim();
      return logVal ? (basePath + "?log=" + encodeURIComponent(logVal)) : basePath;
    }

    function renderProofScorecard(sc) {
      proofScorecardData = sc;
      const tierEl = document.getElementById("proof-sc-tier");
      const labelEl = document.getElementById("proof-sc-label");
      const supEl = document.getElementById("proof-sc-suppression");
      const armsTbody = document.getElementById("proof-sc-arms-tbody");
      const pairsTbody = document.getElementById("proof-sc-pairs-tbody");
      const ledgerEl = document.getElementById("proof-sc-ledger");
      const metaEl = document.getElementById("proof-sc-meta");
      if (!armsTbody) return;

      if (!sc) {
        armsTbody.innerHTML = '<tr><td colspan="9" class="hint">Verified Scorecard needs live local mode. Run <code>crsi-ui</code> to inspect scorecards.</td></tr>';
        if (pairsTbody) pairsTbody.innerHTML = '<tr><td colspan="7" class="hint">No head-to-head comparison rows loaded.</td></tr>';
        return;
      }

      if (tierEl) tierEl.textContent = "Evidence Strength: " + String(sc.evidence_tier || "unknown");
      if (labelEl) labelEl.textContent = String(sc.evidence_label || "unlabeled");
      if (supEl) {
        const sup = !!sc.inferential_stats_suppressed;
        supEl.className = sup ? "pill warn" : "pill live";
        supEl.textContent = sup ? "Not Enough Paired Data for Final Proof" : "Ready for Statistical Proof";
      }

      const anti = sc.anti_survivorship || {};
      [
        ["proof-kpi-eligible", anti.eligible_runs],
        ["proof-kpi-timeouts", anti.timeout_count],
        ["proof-kpi-exclusions", anti.exclusions_count],
        ["proof-kpi-mismatched", anti.mismatched_groups_count]
      ].forEach(([id, v]) => { const e = document.getElementById(id); if (e) e.textContent = v == null ? "0" : String(v); });

      const arms = Array.isArray(sc.arm_rows) ? sc.arm_rows : [];
      armsTbody.innerHTML = arms.length ? arms.map((r) => {
        const reason = r.cost_per_solved_task_null_reason ? '<div class="hint">' + escHtml(r.cost_per_solved_task_null_reason) + "</div>" : "";
        return (
          "<tr><td><strong>" + escHtml(r.arm) + "</strong></td>" +
          "<td><code>" + escHtml(r.verified_solve_display || "not_assessable") + "</code></td>" +
          "<td><code>" + escHtml(r.zero_repeat_error_display || "not_assessable") + "</code></td>" +
          "<td><code>" + escHtml(r.unreverted_regression_display || "not_assessable") + "</code></td>" +
          "<td><code>" + escHtml(r.timeout_display || "0/0") + "</code></td>" +
          "<td><code>" + escHtml(String(r.excluded_runs != null ? r.excluded_runs : 0)) + "</code></td>" +
          "<td>" + fmtNullable(r.actual_tokens_mean, { digits: 1 }) + " / " + fmtNullable(r.actual_cost_usd_mean, { usd: true }) + "</td>" +
          "<td>" + fmtNullable(r.estimated_tokens_mean, { digits: 1 }) + "</td>" +
          "<td>" + fmtNullable(r.cost_per_solved_task_usd, { usd: true }) + reason + "</td></tr>"
        );
      }).join("") : '<tr><td colspan="9" class="hint">No benchmark comparison rows loaded yet (showing project history only). Enter a local benchmark <code>.jsonl</code> path above to compare groups.</td></tr>';

      if (pairsTbody) {
        const pairs = Array.isArray(sc.pairwise_rows) ? sc.pairwise_rows : [];
        pairsTbody.innerHTML = pairs.length ? pairs.map((p) => (
          "<tr><td><code>" + escHtml(p.pair_key) + "</code></td>" +
          "<td><code>" + escHtml(p.metric) + "</code></td>" +
          "<td><code>" + escHtml(String(p.observed) + " / " + String(p.paired_group_count)) + "</code></td>" +
          "<td>" + fmtNullable(p.mean_delta, { digits: 4 }) + "</td>" +
          "<td><code>" + escHtml(String(p.wins) + "W / " + String(p.ties) + "T / " + String(p.losses) + "L") + "</code></td>" +
          "<td>" + fmtNullable(p.sign_test_p_value, { digits: 4 }) + "</td>" +
          "<td>" + fmtCi(p.bootstrap_ci_low, p.bootstrap_ci_high) + "</td></tr>"
        )).join("") : '<tr><td colspan="7" class="hint">No head-to-head comparison pairs in this scorecard yet.</td></tr>';
      }

      if (ledgerEl) {
        const ls = sc.ledger_summary;
        ledgerEl.innerHTML = ls ? (
          '<div class="mini-card"><strong>Saved Lessons Summary (This Project):</strong> ' +
          "<code>" + escHtml(String(ls.total_entries)) + "</code> runs (<code>" +
          escHtml(String(ls.accepted) + " Kept / " + String(ls.rejected) + " Undone / " + String(ls.baseline) + " Baseline") + "</code>) · " +
          "Code pass rate: <code>" + escHtml(String(ls.code_accepted) + "/" + String(ls.code_runs)) + "</code> (" + fmtNullable(ls.code_acceptance_rate, { pct: true }) + ") · " +
          "Follow-up fix rate: <code>" + escHtml(ls.post_hoc_rework_display || "Not Measurable Yet") + "</code> · " +
          "Avoided repeating rejected ideas: <code>" + escHtml(ls.repeat_rejection_avoidance_display || "Not Measurable Yet") + "</code></div>"
        ) : '<span class="hint">No project history summary attached.</span>';
      }

      if (metaEl) {
        const reasons = (sc.insufficiency_reasons || []).map((r) => "<li>" + escHtml(r) + "</li>").join("");
        const caveats = (sc.scope_caveats || []).map((c) => "<li>" + escHtml(c) + "</li>").join("");
        const arts = (sc.source_artifacts || []).map((a) => "<code>" + escHtml((a.role || "artifact") + ": " + (a.path || "")) + "</code>").join(" · ");
        metaEl.innerHTML =
          (reasons ? '<div class="hint" style="margin-bottom:4px;"><strong>Why This Is Not Final Proof Yet:</strong><ul class="risk-list">' + reasons + "</ul></div>" : "") +
          (caveats ? '<div class="hint" style="margin-bottom:4px;"><strong>Important Limits:</strong><ul class="risk-list">' + caveats + "</ul></div>" : "") +
          (arts ? '<div class="hint"><strong>Source Files:</strong> ' + arts + "</div>" : "");
      }
    }

    function renderApprovalQueue(q) {
      proofQueueData = q;
      const countsEl = document.getElementById("proof-aq-counts");
      const pendEl = document.getElementById("proof-aq-pending");
      const verEl = document.getElementById("proof-aq-verified");
      const unvEl = document.getElementById("proof-aq-unverified");
      if (!pendEl) return;

      if (!q) {
        pendEl.innerHTML = '<div class="hint">Pending Cross-Project Lessons require running <code>crsi-ui</code> locally.</div>';
        return;
      }
      if (countsEl) {
        countsEl.textContent = (q.pending_count || 0) + " pending · " + (q.verified_count || 0) + " shared across projects · " + (q.unverified_lessons_count || 0) + " advisory notes";
      }

      const pending = Array.isArray(q.pending_rules) ? q.pending_rules : [];
      pendEl.innerHTML = pending.length ? pending.map((r) => {
        const g = r.gates || {}, ready = !!r.pre_approval_ready;
        const viols = (r.violations || []).length
          ? '<div class="hint" style="color:var(--red);margin-top:4px;"><strong>Safety checks blocking approval:</strong> ' + escHtml(r.violations.join("; ")) + "</div>"
          : "";
        const refs = (r.source_refs || []).map((s) => '<span class="pill stack">' + escHtml(s) + "</span>").join(" ");
        return (
          '<div class="mini-card" data-rule-card="' + escHtml(r.rule_id) + '">' +
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">' +
              '<div><strong><code>' + escHtml(r.rule_id) + '</code></strong> <span class="pill">' + escHtml(r.status || "pending") + "</span> " +
              '<span class="hint" title="' + escHtml((r.current_scope || "project_private") + " → " + (r.target_scope || "global_verified")) + '">This Project Only → Shared Across Projects</span></div>' +
              '<div style="display:flex;gap:5px;flex-wrap:wrap;">' +
                fmtGateBadge("Secrets Scrubbed", !!g.secret_scrubbed, "secret_scrubbed") +
                fmtGateBadge("Verified Proof", !!g.verifiable_provenance, "verifiable_provenance") +
                fmtGateBadge("Human Approval", !!g.explicit_approval, "explicit_approval") +
              "</div></div>" +
            '<div style="margin-top:6px;"><strong>When:</strong> ' + escHtml(r.when || "") + "</div>" +
            (r.action_do ? "<div><strong>Do:</strong> " + escHtml(r.action_do) + "</div>" : "") +
            (r.action_avoid ? "<div><strong>Avoid:</strong> " + escHtml(r.action_avoid) + "</div>" : "") +
            (r.because ? '<div class="hint"><strong>Why:</strong> ' + escHtml(r.because) + "</div>" : "") +
            (refs ? '<div style="margin-top:5px;display:flex;gap:4px;flex-wrap:wrap;">' + refs + "</div>" : "") + viols +
            '<div class="proof-actions">' +
              '<input type="text" class="proof-note-input" placeholder="Optional review note (why approve or reject)..." aria-label="Review note for ' + escHtml(r.rule_id) + '" />' +
              '<button type="button" class="btn primary" title="Share this verified lesson across all your projects" data-aq-action="approve" data-rule-id="' + escHtml(r.rule_id) + '"' + (ready ? "" : " disabled") + '>Approve (Share Across Projects)</button>' +
              '<button type="button" class="btn danger" title="Keep it out of global memory" data-aq-action="reject" data-rule-id="' + escHtml(r.rule_id) + '">Reject (Keep Out of Global)</button>' +
            "</div></div>"
        );
      }).join("") : '<div class="hint">No pending project lessons waiting for your approval.</div>';

      if (verEl) {
        const verified = Array.isArray(q.global_verified_rules) ? q.global_verified_rules : [];
        verEl.innerHTML = verified.length ? verified.map((gr) => (
          '<div class="mini-card"><strong><code>' + escHtml(gr.global_key || gr.rule_id) + '</code></strong> ' +
          '<span class="pill live" title="global_verified">Shared Across Projects</span> <span class="pill stack">' + escHtml(gr.authority || "canonical") + "</span>" +
          '<div style="margin-top:4px;">' + escHtml(gr.when || "") + (gr.action_do ? " → " + escHtml(gr.action_do) : "") + "</div></div>"
        )).join("") : '<div class="hint">No lessons have been shared across projects yet.</div>';
      }

      if (unvEl) {
        const unv = Array.isArray(q.unverified_candidate_lessons) ? q.unverified_candidate_lessons : [];
        unvEl.innerHTML = unv.length ? unv.slice(0, 20).map((u) => (
          '<div class="mini-card"><span class="pill warn">' + escHtml(u.advisory_tag || "[UNVERIFIED CANDIDATE]") + "</span> " +
          "<strong>" + escHtml(u.problem_id || u.verdict || "lesson") + "</strong>" +
          '<div style="margin-top:4px;">' + escHtml(u.rationale || u.observed_outcome || "") + "</div>" +
          '<div class="hint">' + escHtml(u.promotion_policy || "Advisory only — never auto-shared") + "</div></div>"
        )).join("") : '<div class="hint">No unverified advisory notes in <code>lessons.jsonl</code>.</div>';
      }
    }

    function renderOwnershipInventory(inv) {
      proofOwnershipData = inv;
      const listEl = document.getElementById("proof-own-list");
      const countsEl = document.getElementById("proof-own-counts");
      if (!listEl) return;

      if (!inv) {
        listEl.innerHTML = '<div class="hint">Your Data &amp; Privacy Controls require running <code>crsi-ui</code> locally.</div>';
        return;
      }

      const recsObj = inv.records || {}, flat = [];
      Object.keys(recsObj).forEach((s) => (recsObj[s] || []).forEach((it) => flat.push(it)));
      if (countsEl) countsEl.textContent = flat.length + " saved item(s) · history entries: " + String(inv.sim_ledger_entries || 0);
      if (!flat.length) {
        listEl.innerHTML = '<div class="hint">No saved items in the selected memory store.</div>';
        return;
      }

      const storeNames = { local_rules: "This Project Guardrails", global_rules: "Shared Guardrails", gists: "Short Takeaways", conversations: "Session Notes" };
      const scopeNames = { project_private: "This Project Only", global_verified: "Shared Across Projects" };
      listEl.innerHTML = flat.slice(0, 80).map((rec) => {
        const st = String(rec.store || ""), rid = String(rec.id || "");
        const summary = rec.summary || rec.when || rec.prompt || rec.action_do || "";
        const canSup = st === "local_rules" || st === "gists";
        const delLabel = st === "global_rules" ? "Retract from Shared" : (st === "conversations" ? "Delete" : "Archive");
        const scTxt = scopeNames[rec.scope_class] || rec.scope_class || "";
        return (
          '<div class="mini-card">' +
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">' +
              '<div><strong><code>' + escHtml(rid) + '</code></strong> <span class="pill" title="' + escHtml(st) + '">' + escHtml(storeNames[st] || st) + "</span></div>" +
              '<div style="display:flex;gap:4px;flex-wrap:wrap;">' +
                '<span class="pill stack" title="CoALA memory type">Type: ' + escHtml(rec.coala_type || "unknown") + "</span>" +
                '<span class="pill" title="' + escHtml(rec.scope_class || "") + '">' + escHtml(scTxt) + "</span>" +
                '<span class="pill live">' + escHtml(rec.authority || "canonical") + "</span>" +
              "</div></div>" +
            '<div style="margin-top:4px;">' + escHtml(String(summary).slice(0, 220)) + "</div>" +
            '<div class="proof-actions">' +
              '<button type="button" class="btn" data-own-action="inspect" data-store="' + escHtml(st) + '" data-id="' + escHtml(rid) + '">Inspect</button>' +
              '<button type="button" class="btn" data-own-action="export" data-store="' + escHtml(st) + '" data-id="' + escHtml(rid) + '">Export Copy</button>' +
              (canSup ? '<button type="button" class="btn" data-own-action="supersede" data-store="' + escHtml(st) + '" data-id="' + escHtml(rid) + '">Replace (Supersede)</button>' : "") +
              '<button type="button" class="btn danger" data-own-action="delete" data-store="' + escHtml(st) + '" data-id="' + escHtml(rid) + '">' + escHtml(delLabel) + "</button>" +
            "</div></div>"
        );
      }).join("");
    }

    function ensureAeglFeedPanel() {
      const pane = document.getElementById("tab-pane-proof");
      if (!pane || document.getElementById("proof-aegl-panel")) return;
      const sec = document.createElement("section");
      sec.className = "panel";
      sec.id = "proof-aegl-panel";
      sec.innerHTML = '<h3><span title="AEGL Live Evidence Feed (crsi.aegl_live_feed.v1)">0. AEGL Live Evidence Feed</span><span style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;"><span id="proof-aegl-state" class="pill warn">State: loading...</span><span id="proof-aegl-tier" class="pill stack">Tier: null</span><span id="proof-aegl-verdict" class="pill">Gate: null</span><button id="btn-proof-aegl-refresh" class="btn live-only" type="button">↻ Refresh AEGL</button></span></h3><div id="proof-aegl-error" class="mini-card reject" role="alert" style="display:none;"></div><div id="proof-aegl-body"></div>';
      const anchor = document.getElementById("proof-scorecard-panel");
      if (anchor) pane.insertBefore(sec, anchor);
      else pane.appendChild(sec);
    }

    function renderAeglFeed(feed) {
      proofAeglFeedData = feed;
      ensureAeglFeedPanel();
      const sEl = document.getElementById("proof-aegl-state"), tEl = document.getElementById("proof-aegl-tier");
      const vEl = document.getElementById("proof-aegl-verdict"), eEl = document.getElementById("proof-aegl-error"), bEl = document.getElementById("proof-aegl-body");
      if (!bEl) return;
      if (!feed) { if (sEl) { sEl.className = "pill warn"; sEl.textContent = "State: offline"; } bEl.innerHTML = '<div class="hint">AEGL Live Evidence Feed requires running <code>crsi-ui</code> locally.</div>'; return; }
      const isErr = !!feed.fail_closed || feed.state === "error", isEmpty = feed.state === "empty";
      const runs = feed.runs || {}, bench = feed.benchmark || {}, cands = feed.candidates || {}, gate = feed.gate_status || {}, tel = runs.telemetry || {}, promo = feed.promotion || {};
      if (sEl) { sEl.className = isErr ? "pill danger" : (isEmpty ? "pill warn" : "pill live"); sEl.textContent = isErr ? "FAIL-CLOSED ERROR" : (isEmpty ? "Empty (No AEGL Runs Yet)" : "Live Artifacts OK"); }
      if (tEl) tEl.textContent = "Tier: " + (runs.evidence_tier ? String(runs.evidence_tier) : "null") + (runs.human_verified ? " (human_verified)" : "");
      if (vEl) { const v = gate.verdict; vEl.className = isErr || v === "REJECT" ? "pill danger" : (v === "PROMOTE" ? "pill live" : "pill warn"); vEl.textContent = "Gate: " + (v ? String(v) : "null"); }
      const errs = Array.isArray(feed.errors) ? feed.errors : [];
      if (eEl) { eEl.style.display = (isErr && errs.length) ? "block" : "none"; eEl.innerHTML = (isErr && errs.length) ? ('<strong>Fail-Closed Artifact Error:</strong><ul class="risk-list">' + errs.map((e) => "<li>" + escHtml(String(e)) + "</li>").join("") + "</ul>") : ""; }
      const sh = bench.split_hashes || {}, sc = bench.split_counts || {}, skeys = Object.keys(sh), counts = runs.arm_run_counts || {};
      const la = bench.leak_audit || {}, armRows = Array.isArray(runs.arm_metrics) ? runs.arm_metrics : [];
      const armHtml = armRows.length ? armRows.map((a) => "<tr><td><strong>" + escHtml(a.arm) + "</strong></td><td><code>" + escHtml(String(a.run_count)) + "</code></td><td>" + fmtNullable(a.verified_solve_rate, { pct: true }) + "</td><td><code>" + escHtml(String(a.critical_regression_count || 0)) + "</code></td><td><code>" + escHtml(String(a.timeout_count || 0) + "/" + String(a.excluded_count || 0)) + "</code></td><td>" + fmtNullable(a.median_wall_time_sec, { digits: 2 }) + "</td><td>" + fmtNullable(a.actual_tokens_mean, { digits: 1 }) + " / " + fmtNullable(a.actual_cost_usd_mean, { usd: true }) + "</td><td>" + fmtNullable(a.estimated_tokens_mean, { digits: 1 }) + "</td></tr>").join("") : '<tr><td colspan="8" class="hint">' + (isErr ? "Fail-closed error: metrics withheld until corrupt/stale artifacts are fixed." : "No AEGL arm runs recorded yet (honest null state).") + "</td></tr>";
      const splitsHtml = skeys.length ? ("<strong>Frozen Splits:</strong> " + skeys.map((k) => "<code>" + escHtml(k) + "</code>" + (sc[k] != null ? " (N=" + escHtml(String(sc[k])) + ")" : "") + ": <code>" + escHtml(String(sh[k]).slice(0, 12)) + "…</code>").join(" · ")) : "No benchmark split hashes yet (honest <code>null</code> state).";
      const candItems = Array.isArray(cands.items) ? cands.items : [];
      const conflictBadge = (cands.conflict_count || 0) > 0 ? ' <span class="pill danger">' + escHtml(String(cands.conflict_count) + " conflict(s)") + "</span>" : "";
      const candHtml = isErr ? '<div class="hint">Fail-closed error: candidate diffs withheld until artifacts are fixed.</div>' : (candItems.length ? candItems.map((c) => {
        const st = String(c.status || "quarantined"), stCls = st === "active" ? "pill live" : ((st === "rejected" || st === "contested") ? "pill danger" : "pill warn");
        const sup = Array.isArray(c.supporting_sim_ids) ? c.supporting_sim_ids : [], con = Array.isArray(c.contradictory_sim_ids) ? c.contradictory_sim_ids : [];
        const hasCon = !!c.has_conflict || con.length > 0, rej = Array.isArray(c.rejection_reasons) ? c.rejection_reasons : [];
        const scObj = c.scope && typeof c.scope === "object" ? c.scope : {}, scTags = (scObj.stack_tags || []).concat(scObj.path_patterns || []).map((x) => escHtml(String(x))).join(", ");
        const diffLines = '<span class="diff-line-hunk">@@ when: ' + escHtml(String(c.when || "(missing)")) + " @@</span>" + (c.action ? ('<span class="diff-line-add">+ action: ' + escHtml(String(c.action)) + "</span>") : "") + (c.rationale ? ('<span class="diff-line-del">- basis: ' + escHtml(String(c.rationale)) + "</span>") : "");
        const rejHtml = rej.length ? rej.map((r) => "<code>" + escHtml(String(r)) + "</code>").join(" · ") : (c.exit_eligible ? "None (eligible for gate)" : "None recorded");
        return '<div class="mini-card' + (hasCon ? " reject" : " lesson") + '"><div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;"><span><code>' + escHtml(String(c.candidate_id || "")) + '</code> <span class="' + stCls + '">' + escHtml(st) + "</span>" + (hasCon ? ' <span class="pill danger">CONFLICT</span>' : "") + '</span><span class="hint">Scope: ' + (scTags || "—") + '</span></div><pre class="diff-box" style="margin-top:6px;">' + diffLines + '</pre><div class="hint" style="margin-top:4px;"><strong>Supporting:</strong> ' + (sup.length ? sup.map((id) => "<code>" + escHtml(String(id)) + "</code>").join(", ") : "none") + ' · <strong>Contradicting:</strong> ' + (con.length ? con.map((id) => "<code>" + escHtml(String(id)) + "</code>").join(", ") : "none") + '</div><div class="hint" style="margin-top:2px;"><strong>Exit / Rejection Reasons:</strong> ' + rejHtml + "</div></div>";
      }).join("") : '<div class="hint">No quarantined candidate drafts yet (run <code>crsi-run evaluate --emit-aegl-candidate</code> to draft).</div>');
      const promoHtml = '<div id="proof-aegl-promotion" class="mini-card" style="margin-top:8px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;"><span><strong>Active Pointer:</strong> <code>v' + escHtml(String(promo.version || 0)) + '</code> · ' + (promo.active_candidate_id ? ('<code>' + escHtml(String(promo.active_candidate_id)) + '</code>') : '<span class="hint">none</span>') + ' · <span class="pill ' + (promo.enabled ? "live" : "warn") + '">' + escHtml(String(promo.status || "none")) + '</span></span>' + (promo.can_rollback ? '<button id="btn-proof-aegl-rollback" class="btn danger live-only" type="button">Rollback Active</button>' : '<span class="hint">No active promotion to roll back</span>') + "</div>";
      bEl.innerHTML = '<div class="kpi-grid"><div class="kpi"><div class="kpi-label">Manifest Version</div><div class="kpi-val blue">' + (bench.manifest_version ? "<code>" + escHtml(String(bench.manifest_version)) + "</code>" : fmtNullable(null)) + '</div><div class="kpi-sub">' + (la.leaks_detected != null ? ("Leaks: " + escHtml(String(la.leaks_detected))) : "No frozen manifest yet (null)") + '</div></div><div class="kpi"><div class="kpi-label">Arm Runs</div><div class="kpi-val">' + escHtml(String(runs.total_runs || 0)) + '</div><div class="kpi-sub">' + escHtml(Object.keys(counts).map((k) => k + "=" + counts[k]).join(" · ") || "No runs yet") + '</div></div><div class="kpi"><div class="kpi-label">Quarantined Candidates</div><div class="kpi-val amber">' + escHtml(String(cands.quarantined_count || 0)) + '</div><div class="kpi-sub">Zero unverified auto-promotions</div></div><div class="kpi"><div class="kpi-label">Provider Tok / USD</div><div class="kpi-val">' + fmtNullable(tel.actual_tokens, { digits: 0 }) + " / " + fmtNullable(tel.actual_cost_usd, { usd: true }) + '</div><div class="kpi-sub">Est. (local): ' + fmtNullable(tel.estimated_tokens_total, { digits: 0 }) + '</div></div></div>' + promoHtml + '<div class="hint" style="margin-top:8px;">' + splitsHtml + '</div><div class="table-wrap" style="margin-top:8px;"><table><thead><tr><th>AEGL Arm</th><th>Runs</th><th>Verified Solve</th><th>Critical Reg.</th><th>TO/Excl</th><th>Wall (s)</th><th>Actual Tok / USD</th><th>Est. Tok</th></tr></thead><tbody>' + armHtml + '</tbody></table></div><div id="proof-aegl-candidates" style="margin-top:10px;"><h4 style="margin:0 0 6px 0;font-size:0.86rem;">Quarantined Candidate Diffs &amp; Evidence' + conflictBadge + '</h4>' + candHtml + "</div>";
      const rbBtn = document.getElementById("btn-proof-aegl-rollback");
      if (rbBtn) rbBtn.addEventListener("click", () => { if (!IS_OFFLINE_STATIC && window.confirm("Roll back active AEGL pointer?")) proofFetchJson("/api/proof/aegl/rollback", { method: "POST", body: { reason: "ui_manual_rollback" } }).then((r) => { showToast("AEGL rollback v" + String((r.pointer && r.pointer.version) || "?"), "ok"); refreshAeglFeed(); }).catch((e) => showToast("Rollback error: " + e.message, "err")); });
    }

    async function refreshAeglFeed() {
      if (IS_OFFLINE_STATIC) { renderAeglFeed(null); return; }
      try { renderAeglFeed(await proofFetchJson("/api/proof/aegl-feed")); }
      catch (err) { renderAeglFeed({ state: "error", fail_closed: true, errors: [String(err && err.message ? err.message : err)], gate_status: { verdict: "ERROR_FAIL_CLOSED" } }); }
    }

    async function refreshProofScorecard() {
      if (IS_OFFLINE_STATIC) { renderProofScorecard(null); return; }
      try { renderProofScorecard(await proofFetchJson(proofScorecardUrl("/api/proof/scorecard"))); }
      catch (err) { showToast("Scorecard error: " + err.message, "err"); }
    }

    async function refreshApprovalQueue() {
      if (IS_OFFLINE_STATIC) { renderApprovalQueue(null); return; }
      try { renderApprovalQueue(await proofFetchJson("/api/proof/approval-queue")); }
      catch (err) { showToast("Approval queue error: " + err.message, "err"); }
    }

    async function refreshOwnershipInventory() {
      if (IS_OFFLINE_STATIC) { renderOwnershipInventory(null); return; }
      const url = "/api/proof/ownership?store=" + encodeURIComponent(proofOwnershipStore) + "&scope=" + encodeURIComponent(proofOwnershipScope);
      try { renderOwnershipInventory(await proofFetchJson(url)); }
      catch (err) { showToast("Ownership load error: " + err.message, "err"); }
    }

    async function refreshProofTab() {
      const offBanner = document.getElementById("proof-offline-banner");
      if (offBanner) offBanner.style.display = IS_OFFLINE_STATIC ? "block" : "none";
      ensureAeglFeedPanel();
      await Promise.all([refreshAeglFeed(), refreshProofScorecard(), refreshApprovalQueue(), refreshOwnershipInventory()]);
    }

    async function handleApprovalDecision(action, ruleId, note) {
      if (IS_OFFLINE_STATIC) return;
      try {
        const res = await proofFetchJson("/api/proof/approval-queue/decide", {
          method: "POST", body: { rule_id: ruleId, decision: action, review_note: note || "" }
        });
        showToast("Rule " + ruleId + ": " + (res.action || res.decision || "updated"), "ok");
        await Promise.all([refreshApprovalQueue(), refreshOwnershipInventory()]);
      } catch (err) { showToast("Decision blocked: " + err.message, "err"); }
    }

    async function handleOwnershipExport(store, recordId) {
      if (IS_OFFLINE_STATIC) return;
      const params = new URLSearchParams({ store: store || "all" });
      if (recordId) params.set("id", recordId);
      try {
        const bundle = await proofFetchJson("/api/proof/ownership/export?" + params.toString());
        const caveatEl = document.getElementById("proof-own-caveat");
        if (caveatEl && bundle.redaction_caveat) {
          caveatEl.textContent = "Redaction Caveat: " + bundle.redaction_caveat;
          caveatEl.style.display = "block";
        }
        downloadTextFile("crsi_ownership_" + (store || "all") + (recordId ? "_" + recordId : "") + ".json", JSON.stringify(bundle, null, 2) + "\n");
        showToast("Exported " + (bundle.record_count || 0) + " record(s). Review redaction caveat before sharing.", "ok");
      } catch (err) { showToast("Export error: " + err.message, "err"); }
    }

    async function handleOwnershipAction(action, store, recordId) {
      if (action === "inspect") {
        const list = ((proofOwnershipData && proofOwnershipData.records) || {})[store] || [];
        const rec = list.find((r) => String(r.id || "") === recordId);
        const panel = document.getElementById("proof-own-inspect-panel"), pre = document.getElementById("proof-own-inspect-pre");
        if (panel && pre) { pre.textContent = rec ? JSON.stringify(rec, null, 2) : "Record not found."; panel.style.display = "block"; }
        return;
      }
      if (action === "export") { await handleOwnershipExport(store, recordId); return; }
      if (IS_OFFLINE_STATIC) return;
      if (action === "supersede") {
        const msg = store === "local_rules" ? "Replacement rule ID for " + recordId + ":" : "Revised summary for gist " + recordId + ":";
        const val = window.prompt(msg);
        if (!val || !val.trim()) return;
        const body = store === "local_rules" ? { store: store, id: recordId, by_rule_id: val.trim() } : { store: store, id: recordId, summary: val.trim() };
        try {
          await proofFetchJson("/api/proof/ownership/supersede", { method: "POST", body: body });
          showToast("Superseded " + recordId + " in " + store + ".", "ok");
          await Promise.all([refreshOwnershipInventory(), refreshApprovalQueue()]);
        } catch (err) { showToast("Supersede error: " + err.message, "err"); }
        return;
      }
      if (action === "delete") {
        if (!window.confirm("Confirm " + store + " removal/archival for '" + recordId + "'?")) return;
        try {
          const res = await proofFetchJson("/api/proof/ownership/delete", { method: "POST", body: { store: store, id: recordId } });
          showToast("Record " + recordId + " (" + (res.action || "removed") + ").", "ok");
          await Promise.all([refreshOwnershipInventory(), refreshApprovalQueue()]);
        } catch (err) { showToast("Delete error: " + err.message, "err"); }
      }
    }

    function wireProofUiEvents() {
      const prevSetTab = typeof setMainTab === "function" ? setMainTab : null;
      setMainTab = function (tab) {
        const proofPane = document.getElementById("tab-pane-proof"), btnProof = document.getElementById("tab-btn-proof");
        if (tab === "proof") {
          activeTab = "proof";
          ["executive", "arch", "convo", "classic"].forEach((k) => {
            const p = document.getElementById("tab-pane-" + k), b = document.getElementById("tab-btn-" + k);
            if (p) p.style.display = "none";
            if (b) { b.classList.remove("active"); b.setAttribute("aria-selected", "false"); }
          });
          if (proofPane) proofPane.style.display = "flex";
          if (btnProof) { btnProof.classList.add("active"); btnProof.setAttribute("aria-selected", "true"); }
          refreshProofTab();
          return;
        }
        if (proofPane) proofPane.style.display = "none";
        if (btnProof) { btnProof.classList.remove("active"); btnProof.setAttribute("aria-selected", "false"); }
        if (prevSetTab) prevSetTab(tab);
      };

      ensureAeglFeedPanel();
      const on = (id, ev, fn) => { const el = document.getElementById(id); if (el) el.addEventListener(ev, fn); };
      on("btn-proof-aegl-refresh", "click", refreshAeglFeed);
      on("tab-btn-proof", "click", () => setMainTab("proof"));
      on("btn-proof-sc-load", "click", () => { const i = document.getElementById("proof-sc-log-input"); proofLogFilter = (i && i.value) || ""; refreshProofScorecard(); });
      on("btn-proof-sc-json", "click", () => handleExecDownload(proofScorecardUrl("/api/proof/scorecard.json"), "scorecard.json"));
      on("btn-proof-sc-csv", "click", () => handleExecDownload(proofScorecardUrl("/api/proof/scorecard.csv"), "scorecard.csv"));
      on("btn-proof-sc-md", "click", () => handleExecDownload(proofScorecardUrl("/api/proof/scorecard.md"), "SCORECARD.md"));
      on("btn-proof-aq-refresh", "click", refreshApprovalQueue);
      on("proof-aq-pending", "click", (ev) => {
        const btn = ev.target.closest("button[data-aq-action]");
        if (!btn || btn.disabled) return;
        const card = btn.closest("[data-rule-card]"), noteInp = card ? card.querySelector(".proof-note-input") : null;
        handleApprovalDecision(btn.dataset.aqAction, btn.dataset.ruleId, noteInp ? noteInp.value : "");
      });
      on("proof-own-store", "change", (ev) => { proofOwnershipStore = ev.target.value || "all"; refreshOwnershipInventory(); });
      on("proof-own-scope-project", "click", () => {
        proofOwnershipScope = "project";
        const p = document.getElementById("proof-own-scope-project"), g = document.getElementById("proof-own-scope-global");
        if (p) { p.classList.add("active"); p.setAttribute("aria-pressed", "true"); }
        if (g) { g.classList.remove("active"); g.setAttribute("aria-pressed", "false"); }
        refreshOwnershipInventory();
      });
      on("proof-own-scope-global", "click", () => {
        proofOwnershipScope = "global";
        const p = document.getElementById("proof-own-scope-project"), g = document.getElementById("proof-own-scope-global");
        if (g) { g.classList.add("active"); g.setAttribute("aria-pressed", "true"); }
        if (p) { p.classList.remove("active"); p.setAttribute("aria-pressed", "false"); }
        refreshOwnershipInventory();
      });
      on("btn-proof-own-refresh", "click", refreshOwnershipInventory);
      on("btn-proof-own-export-all", "click", () => handleOwnershipExport(proofOwnershipStore, null));
      on("btn-proof-own-inspect-close", "click", () => { const p = document.getElementById("proof-own-inspect-panel"); if (p) p.style.display = "none"; });
      on("proof-own-list", "click", (ev) => {
        const btn = ev.target.closest("button[data-own-action]");
        if (btn) handleOwnershipAction(btn.dataset.ownAction, btn.dataset.store, btn.dataset.id);
      });

      if (typeof renderState === "function") {
        const prevRender = renderState;
        renderState = function (st) { prevRender(st); if (activeTab === "proof") refreshProofTab(); };
      }
    }

    wireProofUiEvents();
