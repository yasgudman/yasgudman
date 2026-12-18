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

from PIL import Image, ImageChops, ImageEnhance, ImageFilter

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
# 90 cols * ~5.45px = ~490px; 51 rows * 9.55px = 487px -> crisp 1:1 square
ASCII_COLS = 90
ASCII_ROWS = 51
ASCII_FONT_SIZE = 9.1
ASCII_LINE_HEIGHT = 9.55

# XML-safe dense ASCII ramp (dark -> bright, no <, >, &)
ASCII_RAMP = " .:-=+*#%@"

# Monochrome obsidian-to-silver palette (8 tones, dark -> bright)
MONO_PALETTE = [
    "#111827",
    "#293548",
    "#43556e",
    "#64748b",
    "#8b9eb3",
    "#b2c2d6",
    "#d1dce8",
    "#f1f5f9",
]

# Sharingan crimson highlight
SHARINGAN_COLOR = "#ff2a4b"

# Image preprocessing tuning
CONTRAST_FACTOR = 1.32
SHARPNESS_FACTOR = 2.0
BRIGHTNESS_FACTOR = 1.05
# Subtle dark-line boost so thin Edo Tensei cracks, eyebrows & bangs survive downsampling
MIN_FILTER_BLEND = 0.22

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


def is_sharingan_red(r: int, g: int, b: int, row: int, rows: int) -> bool:
    """
    Detect vivid red pixels belonging to Madara's Sharingan eyes while
    excluding warm skin tones and dark reddish-brown collar/armor at bottom.
    """
    in_eye_band = int(rows * 0.24) <= row <= int(rows * 0.44)
    dom = r - max(g, b)
    if in_eye_band:
        return r > 90 and dom > 40 and r > g * 1.45 and r > b * 1.45
    return r > 155 and dom > 95 and r > g * 2.0 and r > b * 2.0


def build_ascii_rows(image_path: Path) -> Tuple[List[List[Tuple[str, str, bool]]], int]:
    """
    Convert Madara image into rows of RLE-merged (text, hex_color, is_red) spans.
    Returns (rows_of_spans, sharingan_char_count).
    """
    if not image_path.exists():
        raise FileNotFoundError(f"Source image not found: {image_path}")

    img = Image.open(image_path).convert("RGB")
    img = center_crop_square(img)

    # Clean color copy for accurate Sharingan red detection
    color_small = img.resize((ASCII_COLS, ASCII_ROWS), Image.Resampling.LANCZOS)

    # Luminance copy: preserve dark Edo Tensei cracks & hair contours before downsampling
    enhanced = ImageEnhance.Contrast(img).enhance(CONTRAST_FACTOR)
    enhanced = ImageEnhance.Sharpness(enhanced).enhance(SHARPNESS_FACTOR)
    enhanced = ImageEnhance.Brightness(enhanced).enhance(BRIGHTNESS_FACTOR)
    enhanced = enhanced.filter(ImageFilter.UnsharpMask(radius=1.3, percent=135, threshold=2))

    # Blend a touch of MinFilter(3) so 2px dark Edo Tensei cracks & brow lines stay crisp
    dark_lines = enhanced.filter(ImageFilter.MinFilter(3))
    enhanced = Image.blend(enhanced, dark_lines, MIN_FILTER_BLEND)

    luma_small = enhanced.resize((ASCII_COLS, ASCII_ROWS), Image.Resampling.LANCZOS)

    c_px = color_small.load()
    l_px = luma_small.load()

    ramp_max = len(ASCII_RAMP) - 1
    pal_max = len(MONO_PALETTE) - 1

    rows_spans: List[List[Tuple[str, str, bool]]] = []
    red_count = 0

    for y in range(ASCII_ROWS):
        spans: List[Tuple[str, str, bool]] = []
        cur_chars: List[str] = []
        cur_color: str | None = None
        cur_red = False

        for x in range(ASCII_COLS):
            cr, cg, cb = c_px[x, y]
            lr, lg, lb = l_px[x, y]

            # Rec. 709 perceived luminance with gentle shadow lift so dark hair silhouette reads
            lum = 0.2126 * lr + 0.7152 * lg + 0.0722 * lb
            norm = max(0.0, min(1.0, lum / 255.0))
            # Lift dark hair shadows slightly while keeping blacks deep
            lifted = norm ** 0.86

            red_flag = is_sharingan_red(cr, cg, cb, y, ASCII_ROWS)
            if red_flag:
                red_count += 1
                color = SHARINGAN_COLOR
                red_strength = max(0.0, min(1.0, (cr - max(cg, cb)) / 135.0))
                char_idx = max(6, min(ramp_max, int(round(6 + red_strength * (ramp_max - 6)))))
                ch = ASCII_RAMP[char_idx]
            else:
                char_idx = int(round(lifted * ramp_max))
                pal_idx = int(round(lifted * pal_max))
                # Ensure dark hair pixels (above pure black) still show faint texture
                if norm > 0.06 and char_idx == 0:
                    char_idx = 1
                if norm > 0.08 and pal_idx == 0:
                    pal_idx = 1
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
    start_y = 288
    row_step = 34
    bar_x = 664
    total_blocks = 20
    block_w = 7
    block_gap = 2
    block_h = 11

    for idx, (label, pct, color, stack, delay) in enumerate(items):
        y = start_y + idx * row_step
        filled_blocks = round(total_blocks * pct / 100.0)

        out.append('  <g class="telemetry-row">')
        out.append(
            f'    <text x="566" y="{y}" class="mono-sm" fill="#e2e8f0" font-weight="700">'
            f"{html.escape(label)}</text>"
        )

        # Background dim btop blocks
        out.append(f'    <g transform="translate({bar_x}, {y - 9})">')
        for b in range(total_blocks):
            bx = b * (block_w + block_gap)
            out.append(
                f'      <rect x="{bx}" y="0" width="{block_w}" height="{block_h}" '
                f'rx="1.5" fill="#1e293b"/>'
            )
        # Animated filled blocks (both = backwards + forwards so static viewers show full bar)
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
            f'    <text x="854" y="{y}" class="mono-sm" fill="{color}" font-weight="700">'
            f"{pct}%</text>"
        )
        out.append(
            f'    <text x="896" y="{y}" class="mono-xs" fill="#94a3b8">'
            f"{html.escape(stack)}</text>"
        )
        out.append("  </g>")

    return "\n".join(out)


