# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.50", "pillow>=11"]
# ///
"""Reads the design values of web pages or pictures. Looks only: no forms, and no click but the menu entries you name.

    uv run --script measure.py <url | file.html | picture> ... --out <folder> [--press "Menu entry" ...]

Writes <folder>/measurements.json and one picture per page, and prints a summary.
Exit codes: 0 measured, 2 could not measure.
"""

import argparse
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

WIDE, NARROW = 1440, 390
PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
# Visits must not land in the statistics of the site.
COUNTERS = re.compile(
    r"google-analytics|googletagmanager|analytics\.google|doubleclick|facebook\.net|hotjar|clarity\.ms|plausible|matomo|segment\.(io|com)|posthog|/_vercel/insights"
)

# Hides layers that lie over the page (cookie notices). Nothing in them is clicked.
UNCOVER = r"""
() => { let n = 0;
  for (const e of document.querySelectorAll('body *')) {
    const c = getComputedStyle(e);
    if ((c.position === 'fixed' || c.position === 'sticky') && /cookie|consent|einwillig|analytics|datenschutz/i.test(e.textContent || '')
        && !e.matches('header, nav, main') && !e.querySelector('main, h1') && (e.textContent || '').length < 2500) {
      e.style.setProperty('display', 'none', 'important'); n++; } }
  return n; }
"""

