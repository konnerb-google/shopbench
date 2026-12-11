/* ==========================================================================
   ShopBench Studio — Precision Engineering SVG Visualizers & Icon System
   - Zero external font/CDN dependencies (never flashes raw ligatures offline)
   - True-to-scale FFD Stock Board Nesting & Blade Kerf Diagram
   - Euler-Bernoulli Elastic Deflection Curve & Safety Factor Gauge
   ========================================================================== */

(function () {
  "use strict";

  const ICONS = {
    carpenter:
      '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 12-8.5 8.5c-.83.83-2.17.83-3 0 0 0 0 0 0 0a2.12 2.12 0 0 1 0-3L12 9"/><path d="M17.64 15 22 10.64"/><path d="m20.91 11.7-1.25-1.25c-.6-.6-.93-1.4-.93-2.25v-.86L16.01 4.6a5.56 5.56 0 0 0-3.94-1.64H9l.92.82A6.18 6.18 0 0 1 12 8.4v1.56l2 2h2.47l2.26 1.91"/></svg>',
    studio:
      '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="M12 3v18"/><path d="M15.5 8.5h3"/><path d="M15.5 12.5h3"/><path d="M6.5 9.5h2.5"/><path d="M6.5 14h2.5"/></svg>',
    ruler:
      '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21.3 15.3a2.4 2.4 0 0 1 0 3.4l-2.6 2.6a2.4 2.4 0 0 1-3.4 0L2.7 8.7a2.41 2.41 0 0 1 0-3.4l2.6-2.6a2.41 2.41 0 0 1 3.4 0Z"/><path d="m14.5 12.5 2-2"/><path d="m11.5 9.5 2-2"/><path d="m8.5 6.5 2-2"/><path d="m17.5 15.5 2-2"/></svg>',
    catalog:
      '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/></svg>',
    tools:
      '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>',
    moon:
      '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>',
    sun:
      '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></svg>',
    straighten:
      '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="7" width="20" height="10" rx="2"/><path d="M6 7v4"/><path d="M10 7v3"/><path d="M14 7v4"/><path d="M18 7v3"/></svg>',
    cart:
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="21" r="1"/><circle cx="19" cy="21" r="1"/><path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12"/></svg>',
    plus:
      '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14"/><path d="M5 12h14"/></svg>',
    send:
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></svg>',
    shield_check:
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/><path d="m9 12 2 2 4-4"/></svg>',
    print:
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><path d="M6 9V3h12v6"/><rect x="6" y="14" width="12" height="8" rx="1"/></svg>',
    architecture:
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 20h18"/><path d="M5 20V9l7-5 7 5v11"/><path d="M9 14h6"/></svg>',
    search:
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>',
    close:
      '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
    arrow_right:
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>',
    check:
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
    warn:
      '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>',
    trash:
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/></svg>'
  };

  function escapeHtml(raw) {
    return String(raw ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function iconSvg(name) {
    return ICONS[name] || ICONS.tools;
  }

  function hydrateIcons(root) {
    const scope = root || document;
    scope.querySelectorAll("[data-icon]").forEach((el) => {
      const key = el.getAttribute("data-icon");
      el.innerHTML = iconSvg(key);
    });
  }

  function formatLength(inches, useMetricDual) {
    const num = Number(inches);
    if (!Number.isFinite(num)) return String(inches);
    const inStr = `${Number(num.toFixed(2))}"`;
    if (!useMetricDual) return inStr;
    const mm = Math.round(num * 25.4);
    return `${inStr} (${mm} mm)`;
  }

  function renderMarkdownSafe(mdText) {
    const lines = String(mdText || "").split("\n");
    const htmlParts = [];
    let inList = false;

    const formatInline = (txt) =>
      escapeHtml(txt)
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) {
        if (inList) {
          htmlParts.push("</ul>");
          inList = false;
        }
        continue;
      }
      if (line.startsWith("- ") || line.startsWith("* ")) {
        if (!inList) {
          htmlParts.push("<ul>");
          inList = true;
        }
        htmlParts.push(`<li>${formatInline(line.slice(2))}</li>`);
      } else {
        if (inList) {
          htmlParts.push("</ul>");
          inList = false;
        }
        htmlParts.push(`<p>${formatInline(line)}</p>`);
      }
    }
    if (inList) htmlParts.push("</ul>");
    return htmlParts.join("");
  }

  /**
   * Parse assigned_cuts strings like `Bookshelf Plank (36.0")` into structured cut segments.
   */
  function parseCutSegment(rawCut) {
    const str = String(rawCut || "");
    const match = str.match(/^(.+?)\s*\(([\d.]+)(?:"| in)?/);
    if (match) {
      return {
        label: match[1].trim(),
        lengthIn: parseFloat(match[2])
      };
    }
    const numMatch = str.match(/([\d.]+)/);
    return {
      label: str,
      lengthIn: numMatch ? parseFloat(numMatch[1]) : 18
    };
  }

  /**
   * Render an interactive, scale-accurate SVG Stock Board Nesting & Blade Kerf Diagram.
   */
  function renderCutListSvg(cutPlan, useMetricDual) {
    if (!cutPlan || !Array.isArray(cutPlan.board_allocations) || !cutPlan.board_allocations.length) {
      return '<p class="card-desc">No stock board allocations to visualize.</p>';
    }

    const kerfIn = Number(cutPlan.saw_kerf_in || 0.125);
    const width = 680;
    const padLeft = 18;
    const padRight = 18;
    const drawW = width - padLeft - padRight;
    const rowH = 76;
    const headerH = 26;
    const totalH = headerH + cutPlan.board_allocations.length * rowH + 14;

    let rowsSvg = "";

    cutPlan.board_allocations.forEach((board, idx) => {
      const yTop = headerH + idx * rowH;
      const stockLen = Number(board.stock_length_in || 96);
      const scale = drawW / stockLen;
      const barY = yTop + 22;
      const barH = 32;

      let cursorIn = 0;
      let segmentsSvg = "";

      (board.assigned_cuts || []).forEach((cutStr) => {
        const seg = parseCutSegment(cutStr);
        const segX = padLeft + cursorIn * scale;
        const segW = Math.max(4, seg.lengthIn * scale);
        const shortLabel =
          seg.label.length > 20 ? seg.label.slice(0, 19) + "…" : seg.label;
        const dimLabel = formatLength(seg.lengthIn, useMetricDual);

        segmentsSvg += `
          <g>
            <rect x="${segX.toFixed(1)}" y="${barY}" width="${segW.toFixed(1)}" height="${barH}"
              rx="4" fill="var(--wood-cut-fill)" stroke="var(--wood-cut-stroke)" stroke-width="1.5">
              <title>${escapeHtml(seg.label)} — ${escapeHtml(dimLabel)}</title>
            </rect>
            ${
              segW > 58
                ? `<text x="${(segX + segW / 2).toFixed(1)}" y="${barY + 14}" text-anchor="middle"
                     font-size="10.5" font-weight="600" fill="var(--md-on-surface)">${escapeHtml(shortLabel)}</text>
                   <text x="${(segX + segW / 2).toFixed(1)}" y="${barY + 26}" text-anchor="middle"
                     font-size="10" font-family="var(--font-mono)" fill="var(--md-primary)">${escapeHtml(dimLabel)}</text>`
                : `<text x="${(segX + segW / 2).toFixed(1)}" y="${barY + 20}" text-anchor="middle"
                     font-size="9.5" font-family="var(--font-mono)" fill="var(--md-primary)">${seg.lengthIn}"</text>`
            }
          </g>`;

        cursorIn += seg.lengthIn;

        if (cursorIn + kerfIn <= stockLen + 0.01) {
          const kerfX = padLeft + cursorIn * scale;
          const kerfW = Math.max(2.2, kerfIn * scale);
          segmentsSvg += `
            <rect x="${kerfX.toFixed(1)}" y="${barY}" width="${kerfW.toFixed(1)}" height="${barH}"
              fill="var(--kerf-color)">
              <title>Saw blade kerf loss: ${kerfIn}"</title>
            </rect>`;
          cursorIn += kerfIn;
        }
      });

      const offcutIn = Math.max(0, Number(board.offcut_remaining_in || stockLen - cursorIn));
      if (offcutIn > 0.05) {
        const offX = padLeft + Math.min(stockLen, cursorIn) * scale;
        const offW = Math.max(2, padLeft + drawW - offX);
        segmentsSvg += `
          <g>
            <rect x="${offX.toFixed(1)}" y="${barY}" width="${offW.toFixed(1)}" height="${barH}"
              rx="3" fill="url(#offcutHatch)" stroke="var(--md-outline-variant)" stroke-dasharray="3 2">
              <title>Usable offcut remainder: ${offcutIn.toFixed(2)}"</title>
            </rect>
            ${
              offW > 52
                ? `<text x="${(offX + offW / 2).toFixed(1)}" y="${barY + 20}" text-anchor="middle"
                     font-size="10" font-family="var(--font-mono)" fill="var(--md-on-surface-variant)">
                     Offcut ${offcutIn.toFixed(1)}"
                   </text>`
                : ""
            }
          </g>`;
      }

      // Tick marks at 0, 25%, 50%, 75%, 100%
      let ticksSvg = "";
      [0, 0.25, 0.5, 0.75, 1].forEach((frac) => {
        const tx = padLeft + drawW * frac;
        const val = (stockLen * frac).toFixed(0);
        ticksSvg += `
          <line x1="${tx.toFixed(1)}" y1="${barY + barH}" x2="${tx.toFixed(1)}" y2="${barY + barH + 4}"
            stroke="var(--md-outline)" stroke-width="1" />
          <text x="${tx.toFixed(1)}" y="${barY + barH + 14}" text-anchor="${
            frac === 0 ? "start" : frac === 1 ? "end" : "middle"
          }" font-size="9.5" font-family="var(--font-mono)" fill="var(--md-on-surface-variant)">${val}"</text>`;
      });

      rowsSvg += `
        <g>
          <text x="${padLeft}" y="${yTop + 15}" font-size="11.5" font-weight="700" fill="var(--md-on-surface)">
            Board #${board.board_index}: ${escapeHtml(board.nominal_stock)} (${stockLen}" stock · actual ${escapeHtml(
              board.actual_cross_section_in
            )})
          </text>
          <rect x="${padLeft}" y="${barY}" width="${drawW}" height="${barH}" rx="4"
            fill="var(--wood-offcut-fill)" stroke="var(--wood-stroke)" stroke-width="1" />
          ${segmentsSvg}
          ${ticksSvg}
        </g>`;
    });

    return `
      <svg viewBox="0 0 ${width} ${totalH}" role="img" aria-label="First-fit-decreasing stock board cut layout diagram">
        <defs>
          <pattern id="offcutHatch" width="8" height="8" patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">
            <line x1="0" y1="0" x2="0" y2="8" stroke="var(--md-outline-variant)" stroke-width="2" />
          </pattern>
        </defs>
        <g>
          <circle cx="${padLeft + 5}" cy="11" r="4" fill="var(--wood-cut-stroke)" />
          <text x="${padLeft + 14}" y="15" font-size="10.5" fill="var(--md-on-surface-variant)">Finished Cut</text>
          <rect x="${padLeft + 92}" y="7" width="4" height="9" fill="var(--kerf-color)" />
          <text x="${padLeft + 101}" y="15" font-size="10.5" fill="var(--md-on-surface-variant)">Blade Kerf (${kerfIn}")</text>
          <rect x="${padLeft + 205}" y="7" width="12" height="9" fill="url(#offcutHatch)" stroke="var(--md-outline)" />
          <text x="${padLeft + 222}" y="15" font-size="10.5" fill="var(--md-on-surface-variant)">Offcut Waste (${Number(
            cutPlan.waste_percentage || 0
          ).toFixed(1)}%)</text>
        </g>
        ${rowsSvg}
      </svg>`;
  }

  /**
   * Render an interactive Euler-Bernoulli Beam Deflection & Safety Factor SVG diagram.
   */
  function renderStructuralSvg(audit, spanIn, loadLbs) {
    if (!audit || audit.status !== "success") {
      return '<p class="card-desc">Adjust parameters inside valid DIY limits to view beam deflection curve.</p>';
    }

    const passes = Boolean(audit.passes_safety_audit);
    const sag = Number(audit.estimated_center_sag_in || 0);
    const maxSag = Number(audit.max_allowable_sag_in || 0.1);
    const sf = Number(audit.safety_factor || 0);
    const sagRatio = Math.min(2.2, maxSag > 0 ? sag / maxSag : 0);

    const w = 640;
    const h = 175;
    const x1 = 68;
    const x2 = 430;
    const midX = (x1 + x2) / 2;
    const baseY = 58;
    const limitY = baseY + 42;
    const curveDipPx = Math.max(4, Math.min(72, sagRatio * 42));
    const ctrlY = baseY + curveDipPx * 1.85;
    const strokeColor = passes ? "var(--md-safe)" : "var(--md-error)";

    // Safety factor arc gauge on the right (x=545, y=98)
    const gx = 542;
    const gy = 108;
    const gr = 52;
    const clampedSf = Math.min(6, Math.max(0, sf));
    const angle = Math.PI - (clampedSf / 6) * Math.PI;
    const needleX = gx + gr * 0.78 * Math.cos(angle);
    const needleY = gy - gr * 0.78 * Math.sin(angle);
    // 2.0x minimum threshold marker at 1/3 of 0..6 arc
    const minAngle = Math.PI - (2.0 / 6) * Math.PI;
    const markX1 = gx + (gr - 6) * Math.cos(minAngle);
    const markY1 = gy - (gr - 6) * Math.sin(minAngle);
    const markX2 = gx + (gr + 6) * Math.cos(minAngle);
    const markY2 = gy - (gr + 6) * Math.sin(minAngle);

    return `
      <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Euler-Bernoulli beam deflection and structural safety factor diagram">
        <!-- Uniform distributed load arrows -->
        <text x="${midX}" y="20" text-anchor="middle" font-size="11" font-weight="600" fill="var(--md-on-surface-variant)">
          Uniform Static Load: ${loadLbs ? `${loadLbs} lbs` : "Applied Load"} across ${spanIn ? `${spanIn}"` : "span"}
        </text>
        ${[0.15, 0.32, 0.5, 0.68, 0.85]
          .map((t) => {
            const ax = x1 + (x2 - x1) * t;
            return `<line x1="${ax}" y1="27" x2="${ax}" y2="48" stroke="var(--md-secondary)" stroke-width="1.6" />
                    <polygon points="${ax - 3.5},45 ${ax + 3.5},45 ${ax},52" fill="var(--md-secondary)" />`;
          })
          .join("")}

        <!-- Undeflected reference axis -->
        <line x1="${x1}" y1="${baseY}" x2="${x2}" y2="${baseY}" stroke="var(--md-outline-variant)" stroke-dasharray="4 3" />

        <!-- L/360 Max Allowable Deflection Threshold -->
        <line x1="${x1}" y1="${limitY}" x2="${x2}" y2="${limitY}" stroke="var(--md-warn)" stroke-dasharray="5 4" stroke-width="1.2" />
        <text x="${x2 + 6}" y="${limitY + 4}" font-size="10" font-family="var(--font-mono)" fill="var(--md-warn)">
          L/360 (${maxSag.toFixed(3)}")
        </text>

        <!-- Elastic deflected beam curve (exaggerated vertical scale for visual clarity) -->
        <path d="M ${x1} ${baseY} Q ${midX} ${ctrlY.toFixed(1)} ${x2} ${baseY}"
          fill="none" stroke="${strokeColor}" stroke-width="6" stroke-linecap="round" />

        <!-- Left & right stud/bracket supports -->
        <polygon points="${x1},${baseY + 3} ${x1 - 11},${baseY + 23} ${x1 + 11},${baseY + 23}" fill="var(--md-on-surface-variant)" />
        <polygon points="${x2},${baseY + 3} ${x2 - 11},${baseY + 23} ${x2 + 11},${baseY + 23}" fill="var(--md-on-surface-variant)" />

        <!-- Mid-span sag readout -->
        <line x1="${midX}" y1="${baseY}" x2="${midX}" y2="${(baseY + curveDipPx).toFixed(1)}" stroke="${strokeColor}" stroke-width="1.5" />
        <text x="${midX}" y="${Math.min(156, baseY + curveDipPx + 22).toFixed(1)}" text-anchor="middle"
          font-size="11.5" font-weight="700" font-family="var(--font-mono)" fill="${strokeColor}">
          δ = ${sag.toFixed(4)}" (${passes ? "PASS" : "EXCEEDS LIMIT"})
        </text>

        <!-- Safety Factor Semicircular Gauge -->
        <path d="M ${gx - gr} ${gy} A ${gr} ${gr} 0 0 1 ${gx + gr} ${gy}"
          fill="none" stroke="var(--md-surface-high)" stroke-width="10" stroke-linecap="round" />
        <line x1="${markX1.toFixed(1)}" y1="${markY1.toFixed(1)}" x2="${markX2.toFixed(1)}" y2="${markY2.toFixed(1)}"
          stroke="var(--md-warn)" stroke-width="2.5" />
        <line x1="${gx}" y1="${gy}" x2="${needleX.toFixed(1)}" y2="${needleY.toFixed(1)}"
          stroke="${strokeColor}" stroke-width="3" stroke-linecap="round" />
        <circle cx="${gx}" cy="${gy}" r="4.5" fill="${strokeColor}" />
        <text x="${gx}" y="${gy + 22}" text-anchor="middle" font-size="14" font-weight="700"
          font-family="var(--font-mono)" fill="${strokeColor}">
          ${sf.toFixed(2)}× SF
        </text>
        <text x="${gx}" y="${gy + 37}" text-anchor="middle" font-size="10" fill="var(--md-on-surface-variant)">
          Min ≥ 2.0× required
        </text>
      </svg>`;
  }

  window.ShopBenchViz = {
    escapeHtml,
    iconSvg,
    hydrateIcons,
    formatLength,
    renderMarkdownSafe,
    renderCutListSvg,
    renderStructuralSvg
  };
})();
