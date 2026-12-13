    /* === Conversation Journal Tab (Layer C — Human Backtracking Record) === */
    let convoScope = "project";
    let convoEffortFilter = "ALL";
    let convoSearchFilter = "";
    let convoData = { project: "", total_global: 0, total_project: 0, conversations: [] };

    function renderConvoJournal() {
      const listEl = document.getElementById("convo-journal-list");
      const countEl = document.getElementById("convo-count");
      if (!listEl) return;

      const items = Array.isArray(convoData.conversations) ? convoData.conversations : [];
      const q = (convoSearchFilter || "").trim().toLowerCase();
      const filtered = items.filter((it) => {
        if (convoEffortFilter !== "ALL" && String(it.thinking_effort || "unknown").toLowerCase() !== convoEffortFilter) {
          return false;
        }
        if (q) {
          const hay = [
            it.turn_id, it.project, it.prompt, it.prompt_what, it.insight, it.pareto_80_20,
            it.why, it.how, it.why_this, it.why_now, it.where, it.who,
            (it.tags || []).join(" "), (it.important_facts || []).join(" ")
          ].filter(Boolean).join(" ").toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      const elTotal = document.getElementById("convo-kpi-total");
      const elScopeSub = document.getElementById("convo-kpi-scope-sub");
      const elEffort = document.getElementById("convo-kpi-effort");
      const el5w1h = document.getElementById("convo-kpi-5w1h");
      const elLinked = document.getElementById("convo-kpi-linked");

      if (elTotal) elTotal.textContent = String(items.length);
      if (elScopeSub) elScopeSub.textContent = "This Project Only: " + (convoData.total_project || 0) + " · All Projects: " + (convoData.total_global || 0);
      const hi = items.filter((x) => x.thinking_effort === "high").length;
      const med = items.filter((x) => x.thinking_effort === "medium").length;
      const lo = items.filter((x) => x.thinking_effort === "low").length;
      if (elEffort) elEffort.textContent = hi + " / " + med + " / " + lo;
      const with5w = items.filter((x) => x.why || x.how || x.why_this || x.why_now || x.where || x.who).length;
      if (el5w1h) el5w1h.textContent = items.length ? Math.round((with5w / items.length) * 100) + "%" : "0%";
      const linked = items.filter((x) => (x.linked_sim_ids && x.linked_sim_ids.length) || x.promoted_gist_id).length;
      if (elLinked) elLinked.textContent = String(linked);
      if (countEl) countEl.textContent = "Showing " + filtered.length + " of " + items.length + " session note(s)";

      if (!filtered.length) {
        listEl.innerHTML = '<div class="hint">No session notes logged for this view yet — run <code>crsi-sim convo add ...</code> to save key decisions and takeaways.</div>';
        return;
      }

      const wKeys = [
        ["why", "Why (Goal)"], ["how", "How (Method)"], ["why_this", "Why This (Trade-off)"],
        ["why_now", "Why Now (Timing)"], ["where", "Where (Scope)"], ["who", "Who (Audience)"]
      ];
      const effortLabels = {
        high: "Deep thinking (high)",
        medium: "Moderate thinking (medium)",
        low: "Quick check (low)"
      };

      listEl.innerHTML = filtered.map((it) => {
        const eff = String(it.thinking_effort || "unknown").toLowerCase();
        const effCls = eff === "high" ? "pill warn" : (eff === "medium" ? "pill stack" : "pill");
        const effText = effortLabels[eff] || ("Thinking effort: " + eff);
        const ts = String(it.timestamp || "").slice(0, 19).replace("T", " ");
        const scopeLabel = it.project ? ("This Project (" + it.project + ")") : "All Projects";
        const whatHtml = it.prompt_what
          ? '<div style="margin-top:6px;font-size:0.82rem;" title="What? — distilled question"><strong>What we asked:</strong> ' + escHtml(it.prompt_what) + '</div>'
          : '';
        const facts = Array.isArray(it.important_facts) && it.important_facts.length
          ? '<div style="margin-top:4px;font-size:0.81rem;" title="Important facts recorded during this session"><strong>Key Facts:</strong> ' + escHtml(it.important_facts.join("; ")) + '</div>'
          : '';
        const wBits = wKeys
          .filter(([k]) => it[k])
          .map(([k, label]) => '<div><strong>' + label + ':</strong> ' + escHtml(it[k]) + '</div>')
          .join("");
        const wGrid = wBits
          ? '<div style="margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--card-alt);border:1px solid var(--border);display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:6px;font-size:0.78rem;" title="5W1H decision breakdown">' + wBits + '</div>'
          : '';
        const tagsHtml = (it.tags || []).map((t) => '<span class="pill stack">' + escHtml(t) + '</span>').join(" ");
        const simHtml = (it.linked_sim_ids || []).map((s) => '<span class="pill live" title="Linked Saved Lesson in sim_ledger.json">Lesson: ' + escHtml(s) + '</span>').join(" ");
        const gistHtml = it.promoted_gist_id ? '<span class="pill warn" title="Promoted Short Takeaway (Gist)">Takeaway: ' + escHtml(it.promoted_gist_id) + '</span>' : '';
        return (
          '<div class="lesson-card">' +
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">' +
              '<div><strong>' + escHtml(it.turn_id) + '</strong> · <span class="hint">' + escHtml(scopeLabel) + ' · ' + escHtml(it.model || "unknown model") + '</span></div>' +
              '<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;"><span class="' + effCls + '" title="Thinking effort level for this turn">' + escHtml(effText) + '</span><span class="hint">' + escHtml(ts) + '</span></div>' +
            '</div>' +
            '<div style="margin-top:6px;padding:6px 10px;border-left:3px solid var(--blue);background:var(--card-alt);border-radius:6px;font-size:0.82rem;">' + escHtml(it.prompt || "") + '</div>' +
            whatHtml +
            '<div style="margin-top:6px;font-size:0.83rem;" title="Insight — core lesson from this turn"><strong>Key Takeaway:</strong> ' + escHtml(it.insight || "") + '</div>' +
            facts +
            '<div class="gist-open-q" title="Pareto 80/20 — single highest-leverage takeaway"><strong>80/20 Rule (Highest-Leverage Point):</strong> ' + escHtml(it.pareto_80_20 || "") + '</div>' +
            wGrid +
            ((tagsHtml || simHtml || gistHtml) ? '<div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;">' + tagsHtml + simHtml + gistHtml + '</div>' : '') +
          '</div>'
        );
      }).join("");
    }

    async function refreshConvoJournal() {
      if (IS_OFFLINE_STATIC) {
        renderConvoJournal();
        return;
      }
      try {
        const resp = await fetch("/api/conversations?scope=" + encodeURIComponent(convoScope), {
          headers: { "X-CRSI-Token": window.__CRSI_TOKEN__ },
          credentials: "same-origin"
        });
        if (!resp.ok) return;
        convoData = await resp.json();
        renderConvoJournal();
      } catch (_err) {
        // Non-fatal
      }
    }

    function wireConvoJournalEvents() {
      const bProj = document.getElementById("convo-scope-project");
      const bGlob = document.getElementById("convo-scope-global");
      if (bProj) bProj.addEventListener("click", () => {
        convoScope = "project";
        bProj.classList.add("active");
        if (bGlob) bGlob.classList.remove("active");
        refreshConvoJournal();
      });
      if (bGlob) bGlob.addEventListener("click", () => {
        convoScope = "global";
        bGlob.classList.add("active");
        if (bProj) bProj.classList.remove("active");
        refreshConvoJournal();
      });
      const inp = document.getElementById("convo-filter-search");
      const eff = document.getElementById("convo-filter-effort");
      if (inp) inp.addEventListener("input", () => { convoSearchFilter = inp.value || ""; renderConvoJournal(); });
      if (eff) eff.addEventListener("change", () => { convoEffortFilter = eff.value || "ALL"; renderConvoJournal(); });
      const bMd = document.getElementById("btn-export-convo-md");
      const bCsv = document.getElementById("btn-export-convo-csv");
      if (bMd) bMd.addEventListener("click", () => handleExecDownload("/api/export/conversations.md?scope=" + encodeURIComponent(convoScope), "CONVERSATION_LOG.md"));
      if (bCsv) bCsv.addEventListener("click", () => handleExecDownload("/api/export/conversations.csv?scope=" + encodeURIComponent(convoScope), "crsi_conversations.csv"));
      if (typeof renderState === "function") {
        const prevRender = renderState;
        renderState = function (st) {
          prevRender(st);
          if (activeTab === "convo") refreshConvoJournal();
        };
      }
    }

    wireConvoJournalEvents();
