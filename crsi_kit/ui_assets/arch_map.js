    /* === Zero-Token Interactive Architecture & Dependency Map Tab === */
    let archGraphData = null;
    let archSelectedId = null;
    let archSearchFilter = "";
    let archBadgeFilter = "ALL";

    function _archBadgeClass(badge) {
      if (badge === "Circular") return "pill warn";
      if (badge === "Monolith") return "pill warn";
      if (badge === "Core Hub") return "pill stack";
      return "pill live";
    }

    function renderArchMap() {
      const gridEl = document.getElementById("arch-subsystem-grid");
      const inspEl = document.getElementById("arch-inspector");
      const alertEl = document.getElementById("arch-circular-alert");
      if (!gridEl || !archGraphData) return;

      const nodes = Array.isArray(archGraphData.nodes) ? archGraphData.nodes : [];
      const subsystems = Array.isArray(archGraphData.subsystems) ? archGraphData.subsystems : [];
      const summary = archGraphData.summary || {};
      const plan = archGraphData.active_plan || null;
      const circPairs = Array.isArray(archGraphData.circular_pairs) ? archGraphData.circular_pairs : [];

      const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = String(val); };
      setTxt("arch-kpi-modules", summary.module_count || 0);
      setTxt("arch-kpi-edges", summary.edge_count || 0);
      setTxt("arch-kpi-circular", summary.circular_pair_count || 0);
      setTxt("arch-kpi-scan", (archGraphData.scan_ms || 0) + " ms");
      setTxt("arch-plan-badge", plan && plan.current_phase
        ? "Plan Phase " + plan.current_phase + " (" + (plan.status || "active") + "): " + (plan.phase_title || "")
        : "No ACTIVE_PLAN.json");

      if (alertEl) {
        if (circPairs.length) {
          alertEl.style.display = "block";
          alertEl.innerHTML =
            "<strong>Circular Coupling Alert (" + circPairs.length + " direct pair(s)):</strong> " +
            circPairs.map((p) => "<code>" + escHtml(p[0].split(".").pop()) + " ↔ " + escHtml(p[1].split(".").pop()) + "</code>").join(" · ");
        } else {
          alertEl.style.display = "none";
          alertEl.innerHTML = "";
        }
      }

      const q = (archSearchFilter || "").trim().toLowerCase();
      const selNode = nodes.find((n) => n.id === archSelectedId) || null;
      const depSet = new Set(selNode ? (selNode.depends_on || []) : []);
      const usedSet = new Set(selNode ? (selNode.used_by || []) : []);
      const circSet = new Set();
      if (selNode) {
        circPairs.forEach((p) => {
          if (p[0] === selNode.id) circSet.add(p[1]);
          if (p[1] === selNode.id) circSet.add(p[0]);
        });
      }

      gridEl.innerHTML = subsystems.map((sub) => {
        const subNodes = nodes.filter((n) => {
          if (n.subsystem !== sub.id) return false;
          if (archBadgeFilter !== "ALL" && !(n.badges || []).includes(archBadgeFilter)) return false;
          if (q && !(n.id + " " + n.label + " " + n.role).toLowerCase().includes(q)) return false;
          return true;
        });
        const rowsHtml = subNodes.length ? subNodes.map((n) => {
          let borderStyle = "border:1px solid var(--border);background:var(--card-alt);";
          let relTag = "";
          if (selNode && n.id === selNode.id) {
            borderStyle = "border:2px solid var(--blue);background:rgba(37,99,235,0.12);";
            relTag = '<span class="pill stack">SELECTED</span>';
          } else if (circSet.has(n.id)) {
            borderStyle = "border:2px solid #dc2626;background:rgba(220,38,38,0.12);";
            relTag = '<span class="pill warn">CIRCULAR ↔</span>';
          } else if (depSet.has(n.id)) {
            borderStyle = "border:2px solid #d97706;background:rgba(217,119,6,0.12);";
            relTag = '<span class="pill warn">DEPENDS ON →</span>';
          } else if (usedSet.has(n.id)) {
            borderStyle = "border:2px solid #059669;background:rgba(5,150,105,0.12);";
            relTag = '<span class="pill live">← USED BY</span>';
          }
          return (
            '<div class="arch-mod-row" data-mod-id="' + escHtml(n.id) + '" style="cursor:pointer;padding:8px 10px;border-radius:8px;margin-bottom:6px;' + borderStyle + '">' +
              '<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">' +
                '<strong>' + escHtml(n.label) + '</strong>' +
                '<div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">' +
                  relTag +
                  '<span class="hint">' + Number(n.lines || 0) + 'L · in:' + Number(n.fan_in || 0) + ' out:' + Number(n.fan_out || 0) + '</span>' +
                  '<span class="' + _archBadgeClass(n.primary_badge) + '">' + escHtml(n.primary_badge || "Leaf / Safe") + '</span>' +
                '</div>' +
              '</div>' +
              '<div class="hint" style="margin-top:3px;font-size:0.78rem;">' + escHtml(n.role || "") + '</div>' +
            '</div>'
          );
        }).join("") : '<div class="hint">No modules match current filter.</div>';

        return (
          '<div class="panel" style="border-top:3px solid ' + escHtml(sub.color || "#2563eb") + ';">' +
            '<h3><span>' + escHtml(sub.title) + '</span><span class="hint">' + subNodes.length + ' module(s)</span></h3>' +
            '<div style="max-height:360px;overflow-y:auto;">' + rowsHtml + '</div>' +
          '</div>'
        );
      }).join("");

      gridEl.querySelectorAll(".arch-mod-row").forEach((el) => {
        el.addEventListener("click", () => {
          archSelectedId = el.getAttribute("data-mod-id");
          renderArchMap();
        });
      });

      if (inspEl) {
        if (!selNode) {
          inspEl.innerHTML = '<div class="hint">Click any module in the 4-box map above to inspect its plain-English role, Pareto badges, upstream <strong>Depends on</strong>, and downstream <strong>Used by (blast radius)</strong>.</div>';
        } else {
          const depsHtml = (selNode.depends_on || []).length
            ? selNode.depends_on.map((d) => '<button type="button" class="btn arch-jump-btn" data-mod-id="' + escHtml(d) + '" style="padding:3px 8px;font-size:0.78rem;">→ ' + escHtml(d.split(".").pop()) + '</button>').join(" ")
            : '<span class="hint">None (zero internal dependencies)</span>';
          const usedHtml = (selNode.used_by || []).length
            ? selNode.used_by.map((u) => '<button type="button" class="btn arch-jump-btn" data-mod-id="' + escHtml(u) + '" style="padding:3px 8px;font-size:0.78rem;">← ' + escHtml(u.split(".").pop()) + '</button>').join(" ")
            : '<span class="hint">None (leaf entry point)</span>';
          const circList = Array.from(circSet);
          const circHtml = circList.length
            ? '<div style="margin-top:8px;padding:8px 10px;border-radius:8px;background:rgba(220,38,38,0.1);border:1px solid #dc2626;font-size:0.82rem;"><strong>Circular Coupling:</strong> ' + circList.map((c) => '<code>' + escHtml(c) + '</code>').join(", ") + '</div>'
            : '';
          inspEl.innerHTML =
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">' +
              '<div><strong>' + escHtml(selNode.id) + '</strong> · <code>' + escHtml(selNode.rel_path) + '</code></div>' +
              '<div style="display:flex;gap:6px;flex-wrap:wrap;">' + (selNode.badges || []).map((b) => '<span class="' + _archBadgeClass(b) + '">' + escHtml(b) + '</span>').join("") + '</div>' +
            '</div>' +
            '<p style="margin:8px 0;font-size:0.86rem;">' + escHtml(selNode.role || "") + '</p>' +
            '<div class="hint" style="margin-bottom:8px;">Lines: <strong>' + Number(selNode.lines || 0) + '</strong> · Fan-in (blast radius): <strong>' + Number(selNode.fan_in || 0) + '</strong> · Fan-out (imports): <strong>' + Number(selNode.fan_out || 0) + '</strong></div>' +
            '<div style="margin-top:6px;"><strong>Depends on (' + (selNode.depends_on || []).length + '):</strong> <div style="margin-top:4px;display:flex;gap:6px;flex-wrap:wrap;">' + depsHtml + '</div></div>' +
            '<div style="margin-top:8px;"><strong>Used by / Blast Radius (' + (selNode.used_by || []).length + '):</strong> <div style="margin-top:4px;display:flex;gap:6px;flex-wrap:wrap;">' + usedHtml + '</div></div>' +
            circHtml;
          inspEl.querySelectorAll(".arch-jump-btn").forEach((btn) => {
            btn.addEventListener("click", () => {
              archSelectedId = btn.getAttribute("data-mod-id");
              renderArchMap();
            });
          });
        }
      }
    }

    async function refreshArchMap() {
      if (IS_OFFLINE_STATIC) return;
      try {
        const resp = await fetch("/api/arch", {
          headers: { "X-CRSI-Token": window.__CRSI_TOKEN__ },
          credentials: "same-origin"
        });
        if (!resp.ok) return;
        archGraphData = await resp.json();
        renderArchMap();
      } catch (_err) {
        // Non-fatal
      }
    }

    function wireArchMapEvents() {
      const bRefresh = document.getElementById("btn-arch-refresh");
      if (bRefresh) bRefresh.addEventListener("click", refreshArchMap);
      const bSvg = document.getElementById("btn-export-arch-svg");
      if (bSvg) bSvg.addEventListener("click", () => handleExecDownload("/api/export/architecture.svg", "crsi_architecture.svg"));
      const bHtml = document.getElementById("btn-export-arch-html");
      if (bHtml) bHtml.addEventListener("click", () => handleExecDownload("/api/export/architecture.html", "crsi_architecture.html"));
      const sInp = document.getElementById("arch-filter-search");
      if (sInp) sInp.addEventListener("input", () => { archSearchFilter = sInp.value; renderArchMap(); });
      const bSel = document.getElementById("arch-filter-badge");
      if (bSel) bSel.addEventListener("change", () => { archBadgeFilter = bSel.value; renderArchMap(); });
    }

    wireArchMapEvents();
