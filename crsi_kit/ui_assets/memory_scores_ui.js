    /* === Honest Verified Memory Scoreboard (Plan 12.3 — Pure Vanilla JS + Inline SVG, Zero CDNs) === */
    let memoryScoreFilter = "ALL";
    let memoryScoreSearch = "";
    let memoryScoreEventsWired = false;
    let lastMemoryScoreData = null;

    function _msFmtScore(val) {
      return (typeof val === "number" && Number.isFinite(val)) ? val.toFixed(1) : "Unscored (null)";
    }

    function _msStatusBadge(status) {
      const st = String(status || "unscored").toLowerCase();
      if (st === "compile_ready") return '<span class="pill live">Compile Ready</span>';
      if (st === "scored") return '<span class="pill stack">Scored</span>';
      if (st === "needs_review") return '<span class="pill danger">Needs Review</span>';
      return '<span class="pill nullable">Unscored</span>';
    }

    function _msResolveScoreboard(data) {
      const d = data || {};
      const mon = d.live_learning_monitor || {};
      const sb = d.memory_scoreboard || mon.verified_memory_scoreboard || null;
      const skills = d.hardened_skills || mon.hardened_skills || { count: 0, skills: [] };
      const hooks = mon.ext_plan12_hooks || {};
      const mcpAttached = sb && typeof sb.mcp_events_attached === "boolean"
        ? sb.mcp_events_attached
        : Boolean(hooks.mcp_events_attached);
      if (sb && typeof sb === "object") {
        return { scoreboard: sb, hardenedSkills: skills, mcpAttached: mcpAttached };
      }
      return {
        scoreboard: {
          chain_valid: true,
          outcome_event_count: 0,
          mcp_events_attached: mcpAttached,
          fleet: { avg: null, median: null, scored_count: 0, unscored_count: 0, total_count: 0, compile_candidate_count: 0 },
          compile_candidates: [],
          memories: []
        },
        hardenedSkills: skills,
        mcpAttached: mcpAttached
      };
    }

    function renderMemoryScoreChart(memories, fleet) {
      const el = document.getElementById("exec-memory-scores-chart");
      if (!el) return;
      const scored = (memories || []).filter((m) => typeof m.verified_score === "number" && Number.isFinite(m.verified_score));
      if (!scored.length) {
        el.innerHTML = '<div class="hint">No code-verified memory scores yet — new memories stay honestly Unscored (null) until retrieved and evaluated by <code>crsi-run</code>.</div>';
        return;
      }
      const top = scored.slice(0, 10);
      const w = 520, rowH = 22, topPad = 22, botPad = 14;
      const h = topPad + top.length * rowH + botPad;
      const labelW = 104, barX = labelW + 8, barW = 316;
      const xFor = (v) => (barX + Math.max(0, Math.min(100, v)) / 100 * barW).toFixed(1);

      const bars = top.map((m, idx) => {
        const y = topPad + idx * rowH;
        const sc = Number(m.verified_score);
        const bw = Math.max(2, Math.round((Math.max(0, Math.min(100, sc)) / 100) * barW));
        const fill = m.compile_candidate ? "var(--green)" : (m.regressions > 0 ? "var(--red)" : "var(--blue)");
        return (
          '<text x="' + labelW + '" y="' + (y + 13) + '" text-anchor="end" font-size="10.5" font-weight="600" fill="var(--ink)">' +
            escHtml(String(m.memory_id || "").slice(0, 14)) + "</text>" +
          '<rect x="' + barX + '" y="' + (y + 2) + '" width="' + barW + '" height="14" rx="4" fill="var(--card-alt)" stroke="var(--border)" />' +
          '<rect x="' + barX + '" y="' + (y + 2) + '" width="' + bw + '" height="14" rx="4" fill="' + fill + '"><title>' +
            escHtml(m.memory_id + " · score " + sc.toFixed(1) + "/100 (n=" + (m.verified_uses || 0) + ")") + "</title></rect>" +
          '<text x="' + (barX + barW + 8) + '" y="' + (y + 13) + '" font-size="10.5" fill="var(--muted)">' +
            escHtml(sc.toFixed(1) + " (n=" + (m.verified_uses || 0) + ")") + "</text>"
        );
      }).join("");

      const lines = [];
      if (typeof fleet.avg === "number" && Number.isFinite(fleet.avg)) {
        const ax = xFor(fleet.avg);
        lines.push(
          '<line x1="' + ax + '" y1="' + (topPad - 4) + '" x2="' + ax + '" y2="' + (h - botPad + 2) + '" stroke="var(--amber)" stroke-width="1.5" stroke-dasharray="4,3" />' +
          '<text x="' + ax + '" y="13" text-anchor="middle" font-size="9.5" fill="var(--amber)">Avg ' + escHtml(fleet.avg.toFixed(1)) + "</text>"
        );
      }
      if (typeof fleet.median === "number" && Number.isFinite(fleet.median)) {
        const mx = xFor(fleet.median);
        lines.push(
          '<line x1="' + mx + '" y1="' + (topPad - 4) + '" x2="' + mx + '" y2="' + (h - botPad + 2) + '" stroke="var(--green)" stroke-width="1.5" stroke-dasharray="2,2" />' +
          '<text x="' + mx + '" y="' + (h - 2) + '" text-anchor="middle" font-size="9.5" fill="var(--green)">Med ' + escHtml(fleet.median.toFixed(1)) + "</text>"
        );
      }

      el.innerHTML =
        '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="' + h + '" role="img" aria-label="Verified Memory Score Distribution (0 to 100)">' +
          bars + lines.join("") +
        "</svg>";
    }

    function renderMemoryScoreTable() {
      const tbody = document.getElementById("exec-memory-scores-tbody");
      const countEl = document.getElementById("exec-memory-scores-count");
      if (!tbody || !lastMemoryScoreData) return;
      const all = (lastMemoryScoreData.scoreboard && lastMemoryScoreData.scoreboard.memories) || [];
      const q = memoryScoreSearch.trim().toLowerCase();
      const filtered = all.filter((m) => {
        const isScored = typeof m.verified_score === "number" && Number.isFinite(m.verified_score);
        if (memoryScoreFilter === "SCORED" && !isScored) return false;
        if (memoryScoreFilter === "UNSCORED" && isScored) return false;
        if (memoryScoreFilter === "COMPILE_READY" && !m.compile_candidate) return false;
        if (q) {
          const hay = (String(m.memory_id || "") + " " + String(m.label || "") + " " + String(m.kind || "") + " " + String(m.status || "")).toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      if (countEl) countEl.textContent = "Showing " + filtered.length + " of " + all.length + " memory item(s)";
      if (!filtered.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="hint">No matching memories — try switching filter to All or run <code>crsi_retrieve</code> + <code>crsi-run</code>.</td></tr>';
        return;
      }
      tbody.innerHTML = filtered.slice(0, 60).map((m) => {
        const scoreDisp = (typeof m.verified_score === "number" && Number.isFinite(m.verified_score))
          ? ("<strong>" + escHtml(m.verified_score.toFixed(1)) + "</strong> / 100")
          : '<span class="hint">Unscored (null)</span>';
        const compileDisp = m.compile_candidate
          ? '<span class="pill live">Yes (Ready)</span>'
          : '<span class="hint">No</span>';
        return (
          "<tr>" +
            "<td><code>" + escHtml(m.memory_id || "") + "</code></td>" +
            '<td title="' + escHtml(m.label || "") + '">' + escHtml(String(m.label || m.memory_id || "").slice(0, 90)) + "</td>" +
            "<td>" + scoreDisp + "</td>" +
            "<td>" + escHtml(String(m.verified_uses || 0)) + "</td>" +
            "<td>" + _msStatusBadge(m.status) + "</td>" +
            "<td>" + compileDisp + "</td>" +
          "</tr>"
        );
      }).join("");
    }

    function renderHardenedSkillsList(hardenedSkills) {
      const el = document.getElementById("exec-hardened-skills-list");
      if (!el) return;
      const items = (hardenedSkills && hardenedSkills.skills) || [];
      if (!items.length) {
        el.innerHTML = '<div class="hint">No hardened procedural skills yet — patterns with <code>&gt;= 3</code> verified wins and score <code>&gt;= 85.0</code> graduate via <code>skill_registry.harden_skill</code>.</div>';
        return;
      }
      el.innerHTML = items.map((s) =>
        '<div class="mini-card">' +
          '<div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;">' +
            '<strong><code>' + escHtml(s.skill_id || "") + "</code> · v" + escHtml(s.version || "1.0.0") + "</strong>" +
            '<span><span class="pill live">' + escHtml(s.read_only ? "Read-Only SHA-256" : "Unlocked") + '</span> ' +
            '<span class="pill stack">' + escHtml(s.scope || "project") + "</span></span>" +
          "</div>" +
          '<div style="margin-top:4px;">' + escHtml(s.summary || "") + "</div>" +
          '<div class="hint" style="margin-top:4px;">Verified from ' + escHtml(String(s.source_count || 0)) + " accepted SIM ref(s)</div>" +
        "</div>"
      ).join("");
    }

    function wireMemoryScoreEvents() {
      if (memoryScoreEventsWired) return;
      const sel = document.getElementById("memory-score-filter-status");
      const inp = document.getElementById("memory-score-filter-search");
      if (sel) sel.addEventListener("change", () => { memoryScoreFilter = sel.value || "ALL"; renderMemoryScoreTable(); });
      if (inp) inp.addEventListener("input", () => { memoryScoreSearch = inp.value || ""; renderMemoryScoreTable(); });
      memoryScoreEventsWired = true;
    }

    function renderMemoryScoreboard(data) {
      wireMemoryScoreEvents();
      const resolved = _msResolveScoreboard(data);
      lastMemoryScoreData = resolved;
      const sb = resolved.scoreboard || {};
      const fleet = sb.fleet || {};
      const skills = resolved.hardenedSkills || { count: 0, skills: [] };
      const mcpAttached = Boolean(resolved.mcpAttached);

      const avgEl = document.getElementById("exec-ms-kpi-avg");
      const medEl = document.getElementById("exec-ms-kpi-median");
      const cntEl = document.getElementById("exec-ms-kpi-counts");
      const skEl = document.getElementById("exec-ms-kpi-skills");
      const mcpEl = document.getElementById("exec-ms-mcp-badge");
      const chainEl = document.getElementById("exec-ms-chain-badge");

      if (avgEl) avgEl.textContent = _msFmtScore(fleet.avg);
      if (medEl) medEl.textContent = _msFmtScore(fleet.median);
      if (cntEl) {
        const scoredN = Number(fleet.scored_count || 0);
        const unscoredN = Number(fleet.unscored_count || 0);
        cntEl.textContent = scoredN + " scored · " + unscoredN + " unscored";
      }
      if (skEl) {
        const skN = Number(skills.count || 0);
        const ccN = Number(fleet.compile_candidate_count || (sb.compile_candidates || []).length || 0);
        skEl.textContent = skN + " hardened · " + ccN + " ready";
      }
      if (mcpEl) {
        mcpEl.className = "pill " + (mcpAttached ? "live" : "nullable");
        mcpEl.textContent = mcpAttached ? "mcp_events_attached: true" : "mcp_events_attached: false";
      }
      if (chainEl) {
        const ok = sb.chain_valid !== false;
        chainEl.className = "pill " + (ok ? "live" : "danger");
        chainEl.textContent = ok
          ? ("SHA-256 Chain OK (" + Number(sb.outcome_event_count || 0) + " eval event(s))")
          : "SHA-256 Chain Error";
      }

      renderMemoryScoreChart(sb.memories || [], fleet);
      renderMemoryScoreTable();
      renderHardenedSkillsList(skills);
    }
