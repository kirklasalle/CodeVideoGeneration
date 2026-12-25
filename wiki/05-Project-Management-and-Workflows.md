# 05 — Project Management & Workflows

> **Navigation:** [← 04 StoryIR & SceneIR](04-StoryIR-and-SceneIR-Specification.md) · **05 Project Management** · [06 Compute Backends & Colab Pro →](06-Compute-Backends-and-Colab-Pro.md)

Added in **`v0.8.0`**, **Project Management** turns CodeVideo Studio from a single-session renderer into a durable, multi-episode production workspace—saving every story, portrait, audio track, style preset, director note, and render history safely on disk.

---

## 1. Durable Storage Layout & Entity Model

Projects live inside `d:\Projects\CodeVideoGeneration\lab\projects\` (excluded from Git via `.gitignore`, kept cleanly on `D:` away from `C:\Temp`):

```mermaid
erDiagram
    PROJECT ||--o{ ASSET : owns
    PROJECT ||--o{ RENDER_RECORD : records
    PROJECT {
        string id PK "prj_<10hex>"
        string schema "cvg.project/v1"
        string name "Lantern Valley Ep. 1"
        string profile "slides | animation_2d | video_production"
        string status "draft | in_progress | rendered | archived"
        boolean pinned
        int revision "monotonically incremented"
        string[] tags
        string notes "Director notes"
        json slides_state
        json story_state
        datetime created_at
        datetime updated_at
    }
    ASSET {
        string filename PK "prot_*, voice_*, score_*, art_*"
        string storage "assets/<filename>"
        string mime "image/*, audio/*, text/*"
    }
    RENDER_RECORD {
        string job_id PK
        string trace_id
        string output_name
        string media_url
        float file_size_mb
        float duration_s
        float av_sync_ms
        string codec_used
        json keyframes
    }
```

---

## 2. Automatic Temp-to-Asset Promotion Lifecycle

When you drag-and-drop a protagonist image or `.wav` score in Studio, it initially lands in `%TEMP%\codevideo_studio_uploads`. Windows can purge `%TEMP%` on reboot. The moment you **Create** or **Save** a project, `ProjectManager` automatically **promotes** every temp upload into the project's durable `assets/` folder and rewrites the manifest paths:

```mermaid
stateDiagram-v2
    [*] --> TempUpload: User uploads portrait / WAV / artifact
    TempUpload --> ActiveWorkspace: Immediate preview in browser
    ActiveWorkspace --> PromotedAsset: Create or Save Project (Ctrl+S / 2.5s auto-save)
    PromotedAsset --> DurableDisk: Copied to lab/projects/<id>/assets/
    DurableDisk --> ClonedAsset: Duplicate Project (paths remapped)
    DurableDisk --> PortableZip: Export .cvg.zip (relative assets/ paths)
    DurableDisk --> [*]: 2-Click Confirm Delete
```

---

## 3. Built-In Starter Templates & Smart Folder Import

| Template ID | Name | Profile | Pre-Populated Content |
| :--- | :--- | :--- | :--- |
| **`animated_adventure_2d`** | *Lantern Valley Adventure (2D Local 2.5D)* | `animation_2d` | Classic Cel / Local 2.5D parallax story starter with voiced dialogue |
| **`watercolor_fable_2d`** | *Botanical Fable (Watercolor On-Twos)* | `animation_2d` | Soft botanical watercolor palette with stepped 12 fps hand-drawn cadence |
| **`cinema_short`** | *Coastal Crossing (True Video Production)* | `video_production` | Golden Hour look, human auto lip-sync routing, coastal cliff starter shot |
| **`documentary_nature`** | *Wild Horizon Mini-Doc (Documentary)* | `video_production` | Clean documentary naturalism look for narrated shorts |
| **`slides_showcase`** | *Technical & Data Deck (Animated Slides)* | `slides` | Pure-code deterministic HD presentation settings |
| **`blank`** | *Blank Multi-Profile Workspace* | chosen | Clean slate — ideal before dropping your project folder |

> **Smart Folder Drag-and-Drop (`v0.9.0`):** Drag an entire folder from Explorer into the Project Hub (or click **Choose Folder** / enter an allowlisted local folder path). `lab/engine/folder_classifier.py` recursively classifies scripts, character art, scene plates, voice samples, musical scores, CSV/JSON & code—then auto-configures the Studio profile, cast, script, audio, and tags with 1-click role reassignment (`Set Hero`, `Set Score`, `Set Voice`, `Load Script`).

---

## 4. Studio Project Hub UI/UX

- **Active Project Strip (Top Profile Bar):**
  - **Project Chip:** Shows current project name, **amber dirty dot** (`●`) when unsaved edits exist, and live status (`Saved r3`, `Saving...`, `Unsaved`).
  - **`Save` (`Ctrl+S`):** Immediately persists and promotes new uploads.
  - **`+ New`:** Opens the slide-over **Project Hub Drawer** focused on project creation.
- **Slide-Over Project Hub Drawer (`role="dialog"`, `Escape` to close):**
  - Quick Create bar with Name + Template picker + `Save Current Unsaved Workspace as New Project` button.
  - Live search (matches name, description, protagonist name, and tags), Profile filter pills (`All`, `Slides`, `2D`, `Cinema`), and `Archived` toggle.
  - Card grid with real thumbnail previews (or crisp monogram fallback), pin star (`★`), profile/status badges, tag chips, render count, and actions: **`Open`**, **`Copy`**, **`ZIP`**, **`Archive`/`Restore`**, and **2-click inline `Confirm?` Delete** (zero blocking browser popups!).
- **Right Inspector — `Project & History` Tab:**
  - Inline editing for Name, Status (`draft`, `in_progress`, `rendered`, `archived`), comma-separated Tags, and **Director Notes**.
  - **Render History:** Up to 25 completed renders linked to the project—each showing filename, timestamp, size, duration, A/V sync ms, and a one-click **`Open in Review`** button that loads that exact MP4 & keyframe filmstrip straight back into Step 4!
- **Auto-Save & Session Restore:**
  - Edits trigger a debounced **`2.5s` auto-save** whenever a project is open.
  - Reloading your browser automatically re-opens the last active project via `localStorage` (`cvg_active_project_id`).

---

## 5. Portable Backups (`.cvg.zip` Export)

Clicking **`ZIP`** on any project card (or `GET /api/projects/<id>/export`) streams an in-memory deflated `.cvg.zip` archive containing:
1. A portable `project.json` with all local Windows drive paths rewritten to relative `assets/<filename>` links.
2. Every promoted image, `.wav` audio stem, script, and artifact file inside `assets/`.

---

> **Navigation:** [← 04 StoryIR & SceneIR](04-StoryIR-and-SceneIR-Specification.md) · [06 — Compute Backends & Colab Pro →](06-Compute-Backends-and-Colab-Pro.md)
