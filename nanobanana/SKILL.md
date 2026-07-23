---
name: nanobanana
description: Generate and edit images with Google's Nano Banana model family (Nano Banana 2, Nano Banana 2 Lite, Nano Banana Pro) via the Gemini API - text-to-image, style/subject/layout steering with reference images, multi-image blending, and mask-guided edits.
---

# Nano Banana Image Generation Skill

## Overview

This skill generates real AI images by calling Google's Gemini image models
("Nano Banana" family) through the `google-genai` Python SDK. It supports
text-to-image, reference-steered generation, multi-image blending, image
editing, and mask-guided edits.

**Requirements:** `pip install google-genai pillow`, and a Gemini API key from
https://aistudio.google.com/apikey. Key discovery order: `--api-key` flag,
`GEMINI_API_KEY` / `GOOGLE_API_KEY` env vars, `~/.nanobanana/api_key` file,
`~/.gemini/.env`, then Bitwarden Secrets Manager via the `bws` CLI (looks for
`GOOGLE_API_KEY_PREPAID`, `GEMINI_API_KEY`, or `GOOGLE_API_KEY`; override the
secret name with the `NANOBANANA_BWS_SECRET` env var). Without a key the
script exits with an error — it does not silently produce placeholder art.

## Models (ids current as of July 2026)

| Alias | Real model id | Use for |
| :--- | :--- | :--- |
| `nanobanana-2` (default) | `gemini-3.1-flash-image` | General work: strong quality, 4K, good text rendering |
| `nanobanana-2-flash` / `lite` | `gemini-3.1-flash-lite-image` | Fast, cheap drafts and iteration (1K only) |
| `nanobanana-pro` / `pro` | `gemini-3-pro-image` | Highest fidelity, complex composition, precise text, brand/design work |
| `nanobanana-legacy` | `gemini-2.5-flash-image` | Deprecated original; avoid for new work |

Raw `gemini-*` ids also pass through, so newer models work without editing this
skill. `imagen-*` ids (e.g. `imagen-4.0-generate-001`, `imagen-4.0-ultra-generate-001`)
are supported for text-to-image only, via the separate `generate_images`
endpoint. Run with `--list-models` to see every image model your key can access.

## Execution

```bash
python <path-to-skill>/scripts/nanobanana_generate.py [parameters]
```

### Key Parameters

* **`--prompt`, `-p`** (Required): Description of the desired image or edit.
* **`--model`, `-m`**: Model alias or raw `gemini-*` id (default `nanobanana-2`).
* **`--aspect-ratio`, `-a`**: `1:1` (default), `2:3`, `3:2`, `3:4`, `4:3`, `4:5`, `5:4`, `9:16`, `16:9`, `21:9`.
* **`--resolution`**: `512px`, `1K`, `2K`, or `4K` (Nano Banana 2 and Pro; Lite is 1K-only).
* **`--output`, `-o`**: Output PNG path (auto-increments instead of overwriting).
* **`--image`, `-i`**: One or more input image paths (references, blend sources, or the image to edit). Up to 14.
* **`--reference-type`, `-t`**: `style`, `subject`, `layout`, `face-consistency`, or `edit`.
* **`--reference-strength`, `-s`**: 0.0-1.0 (default 0.7). Mapped to prompt wording - the API has no numeric strength knob.
* **`--mask`**: Black-and-white mask image; edits are steered to the white regions (guidance, not a hard constraint).
* **`--negative-prompt`, `-n`**: Things to avoid.
* **`--list-models`**: Show image models available to the configured key.
* **`--demo`**: Offline procedural placeholder, clearly watermarked "NOT AI-generated". Never used automatically.

`--reference-image`/`-r` (single path) and `--blend`/`-b` (multiple paths) are
accepted as aliases for `--image`.

## Workflow Recipes

### 1. Text-to-image
```bash
python scripts/nanobanana_generate.py \
  -p "A sleek cybernetic banana space station orbiting a neon planet, cinematic lighting" \
  -a 16:9 --resolution 2K -o cyber_station.png
```

### 2. Style steering from a reference image
```bash
python scripts/nanobanana_generate.py \
  -p "A mechanical owl perched on a brass wire" \
  -i assets/oil_painting_reference.png -t style -s 0.85 \
  -o stylized_owl.png
```

### 3. Character/subject consistency
```bash
python scripts/nanobanana_generate.py \
  -p "The mascot sprinting through a futuristic stadium, action shot" \
  -i assets/mascot.png -t subject -s 0.8 -m nanobanana-pro \
  -o consistent_character.png
```

### 4. Blending multiple images
```bash
python scripts/nanobanana_generate.py \
  -p "An ancient temple hidden in an overgrown bioluminescent jungle" \
  -i assets/jungle_bg.png assets/temple_ruins.png assets/glowing_crystal.png \
  -a 16:9 -o blended.png
```

### 5. Editing an existing image
```bash
python scripts/nanobanana_generate.py \
  -p "Change the shirt color to forest green; keep everything else identical" \
  -i designs/shirt_v1.png -t edit -o designs/shirt_v2.png
```

## Expert Recommendations

* **Iterate cheap, finish pro:** draft with `nanobanana-2-flash`, refine the
  winning prompt with `nanobanana-2` or `nanobanana-pro` at 2K/4K.
* **Text in images** (logos, typography, labels): use `nanobanana-pro` - it has
  by far the most reliable text rendering.
* **Print/apparel assets:** generate at 4K with `nanobanana-pro`, and put exact
  wording in quotes inside the prompt.
* **Reference limits:** Nano Banana 2 and Pro accept up to 14 input images;
  see [references/model_specs.md](references/model_specs.md) for per-model
  breakdowns, steering guidance, and honest notes on what is prompt-mediated
  versus a real API parameter.
* All generated images carry Google's invisible SynthID watermark (applied by
  the API itself).
