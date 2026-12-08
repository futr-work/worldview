/* Worldview Unified Spatial Atlas: 2D Blueprint + 3D Data Center Floor + 3D Universe Cosmos */

(function () {
  const WORLD_W = 3080;
  const WORLD_H = 2110;
  const NEAR_CLIP = 22;

  // Deterministic 3D volumetric cluster centers for Cosmos mode (X right, Y up, Z depth)
  const CLUSTER_3D = {
    control:           { cx:    0, cy:  420, cz:    0, rx: 320, ry: 150, rz: 320, accent: "#e0a458", title: "CONTROL & GOVERNANCE" },
    factory_pods:      { cx:  680, cy:  160, cz: -340, rx: 320, ry: 180, rz: 320, accent: "#38bdf8", title: "FACTORY PODS MESH" },
    workspaces_active: { cx: -620, cy:   40, cz: -140, rx: 460, ry: 260, rz: 460, accent: "#5ec289", title: "ACTIVE WORKSPACES" },
    workspaces_other:  { cx: -760, cy: -160, cz:  460, rx: 300, ry: 190, rz: 300, accent: "#8b98ad", title: "PLANNED & LEGACY" },
    unregistered:      { cx: -160, cy:  -80, cz:  640, rx: 180, ry: 110, rz: 180, accent: "#e07a5f", title: "ORPHAN WORKSPACES" },
    runs:              { cx:  160, cy:  -90, cz:  480, rx: 360, ry: 180, rz: 320, accent: "#e06c65", title: "EXECUTION RUNS" },
    fleet:             { cx:  560, cy: -260, cz:  260, rx: 320, ry: 150, rz: 300, accent: "#5fa8d3", title: "FLEET & SERVERS" },
    ops_memory:        { cx: -120, cy: -420, cz: -280, rx: 520, ry: 210, rz: 440, accent: "#a78bfa", title: "OPS, MEMORY & DAEMONS" },
  };

  function hash32(str) {
    let h = 2166136261 >>> 0;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  // Deterministic ambient 3D starfield / spatial depth dust for Cosmos mode
  const STARFIELD = [];
  for (let i = 0; i < 240; i++) {
    const h1 = hash32(`star-x-${i}`) / 4294967295;
    const h2 = hash32(`star-y-${i}`) / 4294967295;
    const h3 = hash32(`star-z-${i}`) / 4294967295;
    STARFIELD.push({
      x: (h1 - 0.5) * 4600,
      y: (h2 - 0.5) * 2800,
      z: (h3 - 0.5) * 4600,
      size: 0.9 + (i % 3) * 0.55,
    });
  }

  const urlParams = new URLSearchParams(window.location.search);
  const initialModeParam = (urlParams.get("mode") || "").toLowerCase();
  const initialMode = initialModeParam === "2d"
    ? "2d"
    : (initialModeParam === "cosmos" || initialModeParam === "3d")
      ? "cosmos"
      : "floor";
  const initialLinksParam = (urlParams.get("links") || "").toLowerCase();
  const initialLinks = ["all", "focus", "off"].includes(initialLinksParam) ? initialLinksParam : "all";

  const state = {
    snapshot: null,
    sectors: {},
    retainedRevisions: [],
    pinnedRevision: null,
    nodesById: new Map(),
    nodesList: [],
    posCosmos: new Map(), // id -> {x, y, z} volumetric Universe positions
    posFloor: new Map(),  // id -> {x, y, z} architectural Data Center floor positions
    failedRunsPayload: null,
    timelinePayload: null,
    legend: null,
    legendFilterId: null,
    legendFilterKinds: null,
    selectedId: null,
    selectedDetail: null,
    hoveredId: null,
    lastPanelSig: "",
    viewMode: initialMode,   // "2d" | "floor" | "cosmos"
    linksMode: initialLinks, // "all" | "focus" | "off"
    lens: "all",
    activeTab: "inspect",
    cam2d: { x: WORLD_W / 2, y: WORLD_H / 2, zoom: 0.36 },
    cam3d: { x: 0, y: 860, z: 1660, yaw: 0, pitch: -0.47, fov: 820 },
    dragMode: null, // null | "look" | "pan"
    dragStart: { x: 0, y: 0, camX: 0, camY: 0, camZ: 0, yaw: 0, pitch: 0 },
    keysDown: new Set(),
    vel: { x: 0, y: 0, z: 0, yaw: 0, pitch: 0, zoom2d: 0 },
    flyTarget: null,
    lastSearchItems: [],
    animPhase: 0,
    reducedMotion: window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    eventSource: null,
  };

  function is3DMode() {
    return state.viewMode === "floor" || state.viewMode === "cosmos";
  }

  function getNodePos3D(id) {
    return state.viewMode === "floor" ? state.posFloor.get(id) : state.posCosmos.get(id);
  }

  const canvas = document.getElementById("atlas-canvas");
  const ctx = canvas.getContext("2d");
  const authOverlay = document.getElementById("auth-overlay");
  const authForm = document.getElementById("auth-form");
  const tokenInput = document.getElementById("token-input");
  const authError = document.getElementById("auth-error");
  const revBadge = document.getElementById("rev-badge");
  const sseBadge = document.getElementById("sse-badge");
  const coverageBar = document.getElementById("coverage-bar");
  const hudCounts = document.getElementById("hud-counts");
  const hoverTip = document.getElementById("hover-tip");
  const inspectorBody = document.getElementById("inspector-body");
  const failCountBadge = document.getElementById("fail-count-badge");
  const searchInput = document.getElementById("search-input");
  const searchResults = document.getElementById("search-results");
  const revSelect = document.getElementById("revision-select");
  const receiptTrack = document.getElementById("receipt-track");
  const sampleTrack = document.getElementById("sample-track");
  const receiptCount = document.getElementById("receipt-count");
  const sampleCount = document.getElementById("sample-count");
  const mode2dBtn = document.getElementById("mode-2d");
  const modeFloorBtn = document.getElementById("mode-floor");
  const modeCosmosBtn = document.getElementById("mode-cosmos");
  const keyBtn = document.getElementById("key-btn");
  const legendPanel = document.getElementById("legend-panel");
  const scanBtn = document.getElementById("scan-btn");
  const scanModal = document.getElementById("scan-modal");
  const scanCloseBtn = document.getElementById("scan-close-btn");
  const scanRescanBtn = document.getElementById("scan-rescan-btn");
  const scanCopyBtn = document.getElementById("scan-copy-btn");
  const scanPromptText = document.getElementById("scan-prompt-text");
  const scanStatus = document.getElementById("scan-status");

  function syncToolbarState() {
    mode2dBtn.classList.toggle("active", state.viewMode === "2d");
    modeFloorBtn.classList.toggle("active", state.viewMode === "floor");
    modeCosmosBtn.classList.toggle("active", state.viewMode === "cosmos");
    for (const btn of document.querySelectorAll(".lens-btn[data-links]")) {
      btn.classList.toggle("active", btn.dataset.links === state.linksMode);
    }
  }
  syncToolbarState();

  async function apiGet(path) {
    const resp = await fetch(path, { credentials: "same-origin", headers: { Accept: "application/json" } });
    if (resp.status === 401) {
      showAuth();
      throw new Error("unauthorized");
    }
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return resp.json();
  }

  function showAuth() {
    authOverlay.classList.remove("hidden");
    tokenInput.focus();
  }

  function hideAuth() {
    authOverlay.classList.add("hidden");
    authError.classList.add("hidden");
  }

  authForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.classList.add("hidden");
    const token = tokenInput.value.trim();
    if (!token) return;
    try {
      const resp = await fetch("/auth/session", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token }),
      });
      if (!resp.ok) {
        authError.textContent = "Invalid session token. Copy the token printed by worldview serve.";
        authError.classList.remove("hidden");
        return;
      }
      tokenInput.value = "";
      hideAuth();
      await bootstrap();
    } catch {
      authError.textContent = "Could not reach local Worldview bridge.";
      authError.classList.remove("hidden");
    }
  });

  function resizeCanvas() {
    const rect = canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.floor(rect.width * dpr));
    canvas.height = Math.max(1, Math.floor(rect.height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    state.cam3d.fov = Math.max(540, Math.min(rect.width, rect.height) * 1.02);
    draw();
  }

  function floorElevationForNode(node) {
    if (node.kind === "memory_sidecar" || node.kind === "hub_session" || node.kind === "governance_gate") return 44;
    if (node.kind === "factory_pod") return node.native_id === "factory-hub" ? 38 : 28;
    if (node.kind === "server") return 22;
    if (node.kind === "run") return ["failed", "blocked", "error"].includes(node.status) ? 26 : 12;
    if (node.kind === "workspace") return 8;
    return 14;
  }

  // Deterministic 3D positions for BOTH Floor (Data Center) and Cosmos (Universe + orbital pod ring) modes
  function compute3DPositions() {
    state.posCosmos.clear();
    state.posFloor.clear();

    const orbitPods = state.nodesList
      .filter((n) => n.kind === "factory_pod" && n.native_id !== "factory-hub")
      .sort((a, b) => a.id.localeCompare(b.id));
    const podIndexById = new Map(orbitPods.map((n, idx) => [n.id, idx]));

    for (const node of state.nodesList) {
      const sec = (node.datum && node.datum.sector) || "control";
      const cl = CLUSTER_3D[sec] || CLUSTER_3D.control;

      // 1. Floor (Data Center) coordinate directly mapped from persistent 2D datum onto Y=0 architectural deck
      const dx = node.datum ? (node.datum.x - WORLD_W / 2) * 0.92 : cl.cx;
      const dz = node.datum ? (node.datum.y - WORLD_H / 2) * 0.92 : cl.cz;
      state.posFloor.set(node.id, { x: dx, y: floorElevationForNode(node), z: dz });

      // 2. Cosmos (Universe) coordinate: anchor hubs + tilted orbital ring for Factory Pods + spherical shells
      if (node.native_id === "factory-hub" || node.kind === "memory_sidecar") {
        state.posCosmos.set(node.id, { x: cl.cx, y: cl.cy, z: cl.cz });
        continue;
      }

      if (node.kind === "factory_pod" && podIndexById.has(node.id)) {
        const idx = podIndexById.get(node.id);
        const count = Math.max(1, orbitPods.length);
        const angle = (idx / count) * Math.PI * 2 + 0.35;
        const elev = ((idx % 2 === 0 ? 1 : -1) * 0.55 + Math.sin(angle * 2) * 0.35) * cl.ry;
        state.posCosmos.set(node.id, {
          x: cl.cx + Math.cos(angle) * cl.rx * 0.92,
          y: cl.cy + elev,
          z: cl.cz + Math.sin(angle) * cl.rz * 0.88,
        });
        continue;
      }

      const h1 = hash32(`${node.id}:theta`) / 4294967295;
      const h2 = hash32(`${node.id}:phi`) / 4294967295;
      const h3 = hash32(`${node.id}:rad`) / 4294967295;
      const theta = h1 * Math.PI * 2;
      const cosPhi = 2 * h2 - 1;
      const sinPhi = Math.sqrt(Math.max(0, 1 - cosPhi * cosPhi));
      const rad = 0.34 + 0.66 * Math.cbrt(h3);

      state.posCosmos.set(node.id, {
        x: cl.cx + Math.cos(theta) * sinPhi * cl.rx * rad,
        y: cl.cy + cosPhi * cl.ry * rad,
        z: cl.cz + Math.sin(theta) * sinPhi * cl.rz * rad,
      });
    }
  }

  function getCameraBasis() {
    const cy = Math.cos(state.cam3d.yaw);
    const sy = Math.sin(state.cam3d.yaw);
    const cp = Math.cos(state.cam3d.pitch);
    const sp = Math.sin(state.cam3d.pitch);
    return {
      fx: sy * cp,
      fy: sp,
      fz: -cy * cp,
      rx: cy,
      ry: 0,
      rz: sy,
      ux: -sy * sp,
      uy: cp,
      uz: cy * sp,
    };
  }

  function toCamSpace3D(wx, wy, wz, basis) {
    const dx = wx - state.cam3d.x;
    const dy = wy - state.cam3d.y;
    const dz = wz - state.cam3d.z;
    return {
      cx: dx * basis.rx + dy * basis.ry + dz * basis.rz,
      cy: dx * basis.ux + dy * basis.uy + dz * basis.uz,
      cz: dx * basis.fx + dy * basis.fy + dz * basis.fz,
    };
  }

  function camSpaceToScreen(pt, rect) {
    const scale = state.cam3d.fov / pt.cz;
    return {
      x: rect.width / 2 + pt.cx * scale,
      y: rect.height / 2 - pt.cy * scale,
      depth: pt.cz,
      scale,
    };
  }

  function clipSegment3D(aCam, bCam) {
    if (aCam.cz <= NEAR_CLIP && bCam.cz <= NEAR_CLIP) return null;
    let p1 = aCam;
    let p2 = bCam;
    if (p1.cz < NEAR_CLIP) {
      const t = (NEAR_CLIP - p1.cz) / (p2.cz - p1.cz);
      p1 = { cx: p1.cx + (p2.cx - p1.cx) * t, cy: p1.cy + (p2.cy - p1.cy) * t, cz: NEAR_CLIP };
    } else if (p2.cz < NEAR_CLIP) {
      const t = (NEAR_CLIP - p2.cz) / (p1.cz - p2.cz);
      p2 = { cx: p2.cx + (p1.cx - p2.cx) * t, cy: p2.cy + (p1.cy - p2.cy) * t, cz: NEAR_CLIP };
    }
    return { p1, p2 };
  }

  function drawClipped3DLine(aCam, bCam, rect) {
    const clipped = clipSegment3D(aCam, bCam);
    if (!clipped) return null;
    const s1 = camSpaceToScreen(clipped.p1, rect);
    const s2 = camSpaceToScreen(clipped.p2, rect);
    ctx.beginPath();
    ctx.moveTo(s1.x, s1.y);
    ctx.lineTo(s2.x, s2.y);
    ctx.stroke();
    return { s1, s2 };
  }

  function evalBezier3D(pA, ctrl, pB, t) {
    const omt = 1 - t;
    return {
      x: omt * omt * pA.x + 2 * omt * t * ctrl.x + t * t * pB.x,
      y: omt * omt * pA.y + 2 * omt * t * ctrl.y + t * t * pB.y,
      z: omt * omt * pA.z + 2 * omt * t * ctrl.z + t * t * pB.z,
    };
  }

  function drawClipped3DBezier(pA, ctrl, pB, basis, rect, segments = 10) {
    let drew = false;
    let prevCam = toCamSpace3D(pA.x, pA.y, pA.z, basis);
    ctx.beginPath();
    for (let i = 1; i <= segments; i++) {
      const pt = evalBezier3D(pA, ctrl, pB, i / segments);
      const curCam = toCamSpace3D(pt.x, pt.y, pt.z, basis);
      const clipped = clipSegment3D(prevCam, curCam);
      if (clipped) {
        const s1 = camSpaceToScreen(clipped.p1, rect);
        const s2 = camSpaceToScreen(clipped.p2, rect);
        ctx.moveTo(s1.x, s1.y);
        ctx.lineTo(s2.x, s2.y);
        drew = true;
      }
      prevCam = curCam;
    }
    if (drew) ctx.stroke();
    return drew;
  }

  function project2D(wx, wy) {
    const rect = canvas.parentElement.getBoundingClientRect();
    return {
      x: (wx - state.cam2d.x) * state.cam2d.zoom + rect.width / 2,
      y: (wy - state.cam2d.y) * state.cam2d.zoom + rect.height / 2,
      scale: state.cam2d.zoom,
    };
  }

  function fitView() {
    const rect = canvas.parentElement.getBoundingClientRect();
    state.flyTarget = null;
    state.vel = { x: 0, y: 0, z: 0, yaw: 0, pitch: 0, zoom2d: 0 };
    if (state.viewMode === "floor") {
      state.cam3d.x = 0;
      state.cam3d.y = 860;
      state.cam3d.z = 1660;
      state.cam3d.yaw = 0;
      state.cam3d.pitch = -0.47;
      state.cam3d.fov = Math.max(540, Math.min(rect.width, rect.height) * 1.02);
    } else if (state.viewMode === "cosmos") {
      state.cam3d.x = 0;
      state.cam3d.y = 340;
      state.cam3d.z = 1750;
      state.cam3d.yaw = 0;
      state.cam3d.pitch = -0.18;
      state.cam3d.fov = Math.max(540, Math.min(rect.width, rect.height) * 1.02);
    } else {
      const pad = 44;
      const zx = (rect.width - pad) / WORLD_W;
      const zy = (rect.height - pad) / WORLD_H;
      state.cam2d.zoom = Math.max(0.14, Math.min(1.1, Math.min(zx, zy)));
      state.cam2d.x = WORLD_W / 2;
      state.cam2d.y = WORLD_H / 2;
    }
    updateHudText();
    draw();
  }

  function setViewMode(mode) {
    state.viewMode = ["2d", "floor", "cosmos"].includes(mode) ? mode : "floor";
    syncToolbarState();
    fitView();
  }

  function setLinksMode(mode) {
    state.linksMode = ["all", "focus", "off"].includes(mode) ? mode : "all";
    syncToolbarState();
    updateHudText();
    draw();
  }

  function clearSelection() {
    if (!state.selectedId && !state.selectedDetail) return;
    state.selectedId = null;
    state.selectedDetail = null;
    state.lastPanelSig = "";
    renderSidePanel(true);
    updateHudText();
    draw();
  }

  function updateHudText() {
    if (!state.snapshot) return;
    const podCount = state.nodesList.filter((n) => n.kind === "factory_pod").length;
    const failCount = (state.failedRunsPayload && state.failedRunsPayload.count) || 0;
    const modeLabel = state.viewMode === "floor" ? "3D FLOOR" : state.viewMode === "cosmos" ? "3D COSMOS" : "2D";
    const extra = is3DMode()
      ? ` · pos (${Math.round(state.cam3d.x)}, ${Math.round(state.cam3d.y)}, ${Math.round(state.cam3d.z)})`
      : "";
    const linksLabel = state.linksMode === "off" ? "links:off" : state.linksMode === "focus" ? "links:focus" : `${state.snapshot.conduits.length} conduits`;
    hudCounts.textContent =
      `[${modeLabel}${extra}] ${state.snapshot.spaces.length} spaces · ` +
      `${podCount} pods · ${state.snapshot.entities.length} entities · ` +
      `${linksLabel} · ${failCount} failed`;
  }

  function nodeColor(node) {
    const s = String(node.status || "").toLowerCase();
    if (s === "failed" || s === "blocked" || s === "error") return "#ef5350";
    if (s === "unregistered" || s === "unavailable") return "#f97316";
    if (node.kind === "factory_pod") return node.native_id === "factory-hub" ? "#22d3ee" : "#38bdf8";
    if (node.kind === "hub_session") return "#c084fc";
    if (node.kind === "memory_surface") return "#f472b6";
    if (node.kind === "ops_resource") return "#818cf8";
    if (node.kind === "daemon") return "#34d399";
    if (node.kind === "server") return s === "active" ? "#60a5fa" : "#64748b";
    if (node.kind === "governance_gate") return "#f59e0b";
    if (node.kind === "memory_sidecar") return s === "ok" ? "#4ade80" : "#fb923c";
    if (node.kind === "session") return "#a78bfa";
    if (node.kind === "workspace") return s === "active" ? "#4ade80" : "#64748b";
    if (node.kind === "run") return s === "ok" ? "#4ade80" : "#fbbf24";
    return "#94a3b8";
  }

  function nodeRadius(node) {
    if (node.kind === "factory_pod") return node.native_id === "factory-hub" ? 26 : 19;
    if (node.kind === "server") return 21;
    if (node.kind === "memory_sidecar" || node.kind === "hub_session") return 22;
    if (node.kind === "governance_gate") return 16;
    if (node.kind === "workspace") return node.status === "unregistered" ? 17 : 13;
    if (node.kind === "run") return ["failed", "blocked", "error"].includes(node.status) ? 18 : 10;
    return 12;
  }

  function conduitColor(c) {
    if (c.resolution === "unresolved") return "#f97316";
    if (c.adapter === "factory-mesh") return "#38bdf8";
    if (c.adapter === "session-hub") return "#c084fc";
    if (c.lens === "containment") return "#4ade80";
    if (c.lens === "dependency") return "#60a5fa";
    if (c.lens === "execution") return "#a78bfa";
    if (c.lens === "memory") return "#f472b6";
    if (c.lens === "governance") return "#f59e0b";
    return "#94a3b8";
  }

  function isNodeDimmed(node, isSel) {
    if (isSel) return false;
    if (state.legendFilterKinds && !state.legendFilterKinds.includes(node.kind)) return true;
    const isFail = ["failed", "blocked", "error", "unavailable", "unregistered"].includes(node.status);
    if (state.lens === "failures") return !isFail;
    if (state.lens === "pods") return node.kind !== "factory_pod" && node.kind !== "hub_session";
    return false;
  }

  function renderLegendPanel() {
    if (!legendPanel || !window.WorldviewInspector || !window.WorldviewInspector.renderLegend) return;
    const countsByKind = {};
    for (const n of state.nodesList) {
      countsByKind[n.kind] = (countsByKind[n.kind] || 0) + 1;
    }
    window.WorldviewInspector.renderLegend(
      legendPanel,
      state.legend,
      countsByKind,
      state.legendFilterId,
      (filterId, kinds) => {
        state.legendFilterId = filterId;
        state.legendFilterKinds = kinds;
        renderLegendPanel();
        draw();
      },
      () => setLegendOpen(false),
    );
  }

  function setLegendOpen(open) {
    if (!legendPanel) return;
    legendPanel.classList.toggle("hidden", !open);
    if (keyBtn) keyBtn.classList.toggle("active", open);
    if (open) renderLegendPanel();
  }

  function shouldDrawConduit(c, a, b, touchesSelected) {
    if (state.linksMode === "off") return false;
    if (state.linksMode === "focus" && !touchesSelected) return false;
    const isFailureEdge = ["failed", "blocked", "error"].includes(a.status) || c.resolution === "unresolved";
    const isPodEdge = c.adapter === "factory-mesh" || a.kind === "factory_pod" || b.kind === "factory_pod";
    if (state.lens === "failures" && !isFailureEdge && !touchesSelected) return false;
    if (state.lens === "pods" && !isPodEdge && !touchesSelected) return false;
    if (!["all", "failures", "pods"].includes(state.lens) && c.lens !== state.lens && !touchesSelected) return false;
    return true;
  }

  // Draw grounded Data Center architectural floor grid & sector bays on Y=0
  function draw3DFloorBase(basis, rect) {
    const reservedBoxes = [];
    const halfW = (WORLD_W / 2) * 0.92 + 120;
    const halfH = (WORLD_H / 2) * 0.92 + 120;
    const step = 160;

    ctx.save();
    ctx.strokeStyle = "rgba(95, 168, 211, 0.08)";
    ctx.lineWidth = 1;
    for (let x = -halfW; x <= halfW; x += step) {
      drawClipped3DLine(toCamSpace3D(x, 0, -halfH, basis), toCamSpace3D(x, 0, halfH, basis), rect);
    }
    for (let z = -halfH; z <= halfH; z += step) {
      drawClipped3DLine(toCamSpace3D(-halfW, 0, z, basis), toCamSpace3D(halfW, 0, z, basis), rect);
    }
    ctx.restore();

    for (const [, sec] of Object.entries(state.sectors)) {
      const x0 = (sec.x - WORLD_W / 2) * 0.92;
      const z0 = (sec.y - WORLD_H / 2) * 0.92;
      const x1 = (sec.x + sec.w - WORLD_W / 2) * 0.92;
      const z1 = (sec.y + sec.h - WORLD_H / 2) * 0.92;
      const accent = sec.accent || "#5fa8d3";

      const corners = [
        toCamSpace3D(x0, 0, z0, basis),
        toCamSpace3D(x1, 0, z0, basis),
        toCamSpace3D(x1, 0, z1, basis),
        toCamSpace3D(x0, 0, z1, basis),
      ];

      ctx.save();
      if (corners.every((c) => c.cz > NEAR_CLIP)) {
        const sc = corners.map((c) => camSpaceToScreen(c, rect));
        ctx.fillStyle = "rgba(15, 22, 34, 0.54)";
        ctx.beginPath();
        ctx.moveTo(sc[0].x, sc[0].y);
        ctx.lineTo(sc[1].x, sc[1].y);
        ctx.lineTo(sc[2].x, sc[2].y);
        ctx.lineTo(sc[3].x, sc[3].y);
        ctx.closePath();
        ctx.fill();
      }

      ctx.strokeStyle = accent;
      ctx.globalAlpha = 0.42;
      ctx.lineWidth = 1.4;
      for (let i = 0; i < 4; i++) {
        drawClipped3DLine(corners[i], corners[(i + 1) % 4], rect);
      }

      const labelCam = toCamSpace3D((x0 + x1) / 2, 12, z0 + 26, basis);
      if (labelCam.cz > NEAR_CLIP && labelCam.cz < 4400) {
        const lp = camSpaceToScreen(labelCam, rect);
        const title = sec.title.toUpperCase();
        ctx.globalAlpha = Math.max(0.32, Math.min(0.9, 1.05 - labelCam.cz / 4400));
        ctx.fillStyle = accent;
        ctx.font = "700 11px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.textAlign = "center";
        const tw = ctx.measureText(title).width + 10;
        reservedBoxes.push({ x1: lp.x - tw / 2, y1: lp.y - 12, x2: lp.x + tw / 2, y2: lp.y + 4 });
        ctx.fillText(title, lp.x, lp.y);
      }
      ctx.restore();
    }
    return reservedBoxes;
  }

  function draw3DCosmosRings(basis, rect) {
    const reservedBoxes = [];
    const steps = 28;
    for (const cl of Object.values(CLUSTER_3D)) {
      ctx.save();
      ctx.strokeStyle = cl.accent;
      ctx.globalAlpha = 0.2;
      ctx.lineWidth = 1.05;
      for (let i = 0; i < steps; i++) {
        const a0 = (i / steps) * Math.PI * 2;
        const a1 = ((i + 1) / steps) * Math.PI * 2;
        const pA = toCamSpace3D(cl.cx + Math.cos(a0) * cl.rx, cl.cy, cl.cz + Math.sin(a0) * cl.rz, basis);
        const pB = toCamSpace3D(cl.cx + Math.cos(a1) * cl.rx, cl.cy, cl.cz + Math.sin(a1) * cl.rz, basis);
        drawClipped3DLine(pA, pB, rect);
      }

      const pole = toCamSpace3D(cl.cx, cl.cy + cl.ry + 28, cl.cz, basis);
      if (pole.cz > NEAR_CLIP && pole.cz < 4200) {
        const sp = camSpaceToScreen(pole, rect);
        ctx.globalAlpha = Math.max(0.28, Math.min(0.88, 1 - pole.cz / 4200));
        ctx.fillStyle = cl.accent;
        ctx.font = "700 11px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.textAlign = "center";
        const tw = ctx.measureText(cl.title).width + 10;
        reservedBoxes.push({ x1: sp.x - tw / 2, y1: sp.y - 12, x2: sp.x + tw / 2, y2: sp.y + 4 });
        ctx.fillText(cl.title, sp.x, sp.y);
      }
      ctx.restore();
    }
    return reservedBoxes;
  }

  function drawOrbitalRing(cx, cy, rx, ry, tiltRad, color, alpha, dashed = false, pipAngle = null) {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(tiltRad);
    ctx.strokeStyle = color;
    ctx.globalAlpha = alpha;
    ctx.lineWidth = 1.3;
    if (dashed) ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();

    if (pipAngle !== null) {
      ctx.setLineDash([]);
      const px = Math.cos(pipAngle) * rx;
      const py = Math.sin(pipAngle) * ry;
      ctx.globalAlpha = Math.min(1, alpha + 0.35);
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(px, py, Math.max(1.6, rx * 0.11), 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  // Distinct semantic 3D geometry per entity class
  function draw3DSemanticNode(node, sp, groundSp, isSel, isHov, dimmed) {
    const col = nodeColor(node);
    const sr = Math.max(3, Math.min(48, nodeRadius(node) * sp.scale));
    const depthFade = Math.max(0.3, Math.min(1.0, 1.22 - sp.depth / 3900));
    const alpha = dimmed ? 0.15 : depthFade;
    const isFail = ["failed", "blocked", "error", "unavailable"].includes(node.status);
    const phase = state.reducedMotion ? 0 : state.animPhase;
    const seed = (hash32(node.id) % 360) * (Math.PI / 180);

    ctx.save();
    ctx.globalAlpha = alpha;

    if (state.viewMode === "floor" && groundSp) {
      ctx.save();
      ctx.fillStyle = "rgba(3, 6, 12, 0.55)";
      ctx.beginPath();
      ctx.ellipse(groundSp.x, groundSp.y, sr * 1.1, sr * 0.45, 0, 0, Math.PI * 2);
      ctx.fill();
      if (Math.abs(groundSp.y - sp.y) > sr * 0.5) {
        ctx.strokeStyle = col;
        ctx.globalAlpha = alpha * (isFail ? 0.65 : 0.3);
        ctx.lineWidth = isFail ? 1.8 : 1.0;
        ctx.beginPath();
        ctx.moveTo(groundSp.x, groundSp.y);
        ctx.lineTo(sp.x, sp.y + sr * 0.5);
        ctx.stroke();
      }
      ctx.restore();
    }

    if (!dimmed && (isSel || isFail || node.kind === "factory_pod" || node.kind === "memory_sidecar" || node.kind === "hub_session")) {
      const pulse = state.reducedMotion ? 1.0 : (0.88 + 0.18 * Math.sin(phase * (isFail ? 3.8 : 1.8) + seed));
      const glowR = sr * (isSel ? 3.1 : isFail ? 2.8 * pulse : 2.2 * pulse);
      const grad = ctx.createRadialGradient(sp.x, sp.y, sr * 0.15, sp.x, sp.y, glowR);
      grad.addColorStop(0, col);
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.save();
      ctx.globalAlpha = alpha * (isFail ? 0.52 : isSel ? 0.45 : 0.28);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(sp.x, sp.y, glowR, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    if (isSel) {
      drawOrbitalRing(sp.x, sp.y, sr * 1.9, sr * 0.72, -0.22, "#ffffff", 0.9, false, phase * 1.8);
    }

    if (node.kind === "factory_pod") {
      // FACTORY POD: Hexagonal crystalline reactor core + rotating tilted orbital energy ring(s)
      const isHub = node.native_id === "factory-hub";
      drawOrbitalRing(sp.x, sp.y, sr * 1.65, sr * 0.55, 0.35, col, alpha * 0.75, false, phase * 1.3 + seed);
      if (isHub) {
        drawOrbitalRing(sp.x, sp.y, sr * 2.0, sr * 0.68, -0.45, "#a5f3fc", alpha * 0.65, true, -phase * 0.9 + seed);
      }

      const topY = sp.y - sr * 1.32;
      const botY = sp.y + sr * 1.32;
      const w = sr * 0.96;
      const midY = sp.y;
      const pts = [
        [sp.x - w, midY],
        [sp.x - w * 0.48, midY + sr * 0.26],
        [sp.x + w * 0.48, midY + sr * 0.26],
        [sp.x + w, midY],
      ];

      const upperShades = ["rgba(255,255,255,0.42)", "rgba(255,255,255,0.16)", "rgba(0,0,0,0.18)"];
      for (let i = 0; i < 3; i++) {
        ctx.beginPath();
        ctx.moveTo(sp.x, topY);
        ctx.lineTo(pts[i][0], pts[i][1]);
        ctx.lineTo(pts[i + 1][0], pts[i + 1][1]);
        ctx.closePath();
        ctx.fillStyle = col;
        ctx.fill();
        ctx.fillStyle = upperShades[i];
        ctx.fill();
      }
      const lowerShades = ["rgba(0,0,0,0.16)", "rgba(0,0,0,0.34)", "rgba(0,0,0,0.52)"];
      for (let i = 0; i < 3; i++) {
        ctx.beginPath();
        ctx.moveTo(sp.x, botY);
        ctx.lineTo(pts[i][0], pts[i][1]);
        ctx.lineTo(pts[i + 1][0], pts[i + 1][1]);
        ctx.closePath();
        ctx.fillStyle = col;
        ctx.fill();
        ctx.fillStyle = lowerShades[i];
        ctx.fill();
      }
      ctx.fillStyle = "#e0f2fe";
      ctx.beginPath();
      ctx.arc(sp.x, sp.y - sr * 0.1, Math.max(1.5, sr * 0.22), 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = isSel ? "#ffffff" : isHov ? "#e0f2fe" : "rgba(8,15,28,0.75)";
      ctx.lineWidth = isSel ? 2.1 : 1.0;
      ctx.beginPath();
      ctx.moveTo(sp.x, topY);
      ctx.lineTo(sp.x + w, midY);
      ctx.lineTo(sp.x, botY);
      ctx.lineTo(sp.x - w, midY);
      ctx.closePath();
      ctx.stroke();

    } else if (node.kind === "memory_sidecar" || node.kind === "governance_gate" || node.kind === "hub_session" || node.kind === "memory_surface") {
      // CONTROL / GOVERNANCE / MEMORY: Dual-axis rotating wireframe gyroscope + luminous core
      const dashed = node.status === "unavailable" || node.status === "degraded";
      drawOrbitalRing(sp.x, sp.y, sr * 1.48, sr * 0.56, 0.55 + phase * 0.25, col, alpha * 0.85, dashed, phase * 1.1 + seed);
      drawOrbitalRing(sp.x, sp.y, sr * 1.48, sr * 0.56, -0.55 - phase * 0.18, "#fde68a", alpha * 0.65, dashed, -phase * 0.8 + seed);

      const coreR = sr * 0.68;
      const grad = ctx.createRadialGradient(sp.x - coreR * 0.3, sp.y - coreR * 0.3, coreR * 0.1, sp.x, sp.y, coreR);
      grad.addColorStop(0, "#ffffff");
      grad.addColorStop(0.4, col);
      grad.addColorStop(1, "rgba(15, 23, 42, 0.92)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(sp.x, sp.y, coreR, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = isSel ? "#ffffff" : "rgba(255,255,255,0.45)";
      ctx.lineWidth = isSel ? 2.2 : 1.0;
      ctx.stroke();

    } else if (node.kind === "server") {
      if (state.viewMode === "floor") {
        // DATA CENTER FLEET HOST: Architectural multi-blade server chassis with illuminated blade slots & LEDs
        const w = sr * 1.35;
        const h = sr * 1.85;
        const x = sp.x - w / 2;
        const y = sp.y - h / 2;
        const bevel = Math.max(3, sr * 0.35);

        ctx.fillStyle = "#1e293b";
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x + bevel, y - bevel * 0.65);
        ctx.lineTo(x + w + bevel, y - bevel * 0.65);
        ctx.lineTo(x + w, y);
        ctx.closePath();
        ctx.fill();
        ctx.strokeStyle = col;
        ctx.lineWidth = 1.0;
        ctx.stroke();

        ctx.fillStyle = "#0b1220";
        ctx.beginPath();
        ctx.moveTo(x + w, y);
        ctx.lineTo(x + w + bevel, y - bevel * 0.65);
        ctx.lineTo(x + w + bevel, y + h - bevel * 0.65);
        ctx.lineTo(x + w, y + h);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = "#131c2e";
        ctx.fillRect(x, y, w, h);
        ctx.strokeStyle = isSel ? "#ffffff" : isHov ? "#e2e8f0" : "rgba(96, 165, 250, 0.55)";
        ctx.lineWidth = isSel ? 2.1 : 1.1;
        ctx.strokeRect(x, y, w, h);

        const slots = 3;
        const padX = w * 0.14;
        const slotH = Math.max(1.8, h * 0.14);
        for (let i = 0; i < slots; i++) {
          const sy = y + h * (0.18 + i * 0.27);
          ctx.fillStyle = "rgba(15, 23, 42, 0.95)";
          ctx.fillRect(x + padX, sy, w - padX * 2, slotH);
          ctx.fillStyle = col;
          ctx.globalAlpha = alpha * 0.72;
          ctx.fillRect(x + padX + 1, sy + 0.5, (w - padX * 2) * 0.62, Math.max(1, slotH - 1));
          const blink = state.reducedMotion ? 1 : (Math.sin(phase * 3.2 + seed + i * 1.7) > -0.25 ? 1 : 0.3);
          ctx.fillStyle = node.status === "active" ? "#4ade80" : "#fb923c";
          ctx.globalAlpha = alpha * blink;
          ctx.beginPath();
          ctx.arc(x + w - padX - 2, sy + slotH / 2, Math.max(1.2, sr * 0.11), 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = alpha;
      } else {
        // COSMOS FLEET HOST: Octahedral anchor beacon + equatorial telemetry ring
        drawOrbitalRing(sp.x, sp.y, sr * 1.55, sr * 0.45, 0.12, col, alpha * 0.65, false, phase * 0.9 + seed);
        ctx.beginPath();
        for (let i = 0; i < 6; i++) {
          const ang = (Math.PI / 3) * i - Math.PI / 6;
          const px = sp.x + Math.cos(ang) * sr;
          const py = sp.y + Math.sin(ang) * sr;
          if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
        }
        ctx.closePath();
        const grad = ctx.createRadialGradient(sp.x - sr * 0.3, sp.y - sr * 0.3, sr * 0.1, sp.x, sp.y, sr);
        grad.addColorStop(0, "#dbeafe");
        grad.addColorStop(0.45, col);
        grad.addColorStop(1, "#1e293b");
        ctx.fillStyle = grad;
        ctx.fill();
        ctx.strokeStyle = isSel ? "#ffffff" : isHov ? "#e2e8f0" : "rgba(15,23,42,0.85)";
        ctx.lineWidth = isSel ? 2.2 : 1.1;
        ctx.stroke();
      }

    } else if (node.kind === "workspace") {
      // WORKSPACE: Sleek beveled hexagonal deck / architectural capsule
      const rx = sr * 1.12;
      const ry = sr * 0.68;
      const thickness = Math.max(3, sr * 0.44);

      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const ang = (Math.PI / 3) * i;
        const px = sp.x + Math.cos(ang) * rx;
        const py = sp.y + thickness + Math.sin(ang) * ry;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.fillStyle = "#0f172a";
      ctx.fill();
      ctx.strokeStyle = "rgba(15,23,42,0.9)";
      ctx.lineWidth = 0.9;
      ctx.stroke();

      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const ang = (Math.PI / 3) * i;
        const px = sp.x + Math.cos(ang) * rx;
        const py = sp.y + Math.sin(ang) * ry;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.closePath();
      const grad = ctx.createLinearGradient(sp.x - rx, sp.y - ry, sp.x + rx, sp.y + ry);
      grad.addColorStop(0, col);
      grad.addColorStop(1, "#1e293b");
      ctx.fillStyle = grad;
      ctx.fill();
      if (node.status === "unregistered") ctx.setLineDash([4, 3]);
      ctx.strokeStyle = isSel ? "#ffffff" : isHov ? "#e2e8f0" : "rgba(255,255,255,0.28)";
      ctx.lineWidth = isSel ? 2.1 : 1.0;
      ctx.stroke();
      ctx.setLineDash([]);

      if (node.status === "active" && sr > 6) {
        ctx.fillStyle = "#ecfdf5";
        ctx.beginPath();
        ctx.arc(sp.x, sp.y, Math.max(1.2, sr * 0.2), 0, Math.PI * 2);
        ctx.fill();
      }

    } else if (node.kind === "run") {
      // EXECUTION RUN: Sharp faceted telemetry diamond + crimson pulsing alert beacon when failed
      if (isFail) {
        const ringR = sr * (1.55 + (state.reducedMotion ? 0 : 0.35 * Math.sin(phase * 4.0 + seed)));
        drawOrbitalRing(sp.x, sp.y, ringR, ringR * 0.48, 0, "#ef5350", alpha * 0.85, true);
        if (state.viewMode === "floor") {
          const spireH = sr * 2.6;
          const grad = ctx.createLinearGradient(sp.x, sp.y - spireH, sp.x, sp.y);
          grad.addColorStop(0, "rgba(239, 83, 80, 0)");
          grad.addColorStop(1, "rgba(239, 83, 80, 0.78)");
          ctx.strokeStyle = grad;
          ctx.lineWidth = 2.0;
          ctx.beginPath();
          ctx.moveTo(sp.x, sp.y);
          ctx.lineTo(sp.x, sp.y - spireH);
          ctx.stroke();
        }
      }
      ctx.beginPath();
      ctx.moveTo(sp.x, sp.y - sr * 1.18);
      ctx.lineTo(sp.x + sr * 0.88, sp.y);
      ctx.lineTo(sp.x, sp.y + sr * 1.18);
      ctx.lineTo(sp.x - sr * 0.88, sp.y);
      ctx.closePath();
      ctx.fillStyle = col;
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(sp.x, sp.y - sr * 1.18);
      ctx.lineTo(sp.x, sp.y);
      ctx.lineTo(sp.x - sr * 0.88, sp.y);
      ctx.closePath();
      ctx.fillStyle = "rgba(255,255,255,0.34)";
      ctx.fill();
      ctx.strokeStyle = isSel ? "#ffffff" : isFail ? "#fecaca" : "rgba(15,23,42,0.8)";
      ctx.lineWidth = isSel ? 2.1 : 1.1;
      ctx.beginPath();
      ctx.moveTo(sp.x, sp.y - sr * 1.18);
      ctx.lineTo(sp.x + sr * 0.88, sp.y);
      ctx.lineTo(sp.x, sp.y + sr * 1.18);
      ctx.lineTo(sp.x - sr * 0.88, sp.y);
      ctx.closePath();
      ctx.stroke();

    } else {
      // DAEMONS / OPS / SESSIONS: Sleek cylindrical sensor pylon with luminous top cap ring
      const rx = sr * 0.86;
      const ry = sr * 0.42;
      const h = sr * 1.05;
      const grad = ctx.createLinearGradient(sp.x - rx, sp.y, sp.x + rx, sp.y);
      grad.addColorStop(0, "#1e293b");
      grad.addColorStop(0.45, col);
      grad.addColorStop(1, "#0f172a");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(sp.x - rx, sp.y - h * 0.45);
      ctx.lineTo(sp.x - rx, sp.y + h * 0.45);
      ctx.ellipse(sp.x, sp.y + h * 0.45, rx, ry, 0, Math.PI, 0, true);
      ctx.lineTo(sp.x + rx, sp.y - h * 0.45);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.ellipse(sp.x, sp.y - h * 0.45, rx, ry, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = isSel ? "#ffffff" : "rgba(255,255,255,0.5)";
      ctx.lineWidth = isSel ? 2.0 : 1.0;
      ctx.stroke();
    }

    ctx.restore();
  }

  function draw3DScene(rect) {
    const basis = getCameraBasis();
    let reservedBoxes = [];

    if (state.viewMode === "floor") {
      reservedBoxes = draw3DFloorBase(basis, rect);
    } else {
      ctx.save();
      for (const s of STARFIELD) {
        const c = toCamSpace3D(s.x, s.y, s.z, basis);
        if (c.cz <= NEAR_CLIP || c.cz > 5000) continue;
        const sp = camSpaceToScreen(c, rect);
        if (sp.x < -10 || sp.x > rect.width + 10 || sp.y < -10 || sp.y > rect.height + 10) continue;
        ctx.fillStyle = "rgba(148, 163, 184, 0.32)";
        ctx.beginPath();
        ctx.arc(sp.x, sp.y, Math.max(0.6, s.size * sp.scale * 1.8), 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
      reservedBoxes = draw3DCosmosRings(basis, rect);
    }

    if (state.linksMode !== "off") {
      const conduits = state.snapshot.conduits || [];
      for (const c of conduits) {
        const a = state.nodesById.get(c.source_id);
        const b = state.nodesById.get(c.target_id);
        const pA3 = getNodePos3D(c.source_id);
        const pB3 = getNodePos3D(c.target_id);
        if (!a || !b || !pA3 || !pB3) continue;

        const touchesSelected = Boolean(state.selectedId && (c.source_id === state.selectedId || c.target_id === state.selectedId));
        if (!shouldDrawConduit(c, a, b, touchesSelected)) continue;

        const isFailureEdge = ["failed", "blocked", "error"].includes(a.status) || c.resolution === "unresolved";
        const isPodEdge = c.adapter === "factory-mesh" || a.kind === "factory_pod" || b.kind === "factory_pod";

        const dist = Math.hypot(pB3.x - pA3.x, pB3.y - pA3.y, pB3.z - pA3.z);
        const lift = state.viewMode === "floor"
          ? Math.min(340, 48 + dist * 0.24)
          : Math.min(180, 24 + dist * 0.12);
        const ctrl = {
          x: (pA3.x + pB3.x) / 2,
          y: Math.max(pA3.y, pB3.y) + lift,
          z: (pA3.z + pB3.z) / 2,
        };

        ctx.save();
        ctx.strokeStyle = conduitColor(c);
        ctx.globalAlpha = touchesSelected ? 0.94 : (state.selectedId ? 0.1 : (isFailureEdge || isPodEdge ? 0.46 : 0.18));
        ctx.lineWidth = touchesSelected ? 2.2 : 1.05;
        if (c.resolution === "unresolved") ctx.setLineDash([6, 4]);
        const drew = drawClipped3DBezier(pA3, ctrl, pB3, basis, rect, touchesSelected ? 14 : 9);

        if (drew && !state.reducedMotion && (touchesSelected || isFailureEdge || isPodEdge || c.adapter === "session-hub")) {
          const seed = ((c.id.charCodeAt(0) * 17 + c.id.length * 31) % 100) / 100;
          const speed = isFailureEdge ? 0.55 : 0.28;
          const t = (state.animPhase * speed + seed) % 1;
          const pulseWorld = evalBezier3D(pA3, ctrl, pB3, t);
          const pulseCam = toCamSpace3D(pulseWorld.x, pulseWorld.y, pulseWorld.z, basis);
          if (pulseCam.cz > NEAR_CLIP) {
            const ps = camSpaceToScreen(pulseCam, rect);
            ctx.setLineDash([]);
            ctx.globalAlpha = touchesSelected ? 1.0 : 0.9;
            ctx.fillStyle = isFailureEdge ? "#fca5a5" : "#e0f2fe";
            ctx.beginPath();
            ctx.arc(ps.x, ps.y, Math.max(1.8, (touchesSelected ? 4.4 : 2.9) * ps.scale), 0, Math.PI * 2);
            ctx.fill();
          }
        }
        ctx.restore();
      }
    }

    const projected = [];
    for (const node of state.nodesList) {
      const p3 = getNodePos3D(node.id);
      if (!p3) continue;
      const c = toCamSpace3D(p3.x, p3.y, p3.z, basis);
      if (c.cz <= NEAR_CLIP) continue;
      const sp = camSpaceToScreen(c, rect);
      if (sp.x < -80 || sp.x > rect.width + 80 || sp.y < -80 || sp.y > rect.height + 80) continue;
      let groundSp = null;
      if (state.viewMode === "floor") {
        const gc = toCamSpace3D(p3.x, 0, p3.z, basis);
        if (gc.cz > NEAR_CLIP) groundSp = camSpaceToScreen(gc, rect);
      }
      projected.push({ node, sp, groundSp });
    }
    projected.sort((a, b) => b.sp.depth - a.sp.depth);

    const labelCandidates = [];
    for (const { node, sp, groundSp } of projected) {
      const isSel = node.id === state.selectedId;
      const isHov = node.id === state.hoveredId;
      const dimmed = isNodeDimmed(node, isSel);
      const isFail = ["failed", "blocked", "error", "unavailable", "unregistered"].includes(node.status);
      draw3DSemanticNode(node, sp, groundSp, isSel, isHov, dimmed);

      const closeEnough = sp.depth < 980;
      const isLandmark =
        node.kind === "server" ||
        node.kind === "factory_pod" ||
        node.kind === "memory_sidecar" ||
        node.kind === "hub_session" ||
        isFail;
      if (!dimmed && (isSel || isHov || closeEnough || (isLandmark && sp.depth < 3100))) {
        const sr = Math.max(4, Math.min(48, nodeRadius(node) * sp.scale));
        labelCandidates.push({ node, x: sp.x, y: sp.y - sr * 1.25 - 7, depth: sp.depth, isSel, isHov, isFail });
      }
    }

    drawNonOverlappingLabels(labelCandidates, reservedBoxes);
  }

  function draw2DNode(node, pt, r, isSelected, isHovered) {
    const col = nodeColor(node);
    const sr = Math.max(4, r * state.cam2d.zoom * 0.85);
    ctx.save();
    ctx.fillStyle = col;
    ctx.strokeStyle = isSelected ? "#ffffff" : isHovered ? "#cbd5e1" : "rgba(12,15,20,0.9)";
    ctx.lineWidth = isSelected ? 2.6 : isHovered ? 1.8 : 1.1;

    if (node.kind === "server" || node.kind === "factory_pod") {
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const ang = (Math.PI / 3) * i - Math.PI / 6;
        const px = pt.x + Math.cos(ang) * sr;
        const py = pt.y + Math.sin(ang) * sr;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (node.kind === "governance_gate" || node.kind === "hub_session" || node.kind === "memory_sidecar") {
      ctx.beginPath();
      ctx.moveTo(pt.x, pt.y - sr);
      ctx.lineTo(pt.x + sr, pt.y);
      ctx.lineTo(pt.x, pt.y + sr);
      ctx.lineTo(pt.x - sr, pt.y);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (node.kind === "workspace") {
      const s = sr * 1.75;
      ctx.beginPath();
      ctx.roundRect(pt.x - s / 2, pt.y - s / 2, s, s, 3);
      ctx.fill();
      if (node.status === "unregistered") ctx.setLineDash([4, 3]);
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, sr, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    if (["failed", "blocked", "error", "unavailable"].includes(node.status)) {
      ctx.setLineDash([]);
      ctx.strokeStyle = "rgba(239, 83, 80, 0.82)";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, sr + 4, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.restore();
  }

  function draw2DScene() {
    for (const [, sec] of Object.entries(state.sectors)) {
      const tl = project2D(sec.x, sec.y);
      const br = project2D(sec.x + sec.w, sec.y + sec.h);
      ctx.save();
      ctx.fillStyle = "rgba(19, 24, 33, 0.72)";
      ctx.strokeStyle = "rgba(58, 71, 94, 0.75)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.roundRect(tl.x, tl.y, br.x - tl.x, br.y - tl.y, 8);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = sec.accent || "#5fa8d3";
      ctx.fillRect(tl.x + 10, tl.y + 10, 8, 8);
      ctx.fillStyle = "#cbd5e1";
      ctx.font = "600 11px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText(sec.title.toUpperCase(), tl.x + 24, tl.y + 18);
      ctx.restore();
    }

    if (state.linksMode !== "off") {
      const conduits = state.snapshot.conduits || [];
      for (const c of conduits) {
        const a = state.nodesById.get(c.source_id);
        const b = state.nodesById.get(c.target_id);
        if (!a || !b || !a.datum || !b.datum) continue;
        const touchesSelected = Boolean(state.selectedId && (c.source_id === state.selectedId || c.target_id === state.selectedId));
        if (!shouldDrawConduit(c, a, b, touchesSelected)) continue;

        const isFailureEdge = ["failed", "blocked", "error"].includes(a.status) || c.resolution === "unresolved";
        const isPodEdge = c.adapter === "factory-mesh" || a.kind === "factory_pod" || b.kind === "factory_pod";

        const pa = project2D(a.datum.x, a.datum.y);
        const pb = project2D(b.datum.x, b.datum.y);
        const midX = (pa.x + pb.x) / 2;
        const midY = (pa.y + pb.y) / 2 - 18;
        ctx.save();
        ctx.strokeStyle = conduitColor(c);
        ctx.globalAlpha = touchesSelected ? 0.96 : (state.selectedId ? 0.14 : (isFailureEdge || isPodEdge ? 0.5 : 0.22));
        ctx.lineWidth = touchesSelected ? 2.2 : 1.1;
        if (c.resolution === "unresolved") ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(pa.x, pa.y);
        ctx.quadraticCurveTo(midX, midY, pb.x, pb.y);
        ctx.stroke();

        if (!state.reducedMotion && (touchesSelected || isFailureEdge || isPodEdge || c.adapter === "session-hub")) {
          const seed = ((c.id.charCodeAt(0) * 17 + c.id.length * 31) % 100) / 100;
          const t = (state.animPhase * (isFailureEdge ? 0.55 : 0.28) + seed) % 1;
          const omt = 1 - t;
          const px = omt * omt * pa.x + 2 * omt * t * midX + t * t * pb.x;
          const py = omt * omt * pa.y + 2 * omt * t * midY + t * t * pb.y;
          ctx.setLineDash([]);
          ctx.globalAlpha = 0.9;
          ctx.fillStyle = isFailureEdge ? "#fca5a5" : "#e0f2fe";
          ctx.beginPath();
          ctx.arc(px, py, touchesSelected ? 3.0 : 2.0, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }
    }

    const showLabels = state.cam2d.zoom >= 0.56;
    const labelCandidates = [];
    for (const node of state.nodesList) {
      if (!node.datum) continue;
      const isSel = node.id === state.selectedId;
      const isHov = node.id === state.hoveredId;
      const dimmed = isNodeDimmed(node, isSel);
      const isFail = ["failed", "blocked", "error", "unavailable", "unregistered"].includes(node.status);
      const pt = project2D(node.datum.x, node.datum.y);
      ctx.save();
      if (dimmed) ctx.globalAlpha = 0.2;
      draw2DNode(node, pt, nodeRadius(node), isSel, isHov);
      ctx.restore();
      const isLandmark = node.kind === "server" || node.kind === "factory_pod" || node.kind === "memory_sidecar" || node.kind === "hub_session" || isFail;
      if (!dimmed && (showLabels || isSel || isHov || isLandmark)) {
        labelCandidates.push({ node, x: pt.x, y: pt.y + Math.max(6, nodeRadius(node) * state.cam2d.zoom * 0.85) + 12, depth: 0, isSel, isHov, isFail });
      }
    }
    drawNonOverlappingLabels(labelCandidates);
  }

  function drawNonOverlappingLabels(labelCandidates, reservedBoxes = []) {
    const priority = (c) => {
      if (c.isSel) return 1000;
      if (c.isHov) return 900;
      if (c.isFail) return 800 - c.depth * 0.05;
      if (c.node.kind === "factory_pod") return 700 - c.depth * 0.05;
      if (c.node.kind === "memory_sidecar" || c.node.kind === "hub_session") return 650 - c.depth * 0.05;
      if (c.node.kind === "server") return 600 - c.depth * 0.05;
      return 450 - c.depth * 0.1;
    };
    labelCandidates.sort((a, b) => priority(b) - priority(a));
    const placed = [...reservedBoxes];
    for (const c of labelCandidates) {
      const text = c.node.label.length > 22 ? `${c.node.label.slice(0, 20)}…` : c.node.label;
      ctx.font = `${c.isSel ? "600 " : ""}10px ui-monospace, SFMono-Regular, Menlo, monospace`;
      const tw = ctx.measureText(text).width + 8;
      const th = 14;
      const offsets = (c.isSel || c.isHov || c.node.kind === "factory_pod" || c.isFail)
        ? [0, -16, 16, -32, 32]
        : [0];
      let chosenBox = null;
      let chosenY = c.y;
      for (const dy of offsets) {
        const y = c.y + dy;
        const box = { x1: c.x - tw / 2, y1: y - 10, x2: c.x + tw / 2, y2: y - 10 + th };
        const collides = !c.isSel && !c.isHov && placed.some(
          (b) => !(box.x2 < b.x1 || box.x1 > b.x2 || box.y2 < b.y1 || box.y1 > b.y2),
        );
        if (!collides) {
          chosenBox = box;
          chosenY = y;
          break;
        }
      }
      if (!chosenBox) continue;
      placed.push(chosenBox);

      ctx.save();
      ctx.fillStyle = "rgba(11, 15, 22, 0.82)";
      ctx.beginPath();
      ctx.roundRect(chosenBox.x1, chosenBox.y1, tw, th, 3);
      ctx.fill();
      ctx.fillStyle = c.isSel ? "#ffffff" : c.isFail ? "#fca5a5" : "#dbeafe";
      ctx.textAlign = "center";
      ctx.fillText(text, c.x, chosenY);
      ctx.restore();
    }
  }

  function draw() {
    const rect = canvas.parentElement.getBoundingClientRect();
    ctx.clearRect(0, 0, rect.width, rect.height);
    if (!state.snapshot) return;
    if (is3DMode()) {
      draw3DScene(rect);
    } else {
      draw2DScene();
    }
  }

  function pickNode(screenX, screenY) {
    const rect = canvas.parentElement.getBoundingClientRect();
    let best = null;
    let bestScore = Infinity;

    if (is3DMode()) {
      const basis = getCameraBasis();
      for (const node of state.nodesList) {
        const p3 = getNodePos3D(node.id);
        if (!p3) continue;
        const c = toCamSpace3D(p3.x, p3.y, p3.z, basis);
        if (c.cz <= NEAR_CLIP) continue;
        const sp = camSpaceToScreen(c, rect);
        const d = Math.hypot(sp.x - screenX, sp.y - screenY);
        const hitR = Math.max(12, Math.min(48, nodeRadius(node) * sp.scale) + 7);
        if (d <= hitR) {
          const score = sp.depth * 0.02 + d;
          if (score < bestScore) {
            best = node;
            bestScore = score;
          }
        }
      }
      return best;
    }

    for (const node of state.nodesList) {
      if (!node.datum) continue;
      const pt = project2D(node.datum.x, node.datum.y);
      const d = Math.hypot(pt.x - screenX, pt.y - screenY);
      const hitR = Math.max(11, nodeRadius(node) * state.cam2d.zoom + 6);
      if (d <= hitR && d < bestScore) {
        best = node;
        bestScore = d;
      }
    }
    return best;
  }

  function centerOnNode(node) {
    if (!node) return;
    if (is3DMode()) {
      const p3 = getNodePos3D(node.id);
      if (!p3) return;
      const destX = p3.x;
      const destY = p3.y + (state.viewMode === "floor" ? 165 : 55);
      const destZ = p3.z + (state.viewMode === "floor" ? 320 : 290);
      const targetYaw = 0;
      const targetPitch = state.viewMode === "floor" ? -0.44 : -0.18;
      if (state.reducedMotion) {
        state.cam3d.x = destX;
        state.cam3d.y = destY;
        state.cam3d.z = destZ;
        state.cam3d.yaw = targetYaw;
        state.cam3d.pitch = targetPitch;
        updateHudText();
        draw();
        return;
      }
      state.flyTarget = { mode: state.viewMode, x: destX, y: destY, z: destZ, yaw: targetYaw, pitch: targetPitch };
      return;
    }

    if (!node.datum) return;
    if (state.reducedMotion) {
      state.cam2d.x = node.datum.x;
      state.cam2d.y = node.datum.y;
      if (state.cam2d.zoom < 0.78) state.cam2d.zoom = 0.88;
      draw();
      return;
    }
    state.flyTarget = { mode: "2d", x: node.datum.x, y: node.datum.y, zoom: Math.max(state.cam2d.zoom, 0.88) };
  }

  async function selectNode(itemId, { pan = false } = {}) {
    state.selectedId = itemId;
    const node = state.nodesById.get(itemId);
    if (pan && node) centerOnNode(node);
    draw();

    const revQs = state.pinnedRevision ? `?revision=${state.pinnedRevision}` : "";
    try {
      const detail = await apiGet(`/api/v1/entity/${encodeURIComponent(itemId)}${revQs}`);
      state.selectedDetail = detail;
      setActiveTab("inspect");
    } catch {
      state.selectedDetail = null;
      renderSidePanel();
    }
  }

  function setActiveTab(tabName) {
    state.activeTab = tabName;
    document.getElementById("tab-inspect").classList.toggle("active", tabName === "inspect");
    document.getElementById("tab-failures").classList.toggle("active", tabName === "failures");
    document.getElementById("tab-coverage").classList.toggle("active", tabName === "coverage");
    renderSidePanel();
  }

  function renderSidePanel(force = false) {
    let sig = "";
    if (state.activeTab === "failures") {
      const ids = ((state.failedRunsPayload && state.failedRunsPayload.failed_runs) || []).map((r) => `${r.id}:${r.status}`).join(",");
      sig = `failures|${ids}`;
    } else if (state.activeTab === "coverage") {
      const cov = ((state.snapshot && state.snapshot.coverage) || []).map((c) => `${c.source}:${c.status}:${c.record_count}:${c.error_count}`).join(",");
      sig = `coverage|${cov}`;
    } else {
      sig = `inspect|${state.selectedId || ""}|${state.selectedDetail ? state.selectedDetail.revision : ""}`;
    }
    if (!force && sig === state.lastPanelSig) return;
    state.lastPanelSig = sig;

    if (state.activeTab === "failures") {
      window.WorldviewInspector.renderFailedRuns(inspectorBody, state.failedRunsPayload, (id) => selectNode(id, { pan: true }));
    } else if (state.activeTab === "coverage") {
      window.WorldviewInspector.renderCoverageDetails(inspectorBody, state.snapshot ? state.snapshot.coverage : []);
    } else {
      window.WorldviewInspector.renderInspector(inspectorBody, state.selectedDetail, (id) => selectNode(id, { pan: true }), clearSelection);
    }
  }

  async function loadSnapshot(revision = null) {
    const revQs = revision ? `?revision=${revision}` : "";
    const [snapWrap, failed, timeline] = await Promise.all([
      apiGet(`/api/v1/snapshot${revQs}`),
      apiGet(`/api/v1/failed-runs${revQs}`),
      apiGet(`/api/v1/timeline${revQs}`),
    ]);

    const firstLoad = !state.snapshot;
    state.snapshot = snapWrap.snapshot;
    state.sectors = snapWrap.sectors || {};
    state.legend = snapWrap.legend || state.legend;
    state.retainedRevisions = snapWrap.retained_revisions || [];
    state.failedRunsPayload = failed;
    state.timelinePayload = timeline;

    state.nodesById.clear();
    state.nodesList = [];
    for (const sp of state.snapshot.spaces || []) {
      const n = { node_type: "space", ...sp };
      state.nodesById.set(n.id, n);
      state.nodesList.push(n);
    }
    for (const ent of state.snapshot.entities || []) {
      const n = { node_type: "entity", ...ent };
      state.nodesById.set(n.id, n);
      state.nodesList.push(n);
    }
    compute3DPositions();

    revBadge.textContent = `rev ${state.snapshot.revision} · ${state.snapshot.epoch.slice(0, 10)}`;
    failCountBadge.textContent = String(failed.count || 0);
    updateHudText();

    while (revSelect.firstChild) revSelect.removeChild(revSelect.firstChild);
    const liveOpt = document.createElement("option");
    liveOpt.value = "";
    liveOpt.textContent = `live (${state.snapshot.revision})`;
    revSelect.appendChild(liveOpt);
    for (const r of [...state.retainedRevisions].reverse()) {
      const opt = document.createElement("option");
      opt.value = String(r);
      opt.textContent = `rev ${r}`;
      if (state.pinnedRevision === r) opt.selected = true;
      revSelect.appendChild(opt);
    }

    window.WorldviewInspector.renderCoverageBar(coverageBar, state.snapshot.coverage);
    window.WorldviewInspector.renderTimeline(
      receiptTrack,
      sampleTrack,
      receiptCount,
      sampleCount,
      timeline,
      (id) => selectNode(id, { pan: true }),
    );

    if (firstLoad) {
      resizeCanvas();
      fitView();
      if (failed.count > 0) setActiveTab("failures");
    } else {
      draw();
    }

    if (state.selectedId && state.nodesById.has(state.selectedId)) {
      const detail = await apiGet(`/api/v1/entity/${encodeURIComponent(state.selectedId)}${revQs}`);
      state.selectedDetail = detail;
    }
    renderSidePanel(firstLoad);
    if (legendPanel && !legendPanel.classList.contains("hidden")) {
      renderLegendPanel();
    }
  }

  function connectSSE() {
    if (state.eventSource) state.eventSource.close();
    if (!state.snapshot) return;
    const url = `/api/v1/events?epoch=${encodeURIComponent(state.snapshot.epoch)}&since=${state.snapshot.revision}`;
    const es = new EventSource(url, { withCredentials: true });
    state.eventSource = es;

    es.onopen = () => {
      sseBadge.textContent = "live SSE";
      sseBadge.className = "pill pill-ok";
    };
    es.addEventListener("delta", () => {
      if (!state.pinnedRevision) loadSnapshot(null).catch(() => {});
    });
    es.addEventListener("resync", () => {
      sseBadge.textContent = "resyncing";
      sseBadge.className = "pill pill-warn";
      loadSnapshot(state.pinnedRevision).then(connectSSE).catch(() => {});
    });
    es.onerror = () => {
      sseBadge.textContent = "reconnecting";
      sseBadge.className = "pill pill-warn";
    };
  }

  canvas.addEventListener("contextmenu", (e) => e.preventDefault());

  canvas.addEventListener("mousedown", (e) => {
    state.flyTarget = null;
    if (is3DMode()) {
      const wantsPan = e.button === 2 || e.button === 1 || e.shiftKey;
      state.dragMode = wantsPan ? "pan" : "look";
      state.dragStart = {
        x: e.clientX,
        y: e.clientY,
        camX: state.cam3d.x,
        camY: state.cam3d.y,
        camZ: state.cam3d.z,
        yaw: state.cam3d.yaw,
        pitch: state.cam3d.pitch,
      };
    } else {
      state.dragMode = "pan";
      state.dragStart = {
        x: e.clientX,
        y: e.clientY,
        camX: state.cam2d.x,
        camY: state.cam2d.y,
        camZ: 0,
        yaw: 0,
        pitch: 0,
      };
    }
  });

  window.addEventListener("mousemove", (e) => {
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;

    if (state.dragMode === "look") {
      const dx = e.clientX - state.dragStart.x;
      const dy = e.clientY - state.dragStart.y;
      state.cam3d.yaw = state.dragStart.yaw - dx * 0.0055;
      state.cam3d.pitch = Math.max(-1.48, Math.min(1.48, state.dragStart.pitch - dy * 0.0055));
      draw();
      return;
    }

    if (state.dragMode === "pan") {
      const dx = e.clientX - state.dragStart.x;
      const dy = e.clientY - state.dragStart.y;
      if (is3DMode()) {
        const b = getCameraBasis();
        const scale = 2.0;
        state.cam3d.x = state.dragStart.camX - (dx * b.rx - dy * b.ux) * scale;
        state.cam3d.y = state.dragStart.camY - (dx * b.ry - dy * b.uy) * scale;
        state.cam3d.z = state.dragStart.camZ - (dx * b.rz - dy * b.uz) * scale;
        updateHudText();
      } else {
        state.cam2d.x = state.dragStart.camX - dx / state.cam2d.zoom;
        state.cam2d.y = state.dragStart.camY - dy / state.cam2d.zoom;
      }
      draw();
      return;
    }

    if (sx >= 0 && sy >= 0 && sx <= rect.width && sy <= rect.height) {
      const hit = pickNode(sx, sy);
      const nextHov = hit ? hit.id : null;
      if (nextHov !== state.hoveredId) {
        state.hoveredId = nextHov;
        draw();
      }
      if (hit) {
        hoverTip.textContent = `${hit.label} [${hit.kind} · ${hit.status} · ${hit.provenance}]`;
        hoverTip.style.left = `${Math.min(rect.width - 240, sx + 14)}px`;
        hoverTip.style.top = `${Math.max(8, sy - 28)}px`;
        hoverTip.classList.remove("hidden");
      } else {
        hoverTip.classList.add("hidden");
      }
    }
  });

  window.addEventListener("mouseup", (e) => {
    if (!state.dragMode) return;
    const moved = Math.hypot(e.clientX - state.dragStart.x, e.clientY - state.dragStart.y);
    const wasLeft = e.button === 0;
    state.dragMode = null;
    if (moved < 5 && wasLeft) {
      const rect = canvas.getBoundingClientRect();
      const hit = pickNode(e.clientX - rect.left, e.clientY - rect.top);
      if (hit) {
        selectNode(hit.id);
      } else {
        clearSelection();
      }
    }
  });

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    state.flyTarget = null;
    if (is3DMode()) {
      const b = getCameraBasis();
      const thrust = -Math.sign(e.deltaY) * 420;
      state.vel.x += b.fx * thrust;
      state.vel.y += b.fy * thrust;
      state.vel.z += b.fz * thrust;
    } else {
      state.vel.zoom2d += -Math.sign(e.deltaY) * Math.max(0.18, state.cam2d.zoom * 0.45);
    }
  }, { passive: false });

  const NAV_KEYS = new Set([
    "w", "a", "s", "d", "q", "e", "r", "t", "c", " ",
    "arrowup", "arrowdown", "arrowleft", "arrowright",
    "+", "=", "-", "_", "shift",
  ]);

  window.addEventListener("keydown", (e) => {
    if (document.activeElement === tokenInput || document.activeElement === scanPromptText) return;
    if (e.key === "/" && document.activeElement !== searchInput) {
      e.preventDefault();
      searchInput.focus();
      return;
    }
    if (e.key === "Escape") {
      const closedOverlay =
        !searchResults.classList.contains("hidden") ||
        !scanModal.classList.contains("hidden") ||
        (legendPanel && !legendPanel.classList.contains("hidden"));
      searchResults.classList.add("hidden");
      scanModal.classList.add("hidden");
      setLegendOpen(false);
      searchInput.blur();
      if (!closedOverlay) {
        if (state.legendFilterId) {
          state.legendFilterId = null;
          state.legendFilterKinds = null;
          draw();
        } else {
          clearSelection();
        }
      }
      return;
    }
    if (document.activeElement === searchInput) return;

    const k = e.key.toLowerCase();
    if (NAV_KEYS.has(k)) {
      if (k === " " || k.startsWith("arrow")) e.preventDefault();
      state.flyTarget = null;
      state.keysDown.add(k);
      return;
    }

    if (e.repeat) return;
    if (k === "v") {
      const order = ["2d", "floor", "cosmos"];
      setViewMode(order[(order.indexOf(state.viewMode) + 1) % order.length]);
    } else if (k === "l") {
      const order = ["all", "focus", "off"];
      setLinksMode(order[(order.indexOf(state.linksMode) + 1) % order.length]);
    } else if (k === "k") {
      setLegendOpen(legendPanel ? legendPanel.classList.contains("hidden") : false);
    } else if (k === "f" || k === "0") {
      fitView();
    } else if (e.key === "Tab" && state.failedRunsPayload && state.failedRunsPayload.failed_runs.length > 0) {
      e.preventDefault();
      const list = state.failedRunsPayload.failed_runs;
      const idx = list.findIndex((r) => r.id === state.selectedId);
      const next = list[(idx + 1) % list.length];
      selectNode(next.id, { pan: true });
    }
  });

  window.addEventListener("keyup", (e) => {
    state.keysDown.delete(e.key.toLowerCase());
  });

  window.addEventListener("blur", () => {
    state.keysDown.clear();
  });

  let searchTimer = null;

  async function runSearch(q) {
    const res = await apiGet(`/api/v1/search?q=${encodeURIComponent(q)}&limit=15`);
    state.lastSearchItems = res.items || [];
    while (searchResults.firstChild) searchResults.removeChild(searchResults.firstChild);
    if (state.lastSearchItems.length === 0) {
      const empty = document.createElement("div");
      empty.className = "search-item";
      empty.textContent = "No matching landmarks";
      searchResults.appendChild(empty);
    } else {
      for (const item of state.lastSearchItems) {
        const btn = document.createElement("button");
        btn.className = "search-item";
        const lbl = document.createElement("span");
        lbl.className = "search-item-label";
        const coordHint = item.datum ? ` (${item.datum.x}, ${item.datum.y})` : "";
        lbl.textContent = `${item.label}${coordHint}`;
        const tag = document.createElement("span");
        tag.className = "pill pill-muted";
        tag.textContent = `${item.kind} · ${item.status}`;
        btn.appendChild(lbl);
        btn.appendChild(tag);
        btn.addEventListener("click", () => {
          searchResults.classList.add("hidden");
          searchInput.value = "";
          selectNode(item.id, { pan: true });
        });
        searchResults.appendChild(btn);
      }
    }
    searchResults.classList.remove("hidden");
    return state.lastSearchItems;
  }

  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    const q = searchInput.value.trim();
    if (!q) {
      state.lastSearchItems = [];
      searchResults.classList.add("hidden");
      return;
    }
    searchTimer = setTimeout(() => {
      runSearch(q).catch(() => {});
    }, 100);
  });

  searchInput.addEventListener("keydown", async (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    clearTimeout(searchTimer);
    const q = searchInput.value.trim();
    if (!q) return;
    try {
      const items = await runSearch(q);
      if (items.length > 0) {
        searchResults.classList.add("hidden");
        searchInput.value = "";
        searchInput.blur();
        selectNode(items[0].id, { pan: true });
      }
    } catch {}
  });

  mode2dBtn.addEventListener("click", () => setViewMode("2d"));
  modeFloorBtn.addEventListener("click", () => setViewMode("floor"));
  modeCosmosBtn.addEventListener("click", () => setViewMode("cosmos"));

  for (const btn of document.querySelectorAll(".lens-btn[data-links]")) {
    btn.addEventListener("click", () => setLinksMode(btn.dataset.links));
  }

  async function openScanModal() {
    scanStatus.classList.add("hidden");
    scanModal.classList.remove("hidden");
    scanPromptText.value = "Loading Full System Scan prompt...";
    try {
      const data = await apiGet("/api/v1/scan-prompt");
      scanPromptText.value = data.prompt || "";
    } catch {
      scanPromptText.value = "Failed to load scan prompt. Re-authenticate and try again.";
    }
  }

  if (keyBtn) {
    keyBtn.addEventListener("click", () => setLegendOpen(legendPanel.classList.contains("hidden")));
  }
  scanBtn.addEventListener("click", openScanModal);
  scanCloseBtn.addEventListener("click", () => scanModal.classList.add("hidden"));

  scanRescanBtn.addEventListener("click", async () => {
    scanStatus.textContent = "Scanning local sources...";
    scanStatus.className = "pill pill-info";
    scanStatus.classList.remove("hidden");
    try {
      await apiGet("/api/v1/snapshot?refresh=1");
      await loadSnapshot(null);
      scanStatus.textContent = `Rescanned → rev ${state.snapshot.revision} (${state.snapshot.spaces.length} spaces · ${state.snapshot.entities.length} entities)`;
      scanStatus.className = "pill pill-ok";
    } catch {
      scanStatus.textContent = "Rescan failed";
      scanStatus.className = "pill pill-err";
    }
  });

  scanCopyBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(scanPromptText.value);
      scanStatus.textContent = "Full System Scan prompt copied to clipboard";
      scanStatus.className = "pill pill-ok";
      scanStatus.classList.remove("hidden");
    } catch {
      scanPromptText.select();
      scanStatus.textContent = "Selected prompt — press Cmd+C to copy";
      scanStatus.className = "pill pill-warn";
      scanStatus.classList.remove("hidden");
    }
  });

  for (const btn of document.querySelectorAll(".lens-btn[data-lens]")) {
    btn.addEventListener("click", () => {
      for (const b of document.querySelectorAll(".lens-btn[data-lens]")) b.classList.remove("active");
      btn.classList.add("active");
      state.lens = btn.dataset.lens;
      draw();
    });
  }

  document.getElementById("tab-inspect").addEventListener("click", () => setActiveTab("inspect"));
  document.getElementById("tab-failures").addEventListener("click", () => setActiveTab("failures"));
  document.getElementById("tab-coverage").addEventListener("click", () => setActiveTab("coverage"));
  document.getElementById("fit-btn").addEventListener("click", fitView);

  revSelect.addEventListener("change", () => {
    const val = revSelect.value;
    state.pinnedRevision = val ? Number(val) : null;
    loadSnapshot(state.pinnedRevision).catch(() => {});
  });

  window.addEventListener("resize", resizeCanvas);

  let lastFrameMs = performance.now();
  function applySmoothControls(dt) {
    const keys = state.keysDown;
    const boost = keys.has("shift") ? 2.6 : 1.0;

    let inRight = (keys.has("d") || keys.has("arrowright") ? 1 : 0) - (keys.has("a") || keys.has("arrowleft") ? 1 : 0);
    let inFwd = (keys.has("w") || keys.has("arrowup") ? 1 : 0) - (keys.has("s") || keys.has("arrowdown") ? 1 : 0);
    const mag = Math.hypot(inRight, inFwd);
    if (mag > 0) { inRight /= mag; inFwd /= mag; }

    const inUp = (keys.has(" ") ? 1 : 0) - (keys.has("c") ? 1 : 0);
    const inYaw = (keys.has("e") ? 1 : 0) - (keys.has("q") ? 1 : 0);
    const inPitch = (keys.has("r") ? 1 : 0) - (keys.has("t") ? 1 : 0);
    const inZoom = (keys.has("+") || keys.has("=") ? 1 : 0) - (keys.has("-") || keys.has("_") ? 1 : 0);

    const accel = 11.0;
    const damp = Math.exp(-8.0 * dt);
    const lerpK = 1 - Math.exp(-accel * dt);
    const v = state.vel;

    if (is3DMode()) {
      const b = getCameraBasis();
      const speed = 720 * boost;
      const fwdPush = inFwd + inZoom * 0.85;
      const hasMove = inRight !== 0 || fwdPush !== 0 || inUp !== 0;

      const targetVx = (b.fx * fwdPush + b.rx * inRight) * speed;
      const targetVy = (b.fy * fwdPush + inUp) * speed;
      const targetVz = (b.fz * fwdPush + b.rz * inRight) * speed;

      v.x = hasMove ? v.x + (targetVx - v.x) * lerpK : v.x * damp;
      v.y = hasMove ? v.y + (targetVy - v.y) * lerpK : v.y * damp;
      v.z = hasMove ? v.z + (targetVz - v.z) * lerpK : v.z * damp;
      v.yaw = inYaw ? v.yaw + (inYaw * 1.6 * boost - v.yaw) * lerpK : v.yaw * damp;
      v.pitch = inPitch ? v.pitch + (inPitch * 1.2 * boost - v.pitch) * lerpK : v.pitch * damp;

      let moved = false;
      if (Math.hypot(v.x, v.y, v.z) > 1.0) {
        state.cam3d.x += v.x * dt;
        state.cam3d.y += v.y * dt;
        state.cam3d.z += v.z * dt;
        moved = true;
      } else { v.x = 0; v.y = 0; v.z = 0; }
      if (Math.abs(v.yaw) > 0.001 || Math.abs(v.pitch) > 0.001) {
        state.cam3d.yaw += v.yaw * dt;
        state.cam3d.pitch = Math.max(-1.48, Math.min(1.48, state.cam3d.pitch + v.pitch * dt));
        moved = true;
      } else { v.yaw = 0; v.pitch = 0; }
      if (moved) updateHudText();
      return moved;
    }

    const maxSpeed2D = (680 / Math.max(0.2, state.cam2d.zoom)) * boost;
    v.x = inRight ? v.x + (inRight * maxSpeed2D - v.x) * lerpK : v.x * damp;
    v.y = inFwd ? v.y + (-inFwd * maxSpeed2D - v.y) * lerpK : v.y * damp;
    if (inZoom) v.zoom2d += inZoom * Math.max(0.6, state.cam2d.zoom * 1.4) * dt * 5;
    v.zoom2d *= Math.exp(-9.0 * dt);

    let moved = false;
    if (Math.abs(v.x) > 0.5 || Math.abs(v.y) > 0.5) {
      state.cam2d.x += v.x * dt;
      state.cam2d.y += v.y * dt;
      moved = true;
    } else { v.x = 0; v.y = 0; }
    if (Math.abs(v.zoom2d) > 0.002) {
      state.cam2d.zoom = Math.max(0.14, Math.min(2.8, state.cam2d.zoom + v.zoom2d * dt));
      moved = true;
    } else { v.zoom2d = 0; }
    return moved;
  }

  function tick(nowMs) {
    const dt = Math.min(0.05, Math.max(0.001, (nowMs - lastFrameMs) / 1000));
    lastFrameMs = nowMs;

    if (!document.hidden && state.snapshot) {
      let needsDraw = applySmoothControls(dt);
      if (!state.reducedMotion) {
        state.animPhase += dt;
        needsDraw = true;
      }
      if (state.flyTarget) {
        const k = 1 - Math.exp(-7.5 * dt);
        if (state.flyTarget.mode === state.viewMode && is3DMode()) {
          state.cam3d.x += (state.flyTarget.x - state.cam3d.x) * k;
          state.cam3d.y += (state.flyTarget.y - state.cam3d.y) * k;
          state.cam3d.z += (state.flyTarget.z - state.cam3d.z) * k;
          state.cam3d.yaw += (state.flyTarget.yaw - state.cam3d.yaw) * k;
          state.cam3d.pitch += (state.flyTarget.pitch - state.cam3d.pitch) * k;
          needsDraw = true;
          updateHudText();
          if (Math.hypot(state.flyTarget.x - state.cam3d.x, state.flyTarget.y - state.cam3d.y, state.flyTarget.z - state.cam3d.z) < 3.0) {
            state.flyTarget = null;
          }
        } else if (state.flyTarget.mode === "2d" && state.viewMode === "2d") {
          state.cam2d.x += (state.flyTarget.x - state.cam2d.x) * k;
          state.cam2d.y += (state.flyTarget.y - state.cam2d.y) * k;
          state.cam2d.zoom += (state.flyTarget.zoom - state.cam2d.zoom) * k;
          needsDraw = true;
          if (Math.hypot(state.flyTarget.x - state.cam2d.x, state.flyTarget.y - state.cam2d.y) < 1.5) {
            state.flyTarget = null;
          }
        }
      }
      if (needsDraw) draw();
    }
    requestAnimationFrame(tick);
  }

  async function bootstrap() {
    const status = await fetch("/auth/status", { credentials: "same-origin" }).then((r) => r.json());
    if (!status.authenticated) {
      showAuth();
      return;
    }
    hideAuth();
    await loadSnapshot(null);
    connectSSE();
    requestAnimationFrame(tick);
  }

  bootstrap().catch(() => showAuth());
})();