def generate_svg(rows_spans: List[List[Tuple[str, str, bool]]]) -> str:
    """Assemble the complete animated terminal profile SVG."""
    # Left panel inner viewport: x=20..532 (w=512), y=78..580 (h=502)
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
      <feGaussianBlur stdDeviation="2.4" result="blur"/>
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
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.8px;
    }}
    .mono-json {{
      font-size: 12.5px;
    }}
    .mono-sm {{
      font-size: 11.5px;
    }}
    .mono-xs {{
      font-size: 11px;
    }}
    .mono-git {{
      font-size: 11.5px;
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
      50% {{ opacity: 0.52; }}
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

    <!-- Right tmux status (explicit left-anchored x for universal SVG renderer compatibility) -->
    <text x="824" y="21.5" class="topbar-text" xml:space="preserve"><tspan class="active-blink" fill="#4ade80" font-weight="700">[ACTIVE]</tspan><tspan fill="#475569"> | </tspan><tspan fill="#94a3b8">cpu: </tspan><tspan fill="#e2e8f0">14%</tspan><tspan fill="#475569"> | </tspan><tspan fill="#94a3b8">mem: </tspan><tspan fill="#e2e8f0">28%</tspan><tspan fill="#475569"> | </tspan><tspan fill="#cbd5e1">19:28:26</tspan></text>
  </g>

  <!-- 2. LEFT PANEL: ASCII // MADARA.RAW -->
  <g id="panel-madara">
    <rect x="14" y="48" width="524" height="536" rx="6" fill="#0d131c" stroke="#334155" stroke-width="1"/>
    <path d="M 14 54 Q 14 48 20 48 L 532 48 Q 538 48 538 54 L 538 76 L 14 76 Z" fill="#111927"/>
    <line x1="14" y1="76" x2="538" y2="76" stroke="#334155" stroke-width="1"/>
    <circle cx="28" cy="62" r="3.5" fill="#f43f5e"/>
    <circle cx="40" cy="62" r="3.5" fill="#fbbf24"/>
    <circle cx="52" cy="62" r="3.5" fill="#4ade80"/>
    <text x="66" y="65.5" class="panel-title" fill="#94a3b8">ASCII // <tspan fill="#38bdf8">MADARA.RAW</tspan></text>
    <text x="524" y="65.5" text-anchor="end" class="mono-xs" fill="#475569">{ASCII_COLS}x{ASCII_ROWS}</text>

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
    <text x="566" y="65.5" class="panel-title" fill="#38bdf8">$ <tspan fill="#e2e8f0">cat identity.json</tspan></text>

    <g class="mono-json">
      <text x="566" y="99" fill="#64748b">{{</text>
      <text x="584" y="118" xml:space="preserve"><tspan fill="#38bdf8">"user"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#4ade80">"yasgudman"</tspan><tspan fill="#64748b">,</tspan></text>
      <text x="584" y="137" xml:space="preserve"><tspan fill="#38bdf8">"alias"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#fbbf24">"Cob"</tspan><tspan fill="#64748b">,</tspan></text>
      <text x="584" y="156" xml:space="preserve"><tspan fill="#38bdf8">"location"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#a7f3d0">"Jakarta, ID"</tspan><tspan fill="#64748b">,</tspan></text>
      <text x="584" y="175" xml:space="preserve"><tspan fill="#38bdf8">"env"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#a7f3d0">"Ubuntu VPS + tmux + Tailscale"</tspan><tspan fill="#64748b">,</tspan></text>
      <text x="584" y="194" xml:space="preserve"><tspan fill="#38bdf8">"role"</tspan><tspan fill="#64748b">: </tspan><tspan fill="#f472b6">"Web 3D &amp; AI Agent Builder"</tspan></text>
      <text x="566" y="211" fill="#64748b">}}</text>
    </g>
  </g>

  <!-- 4. MIDDLE-RIGHT PANEL: STACK // TELEMETRY -->
  <g id="panel-telemetry">
    <rect x="550" y="232" width="556" height="180" rx="6" fill="#0d131c" stroke="#334155" stroke-width="1"/>
    <path d="M 550 238 Q 550 232 556 232 L 1100 232 Q 1106 232 1106 238 L 1106 260 L 550 260 Z" fill="#111927"/>
    <line x1="550" y1="260" x2="1106" y2="260" stroke="#334155" stroke-width="1"/>
    <text x="566" y="249.5" class="panel-title" fill="#94a3b8">STACK // <tspan fill="#38bdf8">TELEMETRY</tspan></text>
    <text x="1090" y="249.5" text-anchor="end" class="mono-xs" fill="#475569">btop v1.3</text>

{btop_svg}
  </g>

  <!-- 5. BOTTOM-RIGHT PANEL: git log -->
  <g id="panel-gitlog">
    <rect x="550" y="424" width="556" height="160" rx="6" fill="#0d131c" stroke="#334155" stroke-width="1"/>
    <path d="M 550 430 Q 550 424 556 424 L 1100 424 Q 1106 424 1106 430 L 1106 452 L 550 452 Z" fill="#111927"/>
    <line x1="550" y1="452" x2="1106" y2="452" stroke="#334155" stroke-width="1"/>
    <text x="566" y="441.5" class="panel-title" fill="#38bdf8">$ <tspan fill="#e2e8f0">git log --oneline -3</tspan></text>

    <g class="mono-git">
      <text x="566" y="480" class="commit-1" xml:space="preserve"><tspan fill="#f43f5e" font-weight="700">*</tspan> <tspan fill="#fbbf24">7f3a1c</tspan> <tspan fill="#38bdf8">(main)</tspan> <tspan fill="#e2e8f0">mavvlaptop.biz.id - web platform</tspan></text>
      <text x="566" y="505" class="commit-2" xml:space="preserve"><tspan fill="#f43f5e" font-weight="700">*</tspan> <tspan fill="#fbbf24">4b9e2d</tspan> <tspan fill="#4ade80">(feat/3d)</tspan> <tspan fill="#e2e8f0">3d-test - 3D landing page</tspan></text>
      <text x="566" y="530" class="commit-3" xml:space="preserve"><tspan fill="#f43f5e" font-weight="700">*</tspan> <tspan fill="#fbbf24">1c8d0a</tspan> <tspan fill="#c084fc">(video)</tspan> <tspan fill="#e2e8f0">motionpruy - motion pipeline</tspan></text>
    </g>

    <!-- Shell prompt + blinking cyan block cursor -->
    <text x="566" y="564" class="mono-git" xml:space="preserve"><tspan fill="#4ade80" font-weight="700">yasgudman@vps</tspan><tspan fill="#64748b">:</tspan><tspan fill="#38bdf8" font-weight="700">~</tspan><tspan fill="#94a3b8">$ </tspan><tspan class="cursor-blink" fill="#38bdf8">&#9608;</tspan></text>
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

    <!-- Right status segments (explicit left-anchored x for universal SVG renderer compatibility) -->
    <text x="826" y="618" class="nvim-text" xml:space="preserve"><tspan fill="#475569">| </tspan><tspan fill="#38bdf8">git:(main)</tspan><tspan fill="#475569"> | </tspan><tspan fill="#94a3b8">UTF-8</tspan><tspan fill="#475569"> | </tspan><tspan fill="#94a3b8">LINUX</tspan><tspan fill="#475569"> | </tspan><tspan fill="#e2e8f0">100% &#8801;</tspan><tspan fill="#475569"> | </tspan><tspan fill="#cbd5e1">1:1</tspan></text>
  </g>
</svg>
'''


def update_readme(readme_path: Path) -> None:
    """Update README.md to display profile.svg centered at 100% width."""
    content = (
        '<p align="center">\n'
        '  <img src="./profile.svg" alt="yasgudman terminal profile" width="100%" />\n'
        "</p>\n"
    )
    readme_path.write_text(content, encoding="utf-8")


def main() -> None:
    rows_spans, red_count = build_ascii_rows(INPUT_IMAGE)
    svg_text = generate_svg(rows_spans)
    OUTPUT_SVG.write_text(svg_text, encoding="utf-8")
    update_readme(README_PATH)

    size_kb = OUTPUT_SVG.stat().st_size / 1024.0
    print(f"Generated {OUTPUT_SVG} ({size_kb:.1f} KB)")
    print(f"ASCII grid: {ASCII_COLS}x{ASCII_ROWS}, Sharingan red cells: {red_count}")
    print(f"Updated {README_PATH}")


if __name__ == "__main__":
    main()
