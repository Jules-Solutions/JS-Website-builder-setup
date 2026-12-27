# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6", "pillow>=11"]
# ///
"""Draws a DESIGN.md as one self-contained page: colours, type, parts, spacing, motion, words.

    uv run --script board.py DESIGN.md [--out board.html] [--font "Name=file.woff2"] [--picture file ...]

--font embeds a typeface; only use files whose licence allows it. Without it the page uses the typeface
when the machine has it and says so at the bottom.
--picture embeds pictures; only use those you may show.
Exit codes: 0 written, 2 could not read the file.
"""

import argparse
import base64
import io
import re
import sys
from html import escape
from pathlib import Path

import yaml

FLUID = re.compile(r"clamp\((\s*[-+]?\s*[\d.]+(px|rem|em|vw)\s*){1,3}(,(\s*[-+]?\s*[\d.]+(px|rem|em|vw)\s*){1,3}){2}\)")
LENGTH = re.compile(r"-?\d*\.?\d+(px|rem|em|%)?( -?\d*\.?\d+(px|rem|em|%)?){0,3}")


def stop(text: str):
    print(f"Could not draw the board: {text}", file=sys.stderr)
    raise SystemExit(2)


def light(v: str) -> float:
    c = [(x / 12.92 if (x := int(v[i : i + 2], 16) / 255) <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for i in (1, 3, 5)]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def mix(a: str, b: str, share: float) -> str:
    return "#" + "".join(f"{round(int(a[i:i+2], 16) * (1 - share) + int(b[i:i+2], 16) * share):02X}" for i in (1, 3, 5))


class Design:
    """The values of a DESIGN.md. The file may describe a stranger's site, so nothing reaches the page unchecked."""

    def __init__(self, path: Path):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            stop(f"{path}: {type(e).__name__}")
        m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n(.*)", text, re.S)
        if not m:
            stop(f"{path.name} does not start with a block of values between two lines of ---")
        try:
            self.values = yaml.safe_load(m[1])
        except yaml.YAMLError as e:
            stop(f"{path.name}: {str(e).splitlines()[0]}")
        if not isinstance(self.values, dict):
            stop(f"{path.name} holds no values")
        self.colours = {str(k): v.upper() for k, v in (self.values.get("colors") or {}).items() if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)}
        if not self.colours:
            stop(f"{path.name} holds no colours as #RRGGBB")
        self.sections: dict[str, str] = {}
        for part in re.split(r"^## +", m[2], flags=re.M)[1:]:
            title, _, body = part.partition("\n")
            self.sections[title.strip()] = body.strip()

    def colour(self, *names: str) -> str | None:
        return next((self.colours[n] for n in names if n in self.colours), None)

    def resolve(self, v):
        m = re.fullmatch(r"\{([\w.-]+)\}", str(v).strip())
        node = self.values if m else v
        for k in m[1].split(".") if m else []:
            node = node.get(k) if isinstance(node, dict) else None
        return node

    def length(self, v, fallback: str = "0") -> str:
        v = str(self.resolve(v) if v is not None else "").strip()
        return v if LENGTH.fullmatch(v) else fallback

    def section(self, *words: str) -> str:
        return next((b for t, b in self.sections.items() if any(w in t.lower() for w in words)), "")


def marks(text: str) -> str:
    """Plain text as HTML; **bold** and `code` keep their look, [M] [S] [A] become small letters."""
    t = escape(re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text))
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"\*(.+?)\*", r"<i>\1</i>", re.sub(r"`(.+?)`", r"\1", t))
    return re.sub(r"\s*\[([MSA])\]", r"<sup>\1</sup>", t)


def bullets(text: str, most: int) -> list[str]:
    text = re.sub(r"\n(?!\s*(?:\n|[-*]\s|\d+\.\s|#|\|))\s*", " ", text)
    return [m[1].strip() for m in re.finditer(r"^\s*(?:[-*]|\d+\.)\s+(.+)$", text, re.M)][:most]


def first_sentences(text: str, n: int) -> str:
    plain = " ".join(p for p in text.splitlines() if p and not re.match(r"[-*|#]", p))
    return " ".join(re.split(r"(?<=[.!?])\s+", re.sub(r"\s*\[[MSA]\]", "", plain))[:n])


