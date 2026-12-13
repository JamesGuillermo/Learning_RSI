    /* === Zero-Token Interactive Architecture & Dependency Map Tab === */
    let archGraphData = null;
    let archSelectedId = null;
    let archSearchFilter = "";
    let archBadgeFilter = "ALL";
    let archShowAllArrows = true;

    function _archBadgeClass(badge) {
      if (badge === "Circular") return "pill warn";
      if (badge === "Monolith") return "pill warn";
      if (badge === "Core Hub") return "pill stack";
      return "pill live";
    }

    function _archBadgeColor(badge) {
      if (badge === "Circular") return "#ef4444";
      if (badge === "Monolith") return "#f59e0b";
      if (badge === "Core Hub") return "#3b82f6";
      return "#10b981";
    }

    function _archBadgeTip(badge) {
      if (badge === "Circular") return "Circular import — two files import each other directly (lower count is better; aim for 0)";
      if (badge === "Monolith") return "Large file (>500 lines) — harder to review and test (lower count is better)";
      if (badge === "Core Hub") return "Core Hub — many other files depend on this; edits have a wider blast radius";
      return "Leaf / Safe — few or no other files depend on this, so edits are safer";
    }

    function _archPlanStateLabel(state) {
      const m = {
        done: "Done (completed)",
        active: "In Progress (active now)",
        queued: "Up Next (queued)",
        locked: "Locked (waiting on earlier gate)"
      };
      return m[state] || String(state || "unknown");
    }

    function renderPlanProgressSvg(items) {
      const box = document.getElementById("arch-plan-svg");
      const sec = document.getElementById("arch-plan-map-section");
      if (!box) return;
      if (!Array.isArray(items) || !items.length) {
        if (sec) sec.style.display = "none";
        return;
      }
      if (sec) sec.style.display = "";

      const byId = {};
      items.forEach((p) => { byId[p.id] = p; });
      const colOf = {};
      function getCol(id, seen) {
        if (colOf[id] !== undefined) return colOf[id];
        const p = byId[id];
        if (!p || !p.depends_on || !p.depends_on.length) { colOf[id] = 0; return 0; }
        let mx = 0;
        p.depends_on.forEach((d) => {
          if (byId[d] && !seen.has(d)) {
            const nxt = new Set(seen); nxt.add(d);
            mx = Math.max(mx, getCol(d, nxt) + 1);
          }
        });
        colOf[id] = mx;
        return mx;
      }
      items.forEach((p) => getCol(p.id, new Set([p.id])));

      const cols = {};
      let maxCol = 0;
      items.forEach((p) => {
        const c = colOf[p.id] || 0;
        maxCol = Math.max(maxCol, c);
        if (!cols[c]) cols[c] = [];
        cols[c].push(p);
      });

      const nodeW = 158, nodeH = 44, colGap = 34, rowGap = 14, pad = 16;
      let maxRows = 1;
      Object.values(cols).forEach((arr) => { maxRows = Math.max(maxRows, arr.length); });
      const svgW = pad * 2 + (maxCol + 1) * nodeW + maxCol * colGap;
      const svgH = pad * 2 + maxRows * nodeH + (maxRows - 1) * rowGap;

      const pos = {};
      Object.keys(cols).forEach((ck) => {
        const c = Number(ck);
        const arr = cols[c];
        const totalH = arr.length * nodeH + (arr.length - 1) * rowGap;
        const startY = Math.round((svgH - totalH) / 2);
        arr.forEach((p, idx) => {
          pos[p.id] = { x: pad + c * (nodeW + colGap), y: startY + idx * (nodeH + rowGap) };
        });
      });

      const styleMap = {
        done: { fill: "#064e3b", stroke: "#10b981", txt: "#ecfdf5", sub: "#a7f3d0", dash: "" },
        active: { fill: "#78350f", stroke: "#f59e0b", txt: "#fffbeb", sub: "#fde68a", dash: "" },
        queued: { fill: "#1e293b", stroke: "#475569", txt: "#e2e8f0", sub: "#94a3b8", dash: "" },
        locked: { fill: "#0f172a", stroke: "#64748b", txt: "#94a3b8", sub: "#64748b", dash: ' stroke-dasharray="5 3"' }
      };

      let edgesSvg = "";
      items.forEach((p) => {
        const to = pos[p.id];
        if (!to) return;
        const directDeps = (p.depends_on || []).filter((d) => pos[d]);
        const kept = directDeps.length <= 3 ? directDeps : directDeps.slice(-2);
        kept.forEach((d) => {
          const fr = pos[d];
          const x1 = fr.x + nodeW, y1 = fr.y + nodeH / 2;
          const x2 = to.x, y2 = to.y + nodeH / 2;
          const mx = Math.round((x1 + x2) / 2);
          edgesSvg += '<path d="M' + x1 + ',' + y1 + ' C' + mx + ',' + y1 + ' ' + mx + ',' + y2 + ' ' + x2 + ',' + y2 + '" fill="none" stroke="#64748b" stroke-width="1.3" opacity="0.7" marker-end="url(#plan-arr)"/>';
        });
      });

      let nodesSvg = "";
      items.forEach((p) => {
        const pt = pos[p.id];
        const st = styleMap[p.state] || styleMap.queued;
        const shortGoal = (p.goal || "").length > 26 ? p.goal.slice(0, 25) + "…" : (p.goal || "");
        nodesSvg +=
          '<g><title>' + escHtml(p.id + ": " + p.goal + " — Status: " + _archPlanStateLabel(p.state) + " [" + p.status_text + "]") + '</title>' +
            '<rect x="' + pt.x + '" y="' + pt.y + '" width="' + nodeW + '" height="' + nodeH + '" rx="8" fill="' + st.fill + '" stroke="' + st.stroke + '" stroke-width="1.6"' + st.dash + '/>' +
            '<text x="' + (pt.x + 10) + '" y="' + (pt.y + 18) + '" font-size="11.5" font-weight="700" fill="' + st.txt + '">' + escHtml(p.id) + '</text>' +
            '<text x="' + (pt.x + 10) + '" y="' + (pt.y + 33) + '" font-size="9.5" fill="' + st.sub + '">' + escHtml(shortGoal) + '</text>' +
          '</g>';
      });

      box.innerHTML =
        '<svg xmlns="http://www.w3.org/2000/svg" width="' + svgW + '" height="' + svgH + '" viewBox="0 0 ' + svgW + ' ' + svgH + '" style="display:block;font-family:system-ui,sans-serif;">' +
          '<defs><marker id="plan-arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,1 L9,5 L0,9 z" fill="#94a3b8"/></marker></defs>' +
          edgesSvg + nodesSvg +
        '</svg>';
    }

    function renderGitDiagramSvg(nodes, edges, subsystems, circPairs) {
      const box = document.getElementById("arch-diagram-svg");
      if (!box) return;
      const bySub = {};
      subsystems.forEach((s) => { bySub[s.id] = []; });
      nodes.forEach((n) => {
        const k = n.subsystem || "analytics_sync";
        if (!bySub[k]) bySub[k] = [];
        bySub[k].push(n);
      });

      const nodeW = 198, nodeH = 34, innerCols = 2, hGap = 14, vGap = 12, boxPad = 14, headH = 34;
      const subW = boxPad * 2 + innerCols * nodeW + (innerCols - 1) * hGap;
      const subGapX = 48, subGapY = 36, outerPad = 18;
      const rowH = [0, 1].map((r) => {
        const s0 = subsystems[r * 2], s1 = subsystems[r * 2 + 1];
        const r0 = s0 ? Math.max(1, Math.ceil((bySub[s0.id] || []).length / innerCols)) : 1;
        const r1 = s1 ? Math.max(1, Math.ceil((bySub[s1.id] || []).length / innerCols)) : 1;
        const rows = Math.max(r0, r1);
        return headH + boxPad + rows * nodeH + (rows - 1) * vGap + boxPad;
      });
      const svgW = outerPad * 2 + subW * 2 + subGapX;
      const svgH = outerPad * 2 + rowH[0] + subGapY + rowH[1];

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

      const pos = {};
      let containersSvg = "";
      let nodesSvg = "";
      subsystems.forEach((sub, idx) => {
        const r = Math.floor(idx / 2), c = idx % 2;
        const bx = outerPad + c * (subW + subGapX);
        const by = outerPad + (r === 0 ? 0 : rowH[0] + subGapY);
        const bh = rowH[r];
        const list = bySub[sub.id] || [];
        containersSvg +=
          '<rect x="' + bx + '" y="' + by + '" width="' + subW + '" height="' + bh + '" rx="12" fill="#111827" stroke="' + escHtml(sub.color) + '" stroke-width="1.6"/>' +
          '<text x="' + (bx + 14) + '" y="' + (by + 22) + '" font-size="12.5" font-weight="700" fill="' + escHtml(sub.color) + '">' + escHtml(sub.title) + ' (' + list.length + ')</text>';

        list.forEach((n, i) => {
          const nc = i % innerCols, nr = Math.floor(i / innerCols);
          const nx = bx + boxPad + nc * (nodeW + hGap);
          const ny = by + headH + nr * (nodeH + vGap);
          pos[n.id] = { x: nx, y: ny, cx: nx + nodeW / 2, cy: ny + nodeH / 2, l: nx, r: nx + nodeW, t: ny, b: ny + nodeH };

          const bc = _archBadgeColor(n.primary_badge);
          let fill = "#1e293b", stroke = bc, sw = 1.4, opacity = 1.0;
          if (selNode) {
            if (n.id === selNode.id) { fill = "#1d4ed8"; stroke = "#93c5fd"; sw = 2.4; }
            else if (circSet.has(n.id)) { fill = "#450a0a"; stroke = "#f87171"; sw = 2.2; }
            else if (depSet.has(n.id)) { fill = "#451a03"; stroke = "#fbbf24"; sw = 2.0; }
            else if (usedSet.has(n.id)) { fill = "#064e3b"; stroke = "#34d399"; sw = 2.0; }
            else { opacity = 0.38; }
          }
          const lbl = n.label.length > 20 ? n.label.slice(0, 19) + "…" : n.label;
          const tip = n.id + " (" + Number(n.lines || 0) + " lines · " + (n.primary_badge || "Leaf / Safe") + ")\n" +
            "Role: " + (n.role || "No description") + "\n" +
            "Used by " + Number(n.fan_in || 0) + " file(s) (blast radius) · Depends on " + Number(n.fan_out || 0) + " file(s)\n" +
            _archBadgeTip(n.primary_badge);
          nodesSvg +=
            '<g class="arch-svg-node" data-mod-id="' + escHtml(n.id) + '" style="cursor:pointer;opacity:' + opacity + ';">' +
              '<title>' + escHtml(tip) + '</title>' +
              '<rect x="' + nx + '" y="' + ny + '" width="' + nodeW + '" height="' + nodeH + '" rx="7" fill="' + fill + '" stroke="' + stroke + '" stroke-width="' + sw + '"/>' +
              '<text x="' + (nx + 9) + '" y="' + (ny + 15) + '" font-size="11" font-weight="700" fill="#f8fafc">' + escHtml(lbl) + '</text>' +
              '<text x="' + (nx + 9) + '" y="' + (ny + 28) + '" font-size="9.5" fill="#cbd5e1">' + Number(n.lines || 0) + 'L · used by ' + Number(n.fan_in || 0) + ' · uses ' + Number(n.fan_out || 0) + '</text>' +
              '<circle cx="' + (nx + nodeW - 12) + '" cy="' + (ny + 17) + '" r="4.5" fill="' + bc + '"/>' +
            '</g>';
        });
      });

      let bgEdgesSvg = "";
      let fgEdgesSvg = "";
      edges.forEach((ed) => {
        const p1 = pos[ed.source], p2 = pos[ed.target];
        if (!p1 || !p2) return;
        const isOut = selNode && ed.source === selNode.id;
        const isIn = selNode && ed.target === selNode.id;
        const isHighlight = isOut || isIn;
        if (!isHighlight && !archShowAllArrows) return;

        let x1 = p1.cx, y1 = p1.cy, x2 = p2.cx, y2 = p2.cy;
        if (p1.r + 8 < p2.l) { x1 = p1.r; x2 = p2.l; }
        else if (p2.r + 8 < p1.l) { x1 = p1.l; x2 = p2.r; }
        else if (p1.b + 6 < p2.t) { y1 = p1.b; y2 = p2.t; }
        else if (p2.b + 6 < p1.t) { y1 = p1.t; y2 = p2.b; }
        else { x1 = p1.r; x2 = p2.r; }
        const mx = Math.round((x1 + x2) / 2 + (x1 === x2 ? 22 : 0));
        const my = Math.round((y1 + y2) / 2);
        const dPath = "M" + x1 + "," + y1 + " Q" + mx + "," + my + " " + x2 + "," + y2;

        if (isHighlight) {
          const isCirc = Boolean(ed.circular);
          const col = isCirc ? "#f87171" : (isOut ? "#fbbf24" : "#34d399");
          const mk = isCirc ? "arr-red" : (isOut ? "arr-amb" : "arr-grn");
          const dash = isCirc ? ' stroke-dasharray="5 3"' : "";
          fgEdgesSvg += '<path d="' + dPath + '" fill="none" stroke="' + col + '" stroke-width="2.1" opacity="0.95"' + dash + ' marker-end="url(#' + mk + ')"/>';
        } else {
          const isCirc = Boolean(ed.circular);
          const col = isCirc ? "#f87171" : "#64748b";
          const op = selNode ? "0.10" : (isCirc ? "0.65" : "0.24");
          const dash = isCirc ? ' stroke-dasharray="4 3"' : "";
          const mk = isCirc ? "arr-red" : "arr-dim";
          bgEdgesSvg += '<path d="' + dPath + '" fill="none" stroke="' + col + '" stroke-width="' + (isCirc ? "1.3" : "0.9") + '" opacity="' + op + '"' + dash + ' marker-end="url(#' + mk + ')"/>';
        }
      });

      box.innerHTML =
        '<svg xmlns="http://www.w3.org/2000/svg" width="' + svgW + '" height="' + svgH + '" viewBox="0 0 ' + svgW + ' ' + svgH + '" style="display:block;font-family:system-ui,sans-serif;">' +
          '<defs>' +
            '<marker id="arr-dim" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0,1 L9,5 L0,9 z" fill="#94a3b8"/></marker>' +
            '<marker id="arr-amb" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,1 L9,5 L0,9 z" fill="#fbbf24"/></marker>' +
            '<marker id="arr-grn" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,1 L9,5 L0,9 z" fill="#34d399"/></marker>' +
            '<marker id="arr-red" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,1 L9,5 L0,9 z" fill="#f87171"/></marker>' +
          '</defs>' +
          containersSvg + bgEdgesSvg + nodesSvg + fgEdgesSvg +
        '</svg>';

      box.querySelectorAll(".arch-svg-node").forEach((el) => {
        el.addEventListener("click", () => {
          archSelectedId = el.getAttribute("data-mod-id");
          renderArchMap();
        });
      });
    }

    function renderHotspotsSummary(nodes, summary, circPairs) {
      const el = document.getElementById("arch-hotspots-body");
      if (!el) return;
      const leaves = nodes.filter((n) => n.fan_out === 0 && n.label !== "crsi_kit").slice(0, 8);
      const topHub = nodes.slice().sort((a, b) => (b.fan_in - a.fan_in) || (b.lines - a.lines))[0];
      const monoliths = nodes.filter((n) => n.lines > 500).sort((a, b) => b.lines - a.lines).slice(0, 6);
      const modChip = (n, extra) =>
        '<button type="button" class="btn arch-jump-btn" data-mod-id="' + escHtml(n.id) + '" style="padding:2px 7px;font-size:0.78rem;margin:2px;"><code>' + escHtml(n.label) + '.py</code> (' + escHtml(extra) + ')</button>';

      el.innerHTML =
        '<ul style="margin:4px 0 0 18px;padding:0;display:flex;flex-direction:column;gap:6px;">' +
          '<li><strong>Files scanned:</strong> ' + Number(summary.module_count || 0) + ' Python files (~' + Number(summary.total_lines || 0).toLocaleString() + ' lines of zero-dependency Python 3.11+ stdlib).</li>' +
          '<li><strong>Safe Leaf Files (0 internal dependencies — safest to edit):</strong> ' +
            (leaves.length ? leaves.map((n) => modChip(n, n.lines + " lines")).join(" ") : '<span class="hint">None</span>') +
          '</li>' +
          '<li><strong>Most-Used Core Hub (highest blast radius — edit carefully):</strong> ' +
            (topHub ? modChip(topHub, "used by " + topHub.fan_in + " file(s)") : '<span class="hint">n/a</span>') +
          '</li>' +
          '<li><strong>Largest Files (&gt;500 lines — candidates to split smaller; lower is better):</strong> ' +
            (monoliths.length ? monoliths.map((n) => modChip(n, n.lines + " lines, uses " + n.fan_out)).join(" ") : '<span class="hint">None (&gt;500 lines)</span>') +
          '</li>' +
          '<li><strong>Circular Import Loops (lower is better; 0 is ideal):</strong> ' +
            (circPairs.length
              ? circPairs.map((p) => '<code>' + escHtml(p[0].split(".").pop()) + ' ↔ ' + escHtml(p[1].split(".").pop()) + '</code>').join(" · ")
              : '<span class="pill live">0 circular loops (healthy)</span>') +
          '</li>' +
        '</ul>';

      el.querySelectorAll(".arch-jump-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          archSelectedId = btn.getAttribute("data-mod-id");
          renderArchMap();
        });
      });
    }

    function renderArchMap() {
      const gridEl = document.getElementById("arch-subsystem-grid");
      const inspEl = document.getElementById("arch-inspector");
      const alertEl = document.getElementById("arch-circular-alert");
      if (!gridEl || !archGraphData) return;

      const nodes = Array.isArray(archGraphData.nodes) ? archGraphData.nodes : [];
      const edges = Array.isArray(archGraphData.edges) ? archGraphData.edges : [];
      const subsystems = Array.isArray(archGraphData.subsystems) ? archGraphData.subsystems : [];
      const summary = archGraphData.summary || {};
      const plan = archGraphData.active_plan || null;
      const circPairs = Array.isArray(archGraphData.circular_pairs) ? archGraphData.circular_pairs : [];

      const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = String(val); };
      setTxt("arch-kpi-modules", summary.module_count || 0);
      setTxt("arch-kpi-edges", summary.edge_count || 0);
      setTxt("arch-kpi-circular", summary.circular_pair_count || 0);
      setTxt("arch-kpi-scan", (archGraphData.scan_ms || 0) + " ms");
      const planStatusMap = {
        pending: "up next",
        in_progress: "in progress",
        active: "in progress",
        done: "completed",
        completed: "completed",
        partial: "partially done"
      };
      setTxt("arch-plan-badge", plan && plan.current_phase
        ? "Active Plan — Phase " + plan.current_phase + " (" + (planStatusMap[plan.status] || plan.status || "in progress") + "): " + (plan.phase_title || "")
        : "No active plan file found (ACTIVE_PLAN.json)");

      if (alertEl) {
        if (circPairs.length) {
          alertEl.style.display = "block";
          alertEl.innerHTML =
            "<strong>Circular Import Warning (" + circPairs.length + " direct loop(s) — lower is better, aim for 0):</strong> " +
            circPairs.map((p) => "<code>" + escHtml(p[0].split(".").pop()) + " ↔ " + escHtml(p[1].split(".").pop()) + "</code>").join(" · ") +
            ' <span class="hint">— these files import each other directly, which makes edits riskier.</span>';
        } else {
          alertEl.style.display = "none";
          alertEl.innerHTML = "";
        }
      }

      renderPlanProgressSvg(archGraphData.plan_progress || []);
      renderGitDiagramSvg(nodes, edges, subsystems, circPairs);
      renderHotspotsSummary(nodes, summary, circPairs);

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
            relTag = '<span class="pill stack" title="Currently inspected file">Selected</span>';
          } else if (circSet.has(n.id)) {
            borderStyle = "border:2px solid #dc2626;background:rgba(220,38,38,0.12);";
            relTag = '<span class="pill warn" title="Imports and is imported by the selected file">Circular Loop ↔</span>';
          } else if (depSet.has(n.id)) {
            borderStyle = "border:2px solid #d97706;background:rgba(217,119,6,0.12);";
            relTag = '<span class="pill warn" title="The selected file imports this file">Depends On →</span>';
          } else if (usedSet.has(n.id)) {
            borderStyle = "border:2px solid #059669;background:rgba(5,150,105,0.12);";
            relTag = '<span class="pill live" title="This file imports the selected file (affected if you edit it)">← Used By (Blast Radius)</span>';
          }
          const badgeLbl = n.primary_badge || "Leaf / Safe";
          return (
            '<div class="arch-mod-row" data-mod-id="' + escHtml(n.id) + '" style="cursor:pointer;padding:8px 10px;border-radius:8px;margin-bottom:6px;' + borderStyle + '">' +
              '<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">' +
                '<strong>' + escHtml(n.label) + '</strong>' +
                '<div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">' +
                  relTag +
                  '<span class="hint" title="Lines · Used by (blast radius) · Depends on">' + Number(n.lines || 0) + 'L · used by ' + Number(n.fan_in || 0) + ' · uses ' + Number(n.fan_out || 0) + '</span>' +
                  '<span class="' + _archBadgeClass(badgeLbl) + '" title="' + escHtml(_archBadgeTip(badgeLbl)) + '">' + escHtml(badgeLbl) + '</span>' +
                '</div>' +
              '</div>' +
              '<div class="hint" style="margin-top:3px;font-size:0.78rem;">' + escHtml(n.role || "") + '</div>' +
            '</div>'
          );
        }).join("") : '<div class="hint">No files match your current search or role filter.</div>';

        return (
          '<div class="panel" style="border-top:3px solid ' + escHtml(sub.color || "#2563eb") + ';">' +
            '<h3><span>' + escHtml(sub.title) + '</span><span class="hint">' + subNodes.length + ' file(s)</span></h3>' +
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
          inspEl.innerHTML = '<div class="hint">Click any file in the Architecture Diagram or 4-box cards to see what it does, what it <strong>Depends on</strong>, and which other files are <strong>Used by (blast radius)</strong> if you edit it.</div>';
        } else {
          const depsHtml = (selNode.depends_on || []).length
            ? selNode.depends_on.map((d) => '<button type="button" class="btn arch-jump-btn" data-mod-id="' + escHtml(d) + '" style="padding:3px 8px;font-size:0.78rem;">→ ' + escHtml(d.split(".").pop()) + '</button>').join(" ")
            : '<span class="hint">None — standalone file (0 internal imports)</span>';
          const usedHtml = (selNode.used_by || []).length
            ? selNode.used_by.map((u) => '<button type="button" class="btn arch-jump-btn" data-mod-id="' + escHtml(u) + '" style="padding:3px 8px;font-size:0.78rem;">← ' + escHtml(u.split(".").pop()) + '</button>').join(" ")
            : '<span class="hint">None — entry point or leaf (low blast radius)</span>';
          const circList = Array.from(circSet);
          const circHtml = circList.length
            ? '<div style="margin-top:8px;padding:8px 10px;border-radius:8px;background:rgba(220,38,38,0.1);border:1px solid #dc2626;font-size:0.82rem;"><strong>Circular Import Warning (imports each other):</strong> ' + circList.map((c) => '<code>' + escHtml(c) + '</code>').join(", ") + '</div>'
            : '';
          inspEl.innerHTML =
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">' +
              '<div><strong>' + escHtml(selNode.id) + '</strong> · <code>' + escHtml(selNode.rel_path) + '</code></div>' +
              '<div style="display:flex;gap:6px;flex-wrap:wrap;">' + (selNode.badges || []).map((b) => '<span class="' + _archBadgeClass(b) + '" title="' + escHtml(_archBadgeTip(b)) + '">' + escHtml(b) + '</span>').join("") + '</div>' +
            '</div>' +
            '<p style="margin:8px 0;font-size:0.86rem;">' + escHtml(selNode.role || "") + '</p>' +
            '<div class="hint" style="margin-bottom:8px;">Size: <strong>' + Number(selNode.lines || 0) + ' lines</strong> · Used by (blast radius): <strong>' + Number(selNode.fan_in || 0) + ' file(s)</strong> · Depends on: <strong>' + Number(selNode.fan_out || 0) + ' file(s)</strong></div>' +
            '<div style="margin-top:6px;"><strong>Depends on (' + (selNode.depends_on || []).length + ' file(s) this imports):</strong> <div style="margin-top:4px;display:flex;gap:6px;flex-wrap:wrap;">' + depsHtml + '</div></div>' +
            '<div style="margin-top:8px;"><strong>Used by — Blast Radius (' + (selNode.used_by || []).length + ' file(s) affected if edited):</strong> <div style="margin-top:4px;display:flex;gap:6px;flex-wrap:wrap;">' + usedHtml + '</div></div>' +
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
      const bArr = document.getElementById("btn-arch-arrows");
      if (bArr) bArr.addEventListener("click", () => {
        archShowAllArrows = !archShowAllArrows;
        bArr.textContent = archShowAllArrows ? "Arrows: Show All (Dimmed)" : "Arrows: Selected File Only";
        renderArchMap();
      });
      const bClr = document.getElementById("btn-arch-clear");
      if (bClr) bClr.addEventListener("click", () => { archSelectedId = null; renderArchMap(); });
      const sInp = document.getElementById("arch-filter-search");
      if (sInp) sInp.addEventListener("input", () => { archSearchFilter = sInp.value; renderArchMap(); });
      const bSel = document.getElementById("arch-filter-badge");
      if (bSel) bSel.addEventListener("change", () => { archBadgeFilter = bSel.value; renderArchMap(); });
    }

    wireArchMapEvents();
