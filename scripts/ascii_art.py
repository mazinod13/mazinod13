import datetime
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape
from PIL import Image, ImageOps

COLS = 100
FONT = 10
CHAR_W, LINE_H = FONT * 0.6, FONT * 1.2
CHARS = " .:-=+*#%@"   # dim -> bright, for a dark background

PAINTINGS = Path("art/paintings.txt")
ART = Path("art")
README = Path("README.md")
API = "https://en.wikipedia.org/w/api.php"
WIKIDATA = "https://www.wikidata.org/w/api.php"
HEADERS = {"User-Agent": "ascii-art-profile-bot/1.0 (GitHub Actions; python-urllib)"}
THUMB_W = 1000
MAX_TRIES = 3          # if a title fails, fall through to the next one in the list


def load_paintings():
    """Return [(title, crop_box_or_None)] from art/paintings.txt."""
    items = []
    for line in PAINTINGS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        title, _, crop = (p.strip() for p in line.partition("|"))
        box = tuple(float(v) for v in crop.split(",")) if crop else None
        items.append((title, box))
    return items


def get(url, retries=4):
    """GET with backoff on rate limits (429) and transient server errors (5xx)."""
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if attempt == retries or not (e.code == 429 or e.code >= 500):
                raise
            retry_after = e.headers.get("Retry-After", "")
            time.sleep(min(int(retry_after), 60) if retry_after.isdigit() else 5 * 2 ** attempt)


def api(url, **params):
    return json.loads(get(f"{url}?{urllib.parse.urlencode({'format': 'json', **params})}"))


def fetch_painting(title):
    """Download the lead image of a Wikipedia article via the PageImages API.

    pilicense defaults to "free", so non-free (copyrighted) images are never returned.
    Returns (image, page) where page has the article title and its Wikidata id.
    """
    page = api(API, action="query", formatversion=2, redirects=1,
               prop="pageimages|pageprops", piprop="thumbnail", pithumbsize=THUMB_W,
               ppprop="wikibase_item", titles=title)["query"]["pages"][0]
    thumb = page.get("thumbnail")
    if not thumb:
        raise LookupError(f"no free lead image for {title!r}")
    return Image.open(io.BytesIO(get(thumb["source"]))), page


def describe(page):
    """Return (painting_name, painter_or_None, article_url) using Wikidata."""
    article = page["title"]
    url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(article.replace(" ", "_"))
    # Name comes from the Wikipedia title, not the Wikidata label: titles are far harder to
    # vandalize. "The Kiss (Klimt)" -> "The Kiss"
    name = article.split(" (")[0]
    painter = None
    qid = page.get("pageprops", {}).get("wikibase_item")
    try:
        if qid:
            ent = api(WIKIDATA, action="wbgetentities", ids=qid, props="claims")["entities"][qid]
            creators = [c["mainsnak"]["datavalue"]["value"]["id"]
                        for c in ent.get("claims", {}).get("P170", [])   # P170 = creator
                        if "datavalue" in c["mainsnak"]]
            if creators:
                cid = creators[0]
                painter = api(WIKIDATA, action="wbgetentities", ids=cid, props="labels",
                              languages="en")["entities"][cid]["labels"]["en"]["value"]
    except Exception as e:                  # the caption is nice-to-have; never fail the run
        print(f"Wikidata lookup failed for {article!r}: {e}", file=sys.stderr)
    if painter and len(painter) > 60:       # cheap guard against vandalized labels
        painter = None
    return name, painter, url


def update_readme(name, painter, url, svg: Path):
    """Replace the caption and image between the painting markers in README.md.

    The image file name changes every day, so browsers and GitHub's image cache can
    never show yesterday's painting.
    """
    text = README.read_text(encoding="utf-8")
    start, end = "<!-- painting:start -->", "<!-- painting:end -->"
    if start not in text or end not in text:
        sys.exit("README.md is missing the painting markers; nothing updated.")
    by = f" by {escape(painter)}" if painter else ""
    label = f"{name}{f' by {painter}' if painter else ''}"
    block = (
        f'<p align="center"><a href="{escape(url)}"><b>{escape(name)}</b></a>{by}</p>\n'
        f'<p align="center">\n'
        f'  <img src="{svg.as_posix()}" alt="ASCII art of {escape(label, {chr(34): "&quot;"})}" />\n'
        f'</p>'
    )
    head, rest = text.split(start, 1)
    _, tail = rest.split(end, 1)
    README.write_text(f"{head}{start}\n{block}\n{end}{tail}", encoding="utf-8", newline="\n")


def build_svg(img: Image.Image, out: Path, crop=None, title=""):
    color = img.convert("RGB")
    if crop:
        w, h = color.size
        l, t, r, b = crop
        color = color.crop((int(l * w), int(t * h), int(r * w), int(b * h)))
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
  <title>{escape(title)}</title>
  <style>
    text {{ font-family: SFMono-Regular, Consolas, "Liberation Mono", Menlo, monospace;
           font-size: {FONT}px; white-space: pre; }}
    .row {{ animation: fade .8s ease both; }}
    @keyframes fade {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
  </style>
  <rect width="100%" height="100%" fill="#0d1117"/>
  {chr(10).join(lines)}
</svg>'''
    out.write_text(svg, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    paintings = load_paintings()
    today = datetime.date.today()
    out = ART / f"today-{today.isoformat()}.svg"
    start = today.timetuple().tm_yday % len(paintings)
    for i in range(MAX_TRIES):
        title, crop = paintings[(start + i) % len(paintings)]
        try:
            img, page = fetch_painting(title)
        except Exception as e:
            print(f"Skipping {title!r}: {e}", file=sys.stderr)
            continue
        name, painter, url = describe(page)
        label = f"{name} by {painter}" if painter else name
        build_svg(img, out, crop, label)
        update_readme(name, painter, url, out)
        for old in ART.glob("today*.svg"):     # drop previous days' files
            if old != out:
                old.unlink()
        print(f"Generated {out}: {label}")
        break
    else:
        sys.exit("All attempts failed; yesterday's painting left in place.")