READ = r"""
() => {
  const out = {colours: {}, type: {}, corners: {}, frames: {}, shadows: {}, space: {}, widths: {}, buttons: [], fields: [], bands: [], pictures: [], roles: {}, variables: {}};
  // Hidden by clipping, the way trap fields for robots and texts for screen readers are.
  const cut = new Map(); const clipped = e => { if (!e || e === document.body) return false; if (cut.has(e)) return cut.get(e);
    const c = getComputedStyle(e), r = e.getBoundingClientRect();
    const v = (c.overflow !== 'visible' && (r.width <= 2 || r.height <= 2)) || /^inset\((50|100)%\)/.test(c.clipPath) || /^rect\((0px,? ?|1px,? ?){4}\)$/.test(c.clip) || clipped(e.parentElement);
    cut.set(e, v); return v; };
  const seen = (e, c, r) => r.width > 0 && r.height > 0 && r.bottom + scrollY > 0 && r.right > 0 && e.checkVisibility({opacityProperty: true, visibilityProperty: true}) && !clipped(e);
  const words = e => { const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), t = []; let n, long = 0;
    while (long < 46 && (n = w.nextNode())) { const x = n.textContent.trim(); if (x && !/^(SCRIPT|STYLE|NOSCRIPT)$/.test(n.parentElement.tagName)) { t.push(x); long += x.length; } }
    return (t.join(' ') || e.getAttribute('aria-label') || e.alt || '').replace(/\s+/g, ' ').slice(0, 46); };
  const name = e => e === document.body ? 'the page' : e.tagName.toLowerCase() + (words(e) ? ' "' + words(e) + '"' : '');
  const top = r => Math.round(r.top + scrollY);
  // Paint in any notation becomes #RRGGBB plus opacity.
  const pad = document.createElement('canvas'); pad.width = pad.height = 1;
  const brush = pad.getContext('2d', {willReadFrequently: true}); const memo = {};
  const hex = v => { if (v in memo) return memo[v]; let r = null;
    if (v && v !== 'none' && v !== 'transparent' && !v.startsWith('url')) {
      brush.clearRect(0, 0, 1, 1); brush.fillStyle = '#000'; brush.fillStyle = v; brush.fillRect(0, 0, 1, 1);
      const d = brush.getImageData(0, 0, 1, 1).data;
      if (d[3] > 5) { const m = v.match(/rgba?\(([^)]+)\)/); let rgb = [d[0], d[1], d[2]];
        if (m) rgb = m[1].split(/[ ,\/]+/).slice(0, 3).map(x => Math.round(parseFloat(x)));
        r = ['#' + rgb.map(x => x.toString(16).padStart(2, '0')).join('').toUpperCase(), Math.round(d[3] / 2.55) / 100]; } }
    return memo[v] = r; };
  const colour = (v, use, weight, e, r) => { const h = hex(v); if (!h) return;
    const o = out.colours[h[0]] = out.colours[h[0]] || {count: 0, uses: {}, seen: []};
    o.count++; o.uses[use] = (o.uses[use] || 0) + Math.round(weight * h[1]);
    if (o.seen.length < 4 && !o.seen.some(s => s.what === name(e))) o.seen.push({what: name(e), use, y: top(r), x: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height), opacity: h[1]}); };
  const add = (o, k, e, r, extra) => { const x = o[k] = o[k] || {count: 0, seen: [], ...extra}; x.count++;
    if (x.seen.length < 3) x.seen.push({what: name(e), y: top(r), x: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height)}); };
  const everyPaint = v => v.match(/(rgba?|oklch|oklab|lab|lch|hsla?|color)\([^()]*\)|#[0-9a-f]{3,8}\b/gi) || [];
  const read = (e, c, r, own) => {
    if (own) { const n = (e.textContent || '').trim().length; colour(c.color, 'text', n, e, r); }
    if (c.backgroundColor) colour(c.backgroundColor, 'area', r.width * r.height, e, r);
    if (c.backgroundImage !== 'none') for (const v of everyPaint(c.backgroundImage)) colour(v, 'gradient', 1, e, r);
    for (const s of ['Top', 'Right', 'Bottom', 'Left']) if (parseFloat(c['border' + s + 'Width']) > 0 && c['border' + s + 'Style'] !== 'none') colour(c['border' + s + 'Color'], 'line', s === 'Top' || s === 'Bottom' ? r.width : r.height, e, r);
    for (const v of everyPaint(c.boxShadow + ' ' + c.filter)) { const h = hex(v); if (h) colour(v, h[0].slice(1, 3) === h[0].slice(3, 5) && h[0].slice(3, 5) === h[0].slice(5) ? 'shadow' : 'glow', 1, e, r); }
  };
  for (const e of document.querySelectorAll('body, body *')) {
    if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|HEAD)$/.test(e.tagName)) continue;
    const c = getComputedStyle(e), r = e.getBoundingClientRect(); if (!seen(e, c, r)) continue;
    if (e.matches('input[type=range], input[type=checkbox], input[type=radio], input[type=file], progress, meter') && c.appearance !== 'none') continue; // drawn by the browser
    const drawing = e instanceof SVGElement;
    const own = !drawing && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (drawing) { if (e.matches('path, line, circle, rect, polyline, polygon, ellipse, text, stop, use')) { colour(c.fill, 'drawing', 1, e, r); colour(c.stroke, 'drawing', 1, e, r); if (e.tagName === 'stop') colour(c.stopColor, 'gradient', 1, e, r); } continue; }
    read(e, c, r, own);
    for (const p of ['::before', '::after']) { const q = getComputedStyle(e, p); if (q.content !== 'none' && q.content !== 'normal' && q.display !== 'none') read(e, q, r, false); }
    if (own) { const chars = (e.textContent || '').trim().length;
      const k = [c.fontFamily.split(',')[0].replace(/["']/g, ''), c.fontSize, c.fontWeight, c.lineHeight, c.letterSpacing, c.textTransform, c.fontStyle].join(' | ');
      add(out.type, k, e, r, {chars: 0}); out.type[k].chars += chars; }
    if (c.borderRadius !== '0px' && c.borderRadius !== '0%') add(out.corners, c.borderRadius, e, r); else if (e.matches('button, input, select, textarea, a[class], img') && r.height > 20) add(out.corners, '0px', e, r);
    const all = ['Top', 'Right', 'Bottom', 'Left'].map(s => [c['border' + s + 'Width'], c['border' + s + 'Color'], c['border' + s + 'Style']].join(' '));
    if (r.width > 200 && r.height > 110 && all.every(x => x === all[0]) && parseFloat(all[0]) > 0 && c.borderTopStyle !== 'none') { const h = hex(c.borderTopColor); if (h) add(out.frames, c.borderTopWidth + ' ' + h[0], e, r); }
    if (c.boxShadow !== 'none') add(out.shadows, c.boxShadow, e, r);
    if (c.paddingTop === c.paddingBottom && parseFloat(c.paddingTop) >= 40 && r.width > innerWidth * 0.8) add(out.space, 'section ' + c.paddingTop, e, r);
    if (c.gap !== 'normal' && parseFloat(c.gap) > 0) add(out.space, 'gap ' + c.gap, e, r);
    if (c.maxWidth !== 'none' && !c.maxWidth.endsWith('%')) add(out.widths, c.maxWidth, e, r);
    const fill = hex(c.backgroundColor), edge = parseFloat(c.borderTopWidth) > 0 ? hex(c.borderTopColor) : null;
    if ((e.matches('button, [role=button], input[type=submit]') || (e.matches('a') && (fill || edge))) && r.height > 22 && r.width < 600)
      out.buttons.push({what: name(e), y: top(r), x: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height), fill: fill && fill[0], text: (hex(c.color) || [])[0], edge: edge && edge[0], corner: c.borderRadius, padding: c.padding, size: c.fontSize, weight: c.fontWeight});
    if (e.matches('input:not([type=range]):not([type=checkbox]):not([type=radio]), textarea, select'))
      out.fields.push({y: top(r), h: Math.round(r.height), fill: fill && fill[0], edge: edge && edge[0], corner: c.borderRadius, padding: c.padding, size: c.fontSize});
    if (fill && r.width > innerWidth * 0.9 && r.height > 90) out.bands.push({colour: fill[0], y: top(r), h: Math.round(r.height), what: name(e)});
    if (e.matches('img, video, canvas') && r.width > 60) out.pictures.push({kind: e.tagName.toLowerCase(), alt: (e.alt || e.getAttribute('aria-label') || '').slice(0, 90), y: top(r), w: Math.round(r.width), h: Math.round(r.height)});
  }
  const role = (k, e) => { if (!e) return; const c = getComputedStyle(e), px = parseFloat(c.fontSize), lh = parseFloat(c.lineHeight), ls = parseFloat(c.letterSpacing);
    out.roles[k] = {what: name(e), fontFamily: c.fontFamily.split(',')[0].replace(/["']/g, ''), fontSize: px, fontWeight: +c.fontWeight, lineHeight: lh ? +(lh / px).toFixed(3) : null, letterSpacing: ls ? +(ls / px).toFixed(4) : 0, colour: (hex(c.color) || [])[0]}; };
  const visible = s => [...document.querySelectorAll(s)].filter(e => seen(e, getComputedStyle(e), e.getBoundingClientRect()));
  // The usual size of a kind: the one used most, the larger one when two are equal.
  const size = e => parseFloat(getComputedStyle(e).fontSize);
  const usual = list => { const t = {}; for (const e of list) (t[size(e)] = t[size(e)] || []).push(e);
    return (Object.entries(t).sort((a, b) => b[1].length - a[1].length || b[0] - a[0])[0] || [0, []])[1][0]; };
  role('h1', visible('h1')[0]); role('h2', usual(visible('h2').filter(e => size(e) > 16))); role('h3', usual(visible('h3').filter(e => size(e) > 16)));
  // Running text: the size that carries the most letters outside headings, buttons and links.
  const letters = {}; for (const e of visible('p, li, dd, td, span, div')) if (!e.closest('button, a, h1, h2, h3, label') && size(e) >= 13) { const n = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join('').length;
    if (n > 2) { const x = letters[size(e)] = letters[size(e)] || {n: 0, e}; x.n += n; } }
  role('body', (Object.values(letters).sort((a, b) => b.n - a.n)[0] || {}).e);
  role('button', visible('main button, main a').filter(e => hex(getComputedStyle(e).backgroundColor) && (e.textContent || '').trim()).sort((a, b) => b.getBoundingClientRect().height - a.getBoundingClientRect().height)[0]);
  for (const s of document.styleSheets) { try { for (const rule of s.cssRules) if (rule.style && /:root|^html|\[data-theme/.test(rule.selectorText || '')) for (const p of rule.style) if (p.startsWith('--')) out.variables[p] = rule.style.getPropertyValue(p).trim().slice(0, 160); } catch (e) {} }
  const ground = [document.body, document.documentElement].map(e => hex(getComputedStyle(e).backgroundColor)).find(Boolean);
  Object.assign(out, {title: document.title, lang: document.documentElement.lang, height: document.documentElement.scrollHeight, ground: ground ? ground[0] : '#FFFFFF'});
  return out;
}
"""

