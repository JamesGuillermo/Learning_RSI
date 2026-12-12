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

    function renderExecHealthCard(card) {
      const badge = document.getElementById("exec-health-badge");
      const pre = document.getElementById("exec-health-lines");
      const meta = document.getElementById("exec-health-meta");
      if (!badge || !pre) return;
      const c = card || { verdict: "IDLE", lines: ["Waiting for workspace status..."], source: "derived" };
      const v = String(c.verdict || "IDLE").toUpperCase();
      badge.className = "pill " + (v === "PASS" ? "live" : (v === "FAIL" ? "danger" : "warn"));
      badge.textContent = v;
      pre.textContent = (c.lines && c.lines.length ? c.lines : [c.text || "No health data"]).join("\n");
      if (meta) {
        meta.textContent = c.source === "eval_fast_card"
          ? ("Live --fast-only --card · " + (c.duration_ms || 0) + "ms")
          : "Instant derived card (click Run Fast Health Check for live --fast-only --card)";
      }
    }

    function renderExecKpis(summary) {
      const s = summary || {};
      const elScore = document.getElementById("exec-kpi-score");
      const elScoreSub = document.getElementById("exec-kpi-score-sub");
      const elCode = document.getElementById("exec-kpi-code-rate");
      const elCodeSub = document.getElementById("exec-kpi-code-sub");
      const elRep = document.getElementById("exec-kpi-repeats");
      const elRepSub = document.getElementById("exec-kpi-repeats-sub");
      const elTok = document.getElementById("exec-kpi-tokens");
      const elTokSub = document.getElementById("exec-kpi-tokens-sub");
      if (!elScore) return;

      elScore.textContent = typeof s.current_score === "number" ? s.current_score.toFixed(3) : "-";
      elScoreSub.textContent = (s.total_entries || 0) + " total · " + (s.accepted || 0) + " acc / " + (s.rejected || 0) + " rej";

      elCode.textContent = fmtPct(s.code_acceptance_rate);
      elCodeSub.textContent = "Code: " + (s.code_accepted || 0) + "/" + (s.code_runs || 0) +
        " · Docs/Plan: " + (s.docs_accepted || 0) + "/" + (s.docs_runs || 0);

      elRep.textContent = String(s.repeat_rejection_count || 0) + " / " + String(s.post_hoc_fix_count || 0);
      elRepSub.textContent = "Repeat rejections / Honest post-hoc fixes";

      elTok.textContent = (typeof s.tokens_saved_pct === "number" ? s.tokens_saved_pct.toFixed(1) : "0.0") + "%";
      elTokSub.textContent = "Ledger ~" + fmtTok(s.ledger_tokens_est) + " vs Brief ~" + fmtTok(s.status_brief_tokens_est) + " tok";
    }

    function renderSvgScoreChart(series) {
      const el = document.getElementById("exec-chart-score");
      if (!el) return;
      if (!series || !series.length) {
        el.innerHTML = '<div class="hint">No scored runs yet.</div>';
        return;
      }
      const w = 480, h = 150, px = 32, py = 16;
      const step = series.length > 1 ? (w - px * 2) / (series.length - 1) : 0;
      const pts = series.map((d, i) => {
        const x = series.length === 1 ? w / 2 : px + i * step;
        const clamped = Math.max(0, Math.min(1, Number(d.score || 0)));
        const y = h - py - clamped * (h - py * 2);
        return { x: x.toFixed(1), y: y.toFixed(1), d: d };
      });
      const poly = pts.map((p) => p.x + "," + p.y).join(" ");
      const area = pts[0].x + "," + (h - py) + " " + poly + " " + pts[pts.length - 1].x + "," + (h - py);
      const dots = pts.map((p) => {
        const fill = p.d.verdict === "Accepted" ? "var(--green)" : (p.d.verdict === "Rejected" ? "var(--red)" : "var(--blue)");
        return '<circle cx="' + p.x + '" cy="' + p.y + '" r="3.4" fill="' + fill + '"><title>' +
          escHtml(p.d.id + " (" + p.d.category + ") " + p.d.verdict + ": " + p.d.score) + "</title></circle>";
      }).join("");
      el.innerHTML =
        '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="150" role="img" aria-label="Score progression">' +
          '<line x1="' + px + '" y1="' + py + '" x2="' + (w - px) + '" y2="' + py + '" stroke="var(--border)" stroke-dasharray="3,3" />' +
          '<line x1="' + px + '" y1="' + (h / 2) + '" x2="' + (w - px) + '" y2="' + (h / 2) + '" stroke="var(--border)" stroke-dasharray="3,3" />' +
          '<line x1="' + px + '" y1="' + (h - py) + '" x2="' + (w - px) + '" y2="' + (h - py) + '" stroke="var(--border)" />' +
          '<text x="4" y="' + (py + 4) + '" font-size="10" fill="var(--muted)">1.0</text>' +
          '<text x="4" y="' + (h / 2 + 4) + '" font-size="10" fill="var(--muted)">0.5</text>' +
          '<text x="4" y="' + (h - py + 3) + '" font-size="10" fill="var(--muted)">0.0</text>' +
          '<polygon points="' + area + '" fill="var(--blue-soft)" />' +
          '<polyline fill="none" stroke="var(--blue)" stroke-width="2.2" points="' + poly + '" />' +
          dots +
        "</svg>";
    }

    function renderSvgVerdictChart(counts) {
      const el = document.getElementById("exec-chart-verdicts");
      if (!el) return;
      const c = counts || { accepted: 0, rejected: 0, baseline: 0 };
      const total = (c.accepted || 0) + (c.rejected || 0) + (c.baseline || 0);
      if (!total) {
        el.innerHTML = '<div class="hint">No verdicts logged yet.</div>';
        return;
      }
      const w = 480, h = 150, barX = 110, barW = 300;
      const rows = [
        { label: "Accepted", val: c.accepted || 0, color: "var(--green)" },
        { label: "Rejected", val: c.rejected || 0, color: "var(--red)" },
        { label: "Baseline", val: c.baseline || 0, color: "var(--blue)" }
      ];
      const svgRows = rows.map((r, i) => {
        const y = 22 + i * 40;
        const pct = Math.round((r.val / total) * 100);
        const rw = Math.max(r.val > 0 ? 4 : 0, Math.round((r.val / total) * barW));
        return (
          '<text x="10" y="' + (y + 15) + '" font-size="12" font-weight="600" fill="var(--ink)">' + r.label + "</text>" +
          '<rect x="' + barX + '" y="' + y + '" width="' + barW + '" height="22" rx="6" fill="var(--card-alt)" stroke="var(--border)" />' +
          '<rect x="' + barX + '" y="' + y + '" width="' + rw + '" height="22" rx="6" fill="' + r.color + '" />' +
          '<text x="' + (barX + barW + 8) + '" y="' + (y + 15) + '" font-size="11" fill="var(--muted)">' + r.val + " (" + pct + "%)</text>"
        );
      }).join("");
      el.innerHTML = '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="150" role="img" aria-label="Accepted vs Rejected">' + svgRows + "</svg>";
    }

    function renderSvgTokenChart(series) {
      const el = document.getElementById("exec-chart-tokens");
      if (!el) return;
      if (!series || !series.length) {
        el.innerHTML = '<div class="hint">No token data yet.</div>';
        return;
      }
      const w = 480, h = 150, px = 40, py = 18;
      const maxTok = Math.max(100, ...series.map((d) => Math.max(d.ledger_tokens || 0, d.brief_tokens || 0)));
      const step = series.length > 1 ? (w - px * 2) / (series.length - 1) : 0;
      const toPt = (val, i) => {
        const x = series.length === 1 ? w / 2 : px + i * step;
        const y = h - py - (Number(val || 0) / maxTok) * (h - py * 2);
        return x.toFixed(1) + "," + y.toFixed(1);
      };
      const ledgerPoly = series.map((d, i) => toPt(d.ledger_tokens, i)).join(" ");
      const briefPoly = series.map((d, i) => toPt(d.brief_tokens, i)).join(" ");
      const last = series[series.length - 1];
      el.innerHTML =
        '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="150" role="img" aria-label="Ledger vs Brief Token Savings">' +
          '<line x1="' + px + '" y1="' + py + '" x2="' + (w - px) + '" y2="' + py + '" stroke="var(--border)" stroke-dasharray="3,3" />' +
          '<line x1="' + px + '" y1="' + (h - py) + '" x2="' + (w - px) + '" y2="' + (h - py) + '" stroke="var(--border)" />' +
          '<text x="4" y="' + (py + 4) + '" font-size="10" fill="var(--muted)">' + fmtTok(maxTok) + "</text>" +
          '<text x="4" y="' + (h - py + 3) + '" font-size="10" fill="var(--muted)">0</text>' +
          '<polyline fill="none" stroke="var(--amber)" stroke-width="2.2" points="' + ledgerPoly + '" />' +
          '<polyline fill="none" stroke="var(--green)" stroke-width="2.4" points="' + briefPoly + '" />' +
          '<text x="' + (px + 4) + '" y="13" font-size="10" fill="var(--amber)">● Full Ledger (~' + fmtTok(last.ledger_tokens) + ")</text>" +
          '<text x="' + (px + 165) + '" y="13" font-size="10" fill="var(--green)">● crsi-status Brief (~' + fmtTok(last.brief_tokens) + ")</text>" +
        "</svg>";
    }

    function renderSvgCategoryChart(breakdown) {
      const el = document.getElementById("exec-chart-categories");
      if (!el) return;
      const items = (breakdown || []).filter((b) => (b.total || 0) > 0);
      if (!items.length) {
        el.innerHTML = '<div class="hint">No categorized runs yet.</div>';
        return;
      }
      const w = 480, h = 150, barX = 86, barW = 280;
      const maxVal = Math.max(1, ...items.map((b) => b.total || 0));
      const rowH = Math.min(28, Math.floor((h - 14) / items.length));
      const bars = items.map((b, i) => {
        const y = 8 + i * rowH;
        const accW = Math.round(((b.accepted || 0) / maxVal) * barW);
        const rejW = Math.round(((b.rejected || 0) / maxVal) * barW);
        const otherW = Math.max(0, Math.round(((b.total - (b.accepted || 0) - (b.rejected || 0)) / maxVal) * barW));
        return (
          '<text x="10" y="' + (y + 14) + '" font-size="11" font-weight="600" fill="var(--ink)">' + escHtml(b.category) + "</text>" +
          '<rect x="' + barX + '" y="' + y + '" width="' + barW + '" height="18" rx="4" fill="var(--card-alt)" stroke="var(--border)" />' +
          '<rect x="' + barX + '" y="' + y + '" width="' + accW + '" height="18" rx="4" fill="var(--green)" />' +
          '<rect x="' + (barX + accW) + '" y="' + y + '" width="' + rejW + '" height="18" fill="var(--red)" />' +
          '<rect x="' + (barX + accW + rejW) + '" y="' + y + '" width="' + otherW + '" height="18" fill="var(--blue)" />' +
          '<text x="' + (barX + barW + 8) + '" y="' + (y + 13) + '" font-size="10.5" fill="var(--muted)">' +
            b.total + " (" + fmtPct(b.acceptance_rate) + ")</text>"
        );
      }).join("");
      el.innerHTML = '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="150" role="img" aria-label="Category Breakdown">' + bars + "</svg>";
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
      if (countEl) countEl.textContent = filtered.length + " / " + allRows.length + " run(s)";
      if (!filtered.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="hint">No runs match the current filters.</td></tr>';
        return;
      }
      tbody.innerHTML = filtered.slice().reverse().map((r) => {
        const vCls = r.verdict === "Accepted" ? "accepted" : (r.verdict === "Rejected" ? "rejected" : "baseline");
        const sc = typeof r.candidate_score === "number" ? r.candidate_score.toFixed(3) : "-";
        const delta = typeof r.score_delta === "number" ? (" (" + (r.score_delta >= 0 ? "+" : "") + r.score_delta.toFixed(3) + ")") : "";
        const fixTag = r.is_post_hoc_fix ? ' <span class="pill warn">post-hoc fix</span>' : "";
        return (
          "<tr>" +
            "<td><code>" + escHtml(r.id) + "</code></td>" +
            '<td><span class="pill stack">' + escHtml(r.change_category) + "</span></td>" +
            '<td><span class="verdict ' + vCls + '">' + escHtml(r.verdict) + "</span></td>" +
            "<td>" + escHtml(r.model || "-") + "</td>" +
            "<td><code>" + escHtml(r.problem_id || "-") + "</code>" + fixTag + "</td>" +
            "<td>" + escHtml(sc + delta) + "</td>" +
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
      if (badge) badge.textContent = list.length + " active";
      if (!list.length) {
        el.innerHTML = '<div class="hint">No active Conditional Rules yet (`crsi_rules.jsonl`).</div>';
        return;
      }
      el.innerHTML = list.map((r) => {
        const stCls = (r.status === "active" || r.status === "approved") ? "live" : (r.status === "contested" ? "warn" : "");
        const excCount = (r.exceptions || []).length;
        return (
          '<div class="mini-card lesson">' +
            '<div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-bottom:4px;">' +
              "<strong><code>" + escHtml(r.rule_id) + "</code> · " + escHtml(r.scope_tier || "project") + "</strong>" +
              '<span class="pill ' + stCls + '">' + escHtml(r.status || "candidate") + (excCount ? " · " + excCount + " exc" : "") + "</span>" +
            "</div>" +
            '<div class="hint"><strong>When:</strong> ' + escHtml(r.when || "-") + "</div>" +
            "<div><strong>Do:</strong> " + escHtml(r.action_do || "-") + "</div>" +
            (r.action_avoid ? '<div class="hint"><strong>Avoid:</strong> ' + escHtml(r.action_avoid) + "</div>" : "") +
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
      kindSel.innerHTML = '<option value="ALL">All Kinds</option>' +
        kinds.map((k) => '<option value="' + escHtml(k) + '">' + escHtml(k) + "</option>").join("");
      kindSel.value = kinds.includes(gistKindFilter) ? gistKindFilter : "ALL";
      gistKindFilter = kindSel.value;
      epSel.innerHTML = '<option value="ALL">All Epistemic</option>' +
        eps.map((e) => '<option value="' + escHtml(e) + '">' + escHtml(e) + "</option>").join("");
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
      if (badge) badge.textContent = filtered.length + " / " + all.length + " gist(s)";
      if (!filtered.length) {
        el.innerHTML = '<div class="hint">No matching gists found (`crsi-sim gist add`).</div>';
        return;
      }
      el.innerHTML = filtered.map((g) => {
        const when = String(g.created_at || "").slice(0, 10);
        const tags = (g.concept_tags || []).map((t) => '<span class="pill stack">' + escHtml(t) + "</span>").join(" ");
        const openQ = String(g.open_question || "").trim();
        return (
          '<div class="mini-card">' +
            '<div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-bottom:4px;">' +
              "<strong><code>" + escHtml(g.gist_id) + "</code> · " + escHtml(g.kind || "note") + "</strong>" +
              '<span class="hint">' + escHtml(when) + " · " + escHtml(g.epistemic_status || "") + " · x" + escHtml(g.recurrence_count || 1) + "</span>" +
            "</div>" +
            "<div>" + escHtml(g.summary || "") + "</div>" +
            (openQ ? '<div class="gist-open-q"><strong>Open Question:</strong> ' + escHtml(openQ) + "</div>" : "") +
            (tags ? '<div style="margin-top:6px;display:flex;gap:4px;flex-wrap:wrap;">' + tags + "</div>" : "") +
          "</div>"
        );
      }).join("");
    }

    function renderExecDashboard(data) {
      execDashboardData = data;
      renderExecHealthCard(data.health_card);
      renderExecKpis(data.summary);
      const charts = data.charts || {};
      renderSvgScoreChart(charts.score_progression || []);
      renderSvgVerdictChart(charts.verdict_counts || {});
      renderSvgTokenChart(charts.token_savings || []);
      renderSvgCategoryChart(charts.category_breakdown || []);
      populateStorySelects(data.story_rows || []);
      renderStoryTable();
      renderRulesPanel(data.rules || []);
      populateGistSelects(data.gists || []);
      renderGistsPanel();
    }

    function buildOfflineExecPayload(state) {
      const entries = (state && state.entries) || [];
      let acc = 0, rej = 0, base = 0;
      const scoreSeries = [], tokenSeries = [], storyRows = [];
      let cumChars = 80;
      entries.forEach((e, idx) => {
        const v = e.verdict || "";
        if (v === "Accepted") acc++; else if (v === "Rejected") rej++; else if (v === "Baseline") base++;
        cumChars += JSON.stringify(e).length + 4;
        const lTok = Math.max(1, Math.ceil(cumChars / 4));
        const bTok = Math.min(lTok, 800);
        const sc = typeof e.candidate_score === "number" ? e.candidate_score : e.baseline_score;
        if (typeof sc === "number") scoreSeries.push({ id: e.id || ("E" + idx), score: sc, verdict: v, category: e.change_category || "code" });
        tokenSeries.push({ id: e.id || ("E" + idx), ledger_tokens: lTok, brief_tokens: bTok, saved_pct: Number(((1 - bTok / lTok) * 100).toFixed(1)) });
        storyRows.push({
          id: e.id || ("E" + idx), change_category: e.change_category || "code", verdict: v,
          model: e.model || "", problem_id: e.problem_id || "", candidate_score: e.candidate_score,
          score_delta: e.score_delta, is_post_hoc_fix: false, target: e.target || "",
          rationale: e.rationale || "", observed_outcome: e.observed_outcome || ""
        });
      });
      const lastTok = tokenSeries.length ? tokenSeries[tokenSeries.length - 1] : { ledger_tokens: 0, brief_tokens: 0, saved_pct: 0 };
      const lastSc = scoreSeries.length ? scoreSeries[scoreSeries.length - 1].score : null;
      return {
        health_card: { verdict: "OFFLINE", source: "derived", lines: ["VERDICT: OFFLINE VIEWER", "Mode: local browser file drop", "Checks: " + entries.length + " entry(ies) loaded", "Blocking: none", "Failures: none"] },
        summary: {
          current_score: lastSc, total_entries: entries.length, accepted: acc, rejected: rej,
          code_runs: acc + rej, code_accepted: acc, code_acceptance_rate: (acc + rej) ? acc / (acc + rej) : null,
          docs_runs: 0, docs_accepted: 0, repeat_rejection_count: 0, post_hoc_fix_count: 0,
          ledger_tokens_est: lastTok.ledger_tokens, status_brief_tokens_est: lastTok.brief_tokens, tokens_saved_pct: lastTok.saved_pct
        },
        charts: {
          score_progression: scoreSeries, verdict_counts: { accepted: acc, rejected: rej, baseline: base },
          token_savings: tokenSeries, category_breakdown: [{ category: "code", total: entries.length, accepted: acc, rejected: rej, acceptance_rate: (acc + rej) ? acc / (acc + rej) : null }]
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
      showToast("Running fast health card (--fast-only --card)...", "");
      try {
        const card = await postAction("/api/actions/health-card");
        renderExecHealthCard(card);
        showToast("Health card: " + (card.verdict || "DONE") + " (" + (card.duration_ms || 0) + "ms)", card.ok ? "ok" : "err");
      } catch (err) {
        showToast("Health card error: " + err.message, "err");
      } finally {
        btn.disabled = false;
      }
    }

    async function handleExecDownload(endpoint, filename) {
      if (IS_OFFLINE_STATIC) {
        showToast("Live server required for " + filename + " export.", "err");
        return;
      }
      try {
        const resp = await fetch(endpoint, {
          headers: { "X-CRSI-Token": window.__CRSI_TOKEN__ },
          credentials: "same-origin"
        });
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        downloadTextFile(filename, await resp.text());
        showToast("Downloaded " + filename, "ok");
      } catch (err) {
        showToast("Export error: " + err.message, "err");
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