def picture(path: Path) -> str:
    from PIL import Image

    try:
        im = Image.open(path).convert("RGB")
    except OSError as e:
        stop(f"{path}: {type(e).__name__}")
    im.thumbnail((1100, 1100))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


class Board:
    def __init__(self, d: Design, fonts: dict[str, Path], pictures: list[Path]):
        self.d, self.fonts, self.pictures = d, fonts, pictures
        self.ground = d.colour("background", "ground", "canvas", "neutral") or max(d.colours.values(), key=light)
        self.ink = d.colour("heading", "on-background", "text", "foreground", "on-surface") or max(d.colours.values(), key=lambda c: contrast(c, self.ground))
        if contrast(self.ink, self.ground) < 3:
            self.ink = max(["#111111", "#FFFFFF"], key=lambda c: contrast(c, self.ground))
        self.accent = d.colour("primary", "accent") or self.ink
        dark = light(self.ground) < 0.2
        # The frame steps back: paper around a dark design, a slightly deeper tone around a light one.
        self.paper = mix(self.ink if light(self.ink) > 0.6 else "#FFFFFF", "#FFFFFF", 0.35) if dark else mix(self.ground, self.ink, 0.035)
        self.dark = self.ground if dark else self.ink if light(self.ink) < 0.2 else "#111111"
        self.quiet = mix(self.dark, self.paper, 0.38)
        self.rule = mix(self.dark, self.paper, 0.82)
        self.used: set[str] = set()

    def face(self, name) -> str:
        name = re.sub(r"[^\w \-]", "", str(name or "")).strip()
        if name:
            self.used.add(name)
        generic = "serif" if re.search(r"serif|roman|garamond|times|georgia|newsreader|playfair|lora|merriweather", name, re.I) and "sans" not in name.lower() else "sans-serif"
        return f"'{name}',{generic}" if name else "sans-serif"

    def type_css(self, t, most: float = 999) -> str:
        t = self.d.resolve(t)
        if not isinstance(t, dict):
            return ""
        css = [f"font-family:{self.face(t.get('fontFamily'))}"]
        px = re.fullmatch(r"(\d*\.?\d+)(px|rem)?", str(t.get("fontSize", "")).strip())
        if px:
            css.append(f"font-size:{min(most, float(px[1]) * (16 if px[2] == 'rem' else 1)):g}px")
        elif FLUID.fullmatch(str(t.get("fontSize", "")).strip()):
            css.append(f"font-size:min({most:g}px,{str(t['fontSize']).strip()})")
        for key, name, allow in (("fontWeight", "font-weight", r"\d{3}|normal|bold"), ("lineHeight", "line-height", r"\d*\.?\d+(px|rem|em)?"), ("letterSpacing", "letter-spacing", r"-?\d*\.?\d+(px|em|rem)"), ("textTransform", "text-transform", "uppercase|none|capitalize|lowercase"), ("fontStyle", "font-style", "italic|normal")):
            if re.fullmatch(allow, str(t.get(key, "")).strip()):
                css.append(f"{name}:{str(t[key]).strip()}")
        return ";".join(css)

    def typography(self) -> dict:
        return {k: v for k, v in (self.d.values.get("typography") or {}).items() if isinstance(v, dict)}

    def role(self, *names: str) -> dict:
        t = self.typography()
        return next((t[n] for n in names if n in t), next(iter(t.values()), {}))

    def section(self, title: str, note: str, body: str) -> str:
        return f'<section><div class="side"><h2>{escape(title)}</h2><p>{note}</p></div><div class="main">{body}</div></section>' if body else ""

    def head(self) -> str:
        v = self.d.values
        name = escape(str(v.get("name", "Design language")))
        line = str(v.get("description", "")).strip()
        lead, _, rest = line.partition(". ")
        about = ". ".join(x for x in (f"Read from {v.get('source')}" if v.get("source") else "", str(v.get("observed") or "")) if x)
        tags = bool(re.search(r"\[[MSA]\]", " ".join(self.d.sections.values())))
        return f"""<header><p class="tag">Design language: {name}</p><h1 style="{self.type_css(self.role('h1', 'display', 'headline-lg'), 84)};font-size:clamp(38px,5.6vw,84px)">{escape(lead.rstrip('.'))}.</h1>
<div class="about"><p>{escape(rest)}</p><p>{escape(about)}</p>{'<p><b>M</b> measured on the page, <b>S</b> seen in a picture, <b>A</b> our interpretation.</p>' if tags else ''}</div></header>"""

    def stage(self) -> str:
        d = self.d
        words = first_sentences(d.section("overview", "brand"), 2) or str(d.values.get("description", ""))
        parts = self.components()
        buttons = [k for k in parts if "button" in k and "hover" not in k][:2]
        image = f'<img alt="" src="{picture(self.pictures[0])}">' if self.pictures else ""
        return f"""<div class="stage{' shown' if image else ''}" style="background:{self.ground};color:{self.ink}">{image}<p style="{self.type_css(self.role('h2', 'headline-md', 'title', 'h1'), 56)};font-size:clamp(26px,3.6vw,54px)">{escape(words)}</p>
<div class="row">{''.join(self.part(k, parts[k], 'Primary action' if i == 0 else 'Second action') for i, k in enumerate(buttons))}</div></div>"""

    def colours(self) -> str:
        where: dict[str, tuple[str, str]] = {}
        for row in re.findall(r"^\|(.+)\|\s*$", self.d.section("color", "colour"), re.M):
            cells = [c.strip() for c in row.split("|")]
            hit = next((re.search(r"#[0-9a-fA-F]{6}", c) for c in cells if re.search(r"#[0-9a-fA-F]{6}", c)), None)
            if hit and len(cells) > 2:
                where.setdefault(hit[0].upper(), (cells[0], cells[2]))
        big, small, done = [], [], set()
        names: dict[str, list[str]] = {}
        for name, v in self.d.colours.items():
            names.setdefault(v, []).append(name.replace("-", " "))
        lead = [c for c in (self.ground, self.accent) if c]
        for name, v in sorted(self.d.colours.items(), key=lambda x: lead.index(x[1]) if x[1] in lead else 9):
            if v in done:
                continue
            done.add(v)
            on = max((self.ink, self.ground, "#FFFFFF", "#111111"), key=lambda c: contrast(c, v))
            title, use = where.get(v, (", ".join(sorted(names[v], key=lambda n: n.startswith("on "))[:3]), ""))
            ratio = "" if v == self.ground else f"{contrast(v, self.ground):.1f} : 1 on the ground"
            (big if len(big) < 2 else small).append(
                f'<div class="colour" style="background:{v};color:{on};{"box-shadow:inset 0 0 0 1px " + self.rule if contrast(v, self.paper) < 1.12 else ""}"><b>{escape(title)}</b><span class="use">{marks(use)}</span><span class="hex">{v}<br>{ratio}</span></div>'
            )
        return f'<div class="colours big">{"".join(big)}</div><div class="colours">{"".join(small)}</div>'

    def type(self) -> str:
        overview = first_sentences(self.d.section("overview", "brand"), 3) or "The quick brown fox jumps over the lazy dog."
        faces = list(dict.fromkeys(str(t.get("fontFamily")) for t in self.typography().values() if t.get("fontFamily")))
        big = "".join(f'<div><span class="aa" style="font-family:{self.face(f)}">Aag</span><b>{escape(f)}</b>{"" if f in self.fonts else " (not in this file: real only where it is installed)"}</div>' for f in faces[:3])
        rows = ""
        for k, t in self.typography().items():
            px = re.match(r"\d*\.?\d+", str(t.get("fontSize", "")))
            text = overview.split(". ")[0].rstrip(".") if not px or float(px[0]) >= 26 else overview
            facts = " / ".join(str(t[x]) for x in ("fontSize", "lineHeight") if t.get(x)) + (f", {t['fontWeight']}" if t.get("fontWeight") else "") + (", drawn smaller" if px and "rem" not in str(t["fontSize"]) and float(px[0]) > 72 else "")
            rows += f'<div class="line"><span>{escape(k)}<br>{escape(facts)}</span><p style="{self.type_css(t, 72)}">{escape(text)}</p></div>'
        return f'<div class="faces">{big}</div>{rows}' if rows else ""

    def components(self) -> dict[str, dict]:
        """The parts of the file. A state such as button-hover takes over what it does not say from its base."""
        parts = {str(k): v for k, v in (self.d.values.get("components") or {}).items() if isinstance(v, dict)}
        base = lambda k: parts.get(re.sub(r"-(hover|active|focus|disabled|pressed|selected)$", "", k), {})
        return {k: base(k) | v for k, v in parts.items()}

    def part(self, name: str, c: dict, text: str) -> str:
        d = self.d
        say = lambda k: v if re.fullmatch(r"#[0-9a-fA-F]{6}", v := str(d.resolve(c.get(k)) or "")) else None
        fill, ink = say("backgroundColor"), say("textColor") or self.ink
        # Without a colour of its own, the edge of something to press is as strong as its text; a card gets the hairline.
        soft = d.colour("line", "border", "outline") if re.search(r"card|panel|field|input|row", name) else d.colour("line-control", "outline")
        edge = say("borderColor") or (soft if not fill or contrast(fill, self.ground) < 1.05 else fill)
        css = f"background:{fill or 'none'};color:{ink};border:1px solid {edge or ink};border-radius:{d.length(c.get('rounded'))};padding:{d.length(c.get('padding'), '12px 18px')};{self.type_css(c.get('typography'), 40)}"
        height = d.length(c.get("height"), "")
        return f'<span class="part" style="{css}{";min-height:" + height if height else ""}">{escape(text)}</span>'

    def parts(self) -> str:
        out = ""
        for k, c in self.components().items():
            wide = " wide band" if "band" in k else " wide" if re.search(r"card|panel|quote|table", k) else " field" if re.search(r"field|input", k) else ""
            text = first_sentences(self.d.section("overview", "brand"), 1) if "wide" in wide else k.replace("-", " ").capitalize()
            out += f'<div class="piece{wide}">{self.part(k, c, text)}<small>{escape(k)}</small></div>'
        return f'<div class="parts" style="background:{self.ground};color:{self.ink}">{out}</div>' if out else ""

    def measure(self) -> str:
        d, out = self.d, ""
        pixels = lambda v: float(m[1]) * (16 if m[2] == "rem" else 1) if (m := re.fullmatch(r"(\d*\.?\d+)(px|rem)?", str(v).strip())) else None
        steps = [(k, v, px) for k, v in (d.values.get("spacing") or {}).items() if (px := pixels(v)) is not None]
        if steps:
            out += '<div class="steps">' + "".join(f'<div><i style="width:{min(px, 200):g}px"></i><b>{escape(str(v))}</b> {escape(k)}</div>' for k, v, px in steps) + "</div>"
        corners = "".join(f'<div><i style="border-radius:{d.length(v)};background:{self.accent}"></i><b>{escape(str(v))}</b> {escape(k)}</div>' for k, v in (d.values.get("rounded") or {}).items())
        curves = ""
        for k, v in (d.values.get("motion") or {}).items():
            named = {"ease": "0.25, 0.1, 0.25, 1", "linear": "0, 0, 1, 1", "ease-in": "0.42, 0, 1, 1", "ease-out": "0, 0, 0.58, 1", "ease-in-out": "0.42, 0, 0.58, 1"}
            if isinstance(v, dict) and str(v.get("timingFunction")) in named:
                v = v | {"timingFunction": f"cubic-bezier({named[v['timingFunction']]})"}
            m = re.search(r"cubic-bezier\(\s*([\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*([\d.]+)\s*,\s*(-?[\d.]+)\s*\)", str(v.get("timingFunction", "")) if isinstance(v, dict) else "")
            if m:
                a, b, c, e = map(float, m.groups())
                curves += f'<div><svg viewBox="-4 -14 128 100" aria-hidden="true"><path d="M0 80H120" stroke="{self.rule}"/><path d="M0 80C{a*120:g} {80-b*80:g} {c*120:g} {80-e*80:g} 120 0" fill="none" stroke="{self.dark}" stroke-width="2"/></svg><b>{escape(str(v.get("duration", "")))}</b> {escape(k)}</div>'
        return out + (f'<div class="shapes">{corners}{curves}</div>' if corners or curves else "")

    def words(self) -> str:
        groups = [("Do and don't", bullets(self.d.section("do's", "don't"), 10)), ("Voice", bullets(self.d.section("voice", "content"), 7)), ("Pictures", bullets(self.d.section("imagery", "picture") or self.d.section("components").partition("### Imagery")[2], 5))]
        return '<div class="words">' + "".join(f'<div><h3>{t}</h3>{"".join(f"<p>{marks(b)}</p>" for b in rows)}</div>' for t, rows in groups if rows) + "</div>" if any(r for _, r in groups) else ""

    def render(self) -> str:
        d = self.d
        body = self.head() + self.stage()
        body += self.section("Colour", "Name, value, and how clearly it stands out from the ground.", self.colours())
        body += self.section("Type", "Every size the file names, set in its own typeface.", self.type())
        body += self.section("Parts", "Drawn from the values in the file.", self.parts())
        body += self.section("Pictures", "", '<div class="pictures">' + "".join(f'<img alt="" src="{picture(p)}">' for p in self.pictures[1:]) + "</div>" if self.pictures[1:] else "")
        body += self.section("Measure", "Distances and corners" + (", and how things move." if d.values.get("motion") else "."), self.measure())
        body += self.section("Rules", "", self.words())
        body += self.section("Open", "Only the owner can answer these.", "".join(f'<p class="ask">{marks(q)}</p>' for q in bullets(d.section("question"), 12)))
        embedded = ""
        for name, file in self.fonts.items():
            if not file.is_file():
                stop(f"no font file at {file}")
            kind = file.suffix.lstrip(".").lower()
            if kind not in ("woff2", "woff", "ttf", "otf"):
                stop(f"not a font file: {file}")
            embedded += f"@font-face{{font-family:'{re.sub(r'[^\w \-]', '', name)}';src:url(data:font/{kind};base64,{base64.b64encode(file.read_bytes()).decode()});font-weight:100 900}}"
        absent = sorted(self.used - set(self.fonts))
        foot = f"Typefaces not in this file, shown only where they are installed: {', '.join(absent)}." if absent else ""
        body_face = self.face(self.role("body", "body-md").get("fontFamily"))
        css = CSS.replace("@paper", self.paper).replace("@ink", self.dark).replace("@quiet", self.quiet).replace("@rule", self.rule).replace("@face", body_face)
        return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(str(d.values.get('name', 'Design language')))}: design language</title>