MOTION = r"""
() => { const t = {}, a = {};
  for (const e of document.querySelectorAll('body *')) { const c = getComputedStyle(e), r = e.getBoundingClientRect(); if (!r.width) continue;
    if (c.transitionDuration !== '0s') { const k = c.transitionDuration.split(',')[0] + ' ' + c.transitionTimingFunction.split(/,(?![^(]*\))/)[0]; t[k] = (t[k] || 0) + 1; }
    if (c.animationName !== 'none') { const k = [c.animationName, c.animationDuration, c.animationTimingFunction, c.animationIterationCount].join(' '); a[k] = (a[k] || 0) + 1; } }
  return {transitions: t, animations: a}; }
"""

STATE = r"""e => { const c = getComputedStyle(e); return {fill: c.backgroundColor, text: c.color, edge: c.borderTopColor, shadow: c.boxShadow, moved: c.transform + ' ' + c.translate, underline: c.textDecorationLine + ' ' + c.textDecorationColor, outline: c.outlineStyle === 'none' ? 'none' : c.outline, offset: c.outlineOffset}; }"""


def stop(text: str):
    print(f"Could not measure: {text}", file=sys.stderr)
    raise SystemExit(2)


def browser_of(p):
    """The browser of Playwright, or the Chrome or Edge that is already on the machine."""
    errors = []
    for how in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
        try:
            return p.chromium.launch(**how)
        except Exception as e:  # each way fails for its own reason; the last message tells what to install
            errors.append(str(e).splitlines()[0])
    stop("no browser found. Install one with: uv run --with playwright playwright install chromium\n" + errors[0])


