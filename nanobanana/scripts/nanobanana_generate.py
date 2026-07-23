#!/usr/bin/env python3
"""
nanobanana Image Generation & Steering Engine
---------------------------------------------
Generates and edits images with Google's real "Nano Banana" model family via
the google-genai SDK (model ids current as of July 2026):

  nanobanana-2         ->  gemini-3.1-flash-image       (Nano Banana 2, 4K workhorse)
  nanobanana-2-flash   ->  gemini-3.1-flash-lite-image  (Nano Banana 2 Lite, fastest, 1K)
  nanobanana-pro       ->  gemini-3-pro-image           (Nano Banana Pro, premium)
  nanobanana-legacy    ->  gemini-2.5-flash-image       (original Nano Banana, deprecated)

Supports text-to-image, reference steering (style / subject / layout /
face-consistency, mediated through prompt composition), multi-image blending,
image editing, and mask-guided edits (the mask is passed as an input image with
instructions — the Gemini API has no hard mask parameter).

Requires GEMINI_API_KEY (or GOOGLE_API_KEY). There is NO silent fallback: if
the API cannot be reached the script fails loudly. The only way to get a
procedurally drawn placeholder is the explicit --demo flag.
"""

import argparse
import os
import re
import sys
import time
from pathlib import Path

MODEL_ALIASES = {
    "nanobanana": "gemini-3.1-flash-image",
    "nanobanana-2": "gemini-3.1-flash-image",
    "nb2": "gemini-3.1-flash-image",
    "nanobanana-2-flash": "gemini-3.1-flash-lite-image",
    "nanobanana-2-lite": "gemini-3.1-flash-lite-image",
    "lite": "gemini-3.1-flash-lite-image",
    "flash": "gemini-3.1-flash-lite-image",
    "nanobanana-pro": "gemini-3-pro-image",
    "pro": "gemini-3-pro-image",
    "nanobanana-legacy": "gemini-2.5-flash-image",
    "nanobanana-1": "gemini-2.5-flash-image",
    "legacy": "gemini-2.5-flash-image",
}

ASPECT_RATIOS = ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]
RESOLUTIONS = ["512px", "1K", "2K", "4K"]  # Lite is 1K-only; legacy is ~1K
MAX_INPUT_IMAGES = 14

RETRYABLE_CODES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3


def log(msg):
    print(f"[*] {msg}", file=sys.stderr)


def fail(msg, code=1):
    print(f"[-] Error: {msg}", file=sys.stderr)
    sys.exit(code)


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Nano Banana image generation CLI (Gemini image models)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--prompt", "-p", default=None, help="Text prompt describing the desired image or edit (required unless --list-models).")
    parser.add_argument(
        "--model", "-m", default="nanobanana-2",
        help="Model alias (nanobanana-2, nanobanana-2-flash, nanobanana-pro) or a raw model id (gemini-*).",
    )
    parser.add_argument("--aspect-ratio", "-a", choices=ASPECT_RATIOS, default="1:1", help="Output aspect ratio.")
    parser.add_argument(
        "--resolution", choices=RESOLUTIONS, default=None,
        help="Output resolution. nanobanana-2 and nanobanana-pro support up to 4K; lite is 1K-only.",
    )
    parser.add_argument("--output", "-o", default="output.png", help="Output PNG path (auto-increments if it exists).")
    parser.add_argument("--negative-prompt", "-n", default="", help="Elements to avoid (appended to the prompt).")

    parser.add_argument(
        "--image", "-i", nargs="+", default=[],
        help="Input image path(s): references for steering, sources for blending, or the image to edit.",
    )
    parser.add_argument("--reference-image", "-r", default=None, help="Alias for --image with a single path.")
    parser.add_argument("--blend", "-b", nargs="+", default=None, help="Alias for --image with multiple paths.")
    parser.add_argument(
        "--reference-type", "-t",
        choices=["style", "subject", "layout", "face-consistency", "edit"], default=None,
        help="How input images steer generation. Default: images are general references described by the prompt.",
    )
    parser.add_argument(
        "--reference-strength", "-s", type=float, default=0.7,
        help="Steering fidelity 0.0-1.0 (mapped to prompt wording; the API has no numeric strength parameter).",
    )
    parser.add_argument(
        "--mask", default=None,
        help="Black-and-white mask image: edits apply only where white. Passed as guidance, not a hard constraint.",
    )
    parser.add_argument("--api-key", default=None, help="Gemini API key (otherwise GEMINI_API_KEY / GOOGLE_API_KEY / key files).")
    parser.add_argument("--list-models", action="store_true", help="List image-capable models available to your API key, then exit.")
    parser.add_argument("--demo", action="store_true", help="Draw an offline procedural placeholder (no AI model is called).")
    return parser.parse_args()


