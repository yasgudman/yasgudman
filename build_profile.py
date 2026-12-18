#!/usr/bin/env python3
"""
build_profile.py - Generate an animated Linux terminal (tmux + btop + Neovim)
GitHub profile SVG (profile.svg) with pixel-accurate Madara ASCII art and
update README.md.

100% pure SVG + CSS @keyframes (no JavaScript, no external fonts/images).
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REPO_DIR = Path(__file__).resolve().parent
INPUT_IMAGE = REPO_DIR / "madara.jpg"
OUTPUT_SVG = REPO_DIR / "profile.svg"
README_PATH = REPO_DIR / "README.md"

# Canvas dimensions
CANVAS_W = 1120
CANVAS_H = 630

# ASCII grid parameters (compensated for ~0.6 monospace aspect ratio)
# 100 cols * (8.0 * 0.6 = 4.8px) = 480px (~91.6% of 524px left panel)
# 55 rows * 8.8px = 484px -> crisp 1:1 square proportion
ASCII_COLS = 100
ASCII_ROWS = 55
ASCII_FONT_SIZE = 8.0
ASCII_LINE_HEIGHT = 8.8

# XML-safe dense ASCII ramp (dark -> bright, no <, >, &)
ASCII_RAMP = " .:-=+*#%@"

# Monochrome obsidian-to-silver palette:
# index 0 = deep lineart/pupil, index 1-2 = lifted dark hair (#263244 - #3b4d66),
# index 3-7 = midtones & bright skin highlights
MONO_PALETTE = [
    "#0f172a",
    "#2d3c52",
    "#465b78",
    "#5d738e",
    "#7e94ae",
    "#a4b8ce",
    "#cddbe8",
    "#f1f5f9",
]

# Sharingan crimson highlight (glowing) & muted dark-red armor palette (no glow)
SHARINGAN_COLOR = "#ff2a4b"
ARMOR_DARK_COLOR = "#7a2333"
ARMOR_LIGHT_COLOR = "#a63044"

# Image preprocessing tuning
CONTRAST_FACTOR = 1.25
SHARPNESS_FACTOR = 2.0
EDGE_DARKEN_WEIGHT = 0.55
MIN_FILTER_BLEND = 0.28

# Font stack (GitHub-safe monospace fallbacks)
FONT_STACK = (
    "'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, "
    "Menlo, Monaco, Consolas, monospace"
)


def center_crop_square(img: Image.Image) -> Image.Image:
    """Crop image to a centered 1:1 square."""
    w, h = img.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    return img.crop((left, top, left + side, top + side))


def is_sharingan_red(
    r: int,
    g: int,
    b: int,
    orig_lum: float,
    row: int,
    rows: int,
) -> bool:
    """
    Detect vivid red pixels belonging to Madara's Sharingan iris while:
    1. Excluding warm skin tones and dark brownish-red collar/armor at bottom.
    2. Keeping the dark center pupil uncolored so the Sharingan ring reads clearly.
    """
    in_eye_band = int(rows * 0.25) <= row <= int(rows * 0.43)
    if not in_eye_band:
        return False
    dom = r - max(g, b)
    # Keep dark pupils dark (do not turn near-black pupil pixels red)
    if orig_lum < 36 or r < 102:
        return False
    return dom > 46 and r > g * 1.50 and r > b * 1.50


def is_armor_red(r: int, g: int, b: int, row: int, rows: int) -> bool:
    """
    Detect Madara's dark crimson armor plates along the lower left/right edges
    without touching warm skin tones or hair.
    """
    if row < int(rows * 0.55):
        return False
    dom = r - max(g, b)
    return 32 <= r <= 105 and dom >= 14 and r > g * 1.50 and r > b * 1.50


def build_ascii_rows(image_path: Path) -> Tuple[List[List[Tuple[str, str, bool]]], int]:
    """
    Convert Madara image into rows of RLE-merged (text, hex_color, is_red) spans.
    Combines edge/lineart extraction with dark-hair shadow lift so:
    - Hair silhouette fills the full left panel (#263244 - #3b4d66)
    - Nose, mouth, chin, brows & Edo Tensei cracks stay razor-sharp
    - Sharingan iris glows crimson while the black center pupil remains dark
    """
    if not image_path.exists():
        raise FileNotFoundError(f"Source image not found: {image_path}")

    img = Image.open(image_path).convert("RGB")
    img = center_crop_square(img)

    # 1. Clean downsampled color map for Sharingan iris detection
    color_small = img.resize((ASCII_COLS, ASCII_ROWS), Image.Resampling.LANCZOS)
    # Tight pupil probe: detect the small black pupil center inside each Sharingan
    pupil_probe = (
        ImageOps.grayscale(img)
        .filter(ImageFilter.MinFilter(5))
        .resize((ASCII_COLS, ASCII_ROWS), Image.Resampling.NEAREST)
    )

    # 2. High-res grayscale & edge/lineart extraction (preserves thin dark cracks & facial lines)
    gray_hi = ImageOps.grayscale(img)
    gray_hi = ImageEnhance.Contrast(gray_hi).enhance(CONTRAST_FACTOR)
    gray_hi = ImageEnhance.Sharpness(gray_hi).enhance(SHARPNESS_FACTOR)
    gray_hi = gray_hi.filter(ImageFilter.UnsharpMask(radius=1.4, percent=140, threshold=2))

    # Extract crisp lineart edges & morphological dark lines before downsampling
    edges_hi = gray_hi.filter(ImageFilter.FIND_EDGES)
    edges_small = edges_hi.resize((ASCII_COLS, ASCII_ROWS), Image.Resampling.LANCZOS)

    dark_lines_hi = gray_hi.filter(ImageFilter.MinFilter(3))
    blended_hi = Image.blend(gray_hi, dark_lines_hi, MIN_FILTER_BLEND)
    luma_small = blended_hi.resize((ASCII_COLS, ASCII_ROWS), Image.Resampling.LANCZOS)
    raw_gray_small = ImageOps.grayscale(img).resize((ASCII_COLS, ASCII_ROWS), Image.Resampling.LANCZOS)

    c_px = color_small.load()
    l_px = luma_small.load()
    e_px = edges_small.load()
    rg_px = raw_gray_small.load()
    pp_px = pupil_probe.load()

    ramp_max = len(ASCII_RAMP) - 1

    rows_spans: List[List[Tuple[str, str, bool]]] = []
    red_count = 0

    for y in range(ASCII_ROWS):
        spans: List[Tuple[str, str, bool]] = []
        cur_chars: List[str] = []
        cur_color: str | None = None
        cur_red = False

        for x in range(ASCII_COLS):
            cr, cg, cb = c_px[x, y]
            raw_lum = float(rg_px[x, y])
            base_lum = float(l_px[x, y])
            edge_val = float(e_px[x, y])
            pupil_dark = float(pp_px[x, y])

            # Subtract strong edges primarily on brighter skin/face regions so
            # Edo Tensei cracks, nose, mouth, jaw, and brows carve crisp dark lines.
            edge_penalty = edge_val * EDGE_DARKEN_WEIGHT if raw_lum > 48 else edge_val * 0.18
            effective_lum = max(0.0, min(255.0, base_lum - edge_penalty))

            # Check Sharingan iris while preserving dark center pupil
            red_flag = is_sharingan_red(cr, cg, cb, raw_lum, y, ASCII_ROWS)
            is_pupil = red_flag and pupil_dark < 22 and cr < 165
            if is_pupil:
                red_flag = False

            armor_flag = (not red_flag) and (not is_pupil) and is_armor_red(cr, cg, cb, y, ASCII_ROWS)

            if red_flag:
                red_count += 1
                color = SHARINGAN_COLOR
                red_strength = max(0.0, min(1.0, (cr - max(cg, cb)) / 130.0))
                char_idx = max(6, min(ramp_max, int(round(6 + red_strength * (ramp_max - 6)))))
                ch = ASCII_RAMP[char_idx]
            elif is_pupil:
                # Keep black pupil center visibly dark inside the glowing red Sharingan ring
                ch = "."
                color = MONO_PALETTE[0]
            elif armor_flag:
                # Subtle muted crimson for Madara's Sengoku armor plates (no glow)
                if cr >= 52:
                    ch = "#" if effective_lum >= 26 else "+"
                    color = ARMOR_LIGHT_COLOR
                else:
                    ch = "=" if effective_lum >= 18 else "-"
                    color = ARMOR_DARK_COLOR
            else:
                # Zone-aware tonal mapping:
                # - True black lineart/cracks/pupils (< 14): dark recess so lines pop
                # - Dark right/bang hair (14..38): lifted #2d3c52 with visible ':' / '-'
                # - Mid-dark left hair (38..76): #465b78 with '=' / '+'
                # - Face/skin & highlights (76..255): smooth high-detail ramp
                if effective_lum < 14:
                    ch = " " if effective_lum < 7 else "."
                    color = MONO_PALETTE[0]
                elif effective_lum < 38:
                    ch = ":" if effective_lum < 22 else "-"
                    color = MONO_PALETTE[1]
                elif effective_lum < 76:
                    ch = "=" if effective_lum < 56 else "+"
                    color = MONO_PALETTE[2]
                else:
                    t = (effective_lum - 76.0) / (255.0 - 76.0)
                    t = max(0.0, min(1.0, t))
                    # Map 0..1 across ramp indices 3..9 ('='..'@') and palette 3..7
                    char_idx = 3 + int(round(t * (ramp_max - 3)))
                    pal_idx = 3 + int(round(t * (len(MONO_PALETTE) - 1 - 3)))
                    ch = ASCII_RAMP[char_idx]
                    color = MONO_PALETTE[pal_idx]

            if color == cur_color and red_flag == cur_red:
                cur_chars.append(ch)
            else:
                if cur_chars and cur_color is not None:
                    spans.append(("".join(cur_chars), cur_color, cur_red))
                cur_chars = [ch]
                cur_color = color
                cur_red = red_flag

        if cur_chars and cur_color is not None:
            spans.append(("".join(cur_chars), cur_color, cur_red))

        rows_spans.append(spans)

    return rows_spans, red_count


def render_ascii_svg(
    rows_spans: List[List[Tuple[str, str, bool]]],
    origin_x: float,
    origin_y: float,
) -> str:
    """
    Render RLE spans into compact SVG <text>/<tspan> lines.
    The Sharingan glow layer mirrors the exact row text with invisible spacers
    so red eye glow aligns sub-pixel accurately across every monospace font.
    """
    base_lines: List[str] = []
    glow_lines: List[str] = []

    for row_idx, spans in enumerate(rows_spans):
        y = origin_y + row_idx * ASCII_LINE_HEIGHT
        tspans: List[str] = []
        glow_tspans: List[str] = []
        has_red = False

        for text, color, is_red in spans:
            escaped = html.escape(text, quote=False)
            if is_red:
                has_red = True
                tspans.append(
                    f'<tspan class="sharingan" fill="{color}">{escaped}</tspan>'
                )
                glow_tspans.append(f'<tspan fill="{color}">{escaped}</tspan>')
            else:
                tspans.append(f'<tspan fill="{color}">{escaped}</tspan>')
                glow_tspans.append(f'<tspan fill="none">{escaped}</tspan>')

        base_lines.append(
            f'    <text x="{origin_x:.2f}" y="{y:.2f}" class="ascii-row" '
            f'xml:space="preserve">{"".join(tspans)}</text>'
        )
        if has_red:
            glow_lines.append(
                f'    <text x="{origin_x:.2f}" y="{y:.2f}" class="ascii-row" '
                f'xml:space="preserve">{"".join(glow_tspans)}</text>'
            )

    lines: List[str] = ['  <g class="ascii-art">']
    lines.extend(base_lines)
    lines.append("  </g>")
    if glow_lines:
        lines.append('  <g class="sharingan-layer" filter="url(#sharingan-glow)">')
        lines.extend(glow_lines)
        lines.append("  </g>")
    return "\n".join(lines)


def render_btop_bars() -> str:
    """Render the 4 btop-style animated telemetry progress bars."""
    items = [
        ("WEB / 3D", 90, "#38bdf8", "Next.js · Three.js", 0.15),
        ("AUTOMATION", 85, "#4ade80", "Node.js · Lua · Bash", 0.30),
        ("AI AGENTS", 85, "#fbbf24", "CLI · MCP · VPS", 0.45),
        ("INFRA", 75, "#f43f5e", "Ubuntu · SSH", 0.60),
    ]

    out: List[str] = []
    start_y = 290
    row_step = 34
    bar_x = 674
    total_blocks = 16
    block_w = 8
    block_gap = 2
    block_h = 12

    for idx, (label, pct, color, stack, delay) in enumerate(items):
        y = start_y + idx * row_step
        filled_blocks = round(total_blocks * pct / 100.0)

        out.append('  <g class="telemetry-row">')
        out.append(
            f'    <text x="566" y="{y}" class="mono-telemetry" fill="#e2e8f0" font-weight="700">'
            f"{html.escape(label)}</text>"
        )

        # Background dim btop blocks
        out.append(f'    <g transform="translate({bar_x}, {y - 10})">')
        for b in range(total_blocks):
            bx = b * (block_w + block_gap)
            out.append(
                f'      <rect x="{bx}" y="0" width="{block_w}" height="{block_h}" '
                f'rx="1.5" fill="#1e293b"/>'
            )
        # Animated filled blocks
        out.append(
            f'      <g class="bar-fill" style="animation-delay: {delay:.2f}s;">'
        )
        for b in range(filled_blocks):
            bx = b * (block_w + block_gap)
            out.append(
                f'        <rect x="{bx}" y="0" width="{block_w}" height="{block_h}" '
                f'rx="1.5" fill="{color}"/>'
            )
        out.append("      </g>")
        out.append("    </g>")

        # Percentage and stack summary
        out.append(
            f'    <text x="844" y="{y}" class="mono-telemetry" fill="{color}" font-weight="700">'
            f"{pct}%</text>"
        )
        out.append(
            f'    <text x="888" y="{y}" class="mono-stack" fill="#94a3b8">'
            f"{html.escape(stack)}</text>"
        )
        out.append("  </g>")

    return "\n".join(out)


def generate_svg(rows_spans: List[List[Tuple[str, str, bool]]]) -> str:
    """Assemble the complete animated terminal profile SVG."""
    # Left panel inner viewport: x=14..538 (w=524), y=48..584 (h=536)
    # Header bar: y=48..76 (h=28). Inner clip: x=20..532 (w=512), y=78..580 (h=502)
    ascii_block_w = ASCII_COLS * (ASCII_FONT_SIZE * 0.6)
    ascii_block_h = ASCII_ROWS * ASCII_LINE_HEIGHT
    ascii_x = 20.0 + (512.0 - ascii_block_w) / 2.0
    ascii_y = 78.0 + (502.0 - ascii_block_h) / 2.0 + ASCII_FONT_SIZE * 0.85

    ascii_svg = render_ascii_svg(rows_spans, ascii_x, ascii_y)
    btop_svg = render_btop_bars()

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_W}" height="{CANVAS_H}" viewBox="0 0 {CANVAS_W} {CANVAS_H}" role="img" aria-label="yasgudman Linux terminal GitHub profile">
  <title>yasgudman@vps — Linux Terminal Profile</title>
  <defs>
    <clipPath id="madara-clip">
      <rect x="20" y="78" width="512" height="502" rx="4"/>
    </clipPath>

    <linearGradient id="scanline-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0"/>
      <stop offset="55%" stop-color="#38bdf8" stop-opacity="0.08"/>
      <stop offset="92%" stop-color="#38bdf8" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </linearGradient>

    <filter id="sharingan-glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2.2" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>

  <style>
    text {{
      font-family: {FONT_STACK};
      font-variant-ligatures: none;
    }}
    .topbar-text {{
      font-size: 12px;
      letter-spacing: 0.1px;
    }}
    .panel-title {{
      font-size: 11.5px;
      font-weight: 700;
      letter-spacing: 0.8px;
    }}
    .mono-json {{
      font-size: 14px;
    }}
    .mono-telemetry {{
      font-size: 13.5px;
    }}
    .mono-stack {{
      font-size: 12.5px;
    }}
    .mono-xs {{
      font-size: 11px;
    }}
    .mono-git {{
      font-size: 13.5px;
    }}
    .nvim-text {{
      font-size: 11.5px;
      letter-spacing: 0.1px;
    }}
    .ascii-row {{
      font-size: {ASCII_FONT_SIZE:.1f}px;
      letter-spacing: 0;
    }}

    @keyframes pulseActive {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.35; }}
    }}
    .active-blink {{
      animation: pulseActive 2.2s ease-in-out infinite;
    }}

    @keyframes scanSweep {{
      0% {{ transform: translateY(-48px); }}
      100% {{ transform: translateY(516px); }}
    }}
    .scanline {{
      animation: scanSweep 5.5s linear infinite;
    }}

    @keyframes sharinganPulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.55; }}
    }}
    .sharingan-layer {{
      animation: sharinganPulse 2.8s ease-in-out infinite;
    }}
    .sharingan {{
      animation: sharinganPulse 2.8s ease-in-out infinite;
    }}

    @keyframes barGrow {{
      0% {{ transform: scaleX(0); opacity: 0.4; }}
      100% {{ transform: scaleX(1); opacity: 1; }}
    }}
    .bar-fill {{
      animation: barGrow 0.9s cubic-bezier(0.22, 1, 0.36, 1) both;
    }}

    @keyframes fadeInCommit {{
      0% {{ opacity: 0; transform: translateY(4px); }}
      100% {{ opacity: 1; transform: translateY(0); }}
    }}
    .commit-1 {{
      animation: fadeInCommit 0.55s ease-out 0.25s both;
    }}
    .commit-2 {{
      animation: fadeInCommit 0.55s ease-out 0.55s both;
    }}
    .commit-3 {{
      animation: fadeInCommit 0.55s ease-out 0.85s both;
    }}

    @keyframes cursorBlink {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0; }}
    }}
    .cursor-blink {{
      animation: cursorBlink 1.05s steps(1, end) infinite;
    }}
  </style>

  <!-- Canvas background -->
  <rect x="0" y="0" width="{CANVAS_W}" height="{CANVAS_H}" fill="#0b1017"/>

  <!-- 1. TOP TMUX BAR (height 34px) -->
  <g id="tmux-bar">
    <rect x="0" y="0" width="{CANVAS_W}" height="34" fill="#101722"/>
    <line x1="0" y1="34" x2="{CANVAS_W}" y2="34" stroke="#334155" stroke-width="1"/>

    <!-- Left tmux windows -->
    <text x="16" y="21.5" class="topbar-text" xml:space="preserve"><tspan fill="#38bdf8" font-weight="700">[0] yasgudman@vps</tspan><tspan fill="#334155">   </tspan><tspan fill="#f43f5e" font-weight="700">1:profile*</tspan><tspan fill="#334155">   </tspan><tspan fill="#94a3b8">2:agents</tspan><tspan fill="#334155">   </tspan><tspan fill="#94a3b8">3:3d-lab</tspan></text>

    <!-- Right tmux status (text-anchor="end" with 20px safe margin from right edge) -->
    <text x="1100" y="21.5" text-anchor="end" class="topbar-text" xml:space="preserve"><tspan class="active-blink" fill="#4ade80" font-weight="700">[ACTIVE]</tspan><tspan fill="#475569"> | </tspan><tspan fill="#94a3b8">cpu: </tspan><tspan fill="#e2e8f0">14%</tspan><tspan fill="#475569"> | </tspan><tspan fill="#94a3b8">mem: </tspan><tspan fill="#e2e8f0">28%</tspan><tspan fill="#475569"> | </tspan><tspan fill="#cbd5e1">19:28:26</tspan></text>
  </g>

  <!-- 2. LEFT PANEL: YASTARO -->
  <g id="panel-madara">
    <rect x="14" y="48" width="524" height="536" rx="6" fill="#0d131c" stroke="#334155" stroke-width="1"/>
    <path d="M 14 54 Q 14 48 20 48 L 532 48 Q 538 48 538 54 L 538 76 L 14 76 Z" fill="#111927"/>
    <line x1="14" y1="76" x2="538" y2="76" stroke="#334155" stroke-width="1"/>
    <text x="28" y="66" class="panel-title" fill="#38bdf8">YASTARO</text>
    <text x="522" y="65.5" text-anchor="end" class="mono-xs" fill="#475569">{ASCII_COLS}x{ASCII_ROWS}</text>

    <g clip-path="url(#madara-clip)">
{ascii_svg}
      <g transform="translate(20, 78)">
        <rect class="scanline" x="0" y="0" width="512" height="36" fill="url(#scanline-grad)"/>
      </g>
    </g>
  </g>

  <!-- 3. TOP-RIGHT PANEL: cat identity.json -->
  <g id="panel-identity">
    <rect x="550" y="48" width="556" height="172" rx="6" fill="#0d131c" stroke="#334155" stroke-width="1"/>
    <path d="M 550 54 Q 550 48 556 48 L 1100 48 Q 1106 48 1106 54 L 1106 76 L 550 76 Z" fill="#111927"/>
    <line x1="550" y1="76" x2="1106" y2="76" stroke="#334155" stroke-width="1"/>
    <text x="566" y="66" class="panel-title" fill="#38bdf8">$ <tspan fill="#e2e8f0">cat identity.json</tspan></text>

    <g class="mono-json">
      <text x="566" y="99" fill="#64748b">{{</text>
      <text x="584" y="118" xml:space="preserve"><tspan fill="#38bdf8">"user"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#4ade80">"yasgudman"</tspan><tspan fill="#64748b">,</tspan></text>
      <text x="584" y="137" xml:space="preserve"><tspan fill="#38bdf8">"alias"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#fbbf24">"Cob"</tspan><tspan fill="#64748b">,</tspan></text>
      <text x="584" y="156" xml:space="preserve"><tspan fill="#38bdf8">"location"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#a7f3d0">"Jakarta, ID"</tspan><tspan fill="#64748b">,</tspan></text>
      <text x="584" y="175" xml:space="preserve"><tspan fill="#38bdf8">"env"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#a7f3d0">"Ubuntu VPS + tmux + Tailscale"</tspan><tspan fill="#64748b">,</tspan></text>
      <text x="584" y="194" xml:space="preserve"><tspan fill="#38bdf8">"role"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#f472b6">"Web 3D &amp; AI Agent Builder"</tspan></text>
      <text x="566" y="212" fill="#64748b">}}</text>
    </g>
  </g>

  <!-- 4. MIDDLE-RIGHT PANEL: STACK TELEMETRY -->
  <g id="panel-telemetry">
    <rect x="550" y="232" width="556" height="180" rx="6" fill="#0d131c" stroke="#334155" stroke-width="1"/>
    <path d="M 550 238 Q 550 232 556 232 L 1100 232 Q 1106 232 1106 238 L 1106 260 L 550 260 Z" fill="#111927"/>
    <line x1="550" y1="260" x2="1106" y2="260" stroke="#334155" stroke-width="1"/>
    <text x="566" y="250" class="panel-title" fill="#94a3b8">STACK <tspan fill="#38bdf8">TELEMETRY</tspan></text>
    <text x="1090" y="249.5" text-anchor="end" class="mono-xs" fill="#475569">btop v1.3</text>

{btop_svg}
  </g>

  <!-- 5. BOTTOM-RIGHT PANEL: git log -->
  <g id="panel-gitlog">
    <rect x="550" y="424" width="556" height="160" rx="6" fill="#0d131c" stroke="#334155" stroke-width="1"/>
    <path d="M 550 430 Q 550 424 556 424 L 1100 424 Q 1106 424 1106 430 L 1106 452 L 550 452 Z" fill="#111927"/>
    <line x1="550" y1="452" x2="1106" y2="452" stroke="#334155" stroke-width="1"/>
    <text x="566" y="442" class="panel-title" fill="#38bdf8">$ <tspan fill="#e2e8f0">git log --oneline -3</tspan></text>

    <g class="mono-git">
      <text x="566" y="481" class="commit-1" xml:space="preserve"><tspan fill="#f43f5e" font-weight="700">*</tspan> <tspan fill="#fbbf24">7f3a1c</tspan> <tspan fill="#38bdf8">(main)</tspan> <tspan fill="#e2e8f0">makasihtuhan.my.id - personal web</tspan></text>
      <text x="566" y="507" class="commit-2" xml:space="preserve"><tspan fill="#f43f5e" font-weight="700">*</tspan> <tspan fill="#fbbf24">4b9e2d</tspan> <tspan fill="#4ade80">(feat/3d)</tspan> <tspan fill="#e2e8f0">3d-test - 3D landing page</tspan></text>
      <text x="566" y="533" class="commit-3" xml:space="preserve"><tspan fill="#f43f5e" font-weight="700">*</tspan> <tspan fill="#fbbf24">1c8d0a</tspan> <tspan fill="#c084fc">(web)</tspan> <tspan fill="#e2e8f0">mavvlaptop.biz.id - web platform</tspan></text>
    </g>

    <!-- Shell prompt + blinking cyan block cursor -->
    <text x="566" y="566" class="mono-git" xml:space="preserve"><tspan fill="#4ade80" font-weight="700">yasgudman@vps</tspan><tspan fill="#64748b">:</tspan><tspan fill="#38bdf8" font-weight="700">~</tspan><tspan fill="#94a3b8">$ </tspan><tspan class="cursor-blink" fill="#38bdf8">&#9608;</tspan></text>
  </g>

  <!-- 6. BOTTOM NEOVIM POWERLINE BAR (height 32px) -->
  <g id="nvim-bar">
    <rect x="0" y="598" width="{CANVAS_W}" height="32" fill="#101722"/>
    <line x1="0" y1="598" x2="{CANVAS_W}" y2="598" stroke="#334155" stroke-width="1"/>

    <!-- Connected dark gray segment -->
    <polygon points="88,598 292,598 304,614 292,630 88,630" fill="#1e293b"/>
    <!-- Red NORMAL badge with slanted edge -->
    <polygon points="0,598 86,598 98,614 86,630 0,630" fill="#ef4444"/>

    <text x="16" y="618" class="nvim-text" fill="#ffffff" font-weight="700">NORMAL</text>
    <text x="112" y="618" class="nvim-text" fill="#e2e8f0">yasgudman/README.md</text>

    <!-- Right status segments (text-anchor="end" with 20px safe margin from right edge) -->
    <text x="1100" y="618" text-anchor="end" class="nvim-text" xml:space="preserve"><tspan fill="#475569">| </tspan><tspan fill="#38bdf8">git:(main)</tspan><tspan fill="#475569"> | </tspan><tspan fill="#94a3b8">UTF-8</tspan><tspan fill="#475569"> | </tspan><tspan fill="#94a3b8">LINUX</tspan><tspan fill="#475569"> | </tspan><tspan fill="#e2e8f0">100% &#8801;</tspan><tspan fill="#475569"> | </tspan><tspan fill="#cbd5e1">1:1</tspan></text>
  </g>
</svg>
'''


def generate_web_badge_svg(domain: str, tag: str, accent: str) -> str:
    """Generate a self-hosted terminal-styled clickable web card SVG with globe icon."""
    safe_domain = html.escape(domain)
    safe_tag = html.escape(tag)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="276" height="44" viewBox="0 0 276 44" role="img" aria-label="{safe_domain}">
  <title>{safe_domain}</title>
  <style>
    text {{
      font-family: {FONT_STACK};
      font-variant-ligatures: none;
    }}
    .tag {{ font-size: 9.5px; font-weight: 700; letter-spacing: 0.7px; }}
    .domain {{ font-size: 12.5px; font-weight: 700; }}
    .arrow {{ font-size: 13px; }}
    @keyframes dotPulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.35; }}
    }}
    .dot {{ animation: dotPulse 2.2s ease-in-out infinite; }}
  </style>

  <!-- Card background & border -->
  <rect x="0.5" y="0.5" width="275" height="43" rx="6" fill="#0d131c" stroke="#334155" stroke-width="1"/>
  <!-- Left accent bar -->
  <rect x="0.5" y="0.5" width="4" height="43" rx="2" fill="{accent}"/>

  <!-- Globe / Web SVG icon -->
  <g transform="translate(17, 13)" fill="none" stroke="{accent}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="9" cy="9" r="7.5"/>
    <ellipse cx="9" cy="9" rx="3.4" ry="7.5"/>
    <line x1="1.8" y1="9" x2="16.2" y2="9"/>
    <path d="M 3.2 4.8 Q 9 6.2 14.8 4.8"/>
    <path d="M 3.2 13.2 Q 9 11.8 14.8 13.2"/>
  </g>

  <!-- Tag & domain -->
  <text x="46" y="16.5" class="tag" fill="#64748b">{safe_tag}</text>
  <text x="46" y="32.5" class="domain" fill="#e2e8f0">{safe_domain}</text>

  <!-- Live dot + external arrow -->
  <circle cx="244" cy="22" r="3" fill="{accent}" class="dot"/>
  <text x="262" y="26.5" text-anchor="end" class="arrow" fill="#94a3b8">&#8599;</text>
</svg>
'''


def update_readme(readme_path: Path) -> None:
    """Update README.md with centered profile.svg and self-hosted SVG web cards."""
    content = (
        '<p align="center">\n'
        '  <a href="https://makasihtuhan.my.id" target="_blank" rel="noopener noreferrer">\n'
        '    <img src="./profile.svg" alt="yasgudman terminal profile" width="100%" />\n'
        '  </a>\n'
        '</p>\n\n'
        '<p align="center">\n'
        '  <a href="https://makasihtuhan.my.id" target="_blank" rel="noopener noreferrer">\n'
        '    <img src="./web-makasihtuhan.svg" alt="makasihtuhan.my.id" />\n'
        '  </a>\n'
        '  &nbsp;\n'
        '  <a href="https://mavvlaptop.biz.id" target="_blank" rel="noopener noreferrer">\n'
        '    <img src="./web-mavvlaptop.svg" alt="mavvlaptop.biz.id" />\n'
        '  </a>\n'
        '</p>\n'
    )
    readme_path.write_text(content, encoding="utf-8")


def main() -> None:
    rows_spans, red_count = build_ascii_rows(INPUT_IMAGE)
    svg_text = generate_svg(rows_spans)
    OUTPUT_SVG.write_text(svg_text, encoding="utf-8")

    (REPO_DIR / "web-makasihtuhan.svg").write_text(
        generate_web_badge_svg("makasihtuhan.my.id", "WEB · PERSONAL", "#ef4444"),
        encoding="utf-8",
    )
    (REPO_DIR / "web-mavvlaptop.svg").write_text(
        generate_web_badge_svg("mavvlaptop.biz.id", "WEB · PLATFORM", "#38bdf8"),
        encoding="utf-8",
    )

    update_readme(README_PATH)

    size_kb = OUTPUT_SVG.stat().st_size / 1024.0
    print(f"Generated {OUTPUT_SVG} ({size_kb:.1f} KB)")
    print(f"Generated web-makasihtuhan.svg & web-mavvlaptop.svg")
    print(f"ASCII grid: {ASCII_COLS}x{ASCII_ROWS}, Sharingan red cells: {red_count}")
    print(f"Updated {README_PATH}")


if __name__ == "__main__":
    main()