<style>{embedded}{css}</style></head><body><main>{body}<footer>{escape(foot)}</footer></main></body></html>
"""


CSS = """
*{box-sizing:border-box;margin:0}
body{background:@paper;color:@ink;font:400 15px/1.55 @face;-webkit-text-size-adjust:100%}
main{max-width:1480px;margin:0 auto;padding:clamp(24px,5vw,72px) clamp(18px,4.6vw,68px) 48px}
.tag{font-size:14px;color:@quiet;margin-bottom:18px}
header{display:grid;grid-template-columns:minmax(0,1fr) minmax(240px,340px);gap:0 48px;align-items:end;padding-bottom:36px}
header .tag{grid-column:1/-1}header h1{text-wrap:balance}.about p{color:@quiet;font-size:14px;margin-top:8px}
.stage{min-height:clamp(300px,38vw,560px);padding:clamp(26px,5vw,76px);display:flex;flex-direction:column;justify-content:space-between;gap:40px}
.stage{position:relative;overflow:hidden}.stage>*{position:relative}.stage>p{max-width:22em;text-wrap:balance}
.shown>p{max-width:min(22em,50%)}.shown img{position:absolute;right:0;top:0;height:100%;width:44%;object-fit:cover;object-position:top left}.row{display:flex;flex-wrap:wrap;gap:14px;align-items:center}
.part{display:inline-flex;align-items:center;max-width:100%}
section{display:grid;grid-template-columns:200px minmax(0,1fr);gap:0 32px;border-top:1px solid @rule;padding:28px 0 56px;margin-top:0}
.stage+section{border-top:0;padding-top:44px}
.side h2{font:inherit;font-weight:600;font-size:17px}.side p{color:@quiet;font-size:14px;margin-top:6px;max-width:17em}
.colours{display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr))}.colours.big{grid-template-columns:1.7fr 1fr}
.colour{min-height:168px;padding:16px 18px;display:flex;flex-direction:column}.big .colour{min-height:250px}.colour b{font-weight:600}.colour b:first-letter{text-transform:uppercase}
.use{font-size:13px;line-height:1.4;margin-top:3px}.hex{margin-top:auto;padding-top:14px;font-size:13px;line-height:1.45;font-variant-numeric:tabular-nums}
sup{font-size:9px;line-height:0;margin-left:2px;opacity:.7}
.faces{display:flex;flex-wrap:wrap;gap:12px 72px;margin-bottom:22px}.aa{display:block;font-size:clamp(90px,13vw,190px);line-height:1.12;letter-spacing:-.03em}
.line{display:grid;grid-template-columns:150px minmax(0,1fr);gap:20px;align-items:baseline;border-top:1px solid @rule;padding:15px 0}
.line span{font-size:13px;line-height:1.45;color:@quiet}.line p{max-width:38em;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.parts{display:flex;flex-wrap:wrap;gap:34px 30px;padding:clamp(22px,3.4vw,46px)}.piece small{display:block;font-size:13px;margin-top:10px;opacity:.72}.wide{flex:1 1 280px}.wide .part{display:flex;min-height:96px;align-items:flex-start}.band .part{justify-content:center;align-items:center}.field .part{min-width:230px}
.pictures{columns:2 340px;column-gap:20px}.pictures img{width:100%;display:block;margin-bottom:20px;break-inside:avoid}
.steps div{display:flex;align-items:center;gap:12px;font-size:14px;padding:6px 0}.steps i{height:14px;background:@ink;flex:none}
.shapes{display:flex;flex-wrap:wrap;gap:30px 48px;margin-top:30px;font-size:14px}.shapes i{display:block;width:120px;height:80px;margin-bottom:12px}.shapes svg{display:block;width:128px;height:100px;margin:-10px 0 2px}
.words{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:32px 40px}h3{font-size:15px;font-weight:600;padding-bottom:10px;border-bottom:2px solid @ink}
.words p{padding:10px 0;border-bottom:1px solid @rule;font-size:14px;line-height:1.5}.ask{padding:12px 0;border-bottom:1px solid @rule;font-size:17px;max-width:46em}
b{font-weight:600}footer{color:@quiet;font-size:13px}
@media(max-width:760px){.shown>p{max-width:none}.shown img{position:static;order:-1;width:100%;height:auto;max-height:300px}header,section{grid-template-columns:minmax(0,1fr)}.side{margin-bottom:18px}.about{margin-top:18px}.colours.big{grid-template-columns:1fr}.big .colour{min-height:170px}.line{grid-template-columns:minmax(0,1fr);gap:6px}}
"""


def main() -> None:
    ask = argparse.ArgumentParser(description="Draws a DESIGN.md as one self-contained page.")
    ask.add_argument("design", type=Path)
    ask.add_argument("--out", type=Path)
    ask.add_argument("--font", action="append", default=[], metavar="NAME=FILE")
    ask.add_argument("--picture", action="append", default=[], type=Path)
    given = ask.parse_args()
    fonts = {}
    for f in given.font:
        name, sign, file = f.partition("=")
        if not sign:
            stop(f'--font needs "Name=file", not {f}')
        fonts[name.strip()] = Path(file.strip())
    out = given.out or given.design.with_name("board.html")
    page = Board(Design(given.design), fonts, given.picture).render()
    out.write_text(page, encoding="utf-8", newline="\n")
    print(f"Written: {out} ({len(page) // 1024} KB)")


if __name__ == "__main__":
    main()
