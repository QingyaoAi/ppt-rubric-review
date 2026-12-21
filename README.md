# ppt-rubric-review

**Handmade PPT Quality Gate & De-AI-Flavor Skill (v2.6)** — An agent skill and zero-dependency CLI for evaluating, de-AI-ing, and iteratively revising `.pptx` presentations until they reach true handmade quality.

Works across **Claude Code**, **Antigravity**, **Codex**, and **DeepSeek (`dsh`)** using only the Python 3 standard library.

---

## Why This Skill Exists

Most AI-generated slide decks fail in one of six recognizable ways:
1. **Document-slicer & baked-image slop**: baked full-bleed PNG backgrounds or non-editable static PNG/JPG cutouts replacing native editable flowcharts, architecture diagrams, data charts, or slide text, 100% Blank layouts, CSS quarter-point font sizes (`11.25pt` / `14.25pt`), full prose dumped into speaker notes, mismatched hand-typed page numbers, and giant 12+ row tables.
2. **Polished cookie-cutter templates**: clean typography, yet zero real domain visuals (substituted with obscure abstract box diagrams, toy 2–3 bar charts, generic 4-box flows, or bloated multi-scenario tables), bloated outline slides stuffed with descriptions, mechanical bottom red/accent bars stamped onto >60% of slides, verbatim boilerplate copied across slides, leaked AI meta-text, or chart-vs-text numerical contradictions.
3. **Flashy card-buzzword, color-block & rainbow-text decks**: full-screen 3–4 column tinted cards, dark banners, and box-in-box stacking instead of a crisp white canvas with thin dividers; rainbow multi-color body/card text (blue + green + orange + purple/red fighting on the same slide instead of ~80–95% neutral black/dark gray + 1–2 restrained semantic hues); meaningless decorative icons (rockets, gears, lightbulbs, unexplained circles/crosses); neon gradients; and empty slogan prose.
4. **Non-human citations, tracking links & defensive annotations**: raw URLs with `?utm_source=chatgpt.com` / `grounding-api-redirect` (in text or embedded `.rels` hyperlinks), leaked Markdown/search tags (`[title](url)`, `【1†source】`), internal working-file names cited as formal footers (`draft_v3.md`, `内部底表合并版`), robotic per-slide pseudo-source stamps, or over-defensive disclaimers ("for illustrative purposes only", "留档可查 / 避免口径争议").
5. **Stiff AI coinages, over-compressed jargon & unreadable prose**: awkward pseudo-executive coinages (`竞合窗口`, `领跑势能`, `前置化解`, `硬任务已压实`, `共享基座`, `队伍底盘`), non-standard four-character abbreviations that force listeners to pause and guess, and stacked multi-clause modifiers that fail a simple read-aloud check.
6. **Tiny dense text, per-slide word overload, cramped margins & multi-level heading nesting**: squeezing a whole talk into 15–25 crammed slides (with 300–500 Chinese characters or 80–120+ English words in `10–13pt` prose, `12pt` card text, `8–10pt` diagram mosquito text, cramped wrapping footers, orphan single-character line wraps, and 3–5 competing heading tiers) instead of following how real handmade decks work — **light text per slide (moderately fuller in Chinese, even leaner in English) across as many progressive slides as needed**.

`ppt-rubric-review` encodes the **Handmade PPT Rubric v2.6** into an **on-demand forensic scan + visual review + revision loop** (invoked only when you explicitly ask the agent to check or revise a `.pptx` with this skill — not auto-triggered every time you create a deck).

---

## What's New in v2.6 (Visual Craft, Native Editability & Text-Color Restraint)

Building on v2.5's bilingual word budgets and multi-slide progression, **v2.6** empirically calibrates visual & native-craft rules across **35+ real handmade decks** (1,400+ content slides):
- **100% Native Editable Graphics (`S1`, `G1★`, `P8`)**: Self-drawn flowcharts, architecture diagrams, comparison visuals, and data charts must be built with native PPT shapes/charts/textboxes (bitmaps allowed only for real photos, UI screenshots, certificates, or original paper figures). Added `baked_page_image_slides` and `large_diagram_image_slides` XML checks.
- **White Canvas + Neutral-Ink Text Discipline (`S9`, `C2★`, `E1`, `E3`, `P4`)**: Empirically, **85.3%** (median; **93–94%** in academic/teaching) of body text in handmade decks is neutral black/dark gray, and **94.3%** (33/35) have `≤8.5%` of slides with `≥3` chromatic text hues (prose median `0.0%`). v2.6 enforces white/ultra-light canvas + thin dividers (max 1 accent block/slide) and neutral black/dark-gray body text with at most 1–2 fixed semantic hues — with explicit exemptions for 1-to-1 code, formula/algorithm variable, and reasoning-trace legends. Added theme-aware `rainbow_text_slides` & `color_block_overload_slides` XML checks.
- **Minimalist Outlines, Instant-Comprehension Visuals & Projection Hygiene (`B3`, `F2★`, `C4`, `S13`)**: Concise top-level-only outline slides (`bloated_outline_slides`), intuitive custom visuals over obscure box diagrams or multi-scenario tables, eliminating `12pt` card text (`small_card_text_slides`) and diagram mosquito text, wide single-line bottom footers (`cramped_footer_slides` + `S7` plain-footer exemption), and zero orphan-character wraps.