def typefaces(page) -> dict[str, str]:
    """Which typeface the browser really drew for each one the page asks for. A page may hide the real name
    behind a made-up one, or ask first for a typeface that is not there; only the browser knows the result."""
    page.evaluate("""() => { const names = new Set(); let n = 0;
      for (const e of document.querySelectorAll('body *')) { const name = getComputedStyle(e).fontFamily.split(',')[0].replace(/["']/g, '').trim();
        if (!names.has(name) && e.checkVisibility() && [...e.childNodes].filter(t => t.nodeType === 3).map(t => t.textContent).join('').trim().length > 3) { names.add(name); e.setAttribute('data-face', name); if (++n > 20) break; } } }""")
    drawn: dict[str, str] = {}
    session = page.context.new_cdp_session(page)
    session.send("DOM.enable")
    session.send("CSS.enable")
    root = session.send("DOM.getDocument")["root"]["nodeId"]
    for node in session.send("DOM.querySelectorAll", {"nodeId": root, "selector": "[data-face]"})["nodeIds"]:
        fonts = session.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
        if fonts:
            pairs = session.send("DOM.getAttributes", {"nodeId": node})["attributes"]
            drawn[pairs[pairs.index("data-face") + 1]] = re.sub(r"\s\d+pt$", "", max(fonts, key=lambda f: f["glyphCount"])["familyName"])  # "DM Sans 9pt" is DM Sans
    session.detach()
    return drawn


def moving(page) -> dict:
    """What still moves without a hand, more than six seconds after loading. Two pictures, two seconds apart."""
    from PIL import Image, ImageChops

    shot = lambda: Image.open(io.BytesIO(page.screenshot())).convert("L")
    page.wait_for_timeout(6000)
    first = shot()
    page.wait_for_timeout(2000)
    change = ImageChops.difference(first, shot()).point(lambda v: 255 if v > 12 else 0)
    pixels = sum(change.histogram()[255:])
    return {"pixels": pixels, "box": change.getbbox() if pixels > 60 else None}


