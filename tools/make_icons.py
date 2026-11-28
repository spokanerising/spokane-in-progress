"""Draws the site icons from the Spokane Rising logos in brand/ (issues #36, #42).

    python3 tools/make_icons.py

Writes, in the site root:
  favicon.svg            the "SR" mark (brand/logo-mark.svg): white letters on
                         teal, like the primary logo, for browsers that take SVG
  favicon.ico            16, 32 and 48 px; 16 px uses brand/logo-mark-16.svg,
                         with bigger letters so it stays sharp
  apple-touch-icon.png   180 px, the primary logo inset on teal, so its words
                         clear the rounded corners iPhones and iPads add
  icon-192.png, icon-512.png   the primary logo, for Android home screens
  icon-maskable-512.png        the logo small and centered on teal, inside
                               the circle Android may crop it to
  splash/*.png           iPhone launch screens (issue #45): teal, with the
                         primary logo in the middle, one per screen size in
                         SPLASH; index.html names them (SPLASH_LINKS prints
                         the tags)

Colors live in the logo files, which come from brand/brand.json via
tools/trace_logo.py; site.webmanifest's colors come from tools/make_brand.py.
Needs Pillow and Playwright's Chromium. Rerun when the logos change; the
files are committed.
"""
import io, os, re, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import branding  # noqa: E402

BRAND_DIR = os.path.join(ROOT, "brand")


def read(name):
    return open(os.path.join(BRAND_DIR, name), encoding="utf-8").read()


def inner(svg):
    """An SVG's drawing, without its outer <svg> tag."""
    return re.sub(r"^<svg[^>]*>|</svg>\s*$", "", svg.strip())


def placed(svg, scale):
    """The 1000-unit logo on a brand-color square (the primary logo's own
    background), scaled about the center."""
    o = 1000 * (1 - scale) / 2
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000">'
            f'<rect width="1000" height="1000" fill="{branding.COLORS["brand"]}"/>'
            f'<g transform="translate({o:.1f} {o:.1f}) scale({scale})">{inner(svg)}</g></svg>')


def rasterize(jobs):
    """jobs: [(svg, px)] → [PNG bytes], drawn by headless Chromium."""
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(device_scale_factor=1)
        for svg, px in jobs:
            pg.set_viewport_size({"width": px, "height": px})
            sized = svg.replace("<svg ", f'<svg width="{px}" height="{px}" ', 1)
            pg.set_content(f'<html><body style="margin:0;background:transparent">{sized}</body></html>')
            out.append(pg.screenshot(omit_background=True, clip={"x": 0, "y": 0, "width": px, "height": px}))
        b.close()
    return out


# iPhone screens in portrait: CSS width, height, pixel ratio. A launch screen
# is only used when its size matches the phone exactly.
SPLASH = [
    (375, 667, 2),   # SE (2nd and 3rd gen), 8
    (414, 736, 3),   # 8 Plus
    (375, 812, 3),   # X, XS, 11 Pro, 12 mini, 13 mini
    (414, 896, 2),   # XR, 11
    (414, 896, 3),   # XS Max, 11 Pro Max
    (390, 844, 3),   # 12, 13, 14, 16e
    (428, 926, 3),   # 12 and 13 Pro Max, 14 Plus
    (393, 852, 3),   # 14 Pro, 15, 15 Pro, 16
    (430, 932, 3),   # 14 Pro Max, 15 Plus and Pro Max, 16 Plus
    (402, 874, 3),   # 16 Pro, 17, 17 Pro
    (440, 956, 3),   # 16 Pro Max, 17 Pro Max
    (420, 912, 3),   # Air
]


def splash_name(w, h, r):
    return f"splash/splash-{w * r}x{h * r}.png"


def SPLASH_LINKS():
    return "\n".join(
        f'<link rel="apple-touch-startup-image" media="screen and (device-width: {w}px) and (device-height: {h}px) '
        f'and (-webkit-device-pixel-ratio: {r}) and (orientation: portrait)" href="/{splash_name(w, h, r)}">'
        for w, h, r in SPLASH)


def splash_svg(logo, w, h):
    """The primary logo, a third of the screen wide, centered on teal."""
    size = round(w * 0.34)
    x, y = (w - size) / 2, (h - size) / 2 - h * 0.04
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" fill="{branding.COLORS["brand"]}"/>'
            f'<g transform="translate({x:.1f} {y:.1f}) scale({size / 1000:.4f})">{inner(logo)}</g></svg>')


def write_splash(logo):
    from playwright.sync_api import sync_playwright
    os.makedirs(os.path.join(ROOT, "splash"), exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for w, h, r in SPLASH:
            pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=r)
            svg = splash_svg(logo, w, h).replace("<svg ", f'<svg width="{w}" height="{h}" ', 1)
            pg.set_content(f'<html><body style="margin:0">{svg}</body></html>')
            png = pg.screenshot(clip={"x": 0, "y": 0, "width": w, "height": h})
            im = Image.open(io.BytesIO(png)).convert("RGB")
            # A flat image squeezes to a few KB as a 32-color palette PNG.
            im.quantize(colors=32).save(os.path.join(ROOT, splash_name(w, h, r)), optimize=True)
            pg.close()
        b.close()


def main():
    mark, mark16, logo = read("logo-mark.svg"), read("logo-mark-16.svg"), branding.logo_svg("main")
    # Home-screen icons must be opaque (iPhones fill see-through parts with
    # black); the primary logo is, and its shrunken copies sit on teal.
    full = placed(logo, 1.0)
    apple = placed(logo, 0.86)      # room for iOS's rounded corners
    maskable = placed(logo, 0.56)   # inside Android's crop circle (radius 40% of the icon)

    open(os.path.join(ROOT, "favicon.svg"), "w").write(mark + "\n")
    p16, p32, p48, p180, p192, p512, pmask = rasterize(
        [(mark16, 16), (mark, 32), (mark, 48), (apple, 180), (full, 192), (full, 512), (maskable, 512)])

    ims = [Image.open(io.BytesIO(p)).convert("RGBA") for p in (p16, p32, p48)]
    ims[2].save(os.path.join(ROOT, "favicon.ico"), format="ICO", sizes=[(16, 16), (32, 32), (48, 48)],
                append_images=ims[:2])
    for name, data in [("apple-touch-icon.png", p180), ("icon-192.png", p192), ("icon-512.png", p512),
                       ("icon-maskable-512.png", pmask)]:
        open(os.path.join(ROOT, name), "wb").write(data)
    write_splash(logo)
    print("Wrote favicon.svg, favicon.ico, apple-touch-icon.png, icon-192.png, icon-512.png, icon-maskable-512.png and splash/")


if __name__ == "__main__":
    main()