---

## Empirical Benchmarks: Light Per Slide, Generous Slide Count (ZH vs EN)

Calibrated across **36 real handmade decks** (25 Chinese, 11 English; 1,779 content slides across 4 genres) vs AI-generated decks:

| Language & Genre | Typical Per-Slide Load (P25–P75) | Median | P90 | Slide Count & Progressive Unpacking |
|---|---:|---:|---:|---|
| **Chinese · Teaching (`04`)** | `30–90` chars/slide | ~`54` | ~`137` | `30–190+` slides (med `53`), step-by-step unpacking |
| **Chinese · Academic (`03`)** | `60–155` chars/slide | ~`104` | ~`286` | `50–86` slides (med `57`), ~`60%` consecutive same-title |
| **Chinese · Award Defense (`02`)** | `110–220` chars/slide | ~`164` | ~`293` | `26–36` slides, dense authentic visuals + animations |
| **Chinese · Project/Talent (`01`)** | `110–250` chars/slide | ~`196` | ~`340` | `25–94` slides, `60–80%` consecutive same-title |
| **English · Academic & Teaching (`03/04`)** | **`15–45` words/slide** | **~`22–29`** | **~`54`** | `25–135` slides (`100%` use multi-slide unpacking), rarely >`80` words |

- **More slides, lighter pages (`P9`)**: `38.9%` of handmade decks exceed **50 slides** (up to 193 slides), and **`94.4%`** (34/36) split complex topics into consecutive same-title progressive slides (median **`47.0%`** of slides), whereas AI decks compress into `~15–30` slides with `0–10%` unpacking. High slide count with light per-slide load is **never penalized**.
- **Automatic bilingual scan**: `rubric.py scan` detects `zh` vs `en` automatically and applies language-specific density thresholds and multi-slide unpacking checks.

---

## v2.6 Rubric Architecture (Dual-Axis Scoring)

Every presentation is scored on **two independent axes (0–100)**:
- **Overall Handmade Score (0–100)** — 23 universal criteria (88 wt) + 3 active genre-specific criteria (12 wt) = **26 active items / 100 wt**.
- **Anti-AI-Flavor Index (0–100)** — 11 high-discrimination core items (`★`, 41 wt) that block polished empty shells from gaming the score.

| Layer | Components | Role |
|---|---|---|
| **1. Delivery Vetoes** | `V1`–`V4` | Immediate **D-tier block** on fabricated/conflicting data or fake URLs, unreadable damage, missing deliverables / leaked AI meta-text or raw search syntax, or ≥2 hard process red flags |
| **2. AI-Flavor Signals** | `S1`–`S6` (Process) + `S7`–`S13` (Visual/Content/Citations/Language/Readability) | Structured `0 / 1 / 2` red-flag fingerprints covering all six Bad AI archetypes (including `S1` baked backgrounds & non-editable diagram PNGs, `S9` color-block, rainbow-text & icon overload, `S11` non-human links, `S12` stiff AI coinages, and `S13` bilingual per-slide overload, `12pt` card text, diagram mosquito text, cramped margins & multi-tier heading stacking) |
| **3. Universal Core** | 23 items (`A`–`G`, 13 whole-deck + 10 per-page, 88 wt) | Claims & granularity, generous multi-slide progression (`B2`) & minimalist outline/navigation (`B3`), white-canvas layout & safe margins (`C2★`), bilingual word budget (`C1`/`C3★`), projection legibility & typography hygiene (`C4`), flat heading hierarchy (`D1`), natural fluent prose (`D2★`), restrained color blocks & neutral-ink text discipline (`E1`/`E3`), first-hand artifacts & instant-comprehension visuals (`F1★`/`F2★`), natural citations (`F4★`), 100% native editable PPT craft (`G1★`) |
| **4. Genre Modules** | `H1`–`H9` (auto-activates 3 items = 12 wt) | `01/02` Project & Award Defense (`H1`–`H3`) · `03` Academic Talk (`H4`–`H6`) · `04` Teaching Lecture (`H7`–`H9`) · `other` (rescales cleanly from 88 wt) |