def open_page(context, url: str, press: str | None = None):
    page = context.new_page()
    for attempt in (1, 2):
        try:
            answer = page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if answer and answer.status >= 400:
                stop(f"{url} answered {answer.status}")
            break
        except Exception as e:
            if attempt == 2:
                stop(f"{url}: {str(e).splitlines()[0]}")
    try:
        page.wait_for_load_state("load", timeout=15000)
    except Exception:
        print("note: the page kept loading; measured what was there after 15 s", file=sys.stderr)
    if press:
        target = page.get_by_role("button", name=press, exact=True).or_(page.get_by_role("link", name=press, exact=True)).or_(page.get_by_role("tab", name=press, exact=True)).locator("visible=true").first
        try:
            target.click(timeout=5000)
        except Exception:
            stop(f'{url} shows no button, link or tab named "{press}"')
        page.mouse.move(0, 0)
    page.evaluate("document.fonts.ready.then(() => 1)")
    page.wait_for_timeout(700)
    return page


def scroll_through(page) -> None:
    height = page.evaluate("document.documentElement.scrollHeight")
    for y in range(0, min(height, 40000), 700):
        page.evaluate("y => window.scrollTo({top: y, behavior: 'instant'})", y)
        page.wait_for_timeout(120)
    page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
    page.wait_for_timeout(300)


def answers(page) -> list[dict]:
    """How buttons and links answer to the pointer and to the keyboard. Points at them, never presses."""
    found, looks = [], set()
    for e in page.query_selector_all("main button, main a, header a, header button, footer a")[:120]:
        try:
            if not e.is_visible() or not e.is_enabled():
                continue
            before = e.evaluate(STATE)
            look = json.dumps(before, sort_keys=True)
            if look in looks:
                continue
            looks.add(look)
            e.scroll_into_view_if_needed(timeout=1500)
            e.hover(timeout=1500)
            page.wait_for_timeout(450)
            over = e.evaluate(STATE)
            e.evaluate("e => e.focus({focusVisible: true})")
            page.wait_for_timeout(120)
            focus = e.evaluate(STATE)
            page.mouse.move(0, 0)
        except Exception as error:  # covered or moving elements cannot be pointed at
            print(f"note: one element could not be pointed at ({type(error).__name__})", file=sys.stderr)
            continue
        change = {k: [before[k], over[k]] for k in before if before[k] != over[k] and k not in ("outline", "offset")}
        found.append({"what": " ".join((e.text_content() or "").split())[:46], "pointer": change, "keyboard": f"{focus['outline']}, {focus['offset']} away" if focus["outline"] != "none" else "none"})
        if len(found) >= 8:
            break
    return found


def page_name(url: str, taken: set[str]) -> str:
    path = urlparse(url).path
    base = re.sub(r"[^a-z0-9]+", "-", (Path(path).stem if url.startswith("file:") else path).lower()).strip("-") or "home"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    taken.add(name)
    return name


def read_page(browser, url: str, press: str | None, name: str, out: Path) -> dict:
    def context(width: int, still: bool):
        c = browser.new_context(viewport={"width": width, "height": 900 if width == WIDE else 844}, reduced_motion="reduce" if still else "no-preference")
        c.route(COUNTERS, lambda r: r.abort())
        return c

    alive = context(WIDE, still=False)
    page = open_page(alive, url, press)
    hidden = page.evaluate(UNCOVER)
    motion = page.evaluate(MOTION)
    motion["moves_by_itself"] = moving(page)
    states = answers(page)
    alive.close()

    calm = context(WIDE, still=True)
    page = open_page(calm, url, press)
    page.evaluate(UNCOVER)
    scroll_through(page)
    data = page.evaluate(READ)
    data["fonts"] = typefaces(page)
    page.screenshot(path=str(out / f"{name}.png"), full_page=True)
    calm.close()

    small = context(NARROW, still=True)
    page = open_page(small, url, press)
    page.evaluate(UNCOVER)
    scroll_through(page)
    phone = page.evaluate(READ)
    page.screenshot(path=str(out / f"{name}-phone.png"), full_page=True)
    small.close()

    data |= {"kind": "page", "url": url, "view": press, "width": WIDE, "motion": motion, "states": states, "layers_hidden": hidden,
             "phone": {"width": NARROW, "roles": phone["roles"], "space": phone["space"], "height": phone["height"]}, "picture": f"{name}.png"}
    return data


