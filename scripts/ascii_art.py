import datetime
from pathlib import Path
from xml.sax.saxutils import escape
from PIL import Image, ImageOps

COLS = 100
FONT = 10
CHAR_W, LINE_H = FONT * 0.6, FONT * 1.2
CHARS = " .:-=+*#%@"   # dim -> bright, for a dark background


def build_svg(src: Path, out: Path):
    color = Image.open(src).convert("RGB")
    w, h = color.size
    rows = int(COLS * h / w * (CHAR_W / LINE_H))
    color = color.resize((COLS, rows))
    gray = ImageOps.autocontrast(color.convert("L"))
    cpx, gpx = color.load(), gray.load()

    width, height = COLS * CHAR_W, rows * LINE_H
    lines = []
    for y in range(rows):
        spans = []
        for x in range(COLS):
            r, g, b = cpx[x, y]
            ch = CHARS[gpx[x, y] * (len(CHARS) - 1) // 255]
            spans.append(f'<tspan fill="#{r:02x}{g:02x}{b:02x}">{escape(ch)}</tspan>')
        lines.append(
            f'<text x="0" y="{(y + 1) * LINE_H:.1f}" textLength="{width:.1f}" '
            f'lengthAdjust="spacing" class="row" '
            f'style="animation-delay:{y * 0.04:.2f}s">{"".join(spans)}</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve"
     width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}">
  <style>
    text {{ font-family: SFMono-Regular, Consolas, "Liberation Mono", Menlo, monospace;
           font-size: {FONT}px; white-space: pre; }}
    .row {{ animation: fade .8s ease both; }}
    @keyframes fade {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
  </style>
  <rect width="100%" height="100%" fill="#0d1117"/>
  {chr(10).join(lines)}
</svg>'''
    out.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    files = sorted(Path("art").glob("*.jpg"))
    pick = files[datetime.date.today().timetuple().tm_yday % len(files)]
    build_svg(pick, Path("art/today.svg"))
    print(f"Generated art/today.svg from {pick.name}")
