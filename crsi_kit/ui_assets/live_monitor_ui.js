    /* === Live Learning Monitor Frontend (Side-Quest 11.4b-2 — Pure Vanilla JS + Inline SVG, Zero CDNs) === */
    let liveMonitorExportWired = false;

    function lmFmtRatio(blk) {
      if (!blk || typeof blk !== "object") return "null (0/0)";
      if (blk.display) return String(blk.display);
      const den = Number(blk.denominator || 0);
      const num = Number(blk.numerator || 0);
      if (den <= 0 || typeof blk.rate !== "number") return "null (" + num + "/" + den + ")";
      return num + "/" + den + " (" + (blk.rate * 100).toFixed(1) + "%)";
    }

    function lmFmtDelta(delta) {
      if (typeof delta !== "number" || !Number.isFinite(delta)) return "Δ null";
      const pts = (delta * 100).toFixed(1);
      return "Δ " + (delta >= 0 ? "+" : "") + pts + "pp";
    }

    function lmFmtNullable(val) {
      return (val === null || val === undefined) ? "null" : String(val);
    }

    function lmFmtTok(val) {
      if (typeof val !== "number" || !Number.isFinite(val)) return "null";
      return val >= 1000 ? (val / 1000).toFixed(1) + "k" : String(val);
    }

    function renderLiveMonitorStrip(mon) {
      const plainEl = document.getElementById("exec-monitor-plain");
      const tierEl = document.getElementById("exec-monitor-tier");
      const contractEl = document.getElementById("exec-monitor-contract");
      const btn = document.getElementById("btn-export-live-monitor");
      const m = mon || {};
      const tier = String(m.evidence_tier || "dev_signal");
      if (plainEl) {
        plainEl.className = "pill warn";
        plainEl.textContent = tier === "dev_signal"
          ? "Early Dev Signal — Descriptive Only (Not Final Proof)"
          : ("Evidence Level: " + tier);
      }
      if (tierEl) {
        tierEl.className = "pill";
        tierEl.textContent = "evidence_tier: " + tier;
      }
      if (contractEl) {
        contractEl.textContent = "Unmeasured values stay blank (null), never faked as 0 or pass.";
        if (m.null_telemetry_contract) contractEl.title = String(m.null_telemetry_contract);
      }
      if (btn) {
        btn.textContent = IS_OFFLINE_STATIC
          ? "⬇ Export Live Monitor JSON (Offline)"
          : "⬇ Export Live Monitor JSON";
      }
    }

    function renderLiveMonitorKpis(mon) {
      const m = mon || {};
      const ft = m.first_try_acceptance || {};
      const evr = ft.early_vs_recent || {};
      const rec = m.failure_signature_recurrence || {};
      const al = m.aligned_ledger_metrics || {};
      const ctx = m.context_and_token_boundary || {};
      const loc = ctx.local_context_served || {};
      const prov = ctx.provider_telemetry || {};

      const elFt = document.getElementById("exec-kpi-first-try");
      const elFtSub = document.getElementById("exec-kpi-first-try-sub");
      if (elFt) {
        const primary = (evr.recent && evr.recent.denominator > 0) ? evr.recent : ft.overall;
        elFt.textContent = lmFmtRatio(primary);
        if (elFtSub) {
          elFtSub.textContent =
            "Earlier runs: " + lmFmtRatio(evr.early) + " · Change: " + lmFmtDelta(evr.recent_minus_early_delta) +
            " · Code only: " + lmFmtRatio(ft.code_only);
        }
      }

      const elNr = document.getElementById("exec-kpi-nonrec");
      const elNrSub = document.getElementById("exec-kpi-nonrec-sub");
      if (elNr) {
        elNr.textContent = lmFmtRatio(rec.zero_recurrence);
        if (elNrSub) {
          elNrSub.textContent =
            "Still open: " + lmFmtNullable(rec.open_count) +
            " · Fixed: " + lmFmtNullable(rec.resolved_count) +
            " · Came back: " + lmFmtNullable(rec.recurred_count);
        }
      }

      const elRw = document.getElementById("exec-kpi-rework-avoid");
      const elRwSub = document.getElementById("exec-kpi-rework-avoid-sub");
      if (elRw) {
        const rwDisp = al.post_hoc_rework_display || "null (0/0)";
        const avDisp = al.repeat_rejection_avoidance_display || "null (0/0)";
        elRw.textContent = rwDisp;
        if (elRwSub) {
          elRwSub.textContent = "Avoided repeating rejected ideas: " + avDisp + " (matches Proof & Approvals)";
        }
      }

      const elCtx = document.getElementById("exec-kpi-local-ctx");
      const elCtxSub = document.getElementById("exec-kpi-local-ctx-sub");
      const elProv = document.getElementById("exec-kpi-provider-null");
      if (elCtx) {
        const comp = typeof loc.local_compaction_ratio_pct === "number"
          ? loc.local_compaction_ratio_pct.toFixed(1) + "% shorter"
          : "Not Measured (null)";
        elCtx.textContent = comp;
        if (elCtxSub) {
          elCtxSub.textContent =
            "Short brief ~" + lmFmtTok(loc.status_brief_tokens_est) +
            " vs. full history ~" + lmFmtTok(loc.ledger_tokens_est) + " tok (file-size estimate)";
        }
      }
      if (elProv) {
        const tokVal = lmFmtNullable(prov.actual_total_tokens);
        const usdVal = lmFmtNullable(prov.actual_cost_usd);
        const status = prov.status || "not_assessable";
        elProv.textContent = (tokVal === "null" && usdVal === "null")
          ? ("Real API Token & Cost Savings: Not Measured — null (" + status + ")")
          : ("Real API Usage: " + tokVal + " tok / $" + usdVal + " (" + status + ")");
      }
    }

    function renderSvgFirstTryTrendChart(ft, rr) {
      const el = document.getElementById("exec-chart-first-try");
      const meta = document.getElementById("exec-chart-first-try-meta");
      if (!el) return;
      const ftSeries = (ft && ft.rolling_series) || [];
      const rrSeries = (rr && rr.rolling_series) || [];
      const win = (ft && ft.window_size) || 10;
      if (meta) meta.textContent = win + "-run moving window · inline chart";
      if (!ftSeries.length) {
        el.innerHTML = '<div class="hint">No completed runs yet to plot a trend.</div>';
        return;
      }
      const w = 480, h = 156, px = 36, py = 20;
      const step = ftSeries.length > 1 ? (w - px * 2) / (ftSeries.length - 1) : 0;
      const toPt = (rate, i) => {
        const x = ftSeries.length === 1 ? w / 2 : px + i * step;
        const clamped = Math.max(0, Math.min(1, typeof rate === "number" ? rate : 0));
        const y = h - py - clamped * (h - py * 2);
        return { x: x.toFixed(1), y: y.toFixed(1) };
      };
      const ftPts = ftSeries.map((d, i) => ({ pt: toPt(d.first_try_rate, i), d: d }));
      const rbPts = rrSeries.map((d, i) => ({ pt: toPt(d.rollback_rate, i), d: d }));
      const ftPoly = ftPts.map((p) => p.pt.x + "," + p.pt.y).join(" ");
      const rbPoly = rbPts.map((p) => p.pt.x + "," + p.pt.y).join(" ");
      const dots = ftPts.map((p) =>
        '<circle cx="' + p.pt.x + '" cy="' + p.pt.y + '" r="3" fill="var(--green)"><title>' +
        escHtml(p.d.id + " · Passed 1st Try: " + (p.d.display || "Not Measured (null)")) + "</title></circle>"
      ).join("");
      el.innerHTML =
        '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="156" role="img" aria-label="Pass vs. Rollback Trend (10-Run Moving Window)">' +
          '<line x1="' + px + '" y1="' + py + '" x2="' + (w - px) + '" y2="' + py + '" stroke="var(--border)" stroke-dasharray="3,3" />' +
          '<line x1="' + px + '" y1="' + (h / 2) + '" x2="' + (w - px) + '" y2="' + (h / 2) + '" stroke="var(--border)" stroke-dasharray="3,3" />' +
          '<line x1="' + px + '" y1="' + (h - py) + '" x2="' + (w - px) + '" y2="' + (h - py) + '" stroke="var(--border)" />' +
          '<text x="4" y="' + (py + 4) + '" font-size="10" fill="var(--muted)">100%</text>' +
          '<text x="4" y="' + (h / 2 + 4) + '" font-size="10" fill="var(--muted)">50%</text>' +
          '<text x="4" y="' + (h - py + 3) + '" font-size="10" fill="var(--muted)">0%</text>' +
          '<polyline fill="none" stroke="var(--green)" stroke-width="2.3" points="' + ftPoly + '" />' +
          (rbPoly ? '<polyline fill="none" stroke="var(--red)" stroke-width="2" stroke-dasharray="5,3" points="' + rbPoly + '" />' : "") +
          dots +
          '<text x="' + (px + 4) + '" y="13" font-size="10" fill="var(--green)">● Passed 1st Try (N=' + win + ")</text>" +
          '<text x="' + (px + 180) + '" y="13" font-size="10" fill="var(--red)">-- Undone / Rollback</text>' +
        "</svg>";
    }

    function renderSvgRecurrencePanel(rec) {
      const el = document.getElementById("exec-chart-recurrence");
      const meta = document.getElementById("exec-chart-recurrence-meta");
      if (!el) return;
      const r = rec || {};
      const distinct = Number(r.distinct_signatures || 0);
      if (meta) meta.textContent = distinct + " unique bug pattern(s)";
      if (!distinct) {
        el.innerHTML = '<div class="hint">No past bug patterns recorded yet.</div>';
        return;
      }
      const zeroC = Number(r.zero_recurrence_count || 0);
      const recC = Number(r.recurred_count || 0);
      const openC = Number(r.open_count || 0);
      const resC = Number(r.resolved_count || 0);
      const w = 480, h = 76, bx = 92, bw = 200;
      const zW = Math.round((zeroC / distinct) * bw);
      const rW = Math.max(0, bw - zW);
      const resW = Math.round((resC / distinct) * bw);
      const opW = Math.max(0, bw - resW);
      const svg =
        '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="76" role="img" aria-label="Did Past Mistakes Come Back">' +
          '<text x="8" y="24" font-size="11" font-weight="600" fill="var(--ink)">Repeats</text>' +
          '<rect x="' + bx + '" y="10" width="' + bw + '" height="18" rx="4" fill="var(--card-alt)" stroke="var(--border)" />' +
          '<rect x="' + bx + '" y="10" width="' + zW + '" height="18" rx="4" fill="var(--green)" />' +
          '<rect x="' + (bx + zW) + '" y="10" width="' + rW + '" height="18" fill="var(--red)" />' +
          '<text x="' + (bx + bw + 8) + '" y="23" font-size="10" fill="var(--muted)">Stayed fixed ' + zeroC + " / Came back " + recC + "</text>" +
          '<text x="8" y="56" font-size="11" font-weight="600" fill="var(--ink)">Status</text>' +
          '<rect x="' + bx + '" y="42" width="' + bw + '" height="18" rx="4" fill="var(--card-alt)" stroke="var(--border)" />' +
          '<rect x="' + bx + '" y="42" width="' + resW + '" height="18" rx="4" fill="var(--blue)" />' +
          '<rect x="' + (bx + resW) + '" y="42" width="' + opW + '" height="18" fill="var(--amber)" />' +
          '<text x="' + (bx + bw + 8) + '" y="55" font-size="10" fill="var(--muted)">Fixed ' + resC + " / Still open " + openC + "</text>" +
        "</svg>";
      const sigs = (r.signatures || []).slice(0, 10);
      const rows = sigs.map((s) => {
        const cls = s.status === "resolved" ? "live" : (s.recurred ? "danger" : "warn");
        const stTxt = s.status === "resolved" ? "Fixed" : "Still open";
        const ref = s.resolved_by_id ? ("→ " + s.resolved_by_id) : ("last " + (s.last_seen_id || "-"));
        return (
          '<div class="sig-row">' +
            "<span><code>" + escHtml(s.signature) + "</code> · " + escHtml(s.first_seen_id || "-") + " " + escHtml(ref) + "</span>" +
            '<span class="pill ' + cls + '">' + escHtml(stTxt) + " · " + escHtml(s.recurrences_after_first) + " repeats</span>" +
          "</div>"
        );
      }).join("");
      el.innerHTML = svg + '<div class="sig-list" role="list" aria-label="Past bug patterns">' + rows + "</div>";
    }

    function renderSvgReworkAvoidChart(aligned, rr, ctxBoundary) {
      const el = document.getElementById("exec-chart-rework-avoid");
      if (!el) return;
      const al = aligned || {};
      const rbRecent = (rr && rr.early_vs_recent_rollback && rr.early_vs_recent_rollback.recent) || {};
      const rows = [
        { label: "Avoided Repeats", rate: al.repeat_rejection_avoidance_rate, disp: al.repeat_rejection_avoidance_display || "null (0/0)", color: "var(--green)" },
        { label: "Follow-Up Fixes", rate: al.post_hoc_rework_rate, disp: al.post_hoc_rework_display || "null (0/0)", color: "var(--amber)" },
        { label: "Recent Rollbacks", rate: rbRecent.rate, disp: lmFmtRatio(rbRecent), color: "var(--red)" }
      ];
      const w = 480, h = 112, bx = 122, bw = 216;
      const svgRows = rows.map((r, i) => {
        const y = 10 + i * 34;
        const fillW = typeof r.rate === "number" ? Math.max(r.rate > 0 ? 4 : 0, Math.round(Math.min(1, r.rate) * bw)) : 0;
        return (
          '<text x="6" y="' + (y + 15) + '" font-size="11" font-weight="600" fill="var(--ink)">' + escHtml(r.label) + "</text>" +
          '<rect x="' + bx + '" y="' + y + '" width="' + bw + '" height="20" rx="5" fill="var(--card-alt)" stroke="var(--border)" />' +
          '<rect x="' + bx + '" y="' + y + '" width="' + fillW + '" height="20" rx="5" fill="' + r.color + '" />' +
          '<text x="' + (bx + bw + 8) + '" y="' + (y + 14) + '" font-size="10.5" fill="var(--muted)">' + escHtml(r.disp) + "</text>"
        );
      }).join("");
      const loc = (ctxBoundary && ctxBoundary.local_context_served) || {};
      const note = loc.warning || "Local file-size estimate only; does NOT measure real AI provider API tokens or dollars saved.";
      el.innerHTML =
        '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="112" role="img" aria-label="Avoided Repeat Mistakes and Follow-Up Fixes">' + svgRows + "</svg>" +
        '<div class="compaction-note"><strong>Local Estimate Only:</strong> ' + escHtml(note) + "</div>";
    }

    function renderMemoryAttributionAndCategories(attr, breakdown) {
      const attrEl = document.getElementById("exec-chart-attribution");
      const catEl = document.getElementById("exec-chart-categories");
      if (attrEl) {
        const a = attr || {};
        const rc = a.rules || {};
        const ev = a.retrieval_events || {};
        const evLabel = ev.event_log_present
          ? ("Lookups: " + lmFmtNullable(ev.total_events) + " (status " + lmFmtNullable(ev.status_or_brief_events) + ", risk check " + lmFmtNullable(ev.pre_check_or_advise_events) + ")")
          : ("Lookups: Not Measured (" + String(ev.status || "not_collected") + ")");
        attrEl.innerHTML =
          '<div class="attr-caveat"><strong>Inventory Only — No Causal Claim:</strong> ' +
            escHtml(a.note || "Counts of saved memory items and local lookups; does not prove they caused higher pass rates.") +
            " (<code>" + escHtml(a.causality_claim || "observational_only_no_causal_attribution") + "</code>)</div>" +
          '<div class="attr-pills">' +
            '<span class="pill live">Active Guardrails: ' + escHtml(lmFmtNullable(rc.project_active)) + "</span>" +
            '<span class="pill stack">Shared Across Projects: ' + escHtml(lmFmtNullable(rc.global_verified)) + "</span>" +
            '<span class="pill warn">Pending / Contested: ' + escHtml(lmFmtNullable(rc.project_candidate)) + "/" + escHtml(lmFmtNullable(rc.project_contested)) + "</span>" +
            '<span class="pill">Short Takeaways: ' + escHtml(lmFmtNullable(a.gists_active)) + "</span>" +
            '<span class="pill nullable">' + escHtml(evLabel) + "</span>" +
          "</div>";
      }
      if (!catEl) return;
      const items = (breakdown || []).filter((b) => (b.total || 0) > 0);
      if (!items.length) {
        catEl.innerHTML = '<div class="hint">No categorized runs yet.</div>';
        return;
      }
      const w = 480, h = 116, barX = 82, barW = 270;
      const maxVal = Math.max(1, ...items.map((b) => b.total || 0));
      const rowH = Math.min(24, Math.floor((h - 10) / items.length));
      const bars = items.map((b, i) => {
        const y = 6 + i * rowH;
        const accW = Math.round(((b.accepted || 0) / maxVal) * barW);
        const rejW = Math.round(((b.rejected || 0) / maxVal) * barW);
        const otherW = Math.max(0, Math.round(((b.total - (b.accepted || 0) - (b.rejected || 0)) / maxVal) * barW));
        return (
          '<text x="8" y="' + (y + 13) + '" font-size="11" font-weight="600" fill="var(--ink)">' + escHtml(b.category) + "</text>" +
          '<rect x="' + barX + '" y="' + y + '" width="' + barW + '" height="16" rx="4" fill="var(--card-alt)" stroke="var(--border)" />' +
          '<rect x="' + barX + '" y="' + y + '" width="' + accW + '" height="16" rx="4" fill="var(--green)" />' +
          '<rect x="' + (barX + accW) + '" y="' + y + '" width="' + rejW + '" height="16" fill="var(--red)" />' +
          '<rect x="' + (barX + accW + rejW) + '" y="' + y + '" width="' + otherW + '" height="16" fill="var(--blue)" />' +
          '<text x="' + (barX + barW + 8) + '" y="' + (y + 12) + '" font-size="10.5" fill="var(--muted)">' +
            escHtml(b.total + " (" + fmtPct(b.acceptance_rate) + ")") + "</text>"
        );
      }).join("");
      catEl.innerHTML = '<svg viewBox="0 0 ' + w + " " + h + '" width="100%" height="116" role="img" aria-label="Category Breakdown">' + bars + "</svg>";
    }

    async function handleExportLiveMonitorJson() {
      if (IS_OFFLINE_STATIC) {
        const mon = (execDashboardData && execDashboardData.live_learning_monitor) || null;
        if (!mon) {
          showToast("No offline live monitor payload loaded yet.", "err");
          return;
        }
        downloadTextFile("crsi_live_learning_monitor_offline.json", JSON.stringify(mon, null, 2) + "\n");
        showToast("Downloaded offline fallback live monitor JSON", "ok");
        return;
      }
      await handleExecDownload("/api/export/learning-monitor.json", "crsi_live_learning_monitor.json");
    }

    function renderLiveLearningMonitor(data) {
      const mon = (data && data.live_learning_monitor) || {};
      const charts = (data && data.charts) || {};
      renderLiveMonitorStrip(mon);
      renderLiveMonitorKpis(mon);
      renderSvgFirstTryTrendChart(mon.first_try_acceptance, mon.rework_and_rollback_trend);
      renderSvgRecurrencePanel(mon.failure_signature_recurrence);
      renderSvgReworkAvoidChart(mon.aligned_ledger_metrics, mon.rework_and_rollback_trend, mon.context_and_token_boundary);
      renderMemoryAttributionAndCategories(mon.memory_attribution, charts.category_breakdown || []);
      if (!liveMonitorExportWired) {
        const btn = document.getElementById("btn-export-live-monitor");
        if (btn) {
          btn.addEventListener("click", handleExportLiveMonitorJson);
          liveMonitorExportWired = true;
        }
      }
    }