def resolve_model(name):
    if name in MODEL_ALIASES:
        return MODEL_ALIASES[name]
    if re.match(r"^(gemini|imagen)-", name):
        return name
    fail(f"Unknown model '{name}'. Use an alias ({', '.join(sorted(set(MODEL_ALIASES)))}) or a raw gemini-* id.")


BWS_SECRET_NAMES = ("GOOGLE_API_KEY_PREPAID", "GEMINI_API_KEY", "GOOGLE_API_KEY")


def bws_lookup():
    """Fetch the API key from Bitwarden Secrets Manager (bws CLI), if available."""
    import json
    import subprocess

    names = ([os.environ["NANOBANANA_BWS_SECRET"]] if os.environ.get("NANOBANANA_BWS_SECRET")
             else list(BWS_SECRET_NAMES))
    try:
        proc = subprocess.run(["bws", "secret", "list"], capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    try:
        secrets = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    by_key = {s.get("key"): s.get("value") for s in secrets if isinstance(s, dict)}
    for name in names:
        if by_key.get(name):
            log(f"Using API key '{name}' from Bitwarden Secrets Manager (bws)")
            return by_key[name]
    return None


def discover_api_key(explicit):
    """Key lookup order: --api-key, env vars, ~/.nanobanana/api_key, ~/.gemini/.env, bws."""
    if explicit:
        return explicit
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if os.environ.get(var):
            return os.environ[var]
    key_file = Path.home() / ".nanobanana" / "api_key"
    if key_file.is_file():
        key = key_file.read_text(encoding="utf-8").strip()
        if key:
            log(f"Using API key from {key_file}")
            return key
    gemini_env = Path.home() / ".gemini" / ".env"
    if gemini_env.is_file():
        for line in gemini_env.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*(?:export\s+)?(GEMINI_API_KEY|GOOGLE_API_KEY)\s*=\s*[\"']?([^\"'\s]+)", line)
            if m:
                log(f"Using {m.group(1)} from {gemini_env}")
                return m.group(2)
    return bws_lookup()


def unique_path(path_str):
    path = Path(path_str)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix or ".png"
    n = 1
    while True:
        candidate = path.with_name(f"{stem}_{n}{suffix}")
        if not candidate.exists():
            return candidate
        n += 1


FORMAT_BY_EXT = {".png": ("PNG", "image/png"), ".jpg": ("JPEG", "image/jpeg"),
                 ".jpeg": ("JPEG", "image/jpeg"), ".webp": ("WEBP", "image/webp")}


def desired_format(out_path):
    return FORMAT_BY_EXT.get(Path(out_path).suffix.lower(), ("PNG", "image/png"))


def save_image_bytes(data, out_path):
    """Write image bytes, converting if the actual format doesn't match the extension."""
    import io
    from PIL import Image

    fmt, _ = desired_format(out_path)
    actual = ("PNG" if data.startswith(b"\x89PNG") else
              "JPEG" if data.startswith(b"\xff\xd8") else
              "WEBP" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None)
    if actual == fmt:
        out_path.write_bytes(data)
        return
    img = Image.open(io.BytesIO(data))
    if fmt == "JPEG" and img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGB")
    img.save(out_path, fmt)
    log(f"API returned {actual or 'unknown format'}; converted to {fmt} for {out_path.name}")


def strength_wording(s):
    if s >= 0.85:
        return "Follow the reference with strict fidelity."
    if s >= 0.6:
        return "Follow the reference closely."
    if s >= 0.35:
        return "Let the reference clearly influence the result, while allowing creative interpretation."
    return "Use the reference only as loose inspiration."


def compose_prompt(args, image_count, has_mask):
    parts = []
    if image_count and args.reference_type:
        fidelity = strength_wording(args.reference_strength)
        noun = "images" if image_count > 1 else "image"
        directives = {
            "style": (
                f"Use the provided reference {noun} strictly as a STYLE reference: replicate the artistic style, "
                f"medium, color palette, lighting, and texture, but do NOT copy the subject matter. {fidelity}"
            ),
            "subject": (
                f"The provided reference {noun} show(s) a specific subject/character. Keep that subject's identity, "
                f"features, colors, and proportions consistent while placing it in the new scene. {fidelity}"
            ),
            "face-consistency": (
                f"The provided reference {noun} show(s) a person's face. Preserve their exact facial identity and "
                f"likeness in the generated image. {fidelity}"
            ),
            "layout": (
                f"Use the provided reference {noun} for LAYOUT only: match the composition, spatial arrangement, "
                f"and structural lines, but freely restyle the content. {fidelity}"
            ),
            "edit": (
                f"Edit the provided {noun}. Apply only the requested change and keep everything else "
                f"(subject, style, lighting, background, composition) identical."
            ),
        }
        parts.append(directives[args.reference_type])
    elif image_count > 1:
        parts.append(
            f"Blend the {image_count} provided images into one single cohesive image, harmonizing their subjects, "
            f"lighting, and style."
        )
    if has_mask:
        parts.append(
            "The final input image is a black-and-white MASK: apply the requested changes only in the white regions "
            "and keep the black regions pixel-identical to the original."
        )
    parts.append(args.prompt)
    if args.negative_prompt:
        parts.append(f"Do not include: {args.negative_prompt}.")
    return "\n\n".join(parts)


def list_models(api_key):
    from google import genai
    client = genai.Client(api_key=api_key)
    log("Querying available models...")
    found = []
    for m in client.models.list():
        name = (m.name or "").removeprefix("models/")
        if "image" in name or "imagen" in name:
            found.append((name, getattr(m, "display_name", "") or ""))
    alias_reverse = {}
    for alias, target in MODEL_ALIASES.items():
        alias_reverse.setdefault(target, []).append(alias)
    for name, display in sorted(found):
        aliases = f"  (aliases: {', '.join(sorted(alias_reverse[name]))})" if name in alias_reverse else ""
        print(f"  {name:<40} {display}{aliases}")
    if not found:
        print("  No image models visible to this API key.")


def run_imagen_generation(args, model, api_key):
    """Imagen models use the generate_images endpoint and are text-to-image only."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    log(f"Requesting {model} (aspect {args.aspect_ratio}) via generate_images ...")
    config_kwargs = {"number_of_images": 1, "aspect_ratio": args.aspect_ratio}
    if args.resolution in ("1K", "2K"):
        config_kwargs["image_size"] = args.resolution
    elif args.resolution:
        log(f"Warning: Imagen supports 1K/2K only; ignoring --resolution {args.resolution}.")
    try:
        response = client.models.generate_images(
            model=model,
            prompt=compose_prompt(args, 0, False),
            config=types.GenerateImagesConfig(**config_kwargs),
        )
    except Exception as e:
        fail(f"Imagen API call failed: {e}")
    if not getattr(response, "generated_images", None):
        fail(f"Imagen returned no image (possibly filtered). Response: {response}")
    saved = []
    for gen in response.generated_images:
        out = unique_path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        save_image_bytes(gen.image.image_bytes, out)
        saved.append(out)
    return saved


def run_api_generation(args, model, api_key, image_paths):
    from google import genai
    from google.genai import types
    from PIL import Image

    contents = []
    for p in image_paths:
        if not os.path.exists(p):
            fail(f"Input image not found: {p}")
        contents.append(Image.open(p))
    if args.mask:
        if not os.path.exists(args.mask):
            fail(f"Mask image not found: {args.mask}")
        contents.append(Image.open(args.mask))

    full_prompt = compose_prompt(args, len(image_paths), bool(args.mask))
    contents.append(full_prompt)

    image_config_kwargs = {"aspect_ratio": args.aspect_ratio}
    if args.resolution:
        if model == "gemini-3.1-flash-lite-image" and args.resolution != "1K":
            log("Warning: Nano Banana 2 Lite only supports 1K output; the API may reject this resolution.")
        elif model == "gemini-2.5-flash-image":
            log("Warning: legacy Nano Banana ignores/rejects explicit resolutions; use nanobanana-2 for 2K/4K.")
        image_config_kwargs["image_size"] = args.resolution

    # The Developer API offers no output-format control (image_output_options is
    # Vertex/Enterprise-only) and gemini-3.x models return JPEG; save_image_bytes
    # converts locally to match the output extension.
    fmt, _ = desired_format(args.output)

    config = types.GenerateContentConfig(
        response_modalities=["TEXT", "IMAGE"],
        image_config=types.ImageConfig(**image_config_kwargs),
    )

    client = genai.Client(api_key=api_key)
    log(f"Requesting {model} (aspect {args.aspect_ratio}"
        + (f", {args.resolution}" if args.resolution else "") + f", {fmt}) ...")

    response = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
            break
        except Exception as e:
            code = getattr(e, "code", None) or getattr(getattr(e, "response", None), "status_code", None)
            if code in RETRYABLE_CODES and attempt < MAX_ATTEMPTS:
                wait = 3 * attempt
                log(f"Transient API error ({code}), retrying in {wait}s (attempt {attempt}/{MAX_ATTEMPTS})...")
                time.sleep(wait)
                continue
            fail(f"Gemini API call failed: {e}")

    if not response.candidates:
        feedback = getattr(response, "prompt_feedback", None)
        fail(f"No candidates returned. The prompt may have been blocked. Feedback: {feedback}")

    saved = []
    texts = []
    for part in response.candidates[0].content.parts or []:
        if getattr(part, "inline_data", None) and part.inline_data.data:
            out = unique_path(args.output)
            out.parent.mkdir(parents=True, exist_ok=True)
            save_image_bytes(part.inline_data.data, out)
            saved.append(out)
        elif getattr(part, "text", None):
            texts.append(part.text)

    for t in texts:
        log(f"Model note: {t.strip()}")
    if not saved:
        finish = getattr(response.candidates[0], "finish_reason", None)
        detail = " ".join(texts) or f"finish_reason={finish}"
        fail(f"The model returned no image. {detail}")
    return saved


def generate_demo_placeholder(args):
    """Explicit --demo mode only: draws a labeled procedural placeholder with PIL."""
    from PIL import Image, ImageDraw, ImageFilter
    import random

    ratio_sizes = {"1:1": (1024, 1024), "16:9": (1344, 768), "9:16": (768, 1344),
                   "4:3": (1152, 864), "3:4": (864, 1152), "3:2": (1216, 812), "2:3": (812, 1216),
                   "4:5": (896, 1120), "5:4": (1120, 896), "21:9": (1536, 658)}
    width, height = ratio_sizes.get(args.aspect_ratio, (1024, 1024))
    random.seed(args.prompt)

    img = Image.new("RGB", (width, height), (24, 24, 32))
    draw = ImageDraw.Draw(img)
    palette = [(120, 60, 220), (230, 80, 160), (255, 180, 100)]
    for y in range(height):
        t = y / height
        c1, c2 = (palette[0], palette[1]) if t < 0.5 else (palette[1], palette[2])
        f = t * 2 if t < 0.5 else (t - 0.5) * 2
        draw.line([(0, y), (width, y)], fill=tuple(int(a + (b - a) * f) for a, b in zip(c1, c2)))
    overlay = Image.new("RGBA", (width, height))
    odraw = ImageDraw.Draw(overlay)
    for _ in range(12):
        cx, cy, r = random.randint(0, width), random.randint(0, height), random.randint(60, 240)
        col = random.choice(palette)
        odraw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col + (random.randint(20, 60),))
    img = Image.alpha_composite(img.convert("RGBA"), overlay.filter(ImageFilter.GaussianBlur(12))).convert("RGB")
    draw = ImageDraw.Draw(img)
    banner_h = 90
    draw.rectangle([0, height - banner_h, width, height], fill=(12, 12, 12))
    shown = args.prompt if len(args.prompt) < 70 else args.prompt[:67] + "..."
    draw.text((24, height - banner_h + 16), f'DEMO MODE — procedural placeholder, NOT AI-generated', fill=(255, 120, 120))
    draw.text((24, height - banner_h + 44), f'PROMPT: "{shown}"', fill=(230, 230, 230))

    out = unique_path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return [out]


def main():
    args = parse_arguments()

    if args.list_models:
        api_key = discover_api_key(args.api_key)
        if not api_key:
            fail("--list-models needs an API key (see https://aistudio.google.com/apikey).", code=2)
        list_models(api_key)
        return

    if not args.prompt:
        fail("--prompt is required (unless using --list-models).", code=2)

    image_paths = list(args.image)
    if args.reference_image:
        image_paths.append(args.reference_image)
    if args.blend:
        image_paths.extend(args.blend)
    if len(image_paths) > MAX_INPUT_IMAGES:
        fail(f"Too many input images ({len(image_paths)}); the API supports at most {MAX_INPUT_IMAGES}.")

    if args.demo:
        saved = generate_demo_placeholder(args)
        print(f"[+] DEMO placeholder saved (no AI model was called): {saved[0].resolve()}")
        return

    model = resolve_model(args.model)
    if model == "gemini-2.5-flash-image" and len(image_paths) > 3:
        log(f"Warning: {len(image_paths)} input images; legacy gemini-2.5-flash-image works best with 3 or fewer "
            f"(nanobanana-2 and nanobanana-pro handle up to {MAX_INPUT_IMAGES}).")

    api_key = discover_api_key(args.api_key)
    if not api_key:
        fail(
            "No Gemini API key found. Get a key at https://aistudio.google.com/apikey then either:\n"
            "      - set the GEMINI_API_KEY environment variable,\n"
            "      - save the key as the only contents of ~/.nanobanana/api_key, or\n"
            "      - store it in Bitwarden Secrets Manager as GOOGLE_API_KEY_PREPAID / GEMINI_API_KEY\n"
            "        (requires the bws CLI with a configured access token).\n"
            "    (No image was generated; this tool does not fall back to placeholders.)",
            code=2,
        )

    if model.startswith("imagen-"):
        if image_paths or args.mask:
            fail("Imagen models are text-to-image only in this skill; use a Nano Banana model "
                 "(nanobanana-2 / nanobanana-pro) for reference, blend, edit, or mask workflows.")
        saved = run_imagen_generation(args, model, api_key)
    else:
        saved = run_api_generation(args, model, api_key, image_paths)
    for p in saved:
        print(f"[+] Image saved: {p.resolve()}")


if __name__ == "__main__":
    main()
