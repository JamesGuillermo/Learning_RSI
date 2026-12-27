    /* === Plan 13 Living Skills, Compile Queue, External Router & User Taste Panel (Zero CDNs) === */
    let skillsPanelFilter = "all";
    let skillsPanelSearch = "";
    let skillsPanelWired = false;
    let lastSkillsDashboard = null;

    function _skBadge(status) {
      const st = String(status || "active").toLowerCase();
      if (st === "active" || st === "reactivated") return '<span class="pill live">' + escHtml(st) + "</span>";
      if (st === "dormant") return '<span class="pill warn">dormant</span>';
      if (st === "quarantined") return '<span class="pill danger">quarantined</span>';
      return '<span class="pill">' + escHtml(st) + "</span>";
    }

    function _skTierBadge(tier) {
      const t = String(tier || "workflow").toLowerCase();
      if (t === "hardened") return '<span class="pill stack">Tier-2 Hardened</span>';
      if (t === "external") return '<span class="pill">External Ptr</span>';
      return '<span class="pill">Tier-1 Workflow</span>';
    }

    function _skNum(val) {
      return (typeof val === "number" && Number.isFinite(val)) ? val.toFixed(2) : "—";
    }

    function renderSkillsTable() {
      const tbody = document.getElementById("exec-skills-tbody");
      const countEl = document.getElementById("exec-skills-count");
      if (!tbody || !lastSkillsDashboard) return;
      const q = skillsPanelSearch.trim().toLowerCase();

      if (skillsPanelFilter === "external") {
        const ext = (lastSkillsDashboard.external_skills && lastSkillsDashboard.external_skills.items) || [];
        const filtered = ext.filter((e) => !q || (String(e.name || "") + " " + String(e.id || "") + " " + String(e.one_line_desc || "") + " " + String(e.source || "")).toLowerCase().includes(q));
        if (countEl) countEl.textContent = "Showing " + filtered.length + " external skill pointer(s) (metadata-only)";
        if (!filtered.length) {
          tbody.innerHTML = '<tr><td colspan="6" class="hint">No matching external skill pointers.</td></tr>';
          return;
        }
        tbody.innerHTML = filtered.slice(0, 40).map((e) => (
          "<tr>" +
            "<td><code>" + escHtml(e.name || e.id || "") + "</code></td>" +
            "<td>" + _skTierBadge("external") + "</td>" +
            '<td><span class="pill">' + escHtml(e.source || "external") + "</span></td>" +
            "<td>—</td>" +
            "<td><code>" + escHtml(String(e.location || "").slice(0, 48)) + "</code></td>" +
            "<td>" + escHtml(e.one_line_desc || "") + "</td>" +
          "</tr>"
        )).join("");
        return;
      }

      const all = lastSkillsDashboard.skills || [];
      const filtered = all.filter((s) => {
        const tier = String(s.tier || "workflow").toLowerCase();
        const st = String(s.status || "active").toLowerCase();
        if (skillsPanelFilter === "workflow" && tier !== "workflow") return false;
        if (skillsPanelFilter === "hardened" && tier !== "hardened") return false;
        if (skillsPanelFilter === "active" && st !== "active" && st !== "reactivated") return false;
        if (skillsPanelFilter === "dormant" && st !== "dormant") return false;
        if (skillsPanelFilter === "quarantined" && st !== "quarantined") return false;
        if (q) {
          const hay = (String(s.skill_id || "") + " " + String(s.summary || "") + " " + String(s.why_state || "") + " " + tier + " " + st).toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      if (countEl) countEl.textContent = "Showing " + filtered.length + " of " + all.length + " living skill(s)";
      if (!filtered.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="hint">No matching skills yet — run <code>crsi-sim skill compile --auto-promote</code> or <code>crsi-sim skill harden</code>.</td></tr>';
        return;
      }
      tbody.innerHTML = filtered.slice(0, 50).map((s) => (
        "<tr>" +
          "<td><code>" + escHtml(s.skill_id || "") + "</code><div class='hint'>" + escHtml(String(s.summary || "").slice(0, 96)) + "</div></td>" +
          "<td>" + _skTierBadge(s.tier) + "</td>" +
          "<td>" + _skBadge(s.status) + "</td>" +
          "<td>" + escHtml(_skNum(s.activation)) + " / " + escHtml(_skNum(s.wilson_score)) + "</td>" +
          "<td>" + escHtml((s.source_sim_ids || []).slice(0, 3).join(", ") || "—") + "</td>" +
          "<td>" + escHtml(s.why_state || s.dormant_stub || "") + "</td>" +
        "</tr>"
      )).join("");
    }

    function wireSkillsPanelEvents() {
      if (skillsPanelWired) return;
      skillsPanelWired = true;
      document.querySelectorAll("[data-skills-filter]").forEach((btn) => {
        btn.addEventListener("click", () => {
          skillsPanelFilter = btn.getAttribute("data-skills-filter") || "all";
          document.querySelectorAll("[data-skills-filter]").forEach((b) => {
            b.classList.toggle("active", b === btn);
            b.setAttribute("aria-pressed", b === btn ? "true" : "false");
          });
          renderSkillsTable();
        });
      });
      const searchEl = document.getElementById("skills-panel-search");
      if (searchEl) {
        searchEl.addEventListener("input", () => {
          skillsPanelSearch = searchEl.value || "";
          renderSkillsTable();
        });
      }
    }

    function renderSkillsDashboard(data) {
      const sd = (data && data.skills_dashboard) || null;
      if (!sd) return;
      lastSkillsDashboard = sd;
      wireSkillsPanelEvents();

      const sum = sd.summary || {};
      const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
      setTxt("sk-kpi-tiers", (sum.workflow_count || 0) + " T1 · " + (sum.hardened_count || 0) + " T2");
      setTxt("sk-kpi-states", (sum.active_count || 0) + " active · " + (sum.dormant_count || 0) + " dormant · " + (sum.quarantined_count || 0) + " quar");
      setTxt("sk-kpi-queue", (sum.compile_queue_pending || 0) + " pending / " + (sum.compile_queue_total || 0) + " total");
      setTxt("sk-kpi-external", (sum.external_indexed_count || 0) + " indexed");

      renderSkillsTable();

      const qBody = document.getElementById("exec-compile-queue-tbody");
      if (qBody) {
        const items = (sd.compile_queue && sd.compile_queue.items) || [];
        if (!items.length) {
          qBody.innerHTML = '<tr><td colspan="4" class="hint">Compile queue is empty.</td></tr>';
        } else {
          qBody.innerHTML = items.slice(0, 20).map((it) => (
            "<tr>" +
              "<td><code>" + escHtml(it.skill_id || "") + "</code></td>" +
              "<td>" + escHtml(it.source_kind || "") + "</td>" +
              "<td>" + _skBadge(it.status || "skill_compile_needed") + "</td>" +
              "<td>" + escHtml(it.last_error || it.summary || "") + "</td>" +
            "</tr>"
          )).join("");
        }
      }

      const tasteEl = document.getElementById("exec-user-taste-box");
      if (tasteEl) {
        const ut = sd.user_taste || {};
        const overrides = (ut.local_override_keys || []).length
          ? '<span class="pill warn">Local overrides: ' + escHtml(ut.local_override_keys.join(", ")) + "</span>"
          : '<span class="pill live">Global taste active</span>';
        tasteEl.innerHTML =
          '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">' + overrides + "</div>" +
          '<div class="hint" style="font-family:var(--mono);font-size:0.78rem;">' + escHtml(ut.compact || "Default user taste active.") + "</div>";
      }
    }
