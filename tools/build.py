#!/usr/bin/env python3
"""Build the Ganor site.

Reads src/*.html, expands the placeholders below, and writes the result to the
repo root. Run from anywhere:  python3 tools/build.py

Placeholders
  {{sprite}}                     inline icon sprite (assets/icons/sprite.svg)
  {{icon:name}}                  <svg><use href="#i-name"></svg> from the sprite
  {{icon:name|class}}            same, with extra classes
  {{svg:path/to/file.svg|class}} inline an SVG file (currentColor logos etc.)
  {{qr:text}}                    QR code as inline SVG, black on white, quiet zone
  {{include:partial.html}}       insert src/partials/partial.html
  {{seo:slug}}                   title, description, canonical, social cards, JSON-LD (tools/seo.py)
"""
import base64
import hashlib
import pathlib
import re

import qrcode
import qrcode.image.svg

import seo

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"

# Cloudflare Web Analytics (no cookies), on the website's pages only. The token is public. Keep Cloudflare's
# automatic install off: it would also add this to app.ganor.ng, where ticket links are private.
ANALYTICS = (
    '<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js" '
    """data-cf-beacon='{"token": "68fb0b1383bb48c697a4ed3af82cfe4d", "spa": false}'></script>"""
)


_SVG_COUNT = [0]


def inline_svg(path: str, cls: str = "") -> str:
    text = (ROOT / path).read_text()
    # Animated brand SVGs carry mask ids; give each inlined copy its own so two on one page never clash.
    ids = re.findall(r'\sid="([^"]+)"', text)
    if ids:
        _SVG_COUNT[0] += 1
        for i in ids:
            new = f"{i}-{_SVG_COUNT[0]}"
            text = text.replace(f'id="{i}"', f'id="{new}"').replace(f"url(#{i})", f"url(#{new})").replace(f'href="#{i}"', f'href="#{new}"')
    text = re.sub(r"<\?xml[^>]*>", "", text).strip()
    text = re.sub(r"<title>.*?</title>", "", text, flags=re.S)
    attrs = ' aria-hidden="true" focusable="false"'
    if cls:
        attrs += f' class="{cls}"'
    # drop fixed width/height so CSS controls the size
    text = re.sub(r'(<svg[^>]*?)\s(width|height)="[^"]*"', r"\1", text, count=2)
    return text.replace("<svg", "<svg" + attrs, 1)


def icon(name: str, cls: str = "") -> str:
    c = ("i " + cls).strip()
    return f'<svg class="{c}" aria-hidden="true" focusable="false"><use href="#i-{name}"/></svg>'


def qr_svg(data: str) -> str:
    qr = qrcode.QRCode(border=4, box_size=10, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(data)
    qr.make(fit=True)
    m = qr.get_matrix()
    n = len(m)
    rects = []
    for y, row in enumerate(m):
        x = 0
        while x < n:
            if row[x]:
                start = x
                while x < n and row[x]:
                    x += 1
                rects.append(f"M{start} {y}h{x - start}v1h-{x - start}z")
            else:
                x += 1
    return (
        f'<svg class="qr" viewBox="0 0 {n} {n}" role="img" aria-label="QR code" shape-rendering="crispEdges">'
        f'<rect width="{n}" height="{n}" fill="#fff"/><path fill="#000" d="{"".join(rects)}"/></svg>'
    )


def pattern_tile() -> None:
    """The pattern tiles are static files: Routes Lanes (assets/img/pattern-lanes.svg, shown at 460.8 px, 1.2x Routes) is the default; Routes (pattern-indigo.svg, 384 px) the original. Nothing to build."""
    return None


def expand(text: str) -> str:
    def repl(m: re.Match) -> str:
        kind, arg = m.group(1), m.group(2)
        parts = arg.split("|", 1)
        main, extra = parts[0], (parts[1] if len(parts) > 1 else "")
        if kind == "icon":
            return icon(main, extra)
        if kind == "svg":
            return inline_svg(main, extra)
        if kind == "qr":
            return qr_svg(main)
        if kind == "include":
            return expand((SRC / "partials" / main).read_text())
        raise ValueError(kind)

    text = text.replace("{{sprite}}", (ROOT / "assets/icons/sprite.svg").read_text())
    return re.sub(r"\{\{(icon|svg|qr|include):([^}]+)\}\}", repl, text)


def rootify(html: str) -> str:
    """404.html is served at any missing path (e.g. /events/kano), so relative links and files would resolve
    under that path and break. Make every relative URL start at the site root."""
    def fix(m: re.Match) -> str:
        attr, q, url = m.group(1), m.group(2), m.group(3)
        if re.match(r"(?:[a-z][a-z0-9+.-]*:|//|/|#)", url, re.I):
            return m.group(0)
        return f"{attr}={q}/{url[2:] if url.startswith('./') else url}{q}"
    return re.sub(r"\b(href|src|action|poster)=([\"'])([^\"']*)\2", fix, html)


def write_script_hashes() -> None:
    """The website only runs scripts it knows (tools/cloudflare-worker.js). Scripts written inside a page are
    listed by fingerprint, so changing one needs a rebuild and nothing else can be slipped in."""
    found = set()
    for page in sorted(SRC.glob("*.html")):
        html = (ROOT / page.name).read_text()
        if re.search(r"<[a-z][^>]*\son[a-z]+=", html):
            raise SystemExit(f"{page.name}: on…= handlers don't run on the website; use assets/js/site.js")
        for attrs, body in re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S):
            if "src=" in attrs or "ld+json" in attrs:
                continue
            found.add("'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'")
    (ROOT / "tools/script-hashes.js").write_text(
        "// Written by tools/build.py: fingerprints of the scripts inside the pages.\n"
        f'export const SCRIPT_HASHES = "{" ".join(sorted(found))}"\n')
    print("script fingerprints:", len(found))


def main() -> None:
    pattern_tile()
    for page in sorted(SRC.glob("*.html")):
        out = ROOT / page.name
        built = expand(page.read_text())
        built = re.sub(r"\{\{seo:([a-z0-9-]+)\}\}", lambda m: seo.head(m.group(1), built), built)
        out.write_text(built)
        print("built", out.relative_to(ROOT))
    # Ganor is open: the site's pages link into the app (app.ganor.ng) instead of the waitlist.
    from export_app import launch, PAGES
    for name in PAGES + ["404.html"]:
        path = ROOT / name
        if path.exists():
            path.write_text(launch(path.read_text(), name, base="https://app.ganor.ng"))
    print("launch mode: links go to app.ganor.ng")
    (ROOT / "404.html").write_text(rootify((ROOT / "404.html").read_text()))
    print("404.html: root-relative links")
    for page in sorted(SRC.glob("*.html")):
        path = ROOT / page.name
        html = path.read_text()
        assert html.count("</body>") == 1, page.name
        path.write_text(html.replace("</body>", ANALYTICS + "\n</body>"))
    print("website statistics added")
    write_script_hashes()
    (ROOT / "sitemap.xml").write_text(seo.sitemap())
    print("built sitemap.xml")


if __name__ == "__main__":
    main()