def read_picture(path: Path) -> dict:
    """A picture has colours and their share. Everything else in it is seen, not measured."""
    from PIL import Image

    im = Image.open(path).convert("RGB")
    size = im.size
    im.thumbnail((1000, 1000), Image.Resampling.NEAREST)
    counts = Counter(zip(*[iter(im.tobytes())] * 3))
    # A flat colour is one value that fills an area; its neighbours within 4 steps are the noise of saving the picture.
    flat: dict[tuple, int] = {}
    for colour, n in counts.most_common(5000):
        home = next((f for f in flat if max(abs(a - b) for a, b in zip(f, colour)) <= 4), None)
        flat[home or colour] = flat.get(home or colour, 0) + n
    whole = im.width * im.height
    colours = {"#%02X%02X%02X" % c: {"count": 1, "uses": {"area": round(1000 * n / whole) / 10}, "seen": []} for c, n in flat.items() if n >= 0.002 * whole}
    return {"kind": "picture", "url": str(path), "title": path.name, "size": size, "colours": colours, "picture": str(path)}


def summary(pages: dict[str, dict]) -> str:
    lines = []
    for name, d in pages.items():
        lines += ["", f"## {name}: {d['title']} ({d['url']}" + (f", after pressing {d['view']})" if d.get("view") else ")")]
        rows = d["colours"].items()
        if d["kind"] == "picture":
            lines.append(f"picture, {d['size'][0]} x {d['size'][1]}. Flat colours by share of the area; nothing else can be measured:")
            lines += [f"  {k}  {v['uses']['area']} %" for k, v in sorted(rows, key=lambda x: -x[1]["uses"]["area"])[:20]]
            lines.append(f"  the other {100 - sum(v['uses']['area'] for v in d['colours'].values()):.0f} % are soft edges, gradients or photographs")
            continue
        lines.append(f"{d['width']} px wide, {d['height']} px high, ground {d['ground']}" + (f", {d['layers_hidden']} notice(s) hidden for the pictures" if d["layers_hidden"] else ""))
        lines.append("typefaces the page asks for = really drawn: " + ", ".join(f"{k} = {v}" for k, v in d["fonts"].items()))
        lines.append("colours (uses, first place):")
        for k, v in sorted(rows, key=lambda x: -x[1]["count"])[:26]:
            lines.append(f"  {k}  {v['count']:>4}x  {', '.join(v['uses'])}  <- {v['seen'][0]['what']} at {v['seen'][0]['y']}")
        real = lambda name: d["fonts"].get(name, name)
        lines.append("text: typeface | size | weight | line | tracking | case | style")
        for k, v in sorted(d["type"].items(), key=lambda x: -x[1]["chars"])[:22]:
            face, _, rest = k.partition(" | ")
            lines.append(f"  {v['count']:>4}x  {real(face)} | {rest}  <- {v['seen'][0]['what']}")
        lines.append("roles: " + "; ".join(f"{k} {real(r['fontFamily'])} {r['fontSize']:g}px/{r['lineHeight']} w{r['fontWeight']} {r['letterSpacing']}em" for k, r in d["roles"].items()))
        lines.append("roles on the phone: " + "; ".join(f"{k} {r['fontSize']:g}px" for k, r in d["phone"]["roles"].items()))
        for key, title in (("corners", "corners"), ("frames", "framed boxes"), ("shadows", "shadows"), ("space", "space"), ("widths", "widths")):
            top = sorted(d[key].items(), key=lambda x: -x[1]["count"])[:9]
            if top:
                lines.append(f"{title}: " + "; ".join(f"{k} ({v['count']}x, {v['seen'][0]['what'][:34]} at {v['seen'][0]['y']})" for k, v in top))
        for key, title in (("buttons", "buttons"), ("fields", "fields")):
            looks = Counter(tuple((a, b[a]) for a in ("fill", "text", "edge", "corner", "padding", "size", "weight", "h") if a in b) for b in d[key])
            if looks:
                lines.append(f"{title}:")
                lines += [f"  {n:>3}x  " + ", ".join(f"{a} {b}" for a, b in look if b) for look, n in looks.most_common(8)]
        lines.append("full-width bands: " + ("; ".join(f"{b['colour']} at {b['y']} ({b['h']} px)" for b in d["bands"][:10]) or "none"))
        m = d["motion"]
        lines.append("transitions: " + ("; ".join(f"{k} ({n}x)" for k, n in sorted(m["transitions"].items(), key=lambda x: -x[1])[:6]) or "none"))
        lines.append("animations: " + ("; ".join(list(m["animations"])[:6]) or "none"))
        own = m["moves_by_itself"]
        lines.append("still moving 6 s after loading: " + (f"yes, inside {own['box']}, {own['pixels']} pixels in 2 s" if own["box"] else "no"))
        for s in d["states"]:
            change = "; ".join(f"{k} {a} -> {b}" for k, (a, b) in s["pointer"].items()) or "no change"
            lines.append(f"  pointed at \"{s['what']}\": {change} | keyboard: {s['keyboard']}")
    return "\n".join(lines).strip()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description="Reads the design values of web pages or pictures.")
    ask.add_argument("source", nargs="+", help="web address, local .html file, or picture")
    ask.add_argument("--press", action="append", default=[], metavar="NAME", help="also read the view of the first address behind this menu entry, when it has no address of its own")
    ask.add_argument("--out", required=True, type=Path)
    given = ask.parse_args()
    given.out.mkdir(parents=True, exist_ok=True)

    taken: set[str] = set()
    pages: dict[str, tuple[str, str | None]] = {}
    pictures: dict[str, Path] = {}
    for s in given.source:
        if re.match(r"https?://", s):
            pages[page_name(s, taken)] = (s, None)
            continue
        path = Path(s)
        if not path.is_file():
            stop(f"no such file, and not a web address: {s}")
        if path.suffix.lower() in PICTURES:
            pictures[page_name(path.resolve().as_uri(), taken)] = path.resolve()
        elif path.suffix.lower() in {".html", ".htm"}:
            pages[page_name(path.resolve().as_uri(), taken)] = (path.resolve().as_uri(), None)
        else:
            stop(f"neither a page nor a picture: {s}")

    if given.press and not pages:
        stop("--press needs a page to press on")
    first = next(iter(pages.values()))[0] if pages else ""
    for press in given.press:
        pages[page_name("/" + press, taken)] = (first, press)

    result: dict[str, dict] = {}
    if pages:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = browser_of(p)
            for name, (url, press) in pages.items():
                result[name] = read_page(browser, url, press, name, given.out)
            browser.close()
    for name, path in pictures.items():
        result[name] = read_picture(path)

    looks: dict[str, str] = {}
    for name, d in result.items():
        look = json.dumps([d["colours"], d.get("type"), d.get("height")], sort_keys=True) if d["kind"] == "page" else name
        if look in looks:
            print(f"note: {looks[look]} and {name} are the same page. A view without an address of its own needs --press.", file=sys.stderr)
        looks.setdefault(look, name)

    if not any(d["colours"] for d in result.values()):
        stop("nothing visible was found; the page may need a sign-in or refuse automated visits")
    (given.out / "measurements.json").write_text(json.dumps({"version": 1, "pages": result}, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    print(summary(result))
    print(f"\nWritten: {given.out / 'measurements.json'} and the pictures beside it.")


if __name__ == "__main__":
    main()
