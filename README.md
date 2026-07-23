# Nano Banana Image Generation & Steering Skill

An image-generation skill for AI agents (Claude Code, Gemini CLI, etc.) that
calls Google's real **Nano Banana** model family through the Gemini API:

| Alias | Model id | Role |
| :--- | :--- | :--- |
| `nanobanana-2` | `gemini-3.1-flash-image` | Nano Banana 2 - generalist, up to 4K |
| `nanobanana-2-flash` | `gemini-3.1-flash-lite-image` | Nano Banana 2 Lite - fastest/cheapest, 1K |
| `nanobanana-pro` | `gemini-3-pro-image` | Nano Banana Pro - premium fidelity & text rendering |
| `nanobanana-legacy` | `gemini-2.5-flash-image` | Original Nano Banana (deprecated) |

> **History note:** the original version of this skill (authored by Gemini) was
> a mock - its "API path" unconditionally fell through to a procedural PIL
> renderer that drew the same gold polygon banana for every prompt, regardless
> of API key. It was rewritten (July 2026) to make real Gemini API calls. The
> placeholder renderer survives only behind an explicit `--demo` flag and is
> clearly labeled on the image itself.

## Features

* **Text-to-image** at 512px/1K/2K/4K in ten aspect ratios
* **Reference steering** - style, subject/character, layout, face consistency
  (composed into the prompt; the API has no numeric steering parameters)
* **Multi-image blending** - up to 14 input images on current models
* **Editing & mask-guided edits** - masks are passed as guidance images
* **`--list-models`** - discover every image model your API key can access
* **No silent fallbacks** - missing key or API failure exits loudly with the reason

## Setup

```bash
pip install google-genai pillow
```

Get a key at https://aistudio.google.com/apikey, then provide it via any of
(checked in this order):

1. `--api-key` flag
2. `GEMINI_API_KEY` or `GOOGLE_API_KEY` environment variable
3. `~/.nanobanana/api_key` (file containing only the key)
4. `~/.gemini/.env` (Gemini CLI convention)
5. Bitwarden Secrets Manager via the `bws` CLI — secret named
   `GOOGLE_API_KEY_PREPAID`, `GEMINI_API_KEY`, or `GOOGLE_API_KEY`
   (override with `NANOBANANA_BWS_SECRET`)

Bonus: `imagen-*` model ids (Imagen 4 / Fast / Ultra) work for plain
text-to-image via the `generate_images` endpoint.

## Usage

```bash
python nanobanana/scripts/nanobanana_generate.py \
  -p "A cozy mountain cabin under the northern lights, cinematic" \
  -a 16:9 --resolution 2K -m nanobanana-2 -o cabin.png
```

See `nanobanana/SKILL.md` for the full parameter list and workflow recipes, and
`nanobanana/references/model_specs.md` for per-model specs and steering notes.

## Folder Structure

```
nanobanana-skill/
├── README.md
├── LICENSE                            # MIT
├── nanobanana.skill                   # Packaged copy of the skill (zip of nanobanana/)
└── nanobanana/
    ├── SKILL.md                       # Agent-facing instructions
    ├── scripts/
    │   └── nanobanana_generate.py     # Real Gemini API image generation CLI
    └── references/
        └── model_specs.md             # Real model specs (July 2026)
```

## License

[MIT](LICENSE)
