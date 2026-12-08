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
      if (elScopeSub) elScopeSub.textContent = "Project: " + (convoData.total_project || 0) + " · Global: " + (convoData.total_global || 0);
      const hi = items.filter((x) => x.thinking_effort === "high").length;
      const med = items.filter((x) => x.thinking_effort === "medium").length;
      const lo = items.filter((x) => x.thinking_effort === "low").length;
      if (elEffort) elEffort.textContent = hi + " / " + med + " / " + lo;
      const with5w = items.filter((x) => x.why || x.how || x.why_this || x.why_now || x.where || x.who).length;
      if (el5w1h) el5w1h.textContent = items.length ? Math.round((with5w / items.length) * 100) + "%" : "0%";
      const linked = items.filter((x) => (x.linked_sim_ids && x.linked_sim_ids.length) || x.promoted_gist_id).length;
      if (elLinked) elLinked.textContent = String(linked);
      if (countEl) countEl.textContent = filtered.length + " / " + items.length + " turn(s)";

      if (!filtered.length) {
        listEl.innerHTML = '<div class="hint">No conversation turns logged yet for this view. Run <code>crsi-sim convo add ...</code> to record new turns moving forward.</div>';
        return;
      }

      const wKeys = [
        ["why", "Why"], ["how", "How"], ["why_this", "Why This"],
        ["why_now", "Why Now"], ["where", "Where"], ["who", "Who"]
      ];

      listEl.innerHTML = filtered.map((it) => {
        const eff = String(it.thinking_effort || "unknown");
        const effCls = eff === "high" ? "pill warn" : (eff === "medium" ? "pill stack" : "pill");
        const ts = String(it.timestamp || "").slice(0, 19).replace("T", " ");
        const whatHtml = it.prompt_what
          ? '<div style="margin-top:6px;font-size:0.82rem;"><strong>What?:</strong> ' + escHtml(it.prompt_what) + '</div>'
          : '';
        const facts = Array.isArray(it.important_facts) && it.important_facts.length
          ? '<div style="margin-top:4px;font-size:0.81rem;"><strong>Important:</strong> ' + escHtml(it.important_facts.join("; ")) + '</div>'
          : '';
        const wBits = wKeys
          .filter(([k]) => it[k])
          .map(([k, label]) => '<div><strong>' + label + ':</strong> ' + escHtml(it[k]) + '</div>')
          .join("");
        const wGrid = wBits
          ? '<div style="margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--card-alt);border:1px solid var(--border);display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:6px;font-size:0.78rem;">' + wBits + '</div>'
          : '';
        const tagsHtml = (it.tags || []).map((t) => '<span class="pill stack">' + escHtml(t) + '</span>').join(" ");
        const simHtml = (it.linked_sim_ids || []).map((s) => '<span class="pill live">' + escHtml(s) + '</span>').join(" ");
        const gistHtml = it.promoted_gist_id ? '<span class="pill warn">Gist: ' + escHtml(it.promoted_gist_id) + '</span>' : '';
        return (
          '<div class="lesson-card">' +
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">' +
              '<div><strong>' + escHtml(it.turn_id) + '</strong> · <span class="hint">' + escHtml(it.project || "global") + ' · ' + escHtml(it.model || "unknown") + '</span></div>' +
              '<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;"><span class="' + effCls + '">effort: ' + escHtml(eff) + '</span><span class="hint">' + escHtml(ts) + '</span></div>' +
            '</div>' +
            '<div style="margin-top:6px;padding:6px 10px;border-left:3px solid var(--blue);background:var(--card-alt);border-radius:6px;font-size:0.82rem;">' + escHtml(it.prompt || "") + '</div>' +
            whatHtml +
            '<div style="margin-top:6px;font-size:0.83rem;"><strong>Insight:</strong> ' + escHtml(it.insight || "") + '</div>' +
            facts +
            '<div class="gist-open-q"><strong>Pareto 80/20:</strong> ' + escHtml(it.pareto_80_20 || "") + '</div>' +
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