### Tier Thresholds

| Tier | Overall | Anti-AI | Hard Constraints |
|---|---:|---:|---|
| **S 级｜优秀手工标杆** | ≥ 88 | ≥ 85 | `V1–V4` all pass · `S1–S13` red flags = 0 · whole-deck 0s = 0 · zero-score slides ≤ 10% |
| **A 级｜良好手工级** | ≥ 75 | ≥ 72 | `V1–V4` all pass · `S1–S6` red flags = 0 · `S7–S13` red flags ≤ 1 |
| **B 级｜混合·短板/AI味** | ≥ 55 | ≥ 40 | Passes vetoes but falls below A-tier |
| **C 级｜明显 AI 味/重做** | < 55 | or < 40 | Severe AI flavor or structural breakdown |
| **D 级｜阻断交付** | Any | Any | Any `V1–V4` veto triggered |

---

## Installation

### Option 1: One-Line Installer (Recommended)

```bash
git clone https://github.com/QingyaoAi/ppt-rubric-review.git
cd ppt-rubric-review

# Install to Claude Code (~/.claude/skills/ppt-rubric-review)
./install.sh --claude

# Or install once in ~/.claude/skills and symlink to Antigravity, Codex, and DeepSeek
./install.sh --all
```

### Option 2: `npx skills` CLI

```bash
npx skills add QingyaoAi/ppt-rubric-review
```

### Option 3: Download Release ZIP

Download `ppt-rubric-review-v2.6.zip` from [Releases](https://github.com/QingyaoAi/ppt-rubric-review/releases) and extract `ppt-rubric-review/` into your agent's skill folder:
- **Claude Code**: `~/.claude/skills/ppt-rubric-review`
- **Antigravity**: `~/.gemini/config/skills/ppt-rubric-review`
- **Codex**: `~/.agents/skills/ppt-rubric-review`
- **DeepSeek (`dsh`)**: `~/.dsh/skills/ppt-rubric-review`

---

## CLI Quick Start (Zero Third-Party Dependencies)

Requires only **Python 3.9+** standard library (`zipfile`, `xml.etree.ElementTree`, `json`, `re`):

```bash
SKILL=~/.claude/skills/ppt-rubric-review

# 1. Inspect v2.6 criteria & anchors for a genre (01 | 02 | 03 | 04 | other)
python3 "$SKILL/scripts/rubric.py" guide --genre 01

# 2. Run instant forensic XML pre-scan on any .pptx
#    (auto-detects zh/en, checks S1-S13: baked/non-editable page images, color-block overload,
#     rainbow/over-colored body text, bloated outline slides, sub-12.5pt card text, cramped
#     wrapping footers, embedded hyperlinks, stiff coinages, bilingual per-slide word budget,
#     multi-slide unpacking & heading nesting)
python3 "$SKILL/scripts/rubric.py" scan /path/to/deck.pptx -o review/scan-v1.json

# 3. Initialize an evidence-backed v2.6 review record
python3 "$SKILL/scripts/rubric.py" init \
  --deck "draft-v1.pptx" --genre 01 --pages 28 --mode full --target 88 \
  -o review/round-01.json

# 4. Validate, score (Overall + Anti-AI + A-H + Tier), and emit prioritized fix_queue
python3 "$SKILL/scripts/rubric.py" score review/round-01.json -o review/score-01.json

# 5. Compare two revision rounds
python3 "$SKILL/scripts/rubric.py" diff review/round-01.json review/round-02.json
```

---

## Repository Structure

```text
.
├── README.md
├── LICENSE
├── install.sh                                       # Cross-agent installer
└── skills/
    └── ppt-rubric-review/
        ├── SKILL.md                                 # Agent runbook (explicit-invocation review & revision loop + P1-P9 quality criteria)
        ├── scripts/
        │   └── rubric.py                            # Zero-dependency CLI (guide / scan / init / score / diff)
        └── references/
            ├── rubric-v2.6.json                     # Machine-readable v2.6 rubric definition
            ├── rubric-v2.6.md                       # Complete scoring anchors, zh/en & text-color benchmarks & anti-false-positive rules
            ├── review-workflow.md                   # CLI guide & de-AI-ing fix playbook
            └── 手工PPT评价量表_v2.6_模板.xlsx        # Blank reusable 6-sheet Excel rubric (1,042 classic formulas)
```

---

## License

MIT License — see [LICENSE](./LICENSE).
