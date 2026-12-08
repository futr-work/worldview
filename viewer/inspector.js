/* Worldview Evidence Inspector (plain-text DOM rendering, zero innerHTML) */

window.WorldviewInspector = (function () {
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function statusPillClass(status) {
    const s = String(status || "").toLowerCase();
    if (["ok", "active", "resolved", "healthy"].includes(s)) return "pill pill-ok";
    if (["failed", "blocked", "error", "unavailable", "unregistered", "unresolved"].includes(s)) return "pill pill-err";
    if (["degraded", "partial", "stale", "planned", "unknown"].includes(s)) return "pill pill-warn";
    return "pill pill-info";
  }

  function clear(container) {
    while (container.firstChild) container.removeChild(container.firstChild);
  }

  function renderCoverageBar(container, coverageList) {
    clear(container);
    for (const cov of coverageList || []) {
      const pill = el("div", `cov-pill cov-${cov.status}`);
      pill.appendChild(el("span", "cov-dot"));
      const countText = cov.record_count === null || cov.record_count === undefined
        ? "UNAVAILABLE"
        : String(cov.record_count);
      pill.appendChild(el("span", "", `${cov.source}: ${countText}`));
      if (cov.error_count > 0) {
        pill.appendChild(el("span", "pill pill-warn", `err:${cov.error_count}`));
      }
      container.appendChild(pill);
    }
  }

  function renderInspector(container, detail, onJump, onClear) {
    clear(container);
    if (!detail || !detail.item) {
      const card = el("div", "section-card");
      card.appendChild(el("h3", "", "Operational Atlas"));
      card.appendChild(el("p", "auth-desc", "Click any landmark to inspect its evidence and illuminate its connections. Click empty space or press Esc to deselect. Use Links (L) to switch between All, Focus-only, or Off, and V to toggle 2D / Floor / Cosmos views."));
      container.appendChild(card);
      return;
    }

    const item = detail.item;

    // Header card
    const head = el("div", "section-card");
    const headTop = el("div", "inspector-head-row");
    headTop.appendChild(el("h2", "item-title", item.label));
    if (onClear) {
      const clearBtn = el("button", "btn-ghost btn-xs", "Clear (Esc)");
      clearBtn.type = "button";
      clearBtn.title = "Clear selection and highlighted connections (Esc)";
      clearBtn.addEventListener("click", () => onClear());
      headTop.appendChild(clearBtn);
    }
    head.appendChild(headTop);
    head.appendChild(el("div", "item-qid", item.id));
    const badges = el("div", "badge-row");
    badges.appendChild(el("span", "pill pill-info", item.kind));
    badges.appendChild(el("span", statusPillClass(item.status), item.status));
    badges.appendChild(el("span", "pill pill-muted", `prov:${item.provenance}`));
    badges.appendChild(el("span", "pill pill-muted", `rev:${detail.revision}`));
    head.appendChild(badges);
    container.appendChild(head);

    // Explicit Unknowns / Evidence Gaps
    if (detail.unknowns && detail.unknowns.length > 0) {
      const box = el("div", "unknown-box");
      box.appendChild(el("strong", "", "Explicit Unknowns & Evidence Limits"));
      for (const u of detail.unknowns) {
        box.appendChild(el("div", "", `• ${u}`));
      }
      container.appendChild(box);
    }

    // Datum card
    if (item.datum) {
      const datumCard = el("div", "section-card");
      datumCard.appendChild(el("h3", "", "Persistent Datum"));
      const kv = el("div", "kv-table");
      for (const [k, v] of [
        ["sector", item.datum.sector],
        ["coords", `(${item.datum.x}, ${item.datum.y})`],
        ["layout", item.datum.layout_version],
      ]) {
        kv.appendChild(el("div", "kv-k", k));
        kv.appendChild(el("div", "kv-v", v));
      }
      datumCard.appendChild(kv);
      container.appendChild(datumCard);
    }

    // Attributes card
    const attrs = item.attrs || {};
    const keys = Object.keys(attrs).sort();
    if (keys.length > 0) {
      const attrCard = el("div", "section-card");
      attrCard.appendChild(el("h3", "", "Validated Metadata"));
      const kv = el("div", "kv-table");
      for (const k of keys) {
        const raw = attrs[k];
        const formatted = raw === null ? "unavailable" : Array.isArray(raw) ? raw.join(", ") : String(raw);
        kv.appendChild(el("div", "kv-k", k));
        kv.appendChild(el("div", "kv-v", formatted));
      }
      attrCard.appendChild(kv);
      container.appendChild(attrCard);
    }

    // Conduits (Outgoing + Incoming)
    const out = detail.outgoing_conduits || [];
    const inc = detail.incoming_conduits || [];
    if (out.length > 0 || inc.length > 0) {
      const relCard = el("div", "section-card");
      relCard.appendChild(el("h3", "", `Typed Relationships (${out.length} out · ${inc.length} in)`));

      for (const c of out) {
        const btn = el("button", "link-btn");
        const top = el("div", "link-top");
        top.appendChild(el("span", "", `→ ${c.relation} [${c.lens}]`));
        top.appendChild(el("span", statusPillClass(c.resolution), c.resolution));
        btn.appendChild(top);
        btn.appendChild(el("div", "link-sub", c.target_label ? `${c.target_label} (${c.target_id})` : c.target_id));
        btn.addEventListener("click", () => onJump(c.target_id));
        relCard.appendChild(btn);
      }

      for (const c of inc.slice(0, 30)) {
        const btn = el("button", "link-btn");
        const top = el("div", "link-top");
        top.appendChild(el("span", "", `← ${c.relation} [${c.lens}]`));
        top.appendChild(el("span", statusPillClass(c.resolution), c.resolution));
        btn.appendChild(top);
        btn.appendChild(el("div", "link-sub", c.source_label ? `${c.source_label} (${c.source_id})` : c.source_id));
        btn.addEventListener("click", () => onJump(c.source_id));
        relCard.appendChild(btn);
      }
      if (inc.length > 30) {
        relCard.appendChild(el("div", "item-qid", `… ${inc.length - 30} more incoming conduits truncated`));
      }
      container.appendChild(relCard);
    }

    // Evidence Handles
    const evList = item.evidence || [];
    const evCard = el("div", "section-card");
    evCard.appendChild(el("h3", "", `Source Evidence (${evList.length})`));
    for (const ev of evList) {
      const row = el("div", "evidence-row");
      row.appendChild(el("div", "", `${ev.source} · ${ev.locator}`));
      row.appendChild(el("div", "link-sub", `observed: ${ev.observed_at}${ev.source_time ? ` · source: ${ev.source_time}` : ""}`));
      if (ev.content_sha256) {
        row.appendChild(el("div", "link-sub", `sha256: ${ev.content_sha256.slice(0, 16)}…`));
      }
      evCard.appendChild(row);
    }
    container.appendChild(evCard);
  }

  function renderFailedRuns(container, failedPayload, onJump) {
    clear(container);
    const list = (failedPayload && failedPayload.failed_runs) || [];
    if (list.length === 0) {
      const card = el("div", "section-card");
      card.appendChild(el("h3", "", "Failed & Blocked Runs"));
      card.appendChild(el("p", "auth-desc", "No failed or blocked runs in the retained receipt index."));
      container.appendChild(card);
      return;
    }

    const card = el("div", "section-card");
    card.appendChild(el("h3", "", `Failed & Blocked Runs (${list.length})`));
    for (const run of list) {
      const btn = el("button", "link-btn");
      const top = el("div", "link-top");
      top.appendChild(el("span", "", `${run.role || "run"} · ${run.workspace_claimed || "unknown"}`));
      top.appendChild(el("span", statusPillClass(run.status), run.status));
      btn.appendChild(top);
      const meta = [
        run.provider || "provider?",
        run.failure_category ? `cat:${run.failure_category}` : null,
        run.exit_code !== null && run.exit_code !== undefined ? `exit:${run.exit_code}` : null,
        `ws:${run.workspace_registration}`,
        `parent:${run.parentage}`,
      ].filter(Boolean).join(" · ");
      btn.appendChild(el("div", "link-sub", meta));
      if (run.failure_reason) {
        btn.appendChild(el("div", "link-sub", run.failure_reason));
      }
      btn.addEventListener("click", () => onJump(run.id));
      card.appendChild(btn);
    }
    container.appendChild(card);
  }

  function renderCoverageDetails(container, coverageList) {
    clear(container);
    for (const cov of coverageList || []) {
      const card = el("div", "section-card");
      const top = el("div", "link-top");
      top.appendChild(el("strong", "", cov.source));
      top.appendChild(el("span", statusPillClass(cov.status), cov.status));
      card.appendChild(top);
      const kv = el("div", "kv-table");
      for (const [k, v] of [
        ["records", cov.record_count === null ? "unavailable" : String(cov.record_count)],
        ["errors", String(cov.error_count)],
        ["observed_at", cov.observed_at],
        ["oldest", cov.oldest_retained_at || "n/a"],
        ["watermark", cov.watermark || "n/a"],
      ]) {
        kv.appendChild(el("div", "kv-k", k));
        kv.appendChild(el("div", "kv-v", v));
      }
      card.appendChild(kv);
      if (cov.unavailable_metrics && cov.unavailable_metrics.length > 0) {
        card.appendChild(el("div", "link-sub", `Unavailable metrics: ${cov.unavailable_metrics.join(", ")}`));
      }
      if (cov.gaps && cov.gaps.length > 0) {
        card.appendChild(el("div", "link-sub", `Gaps: ${cov.gaps.join("; ")}`));
      }
      if (cov.note) {
        card.appendChild(el("div", "link-sub", cov.note));
      }
      container.appendChild(card);
    }
  }

  function renderTimeline(receiptTrack, sampleTrack, receiptCountEl, sampleCountEl, timelineData, onJump) {
    clear(receiptTrack);
    clear(sampleTrack);
    const receipts = (timelineData && timelineData.receipts) || [];
    const samples = (timelineData && timelineData.samples) || [];
    receiptCountEl.textContent = String(receipts.length);
    sampleCountEl.textContent = String(samples.length);

    for (const p of receipts.slice(0, 60)) {
      const m = p.metrics || {};
      const label = `${(p.source_time || p.observed_at || "").slice(5, 16)} · ${m.workspace || "?"} · ${p.status}`;
      const chip = el("button", `pulse-chip status-${p.status}`, label);
      chip.addEventListener("click", () => onJump(p.subject_id));
      receiptTrack.appendChild(chip);
    }
    if (receipts.length === 0) {
      receiptTrack.appendChild(el("span", "link-sub", "No receipt pulses retained."));
    }

    for (const p of samples.slice(0, 40)) {
      const m = p.metrics || {};
      const kindShort = p.kind === "sidecar-health" ? "sidecar" : p.kind === "hub-session" ? "hub" : p.kind;
      const detailText = m.local_status || m.environment || p.status;
      const label = `${(p.observed_at || "").slice(11, 19)} · ${kindShort}:${detailText}`;
      const chip = el("button", `pulse-chip status-${p.status}`, label);
      chip.addEventListener("click", () => onJump(p.subject_id));
      sampleTrack.appendChild(chip);
    }
    if (samples.length === 0) {
      sampleTrack.appendChild(el("span", "link-sub", "No sampled observations recorded."));
    }
  }

  const SVG_NS = "http://www.w3.org/2000/svg";

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      node.setAttribute(k, String(v));
    }
    return node;
  }

  function buildShapeSvg(shape, color) {
    const svg = svgEl("svg", { viewBox: "0 0 24 24", class: "legend-icon", "aria-hidden": "true" });
    if (shape === "reactor_core") {
      svg.appendChild(svgEl("ellipse", { cx: 12, cy: 12, rx: 10, ry: 3.6, fill: "none", stroke: color, "stroke-width": 1.2, transform: "rotate(20 12 12)", opacity: 0.85 }));
      svg.appendChild(svgEl("polygon", { points: "12,3 18,12 12,21 6,12", fill: color, stroke: "#0b1220", "stroke-width": 1 }));
      svg.appendChild(svgEl("circle", { cx: 12, cy: 11.5, r: 2, fill: "#e0f2fe" }));
    } else if (shape === "server_rack") {
      svg.appendChild(svgEl("rect", { x: 5, y: 3, width: 14, height: 18, rx: 1.5, fill: "#131c2e", stroke: color, "stroke-width": 1.3 }));
      for (const y of [6, 11, 16]) {
        svg.appendChild(svgEl("rect", { x: 7, y, width: 7, height: 2.2, fill: color, opacity: 0.85 }));
        svg.appendChild(svgEl("circle", { cx: 16.5, cy: y + 1.1, r: 1, fill: "#4ade80" }));
      }
    } else if (shape === "gyroscope") {
      svg.appendChild(svgEl("ellipse", { cx: 12, cy: 12, rx: 9.5, ry: 3.8, fill: "none", stroke: color, "stroke-width": 1.2, transform: "rotate(32 12 12)" }));
      svg.appendChild(svgEl("ellipse", { cx: 12, cy: 12, rx: 9.5, ry: 3.8, fill: "none", stroke: "#fde68a", "stroke-width": 1.1, transform: "rotate(-32 12 12)", opacity: 0.85 }));
      svg.appendChild(svgEl("circle", { cx: 12, cy: 12, r: 4, fill: color, stroke: "#ffffff", "stroke-width": 0.9 }));
    } else if (shape === "hex_deck") {
      svg.appendChild(svgEl("polygon", { points: "12,8 20,11 20,16 12,19 4,16 4,11", fill: "#0f172a", stroke: "#1e293b", "stroke-width": 1 }));
      svg.appendChild(svgEl("polygon", { points: "12,5 20,8.5 20,13.5 12,17 4,13.5 4,8.5", fill: color, stroke: "#e2e8f0", "stroke-width": 0.9 }));
      svg.appendChild(svgEl("circle", { cx: 12, cy: 11, r: 1.8, fill: "#ecfdf5" }));
    } else if (shape === "diamond") {
      svg.appendChild(svgEl("ellipse", { cx: 12, cy: 12, rx: 10, ry: 4.2, fill: "none", stroke: color, "stroke-width": 1.1, "stroke-dasharray": "3 2" }));
      svg.appendChild(svgEl("polygon", { points: "12,3 18.5,12 12,21 5.5,12", fill: color, stroke: "#fecaca", "stroke-width": 1 }));
    } else {
      svg.appendChild(svgEl("rect", { x: 6.5, y: 7, width: 11, height: 11, rx: 2, fill: "#1e293b", stroke: color, "stroke-width": 1.1 }));
      svg.appendChild(svgEl("ellipse", { cx: 12, cy: 7, rx: 5.5, ry: 2.6, fill: color, stroke: "#e2e8f0", "stroke-width": 0.9 }));
    }
    return svg;
  }

  function renderLegend(container, legendData, countsByKind, activeFilterId, onToggleFilter, onClose) {
    clear(container);
    const head = el("div", "legend-head");
    head.appendChild(el("span", "legend-title", "KEY & LEGEND"));
    const actions = el("div", "legend-actions");
    if (activeFilterId) {
      const clearBtn = el("button", "btn-ghost btn-xs", "Show All");
      clearBtn.type = "button";
      clearBtn.addEventListener("click", () => onToggleFilter(null, null));
      actions.appendChild(clearBtn);
    }
    const closeBtn = el("button", "btn-ghost btn-xs", "Close (K)");
    closeBtn.type = "button";
    closeBtn.addEventListener("click", () => onClose());
    actions.appendChild(closeBtn);
    head.appendChild(actions);
    container.appendChild(head);

    const makeRows = (items, titleText) => {
      if (!items || items.length === 0) return;
      const wrap = el("div", "");
      wrap.appendChild(el("div", "legend-sec-label", titleText));
      const list = el("div", "legend-list");
      for (const item of items) {
        const kinds = Array.isArray(item.kinds) ? item.kinds : [];
        let count = 0;
        for (const k of kinds) count += (countsByKind && countsByKind[k]) || 0;

        const row = el("button", `legend-row${activeFilterId === item.id ? " active" : ""}`);
        row.type = "button";
        row.title = kinds.length > 0 ? `Click to isolate ${item.label} (${kinds.join(", ")})` : item.label;
        row.appendChild(buildShapeSvg(item.shape || "pylon", item.color || "#5fa8d3"));

        const body = el("div", "");
        body.appendChild(el("div", "legend-row-name", item.label));
        body.appendChild(el("div", "legend-row-desc", item.description || ""));
        if (Array.isArray(item.examples) && item.examples.length > 0) {
          const exRow = el("div", "legend-examples");
          for (const ex of item.examples.slice(0, 4)) {
            exRow.appendChild(el("span", "legend-ex-chip", ex));
          }
          body.appendChild(exRow);
        }
        row.appendChild(body);
        row.appendChild(el("span", "pill pill-muted", String(count)));
        row.addEventListener("click", () => {
          if (kinds.length === 0) return;
          if (activeFilterId === item.id) {
            onToggleFilter(null, null);
          } else {
            onToggleFilter(item.id, kinds);
          }
        });
        list.appendChild(row);
      }
      wrap.appendChild(list);
      container.appendChild(wrap);
    };

    const custom = (legendData && legendData.custom_environment) || [];
    if (custom.length > 0) {
      makeRows(custom, "Environment Key (Custom)");
    }
    const canonical = (legendData && legendData.canonical_nodes) || [];
    makeRows(canonical, "3D Shapes & Entity Types (click to isolate)");

    const conduits = (legendData && legendData.conduits) || [];
    if (conduits.length > 0) {
      const cWrap = el("div", "");
      cWrap.appendChild(el("div", "legend-sec-label", "Conduit Links"));
      const grid = el("div", "legend-conduits");
      for (const c of conduits) {
        const item = el("div", "legend-conduit-item");
        const swatch = el("span", `legend-line${c.dashed ? " dashed" : ""}`);
        swatch.style.color = c.color || "#94a3b8";
        item.appendChild(swatch);
        item.appendChild(el("span", "", c.label));
        grid.appendChild(item);
      }
      cWrap.appendChild(grid);
      container.appendChild(cWrap);
    }

    container.appendChild(
      el(
        "div",
        "legend-foot",
        "Onboarding tip: Click Full System Scan to copy the classification prompt so any LLM can key your full environment into system-scan.json.",
      ),
    );
  }

  return {
    renderCoverageBar,
    renderInspector,
    renderFailedRuns,
    renderCoverageDetails,
    renderTimeline,
    renderLegend,
  };
})();
