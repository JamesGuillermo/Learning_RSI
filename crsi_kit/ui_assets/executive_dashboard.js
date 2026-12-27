    /* === Executive Dashboard (v0.9.2 Phase 2 — Pure Vanilla JS + Inline SVG, Zero CDNs) === */
    let activeTab = "executive";
    let execDashboardData = null;
    let execRefreshPending = false;
    let storyModelFilter = "ALL";
    let storyVerdictFilter = "ALL";
    let storyCategoryFilter = "ALL";
    let storySearchFilter = "";
    let gistSearchFilter = "";
    let gistKindFilter = "ALL";
    let gistEpistemicFilter = "ALL";
    let gistOpenOnly = false;

    function setMainTab(tab) {
      activeTab = (tab === "classic" || tab === "convo" || tab === "arch") ? tab : "executive";
      const execPane = document.getElementById("tab-pane-executive");
      const archPane = document.getElementById("tab-pane-arch");
      const convoPane = document.getElementById("tab-pane-convo");
      const classicPane = document.getElementById("tab-pane-classic");
      const btnExec = document.getElementById("tab-btn-executive");
      const btnArch = document.getElementById("tab-btn-arch");
      const btnConvo = document.getElementById("tab-btn-convo");
      const btnClassic = document.getElementById("tab-btn-classic");
      if (execPane) execPane.style.display = activeTab === "executive" ? "flex" : "none";
      if (archPane) archPane.style.display = activeTab === "arch" ? "flex" : "none";
      if (convoPane) convoPane.style.display = activeTab === "convo" ? "flex" : "none";
      if (classicPane) classicPane.style.display = activeTab === "classic" ? "flex" : "none";
      if (btnExec) btnExec.classList.toggle("active", activeTab === "executive");
      if (btnArch) btnArch.classList.toggle("active", activeTab === "arch");
      if (btnConvo) btnConvo.classList.toggle("active", activeTab === "convo");
      if (btnClassic) btnClassic.classList.toggle("active", activeTab === "classic");
      if (activeTab === "convo" && typeof refreshConvoJournal === "function") {
        refreshConvoJournal();
      }
      if (activeTab === "arch" && typeof refreshArchMap === "function") {
        refreshArchMap();
      }
    }

    function fmtPct(rate) {
      return typeof rate === "number" ? (rate * 100).toFixed(1) + "%" : "n/a";
    }

    function fmtTok(n) {
      const v = Number(n || 0);
      return v >= 1000 ? (v / 1000).toFixed(1) + "k" : String(v);
    }

    function _fmtHumanLabel(raw, map) {
      const key = String(raw || "").trim();
      if (!key) return "";
      if (map && map[key]) return map[key];
      return key.replace(/[_-]+/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
    }

    function renderExecHealthCard(card) {
      const badge = document.getElementById("exec-health-badge");
      const pre = document.getElementById("exec-health-lines");
      const meta = document.getElementById("exec-health-meta");
      if (!badge || !pre) return;
      const c = card || { verdict: "IDLE", lines: ["Waiting for workspace status..."], source: "derived" };
      const v = String(c.verdict || "IDLE").toUpperCase();
      const vTips = {
        PASS: "All quick workspace checks passed",
        FAIL: "One or more quick workspace checks failed — inspect details below",
        OFFLINE: "Offline viewer mode — start crsi-ui locally to run live checks",
        IDLE: "Quick health check has not been run yet"
      };
      badge.className = "pill " + (v === "PASS" ? "live" : (v === "FAIL" ? "danger" : "warn"));
      badge.textContent = v;
      badge.title = vTips[v] || ("Workspace health status: " + v);
      pre.textContent = (c.lines && c.lines.length ? c.lines : [c.text || "No workspace health data yet."]).join("\n");
      if (meta) {
        meta.textContent = c.source === "eval_fast_card"
          ? ("Live quick check (--fast-only --card) · " + (c.duration_ms || 0) + "ms")
          : "Estimated from recent log — click Run Quick Health Check to run live tests now";
      }
    }

    function populateStorySelects(rows) {
      const modelSel = document.getElementById("story-filter-model");
      if (!modelSel) return;
      const models = Array.from(new Set((rows || []).map((r) => r.model).filter(Boolean))).sort();
      const prev = storyModelFilter;
      modelSel.innerHTML = '<option value="ALL">All Models</option>' +
        models.map((m) => '<option value="' + escHtml(m) + '">' + escHtml(m) + "</option>").join("");
      modelSel.value = models.includes(prev) ? prev : "ALL";
      storyModelFilter = modelSel.value;
    }

    function renderStoryTable() {
      const tbody = document.getElementById("exec-story-tbody");
      const countEl = document.getElementById("exec-story-count");
      if (!tbody || !execDashboardData) return;
      const allRows = execDashboardData.story_rows || [];
      const q = storySearchFilter.trim().toLowerCase();
      const filtered = allRows.filter((r) => {
        if (storyModelFilter !== "ALL" && r.model !== storyModelFilter) return false;
        if (storyVerdictFilter !== "ALL" && r.verdict !== storyVerdictFilter) return false;
        if (storyCategoryFilter !== "ALL" && r.change_category !== storyCategoryFilter) return false;
        if (q) {
          const hay = (r.id + " " + r.problem_id + " " + r.model + " " + r.target + " " + r.rationale).toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      if (countEl) countEl.textContent = "Showing " + filtered.length + " of " + allRows.length + " recorded run(s)";
      if (!filtered.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="hint">No recorded runs match your current filters — try clearing search or switching dropdowns back to All.</td></tr>';
        return;
      }
      const verdictTips = {
        Accepted: "Passed checks and kept",
        Rejected: "Failed checks and auto-reverted",
        Baseline: "Starting benchmark before edits"
      };
      tbody.innerHTML = filtered.slice().reverse().map((r) => {
        const vCls = r.verdict === "Accepted" ? "accepted" : (r.verdict === "Rejected" ? "rejected" : "baseline");
        const sc = typeof r.candidate_score === "number" ? r.candidate_score.toFixed(3) : "-";
        const delta = typeof r.score_delta === "number" ? (" (" + (r.score_delta >= 0 ? "+" : "") + r.score_delta.toFixed(3) + ")") : "";
        const fixTag = r.is_post_hoc_fix
          ? ' <span class="pill warn" title="post-hoc fix: a later change that patched an earlier accepted edit — lower is better">follow-up fix</span>'
          : "";
        return (
          "<tr>" +
            "<td><code>" + escHtml(r.id) + "</code></td>" +
            '<td><span class="pill stack" title="Change type: ' + escHtml(r.change_category) + '">' + escHtml(_fmtHumanLabel(r.change_category)) + "</span></td>" +
            '<td><span class="verdict ' + vCls + '" title="' + escHtml(verdictTips[r.verdict] || r.verdict) + '">' + escHtml(r.verdict) + "</span></td>" +
            "<td>" + escHtml(r.model || "-") + "</td>" +
            "<td><code>" + escHtml(r.problem_id || "-") + "</code>" + fixTag + "</td>" +
            '<td title="Score after change (change vs. baseline; higher is better)">' + escHtml(sc + delta) + "</td>" +
            "<td>" + escHtml(r.rationale || r.observed_outcome || "-") + "</td>" +
          "</tr>"
        );
      }).join("");
    }

    function renderRulesPanel(rules) {
      const el = document.getElementById("exec-rules-list");
      const badge = document.getElementById("exec-rules-count");
      if (!el) return;
      const list = rules || [];
      if (badge) badge.textContent = list.length + " active guardrail(s)";
      if (!list.length) {
        el.innerHTML = '<div class="hint">No active Do / Avoid guardrails yet — add or approve rules in <code>crsi_rules.jsonl</code> as you learn.</div>';
        return;
      }
      const scopeMap = { project: "This Project", global: "All Projects" };
      el.innerHTML = list.map((r) => {
        const stCls = (r.status === "active" || r.status === "approved") ? "live" : (r.status === "contested" ? "warn" : "");
        const excCount = (r.exceptions || []).length;
        const salHtml = typeof r.salience === "number"
          ? '<span class="pill" title="Freshness / Priority (salience): higher means more recently reinforced">Priority ' + escHtml(r.salience.toFixed(2)) + "</span>"
          : "";
        const scopeLbl = _fmtHumanLabel(r.scope_tier || "project", scopeMap);
        return (
          '<div class="mini-card lesson">' +
            '<div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-bottom:4px;">' +
              '<strong><code>' + escHtml(r.rule_id) + '</code> · <span title="Rule scope: ' + escHtml(r.scope_tier || "project") + '">' + escHtml(scopeLbl) + "</span></strong>" +
              '<span style="display:flex;gap:4px;flex-wrap:wrap;">' +
                salHtml +
                '<span class="pill ' + stCls + '" title="Guardrail status">' + escHtml(_fmtHumanLabel(r.status || "candidate")) + (excCount ? " · " + excCount + " exception(s)" : "") + "</span>" +
              "</span>" +
            "</div>" +
            '<div class="hint"><strong>When:</strong> ' + escHtml(r.when || "-") + "</div>" +
            "<div><strong>Do:</strong> " + escHtml(r.action_do || "-") + "</div>" +
            (r.action_avoid ? '<div class="hint"><strong>Avoid:</strong> ' + escHtml(r.action_avoid) + "</div>" : "") +
            (r.because ? '<div class="hint"><strong>Why:</strong> ' + escHtml(r.because) + "</div>" : "") +
          "</div>"
        );
      }).join("");
    }

    function populateGistSelects(gists) {
      const kindSel = document.getElementById("gist-filter-kind");
      const epSel = document.getElementById("gist-filter-epistemic");
      if (!kindSel || !epSel) return;
      const kinds = Array.from(new Set((gists || []).map((g) => g.kind).filter(Boolean))).sort();
      const eps = Array.from(new Set((gists || []).map((g) => g.epistemic_status).filter(Boolean))).sort();
      const epMap = { grounded_note: "Grounded Note", verified: "Verified", hypothesis: "Working Idea", open_question: "Needs Answer" };
      kindSel.innerHTML = '<option value="ALL">All Types</option>' +
        kinds.map((k) => '<option value="' + escHtml(k) + '">' + escHtml(_fmtHumanLabel(k)) + "</option>").join("");
      kindSel.value = kinds.includes(gistKindFilter) ? gistKindFilter : "ALL";
      gistKindFilter = kindSel.value;
      epSel.innerHTML = '<option value="ALL">All Confidence Levels</option>' +
        eps.map((e) => '<option value="' + escHtml(e) + '">' + escHtml(_fmtHumanLabel(e, epMap)) + "</option>").join("");
      epSel.value = eps.includes(gistEpistemicFilter) ? gistEpistemicFilter : "ALL";
      gistEpistemicFilter = epSel.value;
    }

    function renderGistsPanel() {
      const el = document.getElementById("exec-gists-list");
      const badge = document.getElementById("exec-gists-count");
      if (!el || !execDashboardData) return;
      const all = execDashboardData.gists || [];
      const q = gistSearchFilter.trim().toLowerCase();
      const filtered = all.filter((g) => {
        if (gistKindFilter !== "ALL" && g.kind !== gistKindFilter) return false;
        if (gistEpistemicFilter !== "ALL" && g.epistemic_status !== gistEpistemicFilter) return false;
        if (gistOpenOnly && !String(g.open_question || "").trim()) return false;
        if (q) {
          const tags = (g.concept_tags || []).join(" ");
          const hay = (g.gist_id + " " + g.kind + " " + tags + " " + g.summary + " " + (g.open_question || "")).toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      if (badge) badge.textContent = "Showing " + filtered.length + " of " + all.length + " takeaway(s)";
      if (!filtered.length) {
        el.innerHTML = '<div class="hint">No matching takeaways yet — save one with <code>crsi-sim gist add</code>.</div>';
        return;
      }
      const epMap = { grounded_note: "Grounded Note", verified: "Verified", hypothesis: "Working Idea", open_question: "Needs Answer" };
      el.innerHTML = filtered.map((g) => {
        const when = String(g.created_at || "").slice(0, 10);
        const tags = (g.concept_tags || []).map((t) => '<span class="pill stack">' + escHtml(t) + "</span>").join(" ");
        const openQ = String(g.open_question || "").trim();
        const kindLbl = _fmtHumanLabel(g.kind || "note");
        const epLbl = _fmtHumanLabel(g.epistemic_status || "", epMap);
        return (
          '<div class="mini-card">' +
            '<div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-bottom:4px;">' +
              '<strong><code>' + escHtml(g.gist_id) + '</code> · <span title="Takeaway type: ' + escHtml(g.kind || "note") + '">' + escHtml(kindLbl) + "</span></strong>" +
              '<span class="hint" title="Confidence: ' + escHtml(g.epistemic_status || "unrated") + ' · Reinforced ' + escHtml(g.recurrence_count || 1) + ' time(s)">' +
                escHtml(when) + (epLbl ? " · " + escHtml(epLbl) : "") + " · seen " + escHtml(g.recurrence_count || 1) + "×" +
              "</span>" +
            "</div>" +
            "<div>" + escHtml(g.summary || "") + "</div>" +
            (openQ ? '<div class="gist-open-q"><strong>Open Question (needs answer):</strong> ' + escHtml(openQ) + "</div>" : "") +
            (tags ? '<div style="margin-top:6px;display:flex;gap:4px;flex-wrap:wrap;">' + tags + "</div>" : "") +
          "</div>"
        );
      }).join("");
    }

    function renderExecDashboard(data) {
      execDashboardData = data;
      renderExecHealthCard(data.health_card);
      if (typeof renderLiveLearningMonitor === "function") {
        renderLiveLearningMonitor(data);
      }
      if (typeof renderMemoryScoreboard === "function") {
        renderMemoryScoreboard(data);
      }
      if (typeof renderSkillsDashboard === "function") {
        renderSkillsDashboard(data);
      }
      populateStorySelects(data.story_rows || []);
      renderStoryTable();
      renderRulesPanel(data.rules || []);
      populateGistSelects(data.gists || []);
      renderGistsPanel();
    }

    function _offlineRatio(num, den) {
      if (den <= 0) return { numerator: num, denominator: 0, rate: null, display: "null (0/0)" };
      const rate = Number((num / den).toFixed(4));
      return { numerator: num, denominator: den, rate: rate, display: num + "/" + den + " (" + (rate * 100).toFixed(1) + "%)" };
    }

    function _buildOfflineLiveMonitor(entries, acc, rej, lastTok) {
      const seenRej = new Set();
      const decided = [];
      const bySig = {};
      entries.forEach((e, idx) => {
        const v = e.verdict || "";
        const id = e.id || ("E" + idx);
        const pid = String(e.problem_id || "").trim().toUpperCase();
        if (v === "Rejected") {
          const sig = pid || ("UNCLASSIFIED_" + idx);
          if (!bySig[sig]) {
            bySig[sig] = { signature: sig, first_seen_id: id, last_seen_id: id, total_occurrences: 1, status: "open", resolved_by_id: null };
          } else {
            bySig[sig].last_seen_id = id;
            bySig[sig].total_occurrences += 1;
            bySig[sig].status = "open";
            bySig[sig].resolved_by_id = null;
          }
          if (pid) seenRej.add(pid);
          decided.push({ id: id, verdict: v, first_try: false });
        } else if (v === "Accepted") {
          if (pid && bySig[pid] && bySig[pid].status === "open") {
            bySig[pid].status = "resolved";
            bySig[pid].resolved_by_id = id;
          }
          decided.push({ id: id, verdict: v, first_try: !(pid && seenRej.has(pid)) });
        }
      });
      const win = 10;
      const ftSeries = [];
      const rrSeries = [];
      decided.forEach((d, i) => {
        const sl = decided.slice(Math.max(0, i - win + 1), i + 1);
        const ftB = _offlineRatio(sl.filter((x) => x.first_try).length, sl.length);
        const rbB = _offlineRatio(sl.filter((x) => x.verdict === "Rejected").length, sl.length);
        ftSeries.push({ id: d.id, index: i + 1, window_n: sl.length, first_try_rate: ftB.rate, display: ftB.display });
        rrSeries.push({ id: d.id, index: i + 1, window_n: sl.length, rollback_rate: rbB.rate, rollback_display: rbB.display });
      });
      const mid = Math.floor(decided.length / 2);
      const earlySl = decided.length >= 2 ? decided.slice(0, mid) : [];
      const recentSl = decided.length >= 2 ? decided.slice(mid) : [];
      const earlyFt = _offlineRatio(earlySl.filter((x) => x.first_try).length, earlySl.length);
      const recentFt = _offlineRatio(recentSl.filter((x) => x.first_try).length, recentSl.length);
      const earlyRb = _offlineRatio(earlySl.filter((x) => x.verdict === "Rejected").length, earlySl.length);
      const recentRb = _offlineRatio(recentSl.filter((x) => x.verdict === "Rejected").length, recentSl.length);
      const sigs = Object.values(bySig).map((r) => {
        const recAfter = Math.max(0, r.total_occurrences - 1);
        return { ...r, recurrences_after_first: recAfter, recurred: recAfter >= 1 };
      });
      const zeroRec = sigs.filter((s) => !s.recurred).length;
      const openCnt = sigs.filter((s) => s.status === "open").length;
      const compPct = lastTok.ledger_tokens > 0 ? Number(Math.max(0, (1 - lastTok.brief_tokens / lastTok.ledger_tokens) * 100).toFixed(1)) : null;
      return {
        schema: "crsi.live_learning_monitor.v1",
        schema_version: "1.0",
        evidence_tier: "dev_signal",
        evidence_label: "Insufficient evidence",
        null_telemetry_contract: "Unmeasured telemetry remains strictly null (not_assessable); never coerced to 0.",
        aligned_ledger_metrics: {
          total_entries: entries.length, accepted: acc, rejected: rej,
          post_hoc_fix_count: null, post_hoc_rework_denominator: acc, post_hoc_rework_rate: null, post_hoc_rework_display: "null (offline)",
          repeat_rejection_count: null, reuse_opportunities: null, repeat_rejection_avoidance_rate: null, repeat_rejection_avoidance_display: "null (offline)"
        },
        first_try_acceptance: {
          window_size: win,
          overall: _offlineRatio(decided.filter((x) => x.first_try).length, decided.length),
          code_only: _offlineRatio(0, 0),
          early_vs_recent: {
            early: earlyFt, recent: recentFt,
            recent_minus_early_delta: (typeof recentFt.rate === "number" && typeof earlyFt.rate === "number") ? Number((recentFt.rate - earlyFt.rate).toFixed(4)) : null
          },
          rolling_series: ftSeries
        },
        rework_and_rollback_trend: {
          window_size: win,
          early_vs_recent_rollback: { early: earlyRb, recent: recentRb, recent_minus_early_delta: null },
          rolling_series: rrSeries
        },
        failure_signature_recurrence: {
          distinct_signatures: sigs.length, zero_recurrence_count: zeroRec, recurred_count: sigs.length - zeroRec,
          zero_recurrence: _offlineRatio(zeroRec, sigs.length), open_count: openCnt, resolved_count: sigs.length - openCnt, signatures: sigs
        },
        memory_attribution: {
          causality_claim: "observational_only_no_causal_attribution",
          note: "Offline viewer snapshot: observational counts only; live rules/gists/events require crsi-ui server.",
          rules: { project_active: null, project_candidate: null, project_contested: null, project_archived: null, global_verified: null },
          gists_active: null,
          retrieval_events: { event_log_present: false, status: "not_collected", total_events: null, status_or_brief_events: null, pre_check_or_advise_events: null, decision_events: null }
        },
        context_and_token_boundary: {
          local_context_served: {
            ledger_tokens_est: lastTok.ledger_tokens, status_brief_tokens_est: lastTok.brief_tokens,
            local_compaction_ratio_pct: compPct, heuristic_basis: "4_chars_per_token_local_file_size_only",
            warning: "Heuristic local file compaction only; does NOT measure actual LLM provider tokens saved."
          },
          provider_telemetry: {
            actual_input_tokens: null, actual_output_tokens: null, actual_total_tokens: null,
            actual_cost_usd: null, telemetry_source: null, status: "not_assessable"
          }
        }
      };
    }

    function buildOfflineExecPayload(state) {
      const entries = (state && state.entries) || [];
      let acc = 0, rej = 0, base = 0;
      const storyRows = [];
      let cumChars = 80;
      let lastSc = null;
      let lastTok = { ledger_tokens: 0, brief_tokens: 0 };
      entries.forEach((e, idx) => {
        const v = e.verdict || "";
        if (v === "Accepted") acc++; else if (v === "Rejected") rej++; else if (v === "Baseline") base++;
        cumChars += JSON.stringify(e).length + 4;
        const lTok = Math.max(1, Math.ceil(cumChars / 4));
        const bTok = Math.min(lTok, 800);
        lastTok = { ledger_tokens: lTok, brief_tokens: bTok };
        const sc = typeof e.candidate_score === "number" ? e.candidate_score : e.baseline_score;
        if (typeof sc === "number") lastSc = sc;
        storyRows.push({
          id: e.id || ("E" + idx), change_category: e.change_category || "code", verdict: v,
          model: e.model || "", problem_id: e.problem_id || "", candidate_score: e.candidate_score,
          score_delta: e.score_delta, is_post_hoc_fix: false, target: e.target || "",
          rationale: e.rationale || "", observed_outcome: e.observed_outcome || ""
        });
      });
      return {
        health_card: { verdict: "OFFLINE", source: "derived", lines: ["VERDICT: OFFLINE VIEWER", "Mode: local browser file drop", "Checks: " + entries.length + " entry(ies) loaded", "Blocking: none", "Failures: none"] },
        summary: {
          current_score: lastSc, total_entries: entries.length, accepted: acc, rejected: rej,
          code_runs: acc + rej, code_accepted: acc, code_acceptance_rate: (acc + rej) ? acc / (acc + rej) : null,
          docs_runs: null, docs_accepted: null, repeat_rejection_count: null, post_hoc_fix_count: null,
          ledger_tokens_est: lastTok.ledger_tokens, status_brief_tokens_est: lastTok.brief_tokens, tokens_saved_pct: null
        },
        live_learning_monitor: _buildOfflineLiveMonitor(entries, acc, rej, lastTok),
        charts: {
          verdict_counts: { accepted: acc, rejected: rej, baseline: base },
          category_breakdown: [{ category: "code", total: entries.length, accepted: acc, rejected: rej, acceptance_rate: (acc + rej) ? acc / (acc + rej) : null }]
        },
        story_rows: storyRows, rules: [], gists: []
      };
    }

    async function refreshExecDashboard(stateForOffline) {
      if (IS_OFFLINE_STATIC) {
        renderExecDashboard(buildOfflineExecPayload(stateForOffline || currentState));
        return;
      }
      if (execRefreshPending) return;
      execRefreshPending = true;
      try {
        const resp = await fetch("/api/dashboard", {
          headers: { "X-CRSI-Token": window.__CRSI_TOKEN__ },
          credentials: "same-origin"
        });
        if (resp.ok) renderExecDashboard(await resp.json());
      } catch (_) {
        /* ignore transient poll error */
      } finally {
        execRefreshPending = false;
      }
    }

    async function handleRunHealthCard() {
      const btn = document.getElementById("btn-exec-health");
      if (!btn || IS_OFFLINE_STATIC) return;
      btn.disabled = true;
      showToast("Running quick workspace health check...", "");
      try {
        const card = await postAction("/api/actions/health-card");
        renderExecHealthCard(card);
        showToast("Quick health check: " + (card.verdict || "DONE") + " (" + (card.duration_ms || 0) + "ms)", card.ok ? "ok" : "err");
      } catch (err) {
        showToast("Quick health check failed: " + err.message, "err");
      } finally {
        btn.disabled = false;
      }
    }

    async function handleExecDownload(endpoint, filename) {
      if (IS_OFFLINE_STATIC) {
        showToast("Start crsi-ui locally to export " + filename + " (offline mode is read-only).", "err");
        return;
      }
      try {
        const resp = await fetch(endpoint, {
          headers: { "X-CRSI-Token": window.__CRSI_TOKEN__ },
          credentials: "same-origin"
        });
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        downloadTextFile(filename, await resp.text());
        showToast("Saved " + filename + " to your downloads", "ok");
      } catch (err) {
        showToast("Could not export file: " + err.message, "err");
      }
    }

    function wireExecDashboardEvents() {
      const bExec = document.getElementById("tab-btn-executive");
      const bArch = document.getElementById("tab-btn-arch");
      const bConvo = document.getElementById("tab-btn-convo");
      const bClassic = document.getElementById("tab-btn-classic");
      if (bExec) bExec.addEventListener("click", () => setMainTab("executive"));
      if (bArch) bArch.addEventListener("click", () => setMainTab("arch"));
      if (bConvo) bConvo.addEventListener("click", () => setMainTab("convo"));
      if (bClassic) bClassic.addEventListener("click", () => setMainTab("classic"));
      const bHealth = document.getElementById("btn-exec-health");
      if (bHealth) bHealth.addEventListener("click", handleRunHealthCard);
      const bExpM = document.getElementById("btn-export-metrics-csv");
      if (bExpM) bExpM.addEventListener("click", () => handleExecDownload("/api/export/metrics.csv", "crsi_metrics.csv"));
      const bExpGC = document.getElementById("btn-export-gists-csv");
      if (bExpGC) bExpGC.addEventListener("click", () => handleExecDownload("/api/export/gists.csv", "crsi_gists.csv"));
      const bExpGM = document.getElementById("btn-export-gists-md");
      if (bExpGM) bExpGM.addEventListener("click", () => handleExecDownload("/api/export/gists.md", "CRSI_GIST_REPLAY.md"));

      const mSel = document.getElementById("story-filter-model");
      const vSel = document.getElementById("story-filter-verdict");
      const cSel = document.getElementById("story-filter-category");
      const sInp = document.getElementById("story-filter-search");
      if (mSel) mSel.addEventListener("change", () => { storyModelFilter = mSel.value; renderStoryTable(); });
      if (vSel) vSel.addEventListener("change", () => { storyVerdictFilter = vSel.value; renderStoryTable(); });
      if (cSel) cSel.addEventListener("change", () => { storyCategoryFilter = cSel.value; renderStoryTable(); });
      if (sInp) sInp.addEventListener("input", () => { storySearchFilter = sInp.value || ""; renderStoryTable(); });

      const gInp = document.getElementById("gist-filter-search");
      const gKind = document.getElementById("gist-filter-kind");
      const gEp = document.getElementById("gist-filter-epistemic");
      const gOpen = document.getElementById("gist-filter-open");
      if (gInp) gInp.addEventListener("input", () => { gistSearchFilter = gInp.value || ""; renderGistsPanel(); });
      if (gKind) gKind.addEventListener("change", () => { gistKindFilter = gKind.value; renderGistsPanel(); });
      if (gEp) gEp.addEventListener("change", () => { gistEpistemicFilter = gEp.value; renderGistsPanel(); });
      if (gOpen) gOpen.addEventListener("change", () => { gistOpenOnly = !!gOpen.checked; renderGistsPanel(); });
      setMainTab("executive");
    }

    wireExecDashboardEvents();
