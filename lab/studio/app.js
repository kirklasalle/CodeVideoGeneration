// CodeVideo Studio v0.6.0 — Hardened Zero-Dependency ES Module UI Controller

const CSRF_TOKEN = document.querySelector('meta[name="cvg-csrf"]')?.content || "";

const state = {
  step: 1,
  artifacts: [],
  editedIr: null,
  jobId: null,
  jobData: null,
  selectedKfIdx: 0,
  lastCritic: null,
  pollTimer: null,
  vlmStatus: { ollama: { online: false, models: [] }, llamacpp: { online: false, models: [] } },
  gpuInfo: null,
  ffmpegCaps: null,
};

const $ = (id) => document.getElementById(id);
const fmtBytes = (b) => b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(1)} KB` : `${(b / 1048576).toFixed(2)} MB`;
const announce = (msg) => { $("live-region").textContent = msg; };

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, val] of Object.entries(attrs)) {
    if (val === undefined || val === null || val === false) continue;
    if (key === "className") node.className = String(val);
    else if (key === "textContent") node.textContent = String(val);
    else if (key === "disabled") node.disabled = Boolean(val);
    else if (key.startsWith("data-") || key.startsWith("aria-") || key === "role" || key === "title" || key === "type" || key === "src" || key === "alt" || key === "value") {
      node.setAttribute(key, val === true ? "" : String(val));
    }
  }
  for (const child of children) {
    if (child === undefined || child === null || child === false) continue;
    if (typeof child === "string" || typeof child === "number") {
      node.appendChild(document.createTextNode(String(child)));
    } else {
      node.appendChild(child);
    }
  }
  return node;
}

function safeKeyframeUrl(url) {
  return typeof url === "string" && url.startsWith("/keyframes/") ? url : "";
}

function safeMediaUrl(url) {
  return typeof url === "string" && url.startsWith("/media/") ? url : "";
}

function syncOutputFilenameExt() {
  const fmt = $("opt-format").value;
  const ext = fmt === "avi_raw" ? ".avi" : fmt === "mkv_av1" ? ".mkv" : ".mp4";
  const cur = $("opt-output").value.trim() || `studio_film${ext}`;
  const stem = cur.replace(/\.(avi|mp4|mkv)$/i, "") || "studio_film";
  $("opt-output").value = `${stem}${ext}`;
}

// ---------------------------------------------------------------------------
// Theme (Dark / Light) & UI Scale (Compact / Comfortable / Large)
// ---------------------------------------------------------------------------

function applyTheme(theme) {
  const next = theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("cvg_theme", next);
  const btn = $("theme-toggle");
  const isLight = next === "light";
  btn.setAttribute("aria-pressed", String(isLight));
  btn.setAttribute("aria-label", isLight ? "Switch to dark mode" : "Switch to light mode");
  $("theme-icon").textContent = isLight ? "☾" : "☀";
  $("theme-label").textContent = isLight ? "Dark" : "Light";
}

function applyScale(scale) {
  const allowed = ["compact", "comfortable", "large"];
  const next = allowed.includes(scale) ? scale : "comfortable";
  document.documentElement.dataset.scale = next;
  localStorage.setItem("cvg_scale", next);
  document.querySelectorAll("[data-scale-btn]").forEach((b) => {
    const active = b.dataset.scaleBtn === next;
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });
}

// ---------------------------------------------------------------------------
// Step Navigation
// ---------------------------------------------------------------------------

function goToStep(stepNum) {
  state.step = Math.max(1, Math.min(4, Number(stepNum)));
  document.querySelectorAll(".step-btn").forEach((b) => {
    const active = Number(b.dataset.step) === state.step;
    b.classList.toggle("active", active);
    if (active) b.setAttribute("aria-current", "step");
    else b.removeAttribute("aria-current");
  });
  document.querySelectorAll(".step-panel").forEach((p) => {
    p.classList.toggle("active", Number(p.dataset.panel) === state.step);
  });
  if (state.step === 3) renderPreflight();
  renderInspector();
  announce(`Step ${state.step} of 4`);
}

// ---------------------------------------------------------------------------
// API Helpers
// ---------------------------------------------------------------------------

async function apiJson(url, opts = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...(opts.headers || {}),
  };
  if ((opts.method || "GET").toUpperCase() === "POST" && CSRF_TOKEN) {
    headers["X-CSRF-Token"] = CSRF_TOKEN;
  }
  const res = await fetch(url, { ...opts, headers });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

async function refreshHealth() {
  try {
    const h = await apiJson("/api/health");
    state.gpuInfo = h.gpu;
    state.ffmpegCaps = h.ffmpeg || null;
    if (state.ffmpegCaps && !state.ffmpegCaps.available && $("opt-format").value !== "avi_raw") {
      $("opt-format").value = "avi_raw";
      syncOutputFilenameExt();
    }
    const pill = $("gpu-pill");
    pill.classList.toggle("online", h.rust_ready);
    const ffTag = state.ffmpegCaps?.available
      ? (state.ffmpegCaps.h264_nvenc ? " · NVENC" : " · x264")
      : "";
    $("gpu-pill-text").textContent = h.gpu.available
      ? `${h.gpu.name.replace("NVIDIA GeForce ", "")} · ${h.gpu.vram_used_mib}/${h.gpu.vram_total_mib} MiB${ffTag}`
      : `CPU Mode${ffTag}`;
  } catch {
    $("gpu-pill-text").textContent = "Server offline";
  }
}

function setStatusPill(pillEl, online, labelText) {
  pillEl.classList.toggle("online", Boolean(online));
  pillEl.replaceChildren(
    el("span", { className: "status-dot" }),
    document.createTextNode(labelText)
  );
}

async function refreshVlmProbe() {
  try {
    const data = await apiJson("/api/vlm/probe");
    state.vlmStatus = data;
    setStatusPill(
      $("pill-ollama"),
      data.ollama.online,
      `Ollama :11434 ${data.ollama.online ? `(${data.ollama.models.length})` : "(off)"}`
    );
    setStatusPill(
      $("pill-llamacpp"),
      data.llamacpp.online,
      `llama.cpp :8080 ${data.llamacpp.online ? "(online)" : "(off)"}`
    );

    const dl = $("vlm-model-list");
    const models = new Set([
      "qwen3-vl:2b",
      "moondream:latest",
      "ibm/granite-docling:latest",
      ...data.ollama.models,
      ...data.llamacpp.models,
    ]);
    const opts = [];
    models.forEach((m) => {
      if (!m) return;
      opts.push(el("option", { value: m }));
    });
    dl.replaceChildren(...opts);
  } catch {
    // ignore transient probe errors
  }
}

// ---------------------------------------------------------------------------
// Step 1: Artifacts
// ---------------------------------------------------------------------------

function renderArtifacts() {
  const list = $("artifact-list");
  $("artifact-count").textContent = String(state.artifacts.length);
  $("artifact-empty").hidden = state.artifacts.length > 0;
  $("btn-clear-artifacts").hidden = state.artifacts.length === 0;

  const items = state.artifacts.map((a, idx) =>
    el("li", { className: "artifact-item" }, [
      el("div", { className: "artifact-meta" }, [
        el("span", { className: `kind-pill kind-${a.kind}`, textContent: a.kind }),
        el("span", { className: "artifact-name", title: a.path, textContent: a.name }),
        el("span", { className: "artifact-size", textContent: fmtBytes(a.size_bytes) }),
      ]),
      el("div", { className: "artifact-actions" }, [
        el("button", {
          type: "button",
          className: "btn btn-ghost btn-sm",
          "data-move": `${idx}:-1`,
          disabled: idx === 0,
          "aria-label": "Move up",
          textContent: "↑",
        }),
        el("button", {
          type: "button",
          className: "btn btn-ghost btn-sm",
          "data-move": `${idx}:1`,
          disabled: idx === state.artifacts.length - 1,
          "aria-label": "Move down",
          textContent: "↓",
        }),
        el("button", {
          type: "button",
          className: "btn btn-ghost btn-sm",
          "data-rm": String(idx),
          "aria-label": `Remove ${a.name}`,
          textContent: "✕",
        }),
      ]),
    ])
  );
  list.replaceChildren(...items);
  renderInspector();
}

async function uploadFiles(fileList) {
  for (const file of fileList) {
    try {
      const buf = await file.arrayBuffer();
      const headers = {
        "X-Filename": encodeURIComponent(file.name),
        "Content-Type": "application/octet-stream",
      };
      if (CSRF_TOKEN) headers["X-CSRF-Token"] = CSRF_TOKEN;
      const res = await fetch("/api/artifacts/upload", {
        method: "POST",
        headers,
        body: buf,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Upload failed");
      state.artifacts.push(data);
    } catch (err) {
      announce(`Upload error: ${err.message}`);
    }
  }
  state.editedIr = null;
  renderArtifacts();
}

function getSettings() {
  const backend = $("vlm-backend").value;
  return {
    title: $("film-title").value.trim() || "Universal Artifact Film",
    width: Number($("opt-width").value) || 640,
    height: Number($("opt-height").value) || 360,
    fps: Number($("opt-fps").value) || 30,
    samples: Number($("opt-samples").value) || 2,
    act_duration_s: Number($("opt-act-dur").value) || 2.4,
    output_format: $("opt-format").value || "mp4_h264",
    audio_mode: $("opt-audio-mode").value || "mix",
    output_name: $("opt-output").value.trim() || "studio_film.mp4",
    vlm: backend === "none" ? null : {
      backend,
      model: $("vlm-model").value.trim() || "qwen3-vl:2b",
      num_ctx: Number($("vlm-num-ctx").value) || 2048,
      max_dim: Number($("vlm-max-dim").value) || 640,
    },
  };
}

// ---------------------------------------------------------------------------
// Step 3: Preflight & Render Pipeline
// ---------------------------------------------------------------------------

function makeStat(label, value) {
  return el("div", { className: "summary-stat" }, [
    el("span", { textContent: label }),
    el("strong", { textContent: value }),
  ]);
}

function renderPreflight() {
  const s = getSettings();
  const actDur = Number(state.editedIr?.act_duration_s) || s.act_duration_s;
  const acts = state.editedIr ? state.editedIr.acts.length : state.artifacts.length + (state.artifacts.length ? 1 : 0);
  const estDur = (acts * actDur).toFixed(1);
  const vlmTxt = s.vlm ? `${s.vlm.backend} (${s.vlm.model})` : "Off (pure code)";
  $("preflight-card").replaceChildren(
    makeStat("Artifacts", String(state.artifacts.length)),
    makeStat("Total Acts", `${acts} (${estDur}s)`),
    makeStat("Output", `${s.width}×${s.height} @ ${s.fps} fps`),
    makeStat("Format", s.output_format.replace("_", " ").toUpperCase()),
    makeStat("Audio Mode", s.audio_mode.toUpperCase()),
    makeStat("Shutter Blur", `${s.samples}× Linear HDR`),
    makeStat("Local VLM", vlmTxt)
  );
}

async function startRender() {
  if (!state.editedIr && state.artifacts.length === 0) {
    announce("Add at least one artifact in Step 1 first.");
    goToStep(1);
    return;
  }
  const s = getSettings();
  const payload = {
    ...s,
    paths: state.artifacts.map((a) => a.path),
    scene_ir: state.editedIr || undefined,
  };
  $("btn-render").disabled = true;
  $("btn-to-review").disabled = true;
  $("verify-badges").hidden = true;
  $("render-state-label").textContent = "Starting pipeline…";
  $("render-log").textContent = "Submitting render job…\n";

  try {
    const res = await apiJson("/api/render", { method: "POST", body: JSON.stringify(payload) });
    state.jobId = res.job_id;
    clearInterval(state.pollTimer);
    state.pollTimer = setInterval(pollRender, 350);
    await pollRender();
  } catch (err) {
    $("btn-render").disabled = false;
    $("render-state-label").textContent = `Error: ${err.message}`;
  }
}

async function pollRender() {
  if (!state.jobId) return;
  try {
    const job = await apiJson(`/api/render/status?job_id=${encodeURIComponent(state.jobId)}`);
    state.jobData = job;

    const pct = Math.max(0, Math.min(100, job.progress || 0));
    $("progress-fill").style.width = `${pct}%`;
    $("progress-bar-wrap").setAttribute("aria-valuenow", String(pct));
    $("progress-pct").textContent = `${pct}%`;
    $("progress-stage").textContent = `Stage: ${job.stage} (${job.elapsed_s}s)`;
    $("render-log").textContent = (job.logs || []).join("\n");
    $("render-log").scrollTop = $("render-log").scrollHeight;

    const order = ["ingest", "render", "verify", "keyframes", "done"];
    const curIdx = order.indexOf(job.stage);
    document.querySelectorAll(".pipe-item").forEach((node) => {
      const idx = order.indexOf(node.dataset.stage);
      node.classList.toggle("done", job.status === "completed" || idx < curIdx);
      node.classList.toggle("active", job.status === "running" && idx === curIdx);
    });

    if (job.status === "completed") {
      clearInterval(state.pollTimer);
      $("btn-render").disabled = false;
      $("btn-to-review").disabled = false;
      $("render-state-label").textContent = `Complete in ${job.elapsed_s}s · ${job.render_fps || "—"} fps · ${job.file_size_mb} MB`;
      const badgesEl = $("verify-badges");
      badgesEl.hidden = false;
      const badgeNodes = [
        el("span", {
          className: "badge badge-ok",
          textContent: `A/V Sync: ${job.av_sync_ms != null ? job.av_sync_ms.toFixed(2) : "0.00"} ms`,
        }),
      ];
      if (job.codec_used) {
        badgeNodes.push(el("span", { className: "badge badge-ok", textContent: `Codec: ${job.codec_used}` }));
      }
      if (job.idx1_entries != null) {
        badgeNodes.push(el("span", { className: "badge badge-ok", textContent: `idx1: ${job.idx1_entries} entries` }));
      }
      if (job.determinism_ok) {
        badgeNodes.push(el("span", { className: "badge badge-ok", textContent: "Bit-Exact Verified" }));
      }
      badgesEl.replaceChildren(...badgeNodes);
      const previewCard = $("video-preview-card");
      const videoEl = $("studio-video-player");
      const mUrl = safeMediaUrl(job.media_url);
      if (mUrl && mUrl.toLowerCase().endsWith(".mp4")) {
        previewCard.hidden = false;
        videoEl.setAttribute("src", `${mUrl}?t=${Date.now()}`);
      } else {
        previewCard.hidden = true;
        videoEl.removeAttribute("src");
      }
      $("ff-h264").textContent = job.ffmpeg_h264;
      $("ff-av1").textContent = job.ffmpeg_av1;
      state.selectedKfIdx = 0;
      state.lastCritic = null;
      renderFilmstrip();
      renderInspector();
      refreshHealth();
      announce("Video compilation complete and verified.");
    } else if (job.status === "error") {
      clearInterval(state.pollTimer);
      $("btn-render").disabled = false;
      $("render-state-label").textContent = `Failed: ${job.error}`;
      announce(`Render failed: ${job.error}`);
    }
  } catch {
    // Retry on next poll tick
  }
}

// ---------------------------------------------------------------------------
// Step 4: Filmstrip & Right Inspector
// ---------------------------------------------------------------------------

function renderFilmstrip() {
  const strip = $("filmstrip");
  const kfs = state.jobData?.keyframes || [];
  if (!kfs.length) {
    strip.replaceChildren(
      el("p", {
        className: "muted small",
        textContent: "Render a video in Step 3 to generate act keyframe previews.",
      })
    );
    return;
  }
  const nodes = kfs.map((kf, idx) => {
    const active = idx === state.selectedKfIdx;
    const btn = el(
      "button",
      {
        type: "button",
        className: `thumb-card ${active ? "active" : ""}`,
        role: "option",
        "aria-selected": String(active),
      },
      [
        el("img", { src: safeKeyframeUrl(kf.url), alt: `Act ${kf.act}: ${kf.title}` }),
        el("div", { className: "thumb-meta" }, [
          el("span", { className: `kind-pill kind-${kf.kind}`, textContent: kf.kind }),
          el("span", { textContent: `${kf.timestamp_s}s` }),
        ]),
      ]
    );
    btn.addEventListener("click", () => {
      state.selectedKfIdx = idx;
      state.lastCritic = null;
      renderFilmstrip();
      renderInspector();
    });
    return btn;
  });
  strip.replaceChildren(...nodes);
}

function makeMetaCell(label, value) {
  return el("div", { className: "meta-cell" }, [
    el("span", { textContent: label }),
    el("strong", { textContent: value }),
  ]);
}

function renderInspector() {
  const kicker = $("inspector-kicker");
  const title = $("inspector-title");
  const body = $("inspector-body");

  if (state.step === 4 && state.jobData?.keyframes?.length) {
    const kf = state.jobData.keyframes[state.selectedKfIdx] || state.jobData.keyframes[0];
    kicker.textContent = `KEYFRAME INSPECTOR · ACT ${kf.act}/${state.jobData.keyframes.length}`;
    title.textContent = kf.title;

    const children = [
      el("img", { className: "preview-frame", src: safeKeyframeUrl(kf.url), alt: kf.title }),
      el("div", { className: "meta-grid" }, [
        makeMetaCell("Kind", String(kf.kind || "").toUpperCase()),
        makeMetaCell("Timestamp", `${kf.timestamp_s}s (frame ${kf.frame_idx})`),
        makeMetaCell("Output Size", `${state.jobData.file_size_mb} MB`),
        makeMetaCell(
          "A/V Sync",
          `${state.jobData.av_sync_ms != null ? state.jobData.av_sync_ms.toFixed(4) : "0.0000"} ms`
        ),
      ]),
    ];

    if (state.lastCritic) {
      const box = el("div", { className: "critic-box" }, [
        el("strong", {
          textContent: `VLM Critique (${state.lastCritic.backend} · ${state.lastCritic.eval_tps} tok/s · ${state.lastCritic.vram_used_mib} MiB):`,
        }),
        el("p", { textContent: state.lastCritic.text }),
      ]);
      box.style.marginTop = "14px";
      box.lastChild.style.margin = "6px 0 0";
      children.push(box);
    }
    body.replaceChildren(...children);
    return;
  }

  kicker.textContent = "LIVE STORYBOARD";
  title.textContent = `${state.artifacts.length ? state.artifacts.length + 1 : 0} Planned Act(s)`;
  if (!state.artifacts.length) {
    body.replaceChildren(
      el("p", {
        className: "empty-note muted",
        textContent: "Add artifacts in Step 1 to see your deterministic act storyboard here.",
      })
    );
    return;
  }
  const s = getSettings();
  const actDur = Number(state.editedIr?.act_duration_s) || s.act_duration_s;
  const cards = [
    el("div", { className: "story-card" }, [
      el("div", { className: "story-top" }, [
        el("span", { className: "kind-pill kind-overview", textContent: "overview" }),
        el("span", { className: "muted small", textContent: `${actDur}s` }),
      ]),
      el("div", { className: "story-title", textContent: s.title }),
    ]),
    ...state.artifacts.map((a, i) =>
      el("div", { className: "story-card" }, [
        el("div", { className: "story-top" }, [
          el("span", { className: `kind-pill kind-${a.kind}`, textContent: a.kind }),
          el("span", { className: "muted small", textContent: `Act ${i + 2} · ${actDur}s` }),
        ]),
        el("div", { className: "story-title", textContent: a.name }),
      ])
    ),
  ];
  body.replaceChildren(el("div", { className: "storyboard-list" }, cards));
}

// ---------------------------------------------------------------------------
// Draggable & Keyboard-Accessible Split-Pane Resizer
// ---------------------------------------------------------------------------

function initResizer() {
  const resizer = $("pane-resizer");
  const root = document.documentElement;
  let splitPct = Number(localStorage.getItem("cvg_split_pct")) || 40;
  const setSplit = (pct) => {
    splitPct = Math.max(24, Math.min(58, pct));
    root.style.setProperty("--split-right", `${splitPct}%`);
    localStorage.setItem("cvg_split_pct", String(splitPct));
  };
  setSplit(splitPct);

  let dragging = false;
  resizer.addEventListener("pointerdown", (e) => {
    dragging = true;
    resizer.setPointerCapture(e.pointerId);
  });
  resizer.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const rect = $("workspace").getBoundingClientRect();
    const rightPct = ((rect.right - e.clientX) / Math.max(rect.width, 1)) * 100;
    setSplit(rightPct);
  });
  resizer.addEventListener("pointerup", () => { dragging = false; });
  resizer.addEventListener("dblclick", () => setSplit(40));
  resizer.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") setSplit(splitPct + 3);
    if (e.key === "ArrowRight") setSplit(splitPct - 3);
  });
}

// ---------------------------------------------------------------------------
// Event Wiring
// ---------------------------------------------------------------------------

function init() {
  applyTheme(localStorage.getItem("cvg_theme") || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
  applyScale(localStorage.getItem("cvg_scale") || "comfortable");
  initResizer();
  refreshHealth();
  refreshVlmProbe();

  $("theme-toggle").addEventListener("click", () => {
    applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
  document.querySelectorAll("[data-scale-btn]").forEach((b) => {
    b.addEventListener("click", () => applyScale(b.dataset.scaleBtn));
  });
  document.querySelectorAll(".step-btn, [data-goto]").forEach((b) => {
    b.addEventListener("click", () => goToStep(b.dataset.step || b.dataset.goto));
  });

  // Step 1 drag/drop & buttons
  const dz = $("dropzone");
  ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("dragover"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("dragover"); }));
  dz.addEventListener("drop", (e) => { if (e.dataTransfer?.files?.length) uploadFiles(e.dataTransfer.files); });
  $("file-input").addEventListener("change", (e) => { if (e.target.files?.length) uploadFiles(e.target.files); e.target.value = ""; });

  $("btn-load-samples").addEventListener("click", async () => {
    const data = await apiJson("/api/artifacts/samples", { method: "POST", body: "{}" });
    state.artifacts = data.artifacts || [];
    state.editedIr = null;
    renderArtifacts();
    announce(`Loaded ${state.artifacts.length} sample artifacts.`);
  });
  $("btn-add-path").addEventListener("click", async () => {
    const raw = $("local-path-input").value.trim();
    if (!raw) return;
    try {
      const data = await apiJson("/api/artifacts/from-paths", { method: "POST", body: JSON.stringify({ paths: [raw] }) });
      state.artifacts.push(...(data.artifacts || []));
      $("local-path-input").value = "";
      state.editedIr = null;
      renderArtifacts();
    } catch (err) {
      announce(err.message);
    }
  });
  $("btn-clear-artifacts").addEventListener("click", () => { state.artifacts = []; state.editedIr = null; renderArtifacts(); });
  $("artifact-list").addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    if (btn.dataset.rm != null) {
      state.artifacts.splice(Number(btn.dataset.rm), 1);
      state.editedIr = null;
      renderArtifacts();
    } else if (btn.dataset.move) {
      const [iStr, dStr] = btn.dataset.move.split(":");
      const i = Number(iStr), j = i + Number(dStr);
      if (j >= 0 && j < state.artifacts.length) {
        [state.artifacts[i], state.artifacts[j]] = [state.artifacts[j], state.artifacts[i]];
        state.editedIr = null;
        renderArtifacts();
      }
    }
  });

  // Step 2 controls
  document.querySelectorAll(".preset-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".preset-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      $("opt-width").value = b.dataset.w;
      $("opt-height").value = b.dataset.h;
    });
  });
  $("opt-format").addEventListener("change", syncOutputFilenameExt);
  $("opt-act-dur").addEventListener("input", () => {
    $("act-dur-val").textContent = `${Number($("opt-act-dur").value).toFixed(1)}s`;
    renderInspector();
  });
  $("film-title").addEventListener("input", renderInspector);
  $("btn-probe-vlm").addEventListener("click", refreshVlmProbe);

  $("btn-preview-ir").addEventListener("click", async () => {
    if (!state.artifacts.length) { announce("Add artifacts in Step 1 first."); return; }
    try {
      const s = getSettings();
      const data = await apiJson("/api/compile-ir", { method: "POST", body: JSON.stringify({ ...s, paths: state.artifacts.map((a) => a.path) }) });
      state.editedIr = data.scene_ir;
      $("ir-editor").value = JSON.stringify(data.scene_ir, null, 2);
      announce("Canonical Scene IR compiled.");
    } catch (err) {
      announce(err.message);
    }
  });
  $("btn-clear-ir-edit").addEventListener("click", () => { state.editedIr = null; $("ir-editor").value = ""; });
  $("ir-editor").addEventListener("change", () => {
    const raw = $("ir-editor").value.trim();
    if (!raw) { state.editedIr = null; return; }
    try { state.editedIr = JSON.parse(raw); } catch { announce("Invalid JSON in IR editor."); }
  });

  // Step 3 & 4 actions
  $("btn-render").addEventListener("click", startRender);
  $("btn-run-critic").addEventListener("click", async () => {
    const kf = state.jobData?.keyframes?.[state.selectedKfIdx];
    if (!kf) return;
    const chosen = $("vlm-backend").value === "none" ? "auto" : $("vlm-backend").value;
    $("critic-result").textContent = `Running local VLM visual critic (${chosen})…`;
    $("btn-run-critic").disabled = true;
    try {
      const res = await apiJson("/api/critic", {
        method: "POST",
        body: JSON.stringify({
          keyframe_path: kf.path,
          backend: chosen,
          model: $("vlm-model").value.trim() || "qwen3-vl:2b",
          num_ctx: Number($("vlm-num-ctx").value) || 2048,
          max_dim: Number($("vlm-max-dim").value) || 640,
        }),
      });
      state.lastCritic = res;
      const pEl = el("p", { textContent: res.text });
      pEl.style.margin = "6px 0 0";
      $("critic-result").replaceChildren(
        el("strong", {
          textContent: `${res.backend.toUpperCase()} · ${res.model} · ${res.eval_tps} tok/s · ${res.wall_s}s · ${res.vram_used_mib} MiB`,
        }),
        pEl
      );
      renderInspector();
      refreshHealth();
    } catch (err) {
      $("critic-result").textContent = `Critic error: ${err.message}`;
    } finally {
      $("btn-run-critic").disabled = false;
    }
  });
  $("btn-play-avi").addEventListener("click", () => {
    if (state.jobData?.output_path) {
      apiJson("/api/system/open", {
        method: "POST",
        body: JSON.stringify({ target: "file", path: state.jobData.output_path }),
      });
    }
  });
  $("btn-open-folder").addEventListener("click", () => {
    apiJson("/api/system/open", {
      method: "POST",
      body: JSON.stringify({ target: "folder", path: state.jobData?.output_path || "" }),
    });
  });
  document.querySelectorAll("[data-copy]").forEach((b) => {
    b.addEventListener("click", async () => {
      const txt = $(b.dataset.copy)?.textContent || "";
      if (txt && txt !== "—") {
        await navigator.clipboard.writeText(txt);
        const orig = b.textContent;
        b.textContent = "Copied!";
        setTimeout(() => { b.textContent = orig; }, 1200);
      }
    });
  });

  // Keyboard shortcuts: Alt+1..4 step nav
  window.addEventListener("keydown", (e) => {
    if (e.altKey && ["1", "2", "3", "4"].includes(e.key)) {
      e.preventDefault();
      goToStep(Number(e.key));
    }
  });

  renderArtifacts();
}

init();
