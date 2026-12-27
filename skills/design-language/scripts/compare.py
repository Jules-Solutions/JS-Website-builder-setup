# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6", "pillow>=11"]
# ///
"""Compares measured pages with a brand file and lists what no longer matches.

    uv run --script compare.py <brand file> <folder of measure.py> [--rules <text>] [--known <file>]

Brand file: DESIGN.md, or tokens as .json or .yaml.
Writes report.md and small pictures into the folder, and prints the report.
Exit codes: 0 nothing differs, 1 something differs, 2 could not compare.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

HEX = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z])")
SAME = 1.2  # below this distance two colours are the same colour, rounded differently
NEAR = 5.0  # up to this distance a colour can be the changed version of another one
ROLES = ("h1", "h2", "h3", "body", "button")
ORDERS = re.compile(r"\b(never|no|not|nothing|none|don'?t|only|always|every|must|avoid|without|nichts|nie|niemals|kein\w*|nur|immer|jede\w*|ohne|muss)\b", re.I)


def stop(text: str):
    print(f"Could not compare: {text}", file=sys.stderr)
    raise SystemExit(2)


def full_hex(v: str) -> str:
    v = v.lstrip("#")
    return "#" + ("".join(c * 2 for c in v) if len(v) == 3 else v[:6]).upper()


def lab(v: str) -> tuple[float, float, float]:
    """OKLab times 100: one step is about the smallest difference an eye sees."""
    r, g, b = (x / 12.92 if (x := int(v[i : i + 2], 16) / 255) <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for i in (1, 3, 5))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        100 * (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s),
        100 * (1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s),
        100 * (0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s),
    )


def apart(a: str, b: str) -> float:
    return sum((x - y) ** 2 for x, y in zip(lab(a), lab(b))) ** 0.5


def kin(a: str, b: str) -> float:
    """Like apart(), but lightness counts half: a colour that was changed usually got lighter or darker and kept its hue."""
    (la, *hue_a), (lb, *hue_b) = lab(a), lab(b)
    return (((la - lb) / 2) ** 2 + sum((x - y) ** 2 for x, y in zip(hue_a, hue_b))) ** 0.5


def lengths(text: str, width: int) -> list[float]:
    """Every length in a text, in pixels at this window width: '16px', '1rem', 'clamp(1rem, 0.5rem + 2vw, 3rem)'."""
    text, found = str(text), []
    unit = {"px": 1, "rem": 16, "vw": width / 100}
    side = lambda t: sum((-1 if sign == "-" else 1) * float(n) * unit[u] for sign, n, u in re.findall(r"([+-]?)\s*(\d*\.?\d+)\s*(px|rem|vw)", t))
    for inner in re.findall(r"clamp\(([^)]*)\)", text):
        parts = inner.split(",")
        if len(parts) == 3:
            low, mid, high = map(side, parts)
            found.append(max(low, min(mid, high)))
    rest = re.sub(r"clamp\([^)]*\)", " ", text)
    return found + [float(n) * unit[u] for n, u in re.findall(r"(?<![\w.])(\d*\.?\d+)(px|rem)\b", rest)]


def number(v) -> float | None:
    m = re.search(r"-?\d*\.?\d+", str(v)) if v is not None else None
    return float(m[0]) if m else None


def first_face(v) -> str:
    return str(v).split(",")[0].strip(" \"'").lower()


class Brand:
    def __init__(self, path: Path, ignore: list[str]):
        if not path.is_file():
            stop(f"no brand file at {path}")
        self.text = path.read_text(encoding="utf-8")
        self.colours: dict[str, str] = {}
        self.corners: set[str] = set()
        self.faces: set[str] = set()
        self.roles: dict[str, list[dict]] = {}
        self.note = ""
        tokens = None
        try:
            if path.suffix == ".json":
                tokens = json.loads(self.text)
            elif path.suffix in (".yaml", ".yml"):
                tokens = yaml.safe_load(self.text)
            elif m := re.match(r"---\r?\n(.*?)\r?\n---\r?\n", self.text, re.S):
                tokens = yaml.safe_load(m[1])
        except (ValueError, yaml.YAMLError) as e:
            stop(f"{path.name} cannot be read: {str(e).splitlines()[0]}")
        if isinstance(tokens, dict):
            self.walk(tokens, [], [i.lower() for i in ignore])
        if not self.colours:
            for v in HEX.findall(self.text):
                self.colours.setdefault(full_hex(v), "named in the text")
            self.note = "The brand file has no table of values, so every colour named in its text counts as allowed. Corners and sizes were not compared."
        if not self.colours:
            stop(f"{path.name} names no colours")

    def walk(self, node, path: list[str], ignore: list[str]) -> None:
        where = ".".join(path).lower()
        if any(i in where.split(".") for i in ignore):
            return
        if isinstance(node, dict):
            size = node.get("fontSize", node.get("size"))
            if size is not None and path:
                self.roles.setdefault(path[-1].lower(), []).append(node | {"fontSize": size})
            for k, v in node.items():
                self.walk(v, path + [str(k)], ignore)
        elif isinstance(node, (str, int, float)):
            key = path[-1].lower() if path else ""
            holder = path[-2] if key in ("hex", "value", "$value") and len(path) > 1 else path[-1] if path else "?"
            if key in ("fontfamily", "family") and isinstance(node, str):
                self.faces.add(first_face(node))
            if isinstance(node, str) and HEX.fullmatch(node.strip()):
                self.colours.setdefault(full_hex(node.strip()), holder)
            elif re.search(r"\b(radius|radii|rounded|corner)", where) and key not in ("source", "note", "description"):
                self.corners |= {corner(f"{x:g}px") for x in lengths(str(node), 1440)} | ({"0px"} if str(node).strip() in ("0", "0.0") else set())

    def role(self, kind: str) -> list[dict]:
        named = [d for name, rows in self.roles.items() if name == kind or name.startswith(kind + "-") for d in rows]
        if named or not kind.startswith("h") or any(re.match(r"h[1-6]\b", name) for name in self.roles):
            return named
        # A file may call all its sizes title, display or headline. Then any large size of it is right for a heading.
        return [d for rows in self.roles.values() for d in rows if max(lengths(d["fontSize"], 1440), default=0) >= 24]


def corner(v: str) -> str:
    first = v.split()[0].split("/")[0]
    if first.endswith("%"):
        return first
    px = float(first.removesuffix("px"))
    return "round" if px >= 100 else f"{px:g}px"


def usage(pages: dict) -> dict[str, dict]:
    """All colours of all pages, with where they stand. Shadows are left out: nearly all are black."""
    all_: dict[str, dict] = {}
    for page, d in pages.items():
        for v, c in d["colours"].items():
            uses = {u: n for u, n in c["uses"].items() if u != "shadow"}
            if d["kind"] == "picture" and uses.get("area", 0) < 2:
                continue
            if not uses:
                continue
            row = all_.setdefault(v, {"count": 0, "uses": set(), "places": []})
            row["count"] += c["count"]
            row["uses"] |= set(uses)
            row["places"] += [s | {"page": page} for s in c["seen"] if s["use"] != "shadow"] or [{"page": page, "what": f"{uses['area']} % of the picture"}]
    return all_


def differences(brand: Brand, pages: dict) -> tuple[list[dict], list[str]]:
    found: list[dict] = []
    add = lambda id_, says, shows, places, count: found.append({"id": id_, "brand": says, "site": shows, "places": places, "count": count})

    colours = usage(pages)
    meets = {v: min(brand.colours, key=lambda b: apart(v, b)) for v in colours}
    known = {v for v, b in meets.items() if apart(v, b) < SAME}
    if not known:
        stop("not one colour of the brand file is on these pages. Is it the right site and the right brand file?")
    pointed = {full_hex("#%02x%02x%02x" % tuple(int(float(x)) for x in rgb)) for d in pages.values() for s in d.get("states", []) for pair in s["pointer"].values() for t in pair for rgb in re.findall(r"rgba?\(([\d.]+), ([\d.]+), ([\d.]+)", t)}
    seen = {v for d in pages.values() for v in d["colours"]} | pointed
    missing = {b: name for b, name in brand.colours.items() if not any(apart(b, v) < SAME for v in seen)}
    foreign = [v for v in colours if v not in known]
    changed: dict[str, str] = {}
    for v, b in sorted(((v, b) for v in foreign for b in missing if colours[v]["count"] > 1 and kin(v, b) < NEAR), key=lambda p: kin(*p)):
        if v not in changed and b not in changed.values():
            changed[v] = b
    for v in sorted(foreign, key=lambda v: (v not in changed, -colours[v]["count"])):
        row = colours[v]
        if v in changed:
            says, shows = f"{changed[v]} ({missing.pop(changed[v])}), which is nowhere on these pages", f"{v} instead, probably changed"
        else:
            says, shows = "no such colour", f"{v} as {', '.join(sorted(row['uses']))}"
        add(f"colour:{v}", says, shows, row["places"], row["count"])

    faces: dict[str, dict] = {}
    for page, d in pages.items():
        for key, t in d.get("type", {}).items():
            shown = key.split(" | ")[0]
            real = d["fonts"].get(shown, shown)
            row = faces.setdefault(real, {"count": 0, "places": []})
            row["count"] += t["count"]
            row["places"] += [s | {"page": page} for s in t["seen"]]
    # The values of the file decide. Only a file without typefaces in its values is searched as text.
    foreign_faces = {f for f in faces if (f.lower() not in brand.faces if brand.faces else f.lower() not in brand.text.lower())}
    for face in foreign_faces:
        add(f"typeface:{face}", "only " + ", ".join(sorted(brand.faces)) if brand.faces else "no such typeface", face, faces[face]["places"], faces[face]["count"])

    if brand.corners:
        round_: dict[str, dict] = {}
        for page, d in pages.items():
            for v, c in d.get("corners", {}).items():
                k = corner(v)
                places = [s | {"page": page} for s in c["seen"] if k != "50%" or s["w"] > 64]
                if places:
                    row = round_.setdefault(k, {"count": 0, "places": []})
                    row["count"] += c["count"]
                    row["places"] += places
        for k, row in round_.items():
            if k not in brand.corners and not (k == "50%" and "round" in brand.corners):
                add(f"corner:{k}", "corners of " + ", ".join(sorted(brand.corners)), "fully round" if k == "round" else k, row["places"], row["count"])

    unsaid, absent = [], []
    for kind in ROLES:
        says = brand.role(kind)
        if not says:
            unsaid.append(kind)
            continue
        if not any(kind in d.get("roles", {}) for d in pages.values()):
            absent.append(kind)
        for page, d in pages.items():
            shows = d.get("roles", {}).get(kind)
            if not shows:
                continue
            drawn = d["fonts"].get(shows["fontFamily"], shows["fontFamily"])
            wanted = [str(s["fontFamily"]) for s in says if s.get("fontFamily")]
            if wanted and drawn not in foreign_faces and drawn.lower() not in map(first_face, wanted):
                add(f"typeface:{kind}:{page}", f"{kind} in " + " or ".join(dict.fromkeys(wanted)), drawn, [{"what": shows["what"], "page": page}], 1)
            sizes = [x for s in says for x in lengths(s["fontSize"], d["width"])]
            place = [{"what": shows["what"], "page": page}]
            real = [shows["fontSize"]]
            if kind == "body":  # a page may lead with larger text; the brand's size only has to carry a good part of the letters
                letters: dict[float, int] = {}
                for key, t in d["type"].items():
                    px = float(key.split(" | ")[1].removesuffix("px"))
                    letters[px] = letters.get(px, 0) + t["chars"]
                real += [px for px, n in letters.items() if n >= 0.1 * sum(letters.values())]
            if sizes and not any(abs(x - r) <= max(0.6, 0.03 * x) for x in sizes for r in real):
                add(f"size:{kind}:{page}", f"{kind} at " + " or ".join(f"{x:.4g} px" for x in dict.fromkeys(sizes)), f"{shows['fontSize']:g} px", place, 1)
            weights = [w for s in says if (w := number(s.get("fontWeight", s.get("weight")))) is not None]
            if weights and shows["fontWeight"] not in weights:
                add(f"weight:{kind}:{page}", f"{kind} at weight " + " or ".join(f"{w:g}" for w in dict.fromkeys(weights)), str(shows["fontWeight"]), place, 1)
    if unsaid and brand.roles:
        brand.note += f" The brand file gives no size for: {', '.join(unsaid)}."
    if absent:
        brand.note += f" Not on these pages, so not compared: {', '.join(absent)}."
    return found, [f"{v} {name}" for v, name in missing.items()]


def orders(text: str) -> list[str]:
    """Sentences of the brand that forbid or demand something. A script cannot judge them; the list makes sure none is skipped."""
    text = re.sub(r"\A---\r?\n.*?\r?\n---\r?\n", "", text, flags=re.S)
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"^## +(Questions|Open)\b.*?(?=^## |\Z)", "", text, flags=re.S | re.M)  # asked, not ordered
    text = re.sub(r"^\s*\|.*$", "", text, flags=re.M)  # tables hold values, and those are compared above
    text = re.sub(r"\n(?!\s*(?:\n|[-+*>]\s|\d+\.\s|#))[ \t]*", " ", text)  # a sentence may run over several lines
    rows = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:[-+*>]|\d+\.|#+)\s+|[*_`]", "", line.strip())
        for part in re.split(r"(?<=[.;!?])\s+(?=[A-ZÄÖÜ\"«])", line):
            if len(part) > 12 and ORDERS.search(part) and part not in rows:
                rows.append(part.strip())
    return rows


def facts(pages: dict) -> list[str]:
    """What helps to judge those sentences."""
    rows = []
    for page, d in pages.items():
        if d["kind"] != "page":
            continue
        own = d["motion"]["moves_by_itself"]
        fills: dict[str, list[int]] = {}
        for b in d["buttons"]:
            if b["fill"]:
                fills.setdefault(b["fill"], []).append(b["y"])
        rows += [
            f"{page}: still moving 6 s after loading: {'yes, in the area ' + str(own['box']) if own['box'] else 'no'}",
            f"{page}: full-width bands: " + (", ".join(f"{b['colour']} at {b['y']}" for b in d["bands"]) or "none"),
            f"{page}: framed boxes: " + (", ".join(f"{k} ({v['count']}x, first at {v['seen'][0]['y']}: {v['seen'][0]['what']})" for k, v in d["frames"].items()) or "none"),
            f"{page}: filled buttons: " + ("; ".join(f"{k} at {', '.join(map(str, sorted(set(ys))[:8]))}" for k, ys in fills.items()) or "none"),
        ]
    return rows


def crops(found: list[dict], pages: dict, folder: Path) -> None:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    target = folder / "places"
    target.mkdir(exist_ok=True)
    for old in target.glob("*.png"):
        old.unlink()
    opened: dict[str, Image.Image] = {}
    for f in found:
        place = next((p for p in f["places"] if "y" in p and p["w"] > 1 and p["h"] > 1), None)
        if not place:
            continue
        file = folder / pages[place["page"]]["picture"]
        if not file.is_file():
            continue
        im = opened.setdefault(place["page"], Image.open(file))
        x, y = max(0, place["x"] - 60), max(0, place["y"] - 60)
        box = (x, y, min(im.width, max(x + 420, place["x"] + min(place["w"], 900) + 60)), min(im.height, max(y + 220, place["y"] + min(place["h"], 520) + 60)))
        if box[2] > box[0] and box[3] > box[1]:
            f["picture"] = f"places/{re.sub(r'[^a-zA-Z0-9]+', '-', f['id']).strip('-')}.png"
            im.crop(box).save(folder / f["picture"])


def allowed(path: Path | None) -> dict[str, dict]:
    if not path:
        return {}
    try:
        rows = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError) as e:
        stop(f"list of wanted differences: {str(e).splitlines()[0]}")
    for r in rows:
        if not isinstance(r, dict) or not all(r.get(k) for k in ("id", "why", "by", "date")):
            stop(f"each wanted difference needs id, why, by and date: {r}")
    return {r["id"]: r for r in rows}


def report(brand: Brand, name: str, pages: dict, found, wanted, stale, unseen, rules) -> str:
    where = lambda f: "; ".join(dict.fromkeys(f"{p['page']}" + (f" at {p['y']} px" if "y" in p else "") + f", {p['what'] if 'what' in p else ''}" for p in f["places"][:3])) + (f" (in all {f['count']} places)" if f["count"] > 3 else "")
    cell = lambda t: str(t).replace("|", "\\|").replace("\n", " ")
    lines = [f"# {len(found)} differences between the pages and {name}" if len(found) != 1 else f"# 1 difference between the pages and {name}", ""]
    lines += [f"- {p}: {d['url']}" for p, d in pages.items()]
    if brand.note:
        lines += ["", brand.note.strip()]
    if found:
        lines += ["", "| Id | The brand file says | The page shows | Where | Picture |", "|---|---|---|---|---|"]
        lines += [f"| {cell(f['id'])} | {cell(f['brand'])} | {cell(f['site'])} | {cell(where(f))} | " + (f"![]({f['picture']})" if "picture" in f else "") + " |" for f in found]
    if wanted:
        lines += ["", "## Different on purpose", ""] + [f"- {f['id']}: {w['why']} ({w['by']}, {w['date']})" for f, w in wanted]
    if stale:
        lines += ["", "## No longer different: take these off the list", ""] + [f"- {i}" for i in stale]
    if unseen:
        lines += ["", "## In the brand file, not seen on these pages", "", "Not a mistake in itself: error and success colours only show when something happens, and other pages may use them.", ""] + [f"- {u}" for u in unseen]
    if rules:
        lines += ["", f"## {len(rules)} sentences to judge by eye", "", "A script cannot check these. Look at the pictures of the pages and answer each one with yes, no or cannot tell.", ""]
        lines += [f"{i}. {r}" for i, r in enumerate(rules, 1)]
        lines += ["", "Measured, to help with that:", ""] + [f"- {f}" for f in facts(pages)]
    return "\n".join(lines) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description="Compares measured pages with a brand file.")
    ask.add_argument("brand", type=Path, help="DESIGN.md, or tokens as .json or .yaml")
    ask.add_argument("folder", type=Path, help="the folder measure.py wrote")
    ask.add_argument("--rules", type=Path, help="text with the brand's rules, when they are not in the brand file")
    ask.add_argument("--known", type=Path, help="list of wanted differences (.yaml): id, why, by, date")
    ask.add_argument("--ignore", action="append", default=[], help="part of the brand file that is not about these pages, such as paper")
    given = ask.parse_args()

    try:
        pages = json.loads((given.folder / "measurements.json").read_text(encoding="utf-8"))["pages"]
    except (OSError, ValueError, KeyError) as e:
        stop(f"no measurements in {given.folder} ({type(e).__name__}). Run measure.py first.")
    if given.rules and not given.rules.is_file():
        stop(f"no rules at {given.rules}")
    brand = Brand(given.brand, given.ignore)
    known = allowed(given.known)
    every, unseen = differences(brand, pages)
    found = [f for f in every if f["id"] not in known]
    wanted = [(f, known[f["id"]]) for f in every if f["id"] in known]
    stale = [i for i in known if i not in {f["id"] for f in every}]
    rules = orders((given.rules or given.brand).read_text(encoding="utf-8")) if given.rules or given.brand.suffix == ".md" else []
    crops(found, pages, given.folder)
    text = report(brand, given.brand.name, pages, found, wanted, stale, unseen, rules)
    (given.folder / "report.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    raise SystemExit(1 if found else 0)


if __name__ == "__main__":
    main()
