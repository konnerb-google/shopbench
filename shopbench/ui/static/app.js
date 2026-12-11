/* ==========================================================================
   ShopBench Studio — Simplified Two-Pane + Live 3D Controller (app.js)
   ========================================================================== */

(function () {
  "use strict";

  const Viz = window.ShopBenchViz;

  const TOOL_LABELS = {
    cordless_drill: "Cordless Drill",
    impact_driver: "Impact Driver",
    hand_saw: "Hand Saw",
    circular_saw: "Circular Saw",
    miter_saw: "Miter Saw",
    table_saw: "Table Saw",
    jigsaw: "Jigsaw",
    orbital_sander: "Orbital Sander",
    pocket_hole_jig: "Pocket-Hole Jig",
    clamps: "Clamps",
    stud_finder: "Stud Finder",
    level: "Spirit Level"
  };

  const state = {
    userId: localStorage.getItem("sb_user_id") || "maker_studio",
    sessionId: localStorage.getItem("sb_session_id") || `sess_${Date.now().toString(36)}`,
    theme: localStorage.getItem("sb_theme") || "light",
    rightMode: "3d",
    blueprint: null,
    cutPlan: null,
    structuralAudit: null,
    model3d: {
      archetype: "shelves",
      title: '36" Wall Bookshelves',
      width_in: 36,
      depth_in: 9.25,
      height_in: 24,
      thickness_in: 1.5,
      tiers: 2,
      species: "douglas_fir",
      floating: false,
      load_lbs: 65
    },
    ownedTools: ["cordless_drill", "hand_saw", "stud_finder"],
    pendingHitl: null
  };

  let viewer3d = null;
  let toastTimer = null;
  let liveCalcTimer = null;

  function $(id) {
    return document.getElementById(id);
  }

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.hidden = false;
    $("sr-announcer").textContent = msg;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3000);
  }

  function applyTheme(theme) {
    state.theme = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", state.theme);
    localStorage.setItem("sb_theme", state.theme);
    const slot = $("theme-icon-slot");
    slot.setAttribute("data-icon", state.theme === "dark" ? "sun" : "moon");
    Viz.hydrateIcons($("theme-toggle-btn"));
  }

  function switchRightMode(mode) {
    state.rightMode = mode;
    document.querySelectorAll(".mode-tab").forEach((tab) => {
      const act = tab.getAttribute("data-mode") === mode;
      tab.classList.toggle("is-active", act);
      tab.setAttribute("aria-selected", String(act));
    });
    $("panel-mode-3d").hidden = mode !== "3d";
    $("panel-mode-cuts").hidden = mode !== "cuts";
    $("panel-mode-parts").hidden = mode !== "parts";

    if (mode === "3d" && viewer3d) {
      viewer3d.resize();
    } else if (mode === "cuts") {
      renderCutsSheet();
    } else if (mode === "parts") {
      renderPartsSheet();
    }
  }

  /* ------------------------------------------------------------------------
     Sync 3D Model, Parametric Sliders, and Safety Badge
     ------------------------------------------------------------------------ */
  function syncControlsFromModel(m) {
    if (!m) return;
    state.model3d = { ...state.model3d, ...m };
    if (viewer3d) viewer3d.setModel(state.model3d);

    $("stage-build-title").textContent = state.model3d.title || "Custom Build";
    $("ctrl-width").value = String(Math.round(state.model3d.width_in));
    $("out-width").textContent = `${Math.round(state.model3d.width_in)}"`;

    $("ctrl-depth").value = String(state.model3d.depth_in);
    $("out-depth").textContent = `${Number(state.model3d.depth_in.toFixed(2))}"`;

    $("ctrl-tiers").value = String(state.model3d.tiers);
    $("out-tiers").textContent = String(state.model3d.tiers);

    if ($("ctrl-species").querySelector(`option[value="${state.model3d.species}"]`)) {
      $("ctrl-species").value = state.model3d.species;
    }
  }

  function updateHeaderBadges() {
    const bp = state.blueprint;
    const audit = state.structuralAudit;
    const safetyPill = $("safety-pill");

    if (audit && audit.status === "success") {
      const sf = Number(audit.safety_factor || 0).toFixed(1);
      if (audit.passes_safety_audit) {
        safetyPill.className = "safety-tag";
        safetyPill.textContent = `✓ ${sf}× Safe Load`;
      } else {
        safetyPill.className = "safety-tag is-warn";
        safetyPill.textContent = `⚠ ${sf}× Load (Add Support)`;
      }
    }

    if (bp && bp.subtotal_usd != null) {
      $("reserve-btn-label").textContent = `Reserve Parts ($${Number(bp.subtotal_usd).toFixed(0)})`;
    }
  }

  /* ------------------------------------------------------------------------
     Live Slider Updates -> Instant 3D Morph + Debounced Physics/Cut Recalc
     ------------------------------------------------------------------------ */
  function handleParamSliderInput() {
    const w = parseFloat($("ctrl-width").value);
    const d = parseFloat($("ctrl-depth").value);
    const tiers = parseInt($("ctrl-tiers").value, 10);
    const species = $("ctrl-species").value;

    const speciesLabel = $("ctrl-species").selectedOptions[0]?.text || "Timber";
    const archMap = {
      shelves: state.model3d.floating ? "Floating Shelves" : "Wall Bookshelves",
      planter: "Raised Planter",
      bench: "Shoe Bench",
      table: "Desk / Table",
      rack: "Storage Rack"
    };
    const newTitle = `${Math.round(w)}" ${speciesLabel} ${archMap[state.model3d.archetype] || "Build"}`;

    state.model3d = {
      ...state.model3d,
      title: newTitle,
      width_in: w,
      depth_in: d,
      tiers,
      species
    };

    $("out-width").textContent = `${Math.round(w)}"`;
    $("out-depth").textContent = `${Number(d.toFixed(2))}"`;
    $("out-tiers").textContent = String(tiers);
    $("stage-build-title").textContent = newTitle;

    if (viewer3d) viewer3d.setModel(state.model3d);

    if (liveCalcTimer) clearTimeout(liveCalcTimer);
    liveCalcTimer = setTimeout(recomputePhysicsFor3dModel, 160);
  }

  async function recomputePhysicsFor3dModel() {
    const m = state.model3d;
    const span = m.archetype === "planter" ? Math.min(24, m.depth_in) : Math.max(12, m.width_in - 4);
    try {
      const [sagResp, cutResp] = await Promise.all([
        fetch("/api/tools/structural-audit", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            span_inches: span,
            depth_inches: m.depth_in,
            thickness_inches: m.thickness_in,
            wood_species: m.species,
            expected_load_lbs: m.load_lbs || 75,
            wall_substrate: m.archetype === "shelves" ? "drywall_with_studs" : "freestanding",
            is_cantilever_floating: Boolean(m.floating),
            stud_count_engaged: m.width_in > 40 ? 3 : 2
          })
        }),
        fetch("/api/tools/cut-list", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            project_name: m.title,
            pieces: [
              {
                part_name: "Primary Planks",
                nominal_stock: m.thickness_in >= 1.2 ? "2x10" : "1x6",
                length_in: Math.min(95, m.width_in),
                quantity: Math.max(1, m.tiers)
              }
            ],
            stock_length_in: 96.0,
            saw_kerf_in: 0.125
          })
        })
      ]);

      if (sagResp.ok) state.structuralAudit = await sagResp.json();
      if (cutResp.ok) {
        const cp = await cutResp.json();
        if (cp.status === "success") state.cutPlan = cp;
      }
      updateHeaderBadges();
    } catch (_err) {
      // Ignore transient slider network abort
    }
  }

  /* ------------------------------------------------------------------------
     Secondary Clean Detail Sheets (Cut List & Parts)
     ------------------------------------------------------------------------ */
  function renderCutsSheet() {
    const box = $("cuts-sheet-content");
    const bp = state.blueprint;
    const steps = bp?.step_by_step_plan || bp?.build_steps || [];

    box.innerHTML = `
      ${
        state.cutPlan
          ? `<div class="sheet-section">
               <h3>Stock Board Cut Layout (1/8&quot; Saw Kerf Included)</h3>
               <div class="diagram-box">
                 ${Viz.renderCutListSvg(state.cutPlan, false)}
               </div>
             </div>`
          : ""
      }
      <div class="sheet-section">
        <h3>Weekend Assembly Steps</h3>
        <div class="step-checklist">
          ${steps
            .map(
              (s, idx) => `
            <label class="step-row">
              <input type="checkbox" />
              <span><strong>${idx + 1}.</strong> ${Viz.escapeHtml(s)}</span>
            </label>`
            )
            .join("")}
        </div>
      </div>`;
  }

  function renderPartsSheet() {
    const box = $("parts-sheet-content");
    const bp = state.blueprint;
    const items = bp?.bill_of_materials || [];
    const sub = Number(bp?.subtotal_usd || 0);
    const tot = Number(bp?.estimated_total_usd || sub * 1.0825);

    box.innerHTML = `
      <div class="sheet-section">
        <table class="clean-table">
          <thead>
            <tr>
              <th>Item</th>
              <th class="num">Qty</th>
              <th class="num">Price</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map(
                (it) => `
              <tr>
                <td>
                  <strong>${Viz.escapeHtml(it.item_name)}</strong>
                  <div style="font-size:12px; color:var(--text-muted);">${Viz.escapeHtml(it.purpose)}</div>
                </td>
                <td class="num">${it.quantity}</td>
                <td class="num">$${Number(it.line_total_usd).toFixed(2)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
      <div style="display:flex; justify-content:space-between; align-items:center; padding-top:8px;">
        <div>
          <span style="color:var(--text-muted); font-size:13px;">Est. Total w/ Tax:</span>
          <strong class="mono-num" style="font-size:17px; margin-left:6px;">$${tot.toFixed(2)}</strong>
        </div>
        <button type="button" class="primary-pill-btn" id="sheet-reserve-btn">
          Reserve 48-Hr Will-Call Hold
        </button>
      </div>`;

    $("sheet-reserve-btn")?.addEventListener("click", openReserveHoldFlow);
  }

  /* ------------------------------------------------------------------------
     Load Preset Build
     ------------------------------------------------------------------------ */
  async function loadPresetShowcase(presetId) {
    document.querySelectorAll(".preset-pill").forEach((b) => {
      b.classList.toggle("is-active", b.getAttribute("data-preset") === presetId);
    });

    const resp = await fetch(`/api/blueprints/presets/${encodeURIComponent(presetId)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    state.blueprint = data.blueprint;
    state.cutPlan = data.cut_plan;
    state.structuralAudit = data.structural_audit;
    if (data.model_3d) syncControlsFromModel(data.model_3d);
    updateHeaderBadges();
    if (state.rightMode === "cuts") renderCutsSheet();
    if (state.rightMode === "parts") renderPartsSheet();
  }

  /* ------------------------------------------------------------------------
     Chat Stream -> Moves & Updates 3D Model Live
     ------------------------------------------------------------------------ */
  function appendMessage(role, htmlContent) {
    const welcome = $("welcome-card");
    if (welcome) welcome.hidden = true;

    const stream = $("chat-feed");
    const wrap = document.createElement("div");
    wrap.className = `msg-item ${role === "user" ? "is-user" : "is-agent"}`;
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = htmlContent;
    wrap.appendChild(bubble);
    stream.appendChild(wrap);
    stream.scrollTop = stream.scrollHeight;
    return bubble;
  }

  async function sendChatMessage(rawText) {
    const message = String(rawText || "").trim();
    if (!message) return;

    $("chat-input").value = "";
    $("send-btn").disabled = true;

    appendMessage("user", `<p>${Viz.escapeHtml(message)}</p>`);
    const agentBubble = appendMessage(
      "agent",
      `<p style="color:var(--text-muted);">Updating 3D model &amp; checking load…</p>`
    );

    const chunks = [];
    try {
      const resp = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          user_id: state.userId,
          session_id: state.sessionId,
          message,
          current_model: state.model3d
        })
      });

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const frames = buf.split("\n\n");
        buf = frames.pop() || "";

        for (const frame of frames) {
          let ev = "message";
          let dataStr = "";
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) ev = line.slice(6).trim();
            else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
          }
          if (!dataStr) continue;
          const payload = JSON.parse(dataStr);

          if (ev === "model_3d" && payload.model_3d) {
            syncControlsFromModel(payload.model_3d);
            switchRightMode("3d");
          } else if (ev === "tool_telemetry") {
            if (payload.cut_plan) state.cutPlan = payload.cut_plan;
            if (payload.structural_audit) {
              state.structuralAudit = payload.structural_audit;
              updateHeaderBadges();
            }
          } else if (ev === "blueprint" && payload.blueprint) {
            state.blueprint = payload.blueprint;
            updateHeaderBadges();
          } else if (ev === "message" && payload.text) {
            chunks.push(payload.text);
            agentBubble.innerHTML = Viz.renderMarkdownSafe(chunks.join("\n\n"));
          } else if (ev === "hitl_confirmation") {
            const quote = payload.args?.toolConfirmation?.payload || payload.args?.payload;
            showHitlModal({ callId: payload.call_id, quote });
          } else if (ev === "done" && payload.profile?.owned_tools) {
            state.ownedTools = payload.profile.owned_tools;
            updateToolsBadge();
          }
          $("chat-feed").scrollTop = $("chat-feed").scrollHeight;
        }
      }
    } catch (err) {
      agentBubble.innerHTML = `<p>Could not reach ShopBench server (${Viz.escapeHtml(err.message)}).</p>`;
    } finally {
      $("send-btn").disabled = false;
    }
  }

  /* ------------------------------------------------------------------------
     Lightweight My Tools Modal & HITL Hold Modal
     ------------------------------------------------------------------------ */
  function updateToolsBadge() {
    $("tools-pill-label").textContent = `My Tools (${state.ownedTools.length})`;
  }

  function openToolsModal() {
    const grid = $("tools-chip-grid");
    const set = new Set(state.ownedTools);
    grid.innerHTML = Object.entries(TOOL_LABELS)
      .map(([key, label]) => {
        const on = set.has(key);
        return `
          <button type="button" class="tool-pill-toggle" data-tool="${key}" aria-pressed="${on}">
            <span>${Viz.escapeHtml(label)}</span>
            <span>${on ? "✓" : ""}</span>
          </button>`;
      })
      .join("");

    grid.querySelectorAll("[data-tool]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-tool");
        const idx = state.ownedTools.indexOf(key);
        if (idx >= 0) state.ownedTools.splice(idx, 1);
        else state.ownedTools.push(key);
        openToolsModal();
      });
    });
    $("tools-modal").hidden = false;
  }

  async function saveToolsModal() {
    $("tools-modal").hidden = true;
    updateToolsBadge();
    await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: state.userId,
        owned_tools: state.ownedTools,
        skill_level: "beginner",
        workspace_type: "apartment_balcony",
        preferred_units: "imperial",
        safety_notes: []
      })
    });
    showToast("Saved workshop tools");
  }

  async function openReserveHoldFlow() {
    const bp = state.blueprint;
    if (!bp || !Array.isArray(bp.bill_of_materials)) return;

    const isOutdoor = state.model3d.archetype === "planter";
    const resp = await fetch("/api/cart/quote", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_title: state.model3d.title || bp.project_title,
        items: bp.bill_of_materials.map((i) => ({ sku: i.sku, quantity: i.quantity })),
        store_cut_instructions: (bp.cut_list || []).map(
          (c) => `${c.quantity}x ${c.part_name} (${c.actual_dimensions_in})`
        ),
        project_environment: isOutdoor ? "outdoor" : "indoor",
        preferred_pickup_window: "Saturday 9:00 AM - 12:00 PM"
      })
    });
    const data = await resp.json();
    if (data.status === "error" || data.status === "policy_blocked") {
      showToast(data.message);
      return;
    }
    showHitlModal({
      callId: data.call_id,
      quote: data.quote,
      directCart: {
        project_title: data.quote.project_title,
        items: data.quote.raw_items,
        store_cut_instructions: data.quote.store_cut_instructions,
        project_environment: data.quote.project_environment,
        preferred_pickup_window: data.quote.preferred_pickup_window
      }
    });
  }

  function showHitlModal(ctx) {
    state.pendingHitl = ctx;
    const q = ctx.quote || {};
    $("hitl-body").innerHTML = `
      <table class="clean-table">
        <thead>
          <tr><th>Item</th><th class="num">Qty</th><th class="num">Total</th></tr>
        </thead>
        <tbody>
          ${(q.line_items || [])
            .map(
              (l) => `
            <tr>
              <td>${Viz.escapeHtml(l.name)}</td>
              <td class="num">${l.quantity}</td>
              <td class="num">$${Number(l.line_total_usd).toFixed(2)}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
      <div style="display:flex; justify-content:space-between; margin-top:12px; font-weight:700;">
        <span>Estimated Total (incl. tax)</span>
        <span class="mono-num">$${Number(q.estimated_total_usd || 0).toFixed(2)}</span>
      </div>`;
    $("hitl-modal").hidden = false;
  }

  async function decideHitl(confirmed) {
    const pending = state.pendingHitl;
    $("hitl-modal").hidden = true;
    state.pendingHitl = null;
    if (!pending) return;

    const resp = await fetch("/api/cart/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: state.userId,
        session_id: state.sessionId,
        confirmation_call_id: pending.callId || null,
        confirmed,
        direct_cart: pending.directCart || null
      })
    });
    const data = await resp.json();
    if (confirmed && data.status === "confirmed") {
      showToast(`Reserved! Hold ID: ${data.reservation_id || "Confirmed"}`);
    } else {
      showToast("Reservation cancelled ($0 charged)");
    }
  }

  /* ------------------------------------------------------------------------
     Init
     ------------------------------------------------------------------------ */
  async function init() {
    Viz.hydrateIcons(document);
    applyTheme(state.theme);

    const canvas = $("build-3d-canvas");
    viewer3d = new window.ShopBenchViewer3D(canvas);
    viewer3d.onSpinChange = (on) => {
      $("toggle-spin-btn").classList.toggle("is-on", on);
      $("toggle-spin-btn").setAttribute("aria-pressed", String(on));
    };

    // Preset pills
    document.querySelectorAll(".preset-pill").forEach((btn) => {
      btn.addEventListener("click", () => loadPresetShowcase(btn.getAttribute("data-preset")));
    });

    // Right panel mode switch
    document.querySelectorAll(".mode-tab").forEach((tab) => {
      tab.addEventListener("click", () => switchRightMode(tab.getAttribute("data-mode")));
    });

    // 3D HUD controls
    $("toggle-spin-btn").addEventListener("click", () => {
      const next = !viewer3d.autoSpin;
      viewer3d.setAutoSpin(next);
      $("toggle-spin-btn").classList.toggle("is-on", next);
      $("toggle-spin-btn").setAttribute("aria-pressed", String(next));
    });

    $("explode-slider").addEventListener("input", (e) => {
      viewer3d.setExplode(parseFloat(e.target.value));
    });

    $("toggle-dims-btn").addEventListener("click", () => {
      const next = !viewer3d.showDimensions;
      viewer3d.setShowDimensions(next);
      $("toggle-dims-btn").classList.toggle("is-on", next);
      $("toggle-dims-btn").setAttribute("aria-pressed", String(next));
    });

    $("reset-cam-btn").addEventListener("click", () => {
      $("explode-slider").value = "0";
      viewer3d.setExplode(0);
      viewer3d.resetCamera();
    });

    // Live parametric sliders & wood selector
    ["ctrl-width", "ctrl-depth", "ctrl-tiers", "ctrl-species"].forEach((id) => {
      $(id).addEventListener("input", handleParamSliderInput);
      $(id).addEventListener("change", handleParamSliderInput);
    });

    // Chat & prompt chips
    $("chat-form").addEventListener("submit", (e) => {
      e.preventDefault();
      sendChatMessage($("chat-input").value);
    });

    document.querySelectorAll(".prompt-chip").forEach((chip) => {
      chip.addEventListener("click", () => sendChatMessage(chip.getAttribute("data-prompt")));
    });

    // Header actions & Modals
    $("theme-toggle-btn").addEventListener("click", () => {
      applyTheme(state.theme === "dark" ? "light" : "dark");
    });

    $("tools-modal-btn").addEventListener("click", openToolsModal);
    $("close-tools-modal").addEventListener("click", () => {
      $("tools-modal").hidden = true;
    });
    $("save-tools-btn").addEventListener("click", saveToolsModal);

    $("reserve-parts-btn").addEventListener("click", openReserveHoldFlow);
    $("close-hitl-modal").addEventListener("click", () => decideHitl(false));
    $("hitl-cancel-btn").addEventListener("click", () => decideHitl(false));
    $("hitl-confirm-btn").addEventListener("click", () => decideHitl(true));

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        $("tools-modal").hidden = true;
        if (!$("hitl-modal").hidden) decideHitl(false);
      }
    });

    // Hydrate saved profile & initial 3D preset
    try {
      const profResp = await fetch(`/api/profile?user_id=${encodeURIComponent(state.userId)}`);
      if (profResp.ok) {
        const pData = await profResp.json();
        if (pData.profile?.found_existing_profile && pData.profile.owned_tools?.length) {
          state.ownedTools = pData.profile.owned_tools;
        }
      }
    } catch (_e) {
      // ignore
    }
    updateToolsBadge();
    await loadPresetShowcase("floating_bookshelves");
  }

  document.addEventListener("DOMContentLoaded", init);
})();
