# 04 — StoryIR & SceneIR Specification

> **Navigation:** [← 03 System Architecture](03-System-Architecture-and-Engines.md) · **04 StoryIR & SceneIR** · [05 Project Management →](05-Project-Management-and-Workflows.md)

Following an LLVM-style compiler architecture, CVG separates **frontends** (artifact analyzers, screenplay parsers, Studio forms) from **backends** (Rust HD renderer, Local 2.5D compositor, Colab Pro GPU worker, Google Veo, fal.ai) using two strict canonical JSON intermediate representations.

---

## 1. `cvg.story_ir/v1` — Canonical Cinema & 2D Animation IR

Emitted by `lab/engine/story_ir.py` (`compile_story_to_ir`). Every field is validated, clamped, and hashed into a deterministic 16-hex `seed_hash`.

```json
{
  "schema": "cvg.story_ir/v1",
  "profile": "animation_2d",
  "title": "The Adventures of Sir Mouse-A-Lot",
  "compute_backend": "local",
  "effective_backend": "local",
  "backend_note": "Running 100% locally via 2.5D multi-plane animation + local voice.",
  "width": 1280,
  "height": 720,
  "fps": 24,
  "subtitles": true,
  "image_style": "don_bluth_cel",
  "animation_style": "parallax_25d",
  "effective_animation_style": "parallax_25d",
  "cinema_look": "golden_hour",
  "custom_style_prompt": "",
  "lipsync_mode": "auto",
  "protagonist": {
    "name": "Sir Mouse-A-Lot",
    "species_type": "anthropomorphic",
    "image_path": "D:/Projects/CodeVideoGeneration/lab/projects/prj_a1b2c3d4e5/assets/prot_sir_mouse.png",
    "voice_preset": "hero_baritone",
    "voice_sample_path": ""
  },
  "score_audio_path": "",
  "seed_hash": "9f4d20c8b13a77e1",
  "shots": [
    {
      "shot_number": 1,
      "title": "Establishing Shot",
      "action": "EXT. ANCIENT MOSSY BRIDGE - GOLDEN HOUR",
      "speaker": "",
      "dialogue": "",
      "framing": "wide",
      "camera_move": "dramatic_reveal",
      "environment": "forest",
      "duration_s": 2.6,
      "dialogue_start_s": 0.0,
      "lipsync_route": "joint_audio_video"
    },
    {
      "shot_number": 2,
      "title": "Sir Mouse-A-Lot — Line 1",
      "action": "Sunlight filters through towering oak trees above a misty stone bridge.",
      "speaker": "SIR MOUSE-A-LOT",
      "dialogue": "Even the smallest blade can defend the brightest dawn.",
      "framing": "close_up",
      "camera_move": "close_up_dialogue",
      "environment": "forest",
      "duration_s": 4.6,
      "dialogue_start_s": 0.45,
      "lipsync_route": "joint_audio_video"
    }
  ]
}
```

### Field Validation & Clamping Rules
| Field | Allowed Values / Bounds | Default |
| :--- | :--- | :--- |
| `profile` | `animation_2d`, `video_production` | `animation_2d` |
| `compute_backend` | `local`, `colab`, `remote`, `cloud_google`, `cloud_fal` | **`local`** |
| `width` / `height` | `[160..3840] × [120..2160]`, forced even (`+ (x & 1)`) | `640 × 360` |
| `fps` | `[12..60]` | `24` |
| `image_style` | `don_bluth_cel`, `ghibli_watercolor`, `cinema_anime`, `graphic_novel`, `storybook_gouache`, `editorial_vector` | `don_bluth_cel` |
| `animation_style` | `parallax_25d`, `on_twos_cel`, `dialogue_cutout`, `generative_2d_i2v` | `parallax_25d` |
| `cinema_look` | `natural_35mm`, `golden_hour`, `moody_anamorphic`, `documentary_real` | `natural_35mm` |
| `species_type` | `human`, `anthropomorphic`, `animal` | `human` |
| `voice_preset` | `hero_baritone`, `classic_narrator`, `bright_adventurer`, `gravelly_mentor`, `gentle_companion`, `custom_clone` | `hero_baritone` |
| `shots` | `1..16` shot objects | auto-parsed |

---

## 2. Deterministic Screenplay & Story Parser Grammar

`parse_story_into_shots()` handles **both** casual story prompts AND formatted movie screenplays seamlessly:

1. **Scene Headings:** Lines matching `INT.`, `EXT.`, `INT/EXT.`, `ACT <N>`, `SCENE <N>`, or Markdown headings (`#`, `##`, `###`) become distinct action beats.
2. **Classic Screenplay Dialogue Blocks:** An ALL-CAPS speaker line (`SIR MOUSE-A-LOT (V.O.)`) followed by dialogue lines (skipping parenthetical directions like `(whispering)`).
3. **Inline Dialogue Format:** Lines matching `SPEAKER: "Dialogue line"` (case-insensitive speaker in the Dialogue box; ALL-CAPS or matching protagonist name in the Story box).
4. **Prose Chunking:** Long action paragraphs automatically split along sentence boundaries (`.!?`) at ~110-character cinematic beats.
5. **Length-Prefixed SHA-256 `seed_hash`:** Encodes every field as `<byte_len>:<utf8_value>\n` before hashing so two different strings can never collide by concatenation (`"ab"+"c"` ≠ `"a"+"bc"`).

---

## 3. Environment Auto-Detection Keyword Map

Each shot's `environment` drives Plane 0 gradient colors, silhouette architecture, volumetric light shafts, and Plane 2 particle physics (e.g., fireflies vs. rain streaks):

| Environment | Trigger Keywords | Visual Signature |
| :--- | :--- | :--- |
| **`rain`** | `rain`, `storm`, `thunder`, `downpour`, `wet`, `drizzle` | Cool slate mist + slanted falling rain streaks |
| **`night`** | `night`, `midnight`, `moon`, `moonlight`, `dark`, `star`, `twilight`, `dusk` | Deep indigo sky + high moon orb + cool cyan rim |
| **`sunset`** | `sunset`, `sunrise`, `golden`, `amber`, `dawn`, `horizon` | Warm burnt-amber glow + diagonal golden shafts |
| **`castle`** | `castle`, `tower`, `keep`, `throne`, `hall`, `stone`, `fortress`, `citadel` | Battlemented stone towers + warm torch amber |
| **`ocean`** | `ocean`, `sea`, `wave`, `ship`, `beach`, `coast`, `river`, `lake` | Deep coastal blues + shimmering horizon |
| **`cavern`** | `cave`, `cavern`, `dungeon`, `tunnel`, `underground`, `crypt` | Dramatic low-key ember shadows |
| **`forest`** *(default)* | `forest`, `wood`, `tree`, `meadow`, `moss`, `fern`, `clearing`, `leaf`, `bridge` | Layered trunks + emerald hills + golden fireflies |

---

## 4. Camera Choreography Moves

Every shot executes closed-form eased interpolation $e = 3u^2 - 2u^3$ in `_camera_offsets(camera_move, u, framing)`:

| Move | Zoom Trajectory | Pan Trajectory | Best Use |
| :--- | :--- | :--- | :--- |
| `push_in` | `base → base + 0.12` | slight tilt up | Building tension or hero focus |
| `pull_out` | `base + 0.14 → base` | centered | Closing reveals & endings |
| `pan_right` / `pan_left` | `base + 0.05` | `-0.055 ↔ +0.055` | Sweeping environments |
| `dramatic_reveal` | `base → base + 0.10` | diagonal lift | Opening establishing shots |
| `close_up_dialogue` | `base → base + 0.07` | gentle arc | Spoken lines & acting beats |
| `dutch_drift` | `base + 0.06` | drifting wave | Action/mystery beats |

---

## 5. `cvg.scene_ir` — Canonical Artifact Slides IR (Profile 1)

Parsed directly in zero-crate Rust (`lab/rust_engine/src/json_ir.rs`) with bounded nesting depth, strict RFC 8259 numbers, and UTF-16 surrogate-pair decoding:

```json
{
  "schema_version": "0.6.0",
  "title": "CodeVideoGeneration Film",
  "width": 640,
  "height": 360,
  "fps": 30,
  "act_duration_s": 2.4,
  "audio_mode": "mix",
  "seed_hash": "4a18c0f2e91b33d0",
  "acts": [
    { "kind": "overview", "title": "CodeVideoGeneration Film", "metrics": {} },
    {
      "kind": "audio",
      "title": "THEME.WAV",
      "source_path": "D:/Projects/CodeVideoGeneration/lab/sample_artifacts/theme.wav",
      "histogram": [0.22, 0.45, 0.78, 0.64, 0.51, 0.39, 0.28, 0.19, 0.33, 0.62, 0.85, 0.71, 0.48, 0.36, 0.24, 0.12]
    }
  ]
}
```

*(Note: Every `source_path` in hand-edited IR JSON is validated against `allowed_input_roots` inside `studio_server.py` before rendering.)*

---

> **Navigation:** [← 03 System Architecture](03-System-Architecture-and-Engines.md) · [05 — Project Management & Workflows →](05-Project-Management-and-Workflows.md)
