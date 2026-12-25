// CodeVideo Studio v0.9.0 — Hardened Zero-Dependency Tri-Profile & Smart Project Library Controller

const CSRF_TOKEN = document.querySelector('meta[name="cvg-csrf"]')?.content || "";

const state = {
  profile: "slides", // "slides" | "animation_2d" | "video_production"
  step: 1,
  inspectorTab: "preview", // "preview" | "project"
  // Project Management state
  activeProject: null,
  projectsList: [],
  projectFilterProfile: "",
  projectDirty: false,
  autoSaveTimer: null,
  confirmDeleteId: null,
  // Slides state
  artifacts: [],
  editedIr: null,
  // Story / Cinema state (Profiles 2 & 3)
  catalog: null,
  storyWidth: 640,
  storyHeight: 360,
  storyProtImagePath: "",
  storyProtPreviewDataUrl: "",
  storyVoiceSamplePath: "",
  storyScoreAudioPath: "",
  storyImageStyle: "don_bluth_cel",
  storyAnimStyle: "parallax_25d",
  storyEditedIr: null,
  // Shared job / telemetry state
  jobId: null,
  jobData: null,
  traceViewMode: false,
  selectedKfIdx: 0,
  lastCritic: null,
  pollTimer: null,
  vlmStatus: { ollama: { online: false, models: [] }, llamacpp: { online: false, models: [] } },
  gpuInfo: null,
  ffmpegCaps: null,
  localVoice: null,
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
// Profile Switcher (Animated Slides / 2D Animation / True Video Production)
// ---------------------------------------------------------------------------

function isStoryProfile() {
  return state.profile === "animation_2d" || state.profile === "video_production";
}

function updatePipelineStageLabels() {
  const wrap = $("pipeline-stages");
  if (!wrap) return;
  const stages = isStoryProfile()
    ? [
        ["ingest", "1. StoryIR"],
        ["voice", "2. Local Voice"],
        ["render", "3. 2.5D Render"],
        ["verify", "4. Verify MP4"],
      ]
    : [
        ["ingest", "1. Ingest & IR"],
        ["render", "2. Rust HD Render"],
        ["verify", "3. Verify AVI"],
        ["keyframes", "4. Keyframes"],
      ];
  wrap.replaceChildren(
    ...stages.map(([st, label]) => el("div", { className: "pipe-item", "data-stage": st, textContent: label }))
  );
}

function applyProfile(profile) {
  const allowed = ["slides", "animation_2d", "video_production"];
  state.profile = allowed.includes(profile) ? profile : "slides";
  localStorage.setItem("cvg_profile", state.profile);

  document.querySelectorAll("[data-profile]").forEach((btn) => {
    const active = btn.dataset.profile === state.profile;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });

  const storyMode = isStoryProfile();
  $("slides-step1").hidden = storyMode;
  $("slides-step2").hidden = storyMode;
  $("story-step1").hidden = !storyMode;
  $("story-step2").hidden = !storyMode;

  if (storyMode) {
    const is2d = state.profile === "animation_2d";
    $("story-2d-styles-card").hidden = !is2d;
    $("story-cinema-look-card").hidden = is2d;
    $("h-story-step-1").textContent = is2d
      ? "Protagonist, Story & Dialogue (2D Animation)"
      : "Protagonist, Story & Dialogue (Cinema)";
    $("story-step-1-desc").textContent = is2d
      ? "Upload a protagonist image, pick a 2D image & animation style, and add dialogue. Defaults to fast Local 2.5D parallax."
      : "Provide 1 protagonist image, story/action, and dialogue. Renders voiced Local 2.5D previz today; plug in Colab/Cloud GPU for photorealistic I2V.";
    $("step3-desc").textContent =
      "Local 2.5D engine synthesizes dialogue audio first, locks exact shot timing, renders 3-plane parallax via FFmpeg, and extracts keyframes.";
    $("btn-step1-next").textContent = is2d ? "Next: Style & Compute →" : "Next: Look & Compute →";
    $("btn-download-ir").setAttribute("href", "/api/story/ir/download");
    $("btn-download-ir").setAttribute("download", "story_ir.json");
    $("btn-download-ir").textContent = "Download Story IR";
  } else {
    $("step3-desc").textContent =
      "Zero-crate native Rust HD backend renders all acts in parallel, verifies binary A/V sync, and extracts keyframes.";
    $("btn-step1-next").textContent = "Next: Direct & VLM →";
    $("btn-download-ir").setAttribute("href", "/api/ir/download");
    $("btn-download-ir").setAttribute("download", "scene_ir.json");
    $("btn-download-ir").textContent = "Download Scene IR";
  }

  updatePipelineStageLabels();
  if (state.step === 3) renderPreflight();
  renderInspector();
}

function getStoryPayload() {
  return {
    profile: state.profile === "slides" ? "animation_2d" : state.profile,
    title: $("story-title").value.trim() || "Untitled CVG Film",
    compute_backend: $("story-backend").value || "local",
    width: state.storyWidth,
    height: state.storyHeight,
    fps: Number($("story-fps").value) || 24,
    subtitles: Boolean($("story-subtitles").checked),
    output_format: $("story-format").value || "mp4_h264",
    output_name: $("story-output-name").value.trim() || "cinema_film.mp4",
    image_style: state.storyImageStyle || "don_bluth_cel",
    animation_style: state.storyAnimStyle || "parallax_25d",
    cinema_look: $("story-cinema-look").value || "natural_35mm",
    lipsync_mode: $("story-lipsync-mode").value || "auto",
    protagonist: {
      name: $("story-prot-name").value.trim() || "Protagonist",
      species_type: $("story-species").value || "anthropomorphic",
      voice_preset: $("story-voice-preset").value || "hero_baritone",
      image_path: state.storyProtImagePath || "",
      voice_sample_path: state.storyVoiceSamplePath || "",
    },
    score_audio_path: state.storyScoreAudioPath || "",
    story_text: $("story-text").value,
    dialogue_text: $("story-dialogue").value,
  };
}

function renderStyleCardGrid(containerId, items, activeId, onPick) {
  const wrap = $(containerId);
  if (!wrap) return;
  const nodes = (items || []).map((item) => {
    const isAct = item.id === activeId;
    const kids = [];
    if (item.palette) {
      kids.push(
        el("div", { className: "style-swatch-row" }, [
          el("span", { className: "style-swatch" }),
          el("span", { className: "style-swatch" }),
          el("span", { className: "style-swatch" }),
        ])
      );
      const sw = kids[0].children;
      sw[0].style.background = item.palette.bg_top;
      sw[1].style.background = item.palette.accent;
      sw[2].style.background = item.palette.rim;
    }
    const badge = item.default ? " (Default)" : item.local_ready === false ? " (GPU Phase 3+)" : "";
    kids.push(el("span", { className: "style-card-title", textContent: `${item.label}${badge}` }));
    kids.push(el("span", { className: "style-card-desc", textContent: item.description }));
    const card = el(
      "button",
      {
        type: "button",
        className: `style-card ${isAct ? "active" : ""}`,
        role: "radio",
        "aria-checked": String(isAct),
      },
      kids
    );
    card.addEventListener("click", () => onPick(item.id));
    return card;
  });
  wrap.replaceChildren(...nodes);
}

function updateBackendNote() {
  const sel = $("story-backend");
  const note = $("story-backend-note");
  if (!sel || !note) return;
  const bid = sel.value || "local";
  const entry = (state.catalog?.compute_backends || []).find((b) => b.id === bid);
  if (!entry) {
    note.textContent = "Local PC — 2.5D Animation & Local Voice runs 100% locally today.";
  } else {
    note.textContent = bid === "local"
      ? `Active: ${entry.description}`
      : `${entry.label}: ${entry.description} Falls back to Local 2.5D if unconfigured.`;
  }
  renderProviderPanel();
}

async function refreshProviderStatus() {
  try {
    const data = await apiJson("/api/providers/status");
    state.providersStatus = data.providers || {};
    renderProviderPanel();
  } catch {
    // non-fatal
  }
}

function renderProviderPanel() {
  const panel = $("provider-config-panel");
  if (!panel) return;
  const bid = $("story-backend")?.value || "local";
  if (bid === "local") {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  const isWorker = bid === "colab" || bid === "remote";
  $("provider-worker-fields").hidden = !isWorker;
  $("provider-cloud-fields").hidden = isWorker;
  const st = (state.providersStatus || {})[bid] || {};
  if (isWorker) {
    $("prov-worker-url").value = st.worker_url || "";
    $("prov-worker-token").value = "";
    $("prov-token-hint").textContent = st.has_token ? `(saved ${st.token_hint})` : "(not set)";
  } else {
    $("prov-api-key").value = "";
    $("prov-key-hint").textContent = st.has_token ? `(saved ${st.token_hint})` : "(not set)";
    $("prov-video-model").value = st.models?.video || "";
  }
  $("provider-test-status").textContent = st.configured ? `Configured (${st.source})` : "Not configured yet";
}

async function loadStoryCatalog() {
  try {
    const cat = await apiJson("/api/story/catalog");
    state.catalog = cat;
    state.localVoice = cat.local_voice || null;

    $("story-backend").replaceChildren(
      ...(cat.compute_backends || []).map((b) => {
        const opt = el("option", { value: b.id, textContent: b.ready ? b.label : `${b.label} [${b.phase}]` });
        if (b.id === (cat.default_compute_backend || "local")) opt.selected = true;
        return opt;
      })
    );
    $("story-voice-preset").replaceChildren(
      ...(cat.voice_presets || []).map((v) => {
        const opt = el("option", { value: v.id, textContent: v.label });
        if (v.default) opt.selected = true;
        return opt;
      })
    );
    $("story-cinema-look").replaceChildren(
      ...(cat.cinema_looks || []).map((c) => {
        const opt = el("option", { value: c.id, textContent: c.label });
        if (c.default) opt.selected = true;
        return opt;
      })
    );
    $("story-lipsync-mode").replaceChildren(
      ...(cat.lipsync_modes || []).map((m) => {
        const opt = el("option", { value: m.id, textContent: m.label });
        if (m.default) opt.selected = true;
        return opt;
      })
    );
    const pickImageStyle = (id) => {
      state.storyImageStyle = id;
      state.storyEditedIr = null;
      renderStyleCardGrid("story-image-style-grid", cat.image_styles_2d, id, pickImageStyle);
      renderInspector();
    };
    const pickAnimStyle = (id) => {
      state.storyAnimStyle = id;
      state.storyEditedIr = null;
      renderStyleCardGrid("story-anim-style-grid", cat.animation_styles_2d, id, pickAnimStyle);
      renderInspector();
    };
    renderStyleCardGrid("story-image-style-grid", cat.image_styles_2d, state.storyImageStyle, pickImageStyle);
    renderStyleCardGrid("story-anim-style-grid", cat.animation_styles_2d, state.storyAnimStyle, pickAnimStyle);
    updateBackendNote();

    // Seed generic Lantern Valley demo text if empty so users can click Render immediately
    if (!$("story-text").value.trim() && cat.demo_story) {
      applyDemoStory(cat.demo_story);
    }
  } catch {
    // Non-fatal; catalog retries when switching profiles
  }
}

function applyDemoStory(demo) {
  if (!demo) return;
  $("story-title").value = demo.title || "Lantern Valley Crossing";
  $("story-prot-name").value = demo.protagonist_name || "Aria";
  $("story-species").value = demo.species_type || "human";
  if (demo.voice_preset) $("story-voice-preset").value = demo.voice_preset;
  $("story-text").value = demo.story_text || "";
  $("story-dialogue").value = demo.dialogue_text || "";
  state.storyEditedIr = null;
  renderInspector();
}

async function uploadSingleFile(file) {
  const buf = await file.arrayBuffer();
  const headers = {
    "X-Filename": encodeURIComponent(file.name),
    "Content-Type": "application/octet-stream",
  };
  if (CSRF_TOKEN) headers["X-CSRF-Token"] = CSRF_TOKEN;
  const res = await fetch("/api/artifacts/upload", { method: "POST", headers, body: buf });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Upload failed");
  return data;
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
  if (isStoryProfile()) {
    const p = getStoryPayload();
    const dlgLines = (p.dialogue_text || "").split("\n").map((l) => l.trim()).filter(Boolean).length;
    const styleLabel = p.profile === "animation_2d" ? p.image_style : p.cinema_look;
    const voiceEngine = state.localVoice?.available ? "Local SAPI + FFmpeg" : "Local Synth";
    $("preflight-card").replaceChildren(
      makeStat("Profile", p.profile === "animation_2d" ? "2D Animation" : "True Video Previz"),
      makeStat("Compute", p.compute_backend === "local" ? "Local PC (Default)" : `${p.compute_backend} -> Local 2.5D`),
      makeStat("Style / Look", styleLabel),
      makeStat("Motion", p.animation_style),
      makeStat("Output", `${p.width}×${p.height} @ ${p.fps} fps`),
      makeStat("Dialogue Lines", String(dlgLines)),
      makeStat("Voice Engine", voiceEngine)
    );
    return;
  }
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
  if (isStoryProfile()) {
    const payload = getStoryPayload();
    if (state.activeProject?.id) payload.project_id = state.activeProject.id;
    if (state.storyEditedIr) payload.story_ir = state.storyEditedIr;
    $("btn-render").disabled = true;
    $("btn-to-review").disabled = true;
    $("verify-badges").hidden = true;
    $("render-state-label").textContent = "Starting Local 2.5D production…";
    $("render-log").textContent = "Submitting story render job…\n";
    try {
      const res = await apiJson("/api/story/render", { method: "POST", body: JSON.stringify(payload) });
      state.jobId = res.job_id;
      clearInterval(state.pollTimer);
      state.pollTimer = setInterval(pollRender, 350);
      await pollRender();
    } catch (err) {
      $("btn-render").disabled = false;
      $("render-state-label").textContent = `Error: ${err.message}`;
    }
    return;
  }

  if (!state.editedIr && state.artifacts.length === 0) {
    announce("Add at least one artifact in Step 1 first.");
    goToStep(1);
    return;
  }
  const s = getSettings();
  const payload = {
    ...s,
    project_id: state.activeProject?.id || undefined,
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

function formatTraceEventsText(events, job) {
  const lines = (events || []).map((ev) => {
    const dur = ev.duration_ms != null ? ` (${ev.duration_ms}ms)` : "";
    const st = ev.stage ? ` [${ev.stage}]` : "";
    const base = `${ev.ts || ""} ${ev.level || "INFO"} ${ev.event || ""}${st}${dur} ${ev.message || ""}`.trim();
    return ev.traceback ? `${base}\n${ev.traceback.trimEnd()}` : base;
  });
  if (!lines.length && job?.error_traceback) {
    return job.error_traceback;
  }
  return lines.length ? lines.join("\n") : "No trace events recorded yet.";
}

async function refreshTraceLogView() {
  if (!state.traceViewMode) {
    const baseLines = state.jobData?.logs || [];
    const tb = state.jobData?.error_traceback;
    $("render-log").textContent = baseLines.length
      ? baseLines.join("\n") + (tb ? `\n\n--- TRACEBACK ---\n${tb}` : "")
      : "Waiting for render...";
    $("render-log").scrollTop = $("render-log").scrollHeight;
    return;
  }
  try {
    const qs = state.jobId ? `?limit=200&job_id=${encodeURIComponent(state.jobId)}` : "?limit=150";
    const data = await apiJson(`/api/logs/recent${qs}`);
    $("render-log").textContent = formatTraceEventsText(data.events, state.jobData);
    $("render-log").scrollTop = $("render-log").scrollHeight;
  } catch (err) {
    $("render-log").textContent = `Could not load trace events: ${err.message}`;
  }
}

async function pollRender() {
  if (!state.jobId) return;
  try {
    const job = await apiJson(`/api/render/status?job_id=${encodeURIComponent(state.jobId)}`);
    state.jobData = job;

    if (job.trace_id) {
      $("trace-id-badge").textContent = `Trace: ${job.trace_id} · Job: ${job.job_id}`;
    }
    const dl = $("btn-download-trace");
    if (dl && job.job_id) {
      dl.setAttribute("href", `/api/logs/download?job_id=${encodeURIComponent(job.job_id)}`);
      dl.setAttribute("download", `cvg_trace_${job.job_id}.jsonl`);
    }

    const pct = Math.max(0, Math.min(100, job.progress || 0));
    $("progress-fill").style.width = `${pct}%`;
    $("progress-bar-wrap").setAttribute("aria-valuenow", String(pct));
    $("progress-pct").textContent = `${pct}%`;
    $("progress-stage").textContent = `Stage: ${job.stage} (${job.elapsed_s}s)`;
    if (!state.traceViewMode) {
      const lines = job.logs || [];
      const tb = job.error_traceback;
      $("render-log").textContent = lines.join("\n") + (tb ? `\n\n--- TRACEBACK ---\n${tb}` : "");
      $("render-log").scrollTop = $("render-log").scrollHeight;
    } else if (job.status === "completed" || job.status === "error") {
      refreshTraceLogView();
    }

    const order = isStoryProfile()
      ? ["ingest", "voice", "audio", "render", "verify", "done"]
      : ["ingest", "render", "verify", "keyframes", "done"];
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
      if (state.activeProject?.id) {
        apiJson(`/api/projects/${encodeURIComponent(state.activeProject.id)}`)
          .then((d) => {
            state.activeProject = d.project;
            updateProjectStripUI();
            renderProjectInspectorPanel();
          })
          .catch(() => {});
      }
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

  if (isStoryProfile()) {
    const p = getStoryPayload();
    kicker.textContent = p.profile === "animation_2d" ? "2D STORYBOARD · LOCAL 2.5D" : "CINEMA PREVIZ · LOCAL 2.5D";
    title.textContent = p.title;
    const nodes = [];
    const protKids = [];
    if (state.storyProtPreviewDataUrl) {
      protKids.push(el("img", { className: "prot-inspector-thumb", src: state.storyProtPreviewDataUrl, alt: p.protagonist.name }));
    }
    protKids.push(
      el("div", {}, [
        el("strong", { textContent: p.protagonist.name }),
        el("div", { className: "muted small", textContent: `${p.protagonist.species_type} · ${p.protagonist.voice_preset}` }),
        el("div", { className: "muted small", textContent: `Backend: ${p.compute_backend} (Local 2.5D default)` }),
      ])
    );
    nodes.push(el("div", { className: "prot-inspector-card" }, protKids));

    const dlgLines = (p.dialogue_text || "").split("\n").map((ln) => ln.trim()).filter(Boolean);
    const cards = [];
    if ((p.story_text || "").trim()) {
      cards.push(
        el("div", { className: "story-card" }, [
          el("div", { className: "story-top" }, [
            el("span", { className: "kind-pill kind-overview", textContent: "establishing" }),
            el("span", { className: "muted small", textContent: p.profile === "animation_2d" ? p.image_style : p.cinema_look }),
          ]),
          el("div", { className: "story-title", textContent: p.story_text.trim().slice(0, 90) }),
        ])
      );
    }
    dlgLines.forEach((ln, idx) => {
      cards.push(
        el("div", { className: "story-card" }, [
          el("div", { className: "story-top" }, [
            el("span", { className: "kind-pill kind-audio", textContent: `line ${idx + 1}` }),
            el("span", { className: "muted small", textContent: p.animation_style }),
          ]),
          el("div", { className: "story-title", textContent: ln.slice(0, 90) }),
        ])
      );
    });
    if (!cards.length) {
      cards.push(el("p", { className: "empty-note muted", textContent: "Enter story action and dialogue in Step 1." }));
    }
    nodes.push(el("div", { className: "storyboard-list" }, cards));
    body.replaceChildren(...nodes);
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
// v0.8.0 — Project Management Hub, Auto-Save & Render History Inspector
// ---------------------------------------------------------------------------

function safeProjectAssetUrl(url) {
  return typeof url === "string" && url.startsWith("/api/projects/") ? url : "";
}

function fmtShortTime(isoStr) {
  if (!isoStr) return "";
  try {
    const d = new Date(isoStr);
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  } catch {
    return String(isoStr).slice(0, 16);
  }
}

function updateProjectStripUI(statusText = "") {
  const nameEl = $("active-project-name");
  const dotEl = $("project-dirty-dot");
  const stEl = $("project-save-status");
  if (!nameEl) return;
  if (state.activeProject) {
    nameEl.textContent = state.activeProject.name || "Untitled Project";
    dotEl.hidden = !state.projectDirty;
    stEl.textContent = statusText || (state.projectDirty ? "Unsaved" : `Saved r${state.activeProject.revision || 1}`);
  } else {
    nameEl.textContent = "Unsaved Workspace";
    dotEl.hidden = true;
    stEl.textContent = statusText || "";
  }
}

function collectCurrentProjectState() {
  const s = getSettings();
  const st = getStoryPayload();
  return {
    profile: state.profile,
    slides_state: {
      title: s.title,
      width: s.width,
      height: s.height,
      fps: s.fps,
      samples: s.samples,
      act_duration_s: s.act_duration_s,
      output_format: s.output_format,
      audio_mode: s.audio_mode,
      output_name: s.output_name,
      vlm_backend: $("vlm-backend").value || "none",
      vlm_model: $("vlm-model").value.trim() || "qwen3-vl:2b",
      artifacts: state.artifacts.map((a) => ({ ...a })),
    },
    story_state: st,
  };
}

function markProjectDirty() {
  if (!state.activeProject) return;
  state.projectDirty = true;
  updateProjectStripUI("Unsaved");
  clearTimeout(state.autoSaveTimer);
  state.autoSaveTimer = setTimeout(() => {
    if (state.activeProject && state.projectDirty) {
      saveActiveProject({ silent: true });
    }
  }, 2500);
}

async function saveActiveProject({ silent = false } = {}) {
  if (!state.activeProject) {
    openProjectHub();
    return;
  }
  updateProjectStripUI("Saving...");
  try {
    const snap = collectCurrentProjectState();
    const res = await apiJson(`/api/projects/${encodeURIComponent(state.activeProject.id)}/save`, {
      method: "POST",
      body: JSON.stringify(snap),
    });
    state.activeProject = res.project;
    // Adopt durable promoted asset paths cleanly
    const ss = res.project.story_state || {};
    const prot = ss.protagonist || {};
    if (prot.image_path) state.storyProtImagePath = prot.image_path;
    if (prot.voice_sample_path) state.storyVoiceSamplePath = prot.voice_sample_path;
    if (ss.score_audio_path) state.storyScoreAudioPath = ss.score_audio_path;
    if (res.project.slides_state?.artifacts) {
      state.artifacts = res.project.slides_state.artifacts;
    }
    state.projectDirty = false;
    updateProjectStripUI(`Saved r${res.project.revision}`);
    if (!silent) announce(`Saved project "${res.project.name}".`);
    if (state.inspectorTab === "project") renderProjectInspectorPanel();
  } catch (err) {
    updateProjectStripUI("Save failed");
    if (!silent) announce(`Save failed: ${err.message}`);
  }
}

function hydrateWorkspaceFromProject(proj) {
  state.activeProject = proj;
  state.projectDirty = false;
  localStorage.setItem("cvg_active_project_id", proj.id);

  // Hydrate Slides state
  const sl = proj.slides_state || {};
  if (sl.title != null) $("film-title").value = sl.title;
  if (sl.width) $("opt-width").value = sl.width;
  if (sl.height) $("opt-height").value = sl.height;
  if (sl.fps) $("opt-fps").value = String(sl.fps);
  if (sl.samples) $("opt-samples").value = String(sl.samples);
  if (sl.act_duration_s) {
    $("opt-act-dur").value = String(sl.act_duration_s);
    $("act-dur-val").textContent = `${Number(sl.act_duration_s).toFixed(1)}s`;
  }
  if (sl.output_format) $("opt-format").value = sl.output_format;
  if (sl.audio_mode) $("opt-audio-mode").value = sl.audio_mode;
  if (sl.output_name) $("opt-output").value = sl.output_name;
  if (sl.vlm_backend) $("vlm-backend").value = sl.vlm_backend;
  if (sl.vlm_model) $("vlm-model").value = sl.vlm_model;
  state.artifacts = Array.isArray(sl.artifacts) ? sl.artifacts.map((a) => ({ ...a })) : [];
  state.editedIr = null;
  renderArtifacts();

  // Hydrate Story / Cinema state
  const st = proj.story_state || {};
  const prot = st.protagonist || {};
  $("story-title").value = st.title || proj.name || "Untitled Project";
  $("story-prot-name").value = prot.name || "Protagonist";
  $("story-species").value = prot.species_type || "anthropomorphic";
  if (prot.voice_preset) $("story-voice-preset").value = prot.voice_preset;
  $("story-text").value = st.story_text || "";
  $("story-dialogue").value = st.dialogue_text || "";
  if (st.compute_backend) $("story-backend").value = st.compute_backend;
  if (st.cinema_look) $("story-cinema-look").value = st.cinema_look;
  if (st.lipsync_mode) $("story-lipsync-mode").value = st.lipsync_mode;
  if (st.fps) $("story-fps").value = String(st.fps);
  if (st.output_format) $("story-format").value = st.output_format;
  if (st.output_name) $("story-output-name").value = st.output_name;
  $("story-subtitles").checked = st.subtitles !== false;
  state.storyWidth = Number(st.width) || 640;
  state.storyHeight = Number(st.height) || 360;
  document.querySelectorAll(".story-preset-btn").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.sw) === state.storyWidth && Number(b.dataset.sh) === state.storyHeight);
  });
  state.storyImageStyle = st.image_style || "don_bluth_cel";
  state.storyAnimStyle = st.animation_style || "parallax_25d";
  state.storyProtImagePath = prot.image_path || "";
  state.storyVoiceSamplePath = prot.voice_sample_path || "";
  state.storyScoreAudioPath = st.score_audio_path || "";
  state.storyEditedIr = null;

  // Durable thumbnail preview via authenticated project asset endpoint
  const imgUrl = safeProjectAssetUrl(proj.asset_urls?.protagonist_image || "");
  if (imgUrl) {
    state.storyProtPreviewDataUrl = imgUrl;
    $("story-prot-preview").setAttribute("src", imgUrl);
    $("story-prot-preview").hidden = false;
    $("story-prot-placeholder").hidden = true;
    $("story-prot-filename").textContent = imgUrl.split("/").pop() || "portrait";
  } else {
    state.storyProtPreviewDataUrl = "";
    $("story-prot-preview").hidden = true;
    $("story-prot-placeholder").hidden = false;
    $("story-prot-filename").textContent = "Optional PNG / JPG";
  }
  $("story-score-name").textContent = proj.asset_urls?.score_audio ? proj.asset_urls.score_audio.split("/").pop() : "Auto soft synth bed";
  $("story-voice-sample-name").textContent = proj.asset_urls?.voice_sample ? proj.asset_urls.voice_sample.split("/").pop() : "GPU cloning (Phase 3+)";

  if (state.catalog) {
    const pickImg = (id) => {
      state.storyImageStyle = id;
      state.storyEditedIr = null;
      renderStyleCardGrid("story-image-style-grid", state.catalog.image_styles_2d, id, pickImg);
      markProjectDirty();
      renderInspector();
    };
    const pickAnim = (id) => {
      state.storyAnimStyle = id;
      state.storyEditedIr = null;
      renderStyleCardGrid("story-anim-style-grid", state.catalog.animation_styles_2d, id, pickAnim);
      markProjectDirty();
      renderInspector();
    };
    renderStyleCardGrid("story-image-style-grid", state.catalog.image_styles_2d, state.storyImageStyle, pickImg);
    renderStyleCardGrid("story-anim-style-grid", state.catalog.animation_styles_2d, state.storyAnimStyle, pickAnim);
  }
  updateBackendNote();
  applyProfile(proj.profile || "animation_2d");
  updateProjectStripUI(`Saved r${proj.revision || 1}`);
  renderProjectInspectorPanel();
  renderInspector();
}

function applyInspectorTab(tab) {
  state.inspectorTab = tab === "project" ? "project" : "preview";
  document.querySelectorAll("[data-inspector-tab]").forEach((btn) => {
    const act = btn.dataset.inspectorTab === state.inspectorTab;
    btn.classList.toggle("active", act);
    btn.setAttribute("aria-selected", String(act));
  });
  $("inspector-preview-panel").hidden = state.inspectorTab !== "preview";
  $("inspector-project-panel").hidden = state.inspectorTab !== "project";
  if (state.inspectorTab === "project") renderProjectInspectorPanel();
}

function renderProjectInspectorPanel() {
  const host = $("inspector-project-panel");
  if (!host) return;
  if (!state.activeProject) {
    host.replaceChildren(
      el("div", { className: "card" }, [
        el("h3", { textContent: "No Project Open" }),
        el("p", { className: "muted small", textContent: "Create or open a project to get durable asset storage, auto-save, tags, notes, ZIP export, and full render history." }),
        el("button", { type: "button", className: "btn btn-primary btn-sm", textContent: "Open Project Hub" }),
      ])
    );
    host.querySelector("button")?.addEventListener("click", openProjectHub);
    return;
  }

  const p = state.activeProject;
  const nameInput = el("input", { type: "text", className: "input", value: p.name || "" });
  const statusSel = el("select", { className: "input" }, [
    el("option", { value: "draft", textContent: "Draft" }),
    el("option", { value: "in_progress", textContent: "In Progress" }),
    el("option", { value: "rendered", textContent: "Rendered" }),
    el("option", { value: "archived", textContent: "Archived" }),
  ]);
  statusSel.value = p.status || "draft";
  const tagsInput = el("input", { type: "text", className: "input", value: (p.tags || []).join(", ") });
  const notesArea = el("textarea", { className: "input textarea-md", rows: "4" });
  notesArea.value = p.notes || "";

  const saveMeta = async () => {
    try {
      const res = await apiJson(`/api/projects/${encodeURIComponent(p.id)}/save`, {
        method: "POST",
        body: JSON.stringify({
          name: nameInput.value.trim() || p.name,
          status: statusSel.value,
          tags: tagsInput.value,
          notes: notesArea.value,
        }),
      });
      state.activeProject = res.project;
      updateProjectStripUI(`Saved r${res.project.revision}`);
    } catch (err) {
      announce(err.message);
    }
  };
  [nameInput, statusSel, tagsInput, notesArea].forEach((ctrl) => ctrl.addEventListener("change", saveMeta));

  const dupBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", textContent: "Duplicate" });
  dupBtn.addEventListener("click", async () => {
    const res = await apiJson(`/api/projects/${encodeURIComponent(p.id)}/duplicate`, { method: "POST", body: "{}" });
    hydrateWorkspaceFromProject(res.project);
    announce(`Duplicated as "${res.project.name}".`);
  });
  const expLink = el("a", {
    className: "btn btn-secondary btn-sm",
    href: `/api/projects/${encodeURIComponent(p.id)}/export`,
    textContent: "Export .zip",
  });

  const hist = p.render_history || [];
  const histNodes = hist.length
    ? hist.map((r) => {
        const openBtn = el("button", { type: "button", className: "btn btn-ghost btn-sm", textContent: "Open in Review" });
        openBtn.addEventListener("click", () => {
          state.jobData = {
            job_id: r.job_id,
            trace_id: r.trace_id,
            output_name: r.output_name,
            media_url: r.media_url,
            file_size_mb: r.file_size_mb,
            av_sync_ms: r.av_sync_ms,
            codec_used: r.codec_used,
            keyframes: r.keyframes || [],
            status: "completed",
          };
          const mUrl = safeMediaUrl(r.media_url);
          if (mUrl && mUrl.toLowerCase().endsWith(".mp4")) {
            $("video-preview-card").hidden = false;
            $("studio-video-player").setAttribute("src", `${mUrl}?t=${Date.now()}`);
          }
          state.selectedKfIdx = 0;
          renderFilmstrip();
          applyInspectorTab("preview");
          goToStep(4);
        });
        return el("div", { className: "history-card" }, [
          el("div", { className: "history-top" }, [
            el("strong", { textContent: r.output_name || "render.mp4" }),
            el("span", { className: "muted small", textContent: fmtShortTime(r.timestamp) }),
          ]),
          el("div", {
            className: "muted small",
            textContent: `${r.file_size_mb ?? "—"} MB · ${r.duration_s ?? "—"}s · sync ${r.av_sync_ms ?? "—"} ms`,
          }),
          el("div", { className: "btn-row" }, [openBtn]),
        ]);
      })
    : [el("p", { className: "muted small", textContent: "No completed renders yet for this project." })];

  host.replaceChildren(
    el("div", { className: "proj-meta-form" }, [
      el("span", { className: "inspector-kicker", textContent: `PROJECT · ${p.id}` }),
      el("label", { className: "field-label", textContent: "Name" }),
      nameInput,
      el("label", { className: "field-label", textContent: "Status" }),
      statusSel,
      el("label", { className: "field-label", textContent: "Tags (comma-separated)" }),
      tagsInput,
      el("label", { className: "field-label", textContent: "Director Notes" }),
      notesArea,
      el("div", { className: "btn-row" }, [dupBtn, expLink]),
    ]),
    el("div", {}, [
      el("h3", { textContent: `Smart Asset Library (${(p.assets_manifest || []).length})` }),
      ...(renderAssetLibraryBuckets(p)),
    ]),
    el("div", {}, [
      el("h3", { textContent: `Render History (${hist.length})` }),
      ...histNodes,
    ])
  );
}

function renderAssetLibraryBuckets(proj) {
  const manifest = proj.assets_manifest || [];
  if (!manifest.length) {
    return [
      el("p", {
        className: "muted small",
        textContent: "Drop a project folder in the Project Hub to automatically sort scripts, characters, scenes, audio & data here.",
      }),
    ];
  }
  const order = [
    ["scripts", "Scripts & Story"],
    ["characters", "Characters & Portraits"],
    ["scenes", "Scenes & Backdrops"],
    ["audio", "Music & Voice Audio"],
    ["data_code", "Data & Code"],
    ["other", "Other Assets"],
  ];
  const groups = new Map();
  for (const item of manifest) {
    const b = item.bucket || "other";
    if (!groups.has(b)) groups.set(b, []);
    groups.get(b).push(item);
  }
  const sections = [];
  for (const [bKey, bLabel] of order) {
    const list = groups.get(bKey) || [];
    if (!list.length) continue;
    const cards = list.map((item) => {
      const storedName = item.stored_name || item.name;
      const aUrl = safeProjectAssetUrl(item.url || "");
      const isImg = [".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"].includes(String(item.ext || "").toLowerCase());
      const thumb = isImg && aUrl
        ? el("img", { className: "asset-lib-thumb", src: aUrl, alt: item.name })
        : el("div", { className: "asset-lib-icon", textContent: String(item.ext || "FILE").replace(".", "").toUpperCase().slice(0, 4) });
      const actBtns = [];
      const addRoleBtn = (label, role) => {
        const b = el("button", { type: "button", className: "btn btn-ghost btn-sm", textContent: label });
        b.addEventListener("click", async () => {
          try {
            const res = await apiJson(`/api/projects/${encodeURIComponent(proj.id)}/assign-asset`, {
              method: "POST",
              body: JSON.stringify({ asset_name: storedName, role }),
            });
            hydrateWorkspaceFromProject(res.project);
            applyInspectorTab("project");
            announce(`Assigned ${item.name} as ${role}.`);
          } catch (err) {
            announce(err.message);
          }
        });
        actBtns.push(b);
      };
      if (isImg) {
        addRoleBtn("Set Hero", "protagonist_image");
      } else if ([".wav", ".mp3", ".flac", ".ogg", ".m4a"].includes(String(item.ext || "").toLowerCase())) {
        addRoleBtn("Set Score", "music_score");
        addRoleBtn("Set Voice", "voice_sample");
      } else if ([".md", ".txt", ".rst", ".fountain"].includes(String(item.ext || "").toLowerCase())) {
        addRoleBtn("Load Script", "screenplay");
      }
      return el("div", { className: "asset-lib-card" }, [
        thumb,
        el("div", { className: "asset-lib-meta" }, [
          el("div", { className: "asset-lib-name", title: item.rel_path || item.name, textContent: item.name }),
          el("div", {
            className: "muted small",
            textContent: `${String(item.role || "").replaceAll("_", " ")} · ${Math.round((item.confidence || 0) * 100)}%`,
          }),
        ]),
        ...(actBtns.length ? [el("div", { className: "asset-lib-actions" }, actBtns)] : []),
      ]);
    });
    sections.push(
      el("div", { className: "asset-bucket" }, [
        el("h4", { className: "asset-bucket-title", textContent: `${bLabel} (${list.length})` }),
        ...cards,
      ])
    );
  }
  return sections;
}

async function readDroppedEntriesRecursively(dataTransfer) {
  const out = [];
  const items = Array.from(dataTransfer?.items || []);
  const entries = items
    .map((it) => (typeof it.webkitGetAsEntry === "function" ? it.webkitGetAsEntry() : null))
    .filter(Boolean);

  if (!entries.length) {
    for (const f of Array.from(dataTransfer?.files || [])) {
      out.push({ file: f, relPath: f.webkitRelativePath || f.name });
    }
    return { folderName: "Dropped Files", files: out };
  }

  let folderName = entries[0]?.isDirectory ? entries[0].name : "Imported Project";
  const walk = async (entry, prefix) => {
    if (!entry || out.length >= 64) return;
    if (entry.isFile) {
      await new Promise((resolve) => {
        entry.file(
          (file) => {
            const rel = prefix ? `${prefix}/${file.name}` : file.name;
            out.push({ file, relPath: rel });
            resolve();
          },
          () => resolve()
        );
      });
    } else if (entry.isDirectory) {
      if ([".git", "__pycache__", "node_modules", "target"].includes(entry.name.toLowerCase())) return;
      const reader = entry.createReader();
      const nextPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
      const readBatch = () =>
        new Promise((resolve) => {
          reader.readEntries(
            async (batch) => {
              if (!batch || !batch.length) {
                resolve();
                return;
              }
              for (const child of batch) {
                if (out.length >= 64) break;
                await walk(child, nextPrefix);
              }
              await readBatch();
              resolve();
            },
            () => resolve()
          );
        });
      await readBatch();
    }
  };
  for (const e of entries) {
    if (out.length >= 64) break;
    await walk(e, "");
  }
  return { folderName, files: out };
}

async function handleFolderImportUpload(folderName, filePairs) {
  const statusEl = $("proj-folder-status");
  if (!filePairs.length) {
    statusEl.textContent = "No supported files found in that folder.";
    return;
  }
  statusEl.textContent = `Uploading & sorting ${filePairs.length} file(s) from "${folderName}"...`;
  const uploaded = [];
  for (const pair of filePairs.slice(0, 64)) {
    try {
      const up = await uploadSingleFile(pair.file);
      uploaded.push({ path: up.path, rel_path: pair.relPath });
    } catch {
      // skip individual unreadable/oversize files cleanly
    }
  }
  if (!uploaded.length) {
    statusEl.textContent = "Could not upload any files from that folder.";
    return;
  }
  try {
    let targetId = state.activeProject?.id;
    if (!targetId) {
      const created = await apiJson("/api/projects", {
        method: "POST",
        body: JSON.stringify({ name: folderName, template: "blank" }),
      });
      targetId = created.project.id;
    }
    const res = await apiJson(`/api/projects/${encodeURIComponent(targetId)}/ingest-batch`, {
      method: "POST",
      body: JSON.stringify({ folder_name: folderName, files: uploaded, apply_smart_fill: true }),
    });
    hydrateWorkspaceFromProject(res.project);
    applyInspectorTab("project");
    const c = res.summary.bucket_counts || {};
    statusEl.textContent = `Sorted ${res.summary.total_files} file(s) -> Profile '${res.summary.profile}' (${c.scripts || 0} scripts, ${c.characters || 0} chars, ${c.scenes || 0} scenes, ${c.audio || 0} audio, ${c.data_code || 0} data/code).`;
    refreshProjectsList();
    announce(statusEl.textContent);
  } catch (err) {
    statusEl.textContent = `Import error: ${err.message}`;
  }
}

function openProjectHub() {
  $("project-hub-backdrop").hidden = false;
  $("project-hub-drawer").hidden = false;
  state.confirmDeleteId = null;
  refreshProjectsList();
  $("proj-new-name").focus();
}

function closeProjectHub() {
  $("project-hub-backdrop").hidden = true;
  $("project-hub-drawer").hidden = true;
  state.confirmDeleteId = null;
}

async function refreshProjectsList() {
  try {
    const q = encodeURIComponent($("proj-search").value.trim());
    const pf = encodeURIComponent(state.projectFilterProfile || "");
    const arch = $("proj-show-archived").checked ? "1" : "0";
    const data = await apiJson(`/api/projects?q=${q}&profile=${pf}&archived=${arch}`);
    state.projectsList = data.projects || [];
    renderProjectsGrid();
  } catch (err) {
    announce(`Could not load projects: ${err.message}`);
  }
}

function renderProjectsGrid() {
  const grid = $("proj-grid");
  if (!state.projectsList.length) {
    grid.replaceChildren(
      el("p", { className: "muted", textContent: "No projects found. Create your first project above!" })
    );
    return;
  }
  const cards = state.projectsList.map((p) => {
    const isAct = state.activeProject?.id === p.id;
    const thumbUrl = safeProjectAssetUrl(p.thumbnail_url || "");
    const thumbWrap = el("div", { className: "proj-thumb-wrap" }, [
      thumbUrl
        ? el("img", { className: "proj-thumb-img", src: thumbUrl, alt: p.name })
        : el("span", {
            className: "proj-thumb-monogram",
            textContent: (p.name || "P").split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "P",
          }),
    ]);
    const pinBtn = el("button", {
      type: "button",
      className: "btn btn-ghost btn-sm",
      title: p.pinned ? "Unpin" : "Pin to top",
      textContent: p.pinned ? "★" : "☆",
    });
    pinBtn.addEventListener("click", async () => {
      await apiJson(`/api/projects/${encodeURIComponent(p.id)}/save`, {
        method: "POST",
        body: JSON.stringify({ pinned: !p.pinned }),
      });
      refreshProjectsList();
    });
    const openBtn = el("button", { type: "button", className: "btn btn-primary btn-sm", textContent: isAct ? "Active" : "Open" });
    openBtn.addEventListener("click", async () => {
      const res = await apiJson(`/api/projects/${encodeURIComponent(p.id)}`);
      hydrateWorkspaceFromProject(res.project);
      closeProjectHub();
      announce(`Opened project "${res.project.name}".`);
    });
    const dupBtn = el("button", { type: "button", className: "btn btn-ghost btn-sm", textContent: "Copy" });
    dupBtn.addEventListener("click", async () => {
      await apiJson(`/api/projects/${encodeURIComponent(p.id)}/duplicate`, { method: "POST", body: "{}" });
      refreshProjectsList();
    });
    const archBtn = el("button", {
      type: "button",
      className: "btn btn-ghost btn-sm",
      textContent: p.status === "archived" ? "Restore" : "Archive",
    });
    archBtn.addEventListener("click", async () => {
      await apiJson(`/api/projects/${encodeURIComponent(p.id)}/save`, {
        method: "POST",
        body: JSON.stringify({ status: p.status === "archived" ? "draft" : "archived" }),
      });
      refreshProjectsList();
    });
    const delConfirm = state.confirmDeleteId === p.id;
    const delBtn = el("button", {
      type: "button",
      className: "btn btn-ghost btn-sm",
      textContent: delConfirm ? "Confirm?" : "Delete",
    });
    delBtn.addEventListener("click", async () => {
      if (state.confirmDeleteId !== p.id) {
        state.confirmDeleteId = p.id;
        renderProjectsGrid();
        return;
      }
      await apiJson(`/api/projects/${encodeURIComponent(p.id)}/delete`, { method: "POST", body: "{}" });
      if (state.activeProject?.id === p.id) {
        state.activeProject = null;
        localStorage.removeItem("cvg_active_project_id");
        updateProjectStripUI();
      }
      state.confirmDeleteId = null;
      refreshProjectsList();
    });

    const profLabel = p.profile === "slides" ? "Slides" : p.profile === "video_production" ? "Cinema" : "2D Anim";
    return el("article", { className: `proj-card ${isAct ? "active" : ""}` }, [
      thumbWrap,
      el("div", { className: "proj-card-head" }, [
        el("span", { className: "proj-card-title", title: p.name, textContent: p.name }),
        pinBtn,
      ]),
      el("div", { className: "proj-badges" }, [
        el("span", { className: "kind-pill kind-overview", textContent: profLabel }),
        el("span", { className: `status-badge status-${p.status}`, textContent: p.status }),
        ...(p.tags || []).slice(0, 3).map((t) => el("span", { className: "tag-chip", textContent: t })),
      ]),
      el("div", {
        className: "muted small",
        textContent: `${p.render_count} render(s) · Updated ${fmtShortTime(p.updated_at)}`,
      }),
      el("div", { className: "proj-actions" }, [
        openBtn,
        dupBtn,
        el("a", { className: "btn btn-ghost btn-sm", href: `/api/projects/${encodeURIComponent(p.id)}/export`, textContent: "ZIP" }),
        archBtn,
        delBtn,
      ]),
    ]);
  });
  grid.replaceChildren(...cards);
}

// ---------------------------------------------------------------------------
// Draggable & Keyboard-Accessible Split-Pane Resizer (Mouse + Pointer + Touch)
// ---------------------------------------------------------------------------

function initResizer() {
  const resizer = $("pane-resizer");
  const workspace = $("workspace");
  const root = document.documentElement;
  let splitPct = Number(localStorage.getItem("cvg_split_pct")) || 38;
  const setSplit = (pct) => {
    splitPct = Math.max(20, Math.min(68, pct));
    root.style.setProperty("--split-right", `${splitPct.toFixed(1)}%`);
    localStorage.setItem("cvg_split_pct", String(Math.round(splitPct)));
  };
  setSplit(splitPct);

  let dragging = false;
  const updateFromClientX = (clientX) => {
    const rect = workspace.getBoundingClientRect();
    if (rect.width <= 0) return;
    const rightPct = ((rect.right - clientX) / rect.width) * 100;
    setSplit(rightPct);
  };

  const stopDrag = () => {
    if (!dragging) return;
    dragging = false;
    document.body.classList.remove("is-resizing");
  };

  resizer.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    e.preventDefault();
    dragging = true;
    document.body.classList.add("is-resizing");
    try { resizer.setPointerCapture(e.pointerId); } catch {}
    updateFromClientX(e.clientX);
  });
  window.addEventListener("pointermove", (e) => {
    if (dragging) updateFromClientX(e.clientX);
  });
  window.addEventListener("pointerup", stopDrag);
  window.addEventListener("pointercancel", stopDrag);
  // Classic mouse fallback in case pointer capture is interrupted
  resizer.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    dragging = true;
    document.body.classList.add("is-resizing");
  });
  window.addEventListener("mousemove", (e) => {
    if (dragging) updateFromClientX(e.clientX);
  });
  window.addEventListener("mouseup", stopDrag);
  resizer.addEventListener("dblclick", () => setSplit(38));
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
  refreshProviderStatus();
  const catalogReady = loadStoryCatalog();

  // Top-level Project Hub & Inspector Tabs wiring
  $("btn-open-projects").addEventListener("click", openProjectHub);
  $("btn-close-projects").addEventListener("click", closeProjectHub);
  $("project-hub-backdrop").addEventListener("click", closeProjectHub);
  $("btn-new-project-quick").addEventListener("click", openProjectHub);
  $("btn-save-project").addEventListener("click", () => saveActiveProject({ silent: false }));
  document.querySelectorAll("[data-inspector-tab]").forEach((btn) => {
    btn.addEventListener("click", () => applyInspectorTab(btn.dataset.inspectorTab));
  });
  $("btn-create-project").addEventListener("click", async () => {
    const tmpl = $("proj-new-template").value || "animated_adventure_2d";
    const name = $("proj-new-name").value.trim();
    const res = await apiJson("/api/projects", {
      method: "POST",
      body: JSON.stringify({ name, template: tmpl }),
    });
    $("proj-new-name").value = "";
    hydrateWorkspaceFromProject(res.project);
    closeProjectHub();
    announce(`Created project "${res.project.name}".`);
  });

  // Smart Project Folder Drag-and-Drop, Picker & Local Path Import
  const fdz = $("proj-folder-dropzone");
  ["dragenter", "dragover"].forEach((ev) => fdz.addEventListener(ev, (e) => { e.preventDefault(); fdz.classList.add("dragover"); }));
  ["dragleave", "drop"].forEach((ev) => fdz.addEventListener(ev, (e) => { e.preventDefault(); fdz.classList.remove("dragover"); }));
  fdz.addEventListener("drop", async (e) => {
    const { folderName, files } = await readDroppedEntriesRecursively(e.dataTransfer);
    await handleFolderImportUpload(folderName, files);
  });
  $("proj-folder-input").addEventListener("change", async (e) => {
    const fileList = Array.from(e.target.files || []);
    if (!fileList.length) return;
    const firstRel = fileList[0].webkitRelativePath || fileList[0].name;
    const folderName = firstRel.includes("/") ? firstRel.split("/")[0] : "Imported Folder";
    const pairs = fileList.map((f) => ({ file: f, relPath: f.webkitRelativePath || f.name }));
    await handleFolderImportUpload(folderName, pairs);
    e.target.value = "";
  });
  $("btn-import-local-folder").addEventListener("click", async () => {
    const fp = $("proj-local-folder-input").value.trim();
    if (!fp) return;
    const statusEl = $("proj-folder-status");
    statusEl.textContent = `Scanning local folder "${fp}"...`;
    try {
      const res = await apiJson("/api/projects/import-local-folder", {
        method: "POST",
        body: JSON.stringify({ folder_path: fp }),
      });
      hydrateWorkspaceFromProject(res.project);
      applyInspectorTab("project");
      $("proj-local-folder-input").value = "";
      const c = res.summary.bucket_counts || {};
      statusEl.textContent = `Imported ${res.summary.total_files} file(s) -> Profile '${res.summary.profile}' (${c.scripts || 0} scripts, ${c.characters || 0} chars, ${c.scenes || 0} scenes, ${c.audio || 0} audio).`;
      refreshProjectsList();
      announce(statusEl.textContent);
    } catch (err) {
      statusEl.textContent = `Import error: ${err.message}`;
    }
  });
  $("btn-save-current-as-project").addEventListener("click", async () => {
    const snap = collectCurrentProjectState();
    const name =
      $("proj-new-name").value.trim() ||
      (isStoryProfile() ? $("story-title").value.trim() : $("film-title").value.trim()) ||
      "Saved Studio Project";
    const res = await apiJson("/api/projects", {
      method: "POST",
      body: JSON.stringify({ ...snap, name }),
    });
    $("proj-new-name").value = "";
    hydrateWorkspaceFromProject(res.project);
    closeProjectHub();
    announce(`Saved workspace as "${res.project.name}".`);
  });
  $("proj-search").addEventListener("input", () => refreshProjectsList());
  $("proj-show-archived").addEventListener("change", () => refreshProjectsList());
  document.querySelectorAll("[data-proj-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-proj-filter]").forEach((x) => x.classList.remove("active"));
      btn.classList.add("active");
      state.projectFilterProfile = btn.dataset.projFilter || "";
      refreshProjectsList();
    });
  });

  // Top-level 3-profile switcher
  document.querySelectorAll("[data-profile]").forEach((btn) => {
    btn.addEventListener("click", () => { applyProfile(btn.dataset.profile); markProjectDirty(); });
  });
  applyProfile(localStorage.getItem("cvg_profile") || "slides");

  // Restore last active project automatically if it still exists on the server
  const lastPid = localStorage.getItem("cvg_active_project_id");
  if (lastPid) {
    catalogReady.then(() => {
      apiJson(`/api/projects/${encodeURIComponent(lastPid)}`)
        .then((d) => hydrateWorkspaceFromProject(d.project))
        .catch(() => localStorage.removeItem("cvg_active_project_id"));
    });
  } else {
    updateProjectStripUI();
  }

  // Story / Cinema Step 1 & 2 event wiring
  $("btn-load-demo-story").addEventListener("click", () => {
    applyDemoStory(state.catalog?.demo_story);
    announce("Loaded Lantern Valley demo story.");
  });
  $("story-prot-file").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const up = await uploadSingleFile(file);
      state.storyProtImagePath = up.path;
      state.storyEditedIr = null;
      $("story-prot-filename").textContent = file.name;
      const reader = new FileReader();
      reader.onload = () => {
        if (typeof reader.result === "string" && reader.result.startsWith("data:image/")) {
          state.storyProtPreviewDataUrl = reader.result;
          $("story-prot-preview").setAttribute("src", reader.result);
          $("story-prot-preview").hidden = false;
          $("story-prot-placeholder").hidden = true;
          renderInspector();
        }
      };
      reader.readAsDataURL(file);
      markProjectDirty();
      announce(`Uploaded protagonist image ${file.name}.`);
    } catch (err) {
      announce(`Image upload error: ${err.message}`);
    }
    e.target.value = "";
  });
  $("story-voice-sample-file").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const up = await uploadSingleFile(file);
      state.storyVoiceSamplePath = up.path;
      $("story-voice-sample-name").textContent = file.name;
      state.storyEditedIr = null;
      markProjectDirty();
    } catch (err) {
      announce(`Voice sample error: ${err.message}`);
    }
    e.target.value = "";
  });
  $("story-score-file").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const up = await uploadSingleFile(file);
      state.storyScoreAudioPath = up.path;
      $("story-score-name").textContent = file.name;
      state.storyEditedIr = null;
      markProjectDirty();
    } catch (err) {
      announce(`Score upload error: ${err.message}`);
    }
    e.target.value = "";
  });
  $("story-script-file").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const txt = await file.text();
      $("story-text").value = txt.slice(0, 60000);
      state.storyEditedIr = null;
      markProjectDirty();
      renderInspector();
      announce(`Imported script ${file.name}.`);
    } catch (err) {
      announce(`Script import error: ${err.message}`);
    }
    e.target.value = "";
  });
  ["story-title", "story-prot-name", "story-species", "story-voice-preset", "story-text", "story-dialogue", "story-cinema-look", "story-lipsync-mode"].forEach((id) => {
    $(id).addEventListener("input", () => { state.storyEditedIr = null; markProjectDirty(); renderInspector(); });
    $(id).addEventListener("change", () => { state.storyEditedIr = null; markProjectDirty(); renderInspector(); });
  });
  $("story-backend").addEventListener("change", () => {
    state.storyEditedIr = null;
    updateBackendNote();
    markProjectDirty();
    renderInspector();
  });
  $("btn-save-provider").addEventListener("click", async () => {
    const bid = $("story-backend").value || "local";
    if (bid === "local") return;
    const isWorker = bid === "colab" || bid === "remote";
    const body = isWorker
      ? { backend: bid, worker_url: $("prov-worker-url").value.trim(), token: $("prov-worker-token").value.trim() }
      : { backend: bid, api_key: $("prov-api-key").value.trim(), models: { video: $("prov-video-model").value.trim() } };
    try {
      const res = await apiJson("/api/providers/config", { method: "POST", body: JSON.stringify(body) });
      state.providersStatus = res.providers || {};
      renderProviderPanel();
      $("provider-test-status").textContent = `Saved (${res.status.token_hint || "ok"})`;
    } catch (err) {
      $("provider-test-status").textContent = `Error: ${err.message}`;
    }
  });
  $("btn-test-provider").addEventListener("click", async () => {
    const bid = $("story-backend").value || "local";
    $("provider-test-status").textContent = "Testing connection...";
    try {
      const res = await apiJson("/api/providers/test", { method: "POST", body: JSON.stringify({ backend: bid }) });
      if (res.online) {
        const caps = (res.capabilities || []).join(", ");
        $("provider-test-status").textContent = `ONLINE · ${res.gpu_name} · [${caps}] (${res.latency_ms} ms)`;
      } else {
        $("provider-test-status").textContent = `OFFLINE · ${res.message}`;
      }
    } catch (err) {
      $("provider-test-status").textContent = `Test failed: ${err.message}`;
    }
  });
  document.querySelectorAll(".story-preset-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".story-preset-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.storyWidth = Number(b.dataset.sw) || 640;
      state.storyHeight = Number(b.dataset.sh) || 360;
    });
  });
  $("story-format").addEventListener("change", () => {
    const ext = $("story-format").value === "mkv_av1" ? ".mkv" : ".mp4";
    const cur = $("story-output-name").value.trim() || `cinema_film${ext}`;
    $("story-output-name").value = `${cur.replace(/\.(avi|mp4|mkv)$/i, "") || "cinema_film"}${ext}`;
  });
  $("btn-preview-story-ir").addEventListener("click", async () => {
    try {
      const data = await apiJson("/api/story/compile", { method: "POST", body: JSON.stringify(getStoryPayload()) });
      state.storyEditedIr = data.story_ir;
      $("story-ir-editor").value = JSON.stringify(data.story_ir, null, 2);
      announce("Canonical StoryIR compiled.");
    } catch (err) {
      announce(err.message);
    }
  });
  $("btn-clear-story-ir").addEventListener("click", () => { state.storyEditedIr = null; $("story-ir-editor").value = ""; });
  $("story-ir-editor").addEventListener("change", () => {
    const raw = $("story-ir-editor").value.trim();
    if (!raw) { state.storyEditedIr = null; return; }
    try { state.storyEditedIr = JSON.parse(raw); } catch { announce("Invalid JSON in StoryIR editor."); }
  });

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
  $("btn-toggle-trace").addEventListener("click", async () => {
    state.traceViewMode = !state.traceViewMode;
    const btn = $("btn-toggle-trace");
    btn.setAttribute("aria-pressed", String(state.traceViewMode));
    btn.textContent = state.traceViewMode ? "Show Summary Log" : "Show Trace Events";
    await refreshTraceLogView();
  });
  $("btn-copy-log").addEventListener("click", async () => {
    const txt = $("render-log").textContent || "";
    if (!txt) return;
    await navigator.clipboard.writeText(txt);
    const btn = $("btn-copy-log");
    const orig = btn.textContent;
    btn.textContent = "Copied!";
    setTimeout(() => { btn.textContent = orig; }, 1200);
  });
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

  // Keyboard shortcuts: Alt+1..4 step nav, Ctrl+S save project, Escape closes Project Hub
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("project-hub-drawer").hidden) {
      closeProjectHub();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      saveActiveProject({ silent: false });
      return;
    }
    if (e.altKey && ["1", "2", "3", "4"].includes(e.key)) {
      e.preventDefault();
      goToStep(Number(e.key));
    }
  });

  renderArtifacts();
}

init();
