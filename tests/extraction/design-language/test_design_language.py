"""Checks for skills/design-language: measure.py, compare.py and board.py.

The site in fixture/ is invented. clean.html agrees with DESIGN.md and must stay silent; drifted.html has
eight planted deviations. Both carry a hidden trap field and a cookie notice in loud colours, which must
never be reported. The scripts run the way a person runs them (`uv run --script`), in a real browser.
"""

import functools
import http.server
import importlib.util
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

HERE = Path(__file__).parent
FIXTURE = HERE / "fixture"
SCRIPTS = HERE.parents[2] / "skills" / "design-language" / "scripts"
pytestmark = pytest.mark.skipif(shutil.which("uv") is None, reason="the scripts run through uv, which is not installed")


def run(script: str, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["uv", "run", "-q", "--script", str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True, encoding="utf-8", timeout=240)


def ids(report: str) -> set[str]:
    return set(re.findall(r"^\| ((?:colour|typeface|corner|size|weight):[^|]+?) \|", report, re.M))


@pytest.fixture(scope="module")
def measured(tmp_path_factory):
    folders = {}
    for page in ("clean", "drifted"):
        folders[page] = tmp_path_factory.mktemp(page)
        done = run("measure.py", FIXTURE / f"{page}.html", "--out", folders[page])
        assert done.returncode == 0, done.stderr
        folders[page + "-summary"] = done.stdout
    return folders


@pytest.fixture(scope="module")
def compare_module():
    spec = importlib.util.spec_from_file_location("compare", SCRIPTS / "compare.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestCompare:
    def test_a_site_that_agrees_stays_silent(self, measured):
        done = run("compare.py", FIXTURE / "DESIGN.md", measured["clean"])
        assert done.returncode == 0, done.stdout + done.stderr
        assert ids(done.stdout) == set()

    def test_every_planted_value_is_found_and_nothing_else(self, measured):
        done = run("compare.py", FIXTURE / "DESIGN.md", measured["drifted"])
        assert done.returncode == 1, done.stderr
        assert ids(done.stdout) == {"colour:#6B7A89", "colour:#C2185B", "typeface:Borrowed Grotesk", "corner:round", "size:h1:drifted"}

    def test_a_changed_colour_is_paired_with_its_original(self, measured):
        report = run("compare.py", FIXTURE / "DESIGN.md", measured["drifted"]).stdout
        assert re.search(r"colour:#6B7A89 \| #5C6B7A \(outline\).*probably changed", report)
        assert "- #5C6B7A" not in report, "a colour that was changed is not also listed as unseen"

    def test_what_only_the_text_forbids_is_put_beside_the_facts(self, measured):
        clean = run("compare.py", FIXTURE / "DESIGN.md", measured["clean"]).stdout
        drifted = run("compare.py", FIXTURE / "DESIGN.md", measured["drifted"]).stdout
        for report in (clean, drifted):
            assert "Do close every page with the orange band." in report
            assert "Never put an orange frame around a card; orange belongs to the one action." in report, "a sentence over two lines stays whole"
            assert "Nothing moves by itself." in report
        assert "clean: still moving 6 s after loading: no" in clean and "drifted: still moving 6 s after loading: yes" in drifted
        assert re.search(r"clean: full-width bands: .*#D9622B", clean) and not re.search(r"drifted: full-width bands: .*#D9622B", drifted)
        assert "2px #D9622B" in drifted and "#D9622B (" not in clean

    def test_a_typeface_counts_by_the_values_not_by_a_mention(self, measured, tmp_path):
        text = (FIXTURE / "DESIGN.md").read_text(encoding="utf-8")
        wrong = tmp_path / "wrong.md"
        wrong.write_text(text.replace('fontFamily: "Harbour Serif"', 'fontFamily: "Arial"') + "\nThe site shows Harbour Serif.\n", encoding="utf-8")
        assert "typeface:Harbour Serif" in ids(run("compare.py", wrong, measured["clean"]).stdout)
        swapped = tmp_path / "swapped.md"
        swapped.write_text(text.replace('fontFamily: "Harbour Serif"', 'fontFamily: "Verdana, sans-serif"', 1), encoding="utf-8")
        assert ids(run("compare.py", swapped, measured["clean"]).stdout) == {"typeface:h1:clean"}

    def test_other_names_for_the_sizes_are_no_mistake_but_a_foreign_size_is(self, measured, tmp_path):
        brand = tmp_path / "brand.md"
        brand.write_text((FIXTURE / "DESIGN.md").read_text(encoding="utf-8").replace("  h1:\n", "  display-number:\n").replace("  h2:\n", "  title:\n"), encoding="utf-8")
        assert ids(run("compare.py", brand, measured["clean"]).stdout) == set()
        assert "size:h1:drifted" in ids(run("compare.py", brand, measured["drifted"]).stdout)

    def test_says_what_it_could_not_compare(self, measured, tmp_path):
        brand = tmp_path / "brand.md"
        brand.write_text((FIXTURE / "DESIGN.md").read_text(encoding="utf-8").replace("  button:\n    fontFamily", "  h3:\n    fontFamily: \"Verdana\"\n    fontSize: \"20px\"\n  button:\n    fontFamily", 1), encoding="utf-8")
        assert "Not on these pages, so not compared: h3." in run("compare.py", brand, measured["clean"]).stdout

    def test_a_colour_that_only_shows_under_the_pointer_counts_as_seen(self, measured):
        unseen = run("compare.py", FIXTURE / "DESIGN.md", measured["clean"]).stdout.partition("## In the brand file, not seen")[2]
        assert "#B3261E error" in unseen and "#F08A55" not in unseen

    def test_each_finding_has_a_picture_of_its_place(self, measured):
        run("compare.py", FIXTURE / "DESIGN.md", measured["drifted"])
        assert {p.stem for p in (measured["drifted"] / "places").glob("*.png")} == {"colour-6B7A89", "colour-C2185B", "typeface-Borrowed-Grotesk", "corner-round"}

    def test_wanted_differences_leave_the_list_and_old_ones_are_named(self, measured, tmp_path):
        known = tmp_path / "known.yaml"
        row = lambda i: f"- id: '{i}'\n  why: the badge has its own colour\n  by: the owner\n  date: 2026-12-26\n"
        known.write_text(row("colour:#C2185B") + row("corner:12px"), encoding="utf-8")
        done = run("compare.py", FIXTURE / "DESIGN.md", measured["drifted"], "--known", known)
        assert done.returncode == 1 and "colour:#C2185B" not in ids(done.stdout)
        assert "colour:#C2185B: the badge has its own colour (the owner, 2026-12-26)" in done.stdout
        assert re.search(r"take these off the list\s+- corner:12px", done.stdout)

    def test_tokens_as_json_give_the_same_answer(self, measured, tmp_path):
        import yaml

        values = yaml.safe_load((FIXTURE / "DESIGN.md").read_text(encoding="utf-8").split("---")[1])
        values["colors"] = {k: {"hex": v, "source": "a file"} for k, v in values["colors"].items()} | {"paper": {"ink": "#C2185B"}}
        brand = tmp_path / "tokens.json"
        brand.write_text(json.dumps(values), encoding="utf-8")
        assert "colour:#C2185B" not in ids(run("compare.py", brand, measured["drifted"]).stdout)
        assert ids(run("compare.py", brand, measured["drifted"], "--ignore", "paper").stdout) == {"colour:#6B7A89", "colour:#C2185B", "typeface:Borrowed Grotesk", "corner:round", "size:h1:drifted"}

    @pytest.mark.parametrize("problem", ["other brand", "no colours", "no measurements", "no brand file", "known without a reason"])
    def test_could_not_compare_is_never_no_difference(self, problem, measured, tmp_path):
        brand, folder, more = FIXTURE / "DESIGN.md", measured["clean"], []
        if problem == "other brand":
            brand = tmp_path / "other.md"
            brand.write_text("---\ncolors:\n  primary: '#00AA88'\n---\n", encoding="utf-8")
        elif problem == "no colours":
            brand = tmp_path / "empty.md"
            brand.write_text("# A brand without values\n", encoding="utf-8")
        elif problem == "no measurements":
            folder = tmp_path
        elif problem == "no brand file":
            brand = tmp_path / "missing.md"
        else:
            (tmp_path / "known.yaml").write_text("- id: corner:round\n", encoding="utf-8")
            more = ["--known", tmp_path / "known.yaml"]
        done = run("compare.py", brand, folder, *more)
        assert done.returncode == 2 and "Could not compare" in done.stderr and "differences" not in done.stdout

    def test_fluid_sizes_are_worked_out_for_the_window(self, compare_module):
        assert compare_module.lengths("clamp(1rem,.97rem + .15vw,1.0625rem)", 1440) == [17.0]
        assert compare_module.lengths("clamp(2rem, 1.3rem + 2.5vw, 3.5rem)", 1440) == [56.0]
        assert compare_module.lengths("clamp(4rem, 9rem - 2vw, 9rem)", 1440) == [pytest.approx(115.2)]
        assert compare_module.lengths("0.92rem (0.86rem small)", 1440) == [pytest.approx(14.72), pytest.approx(13.76)]


class TestMeasure:
    def test_names_the_typeface_that_was_drawn_not_the_one_the_page_asks_for(self, measured):
        assert "head = Harbour Serif" in measured["clean-summary"], "a made-up name on the page"
        assert "head = Borrowed Grotesk" in measured["drifted-summary"], "the same name, another file"
        assert "Wished Sans = Verdana" in measured["clean-summary"], "the first typeface of the list does not exist"

    def test_a_view_without_an_address_is_read_after_pressing_its_menu_entry(self, tmp_path):
        done = run("measure.py", FIXTURE / "clean.html", "--press", "Season", "--out", tmp_path)
        assert done.returncode == 0, done.stderr
        report = run("compare.py", FIXTURE / "DESIGN.md", tmp_path)
        assert ids(report.stdout) == {"colour:#5E35B1"} and "season at" in report.stdout
        same = run("measure.py", (FIXTURE / "clean.html").as_posix(), FIXTURE / "clean.html", "--out", tmp_path)
        assert "are the same page" in same.stderr and "are the same page" not in done.stderr
        missing = run("measure.py", FIXTURE / "clean.html", "--press", "Nowhere", "--out", tmp_path)
        assert missing.returncode == 2 and "Nowhere" in missing.stderr

    def test_hidden_fields_and_notices_are_not_part_of_the_design(self, measured):
        for page in ("clean", "drifted"):
            colours = json.loads((measured[page] / "measurements.json").read_text(encoding="utf-8"))["pages"][page]["colours"]
            assert not {"#00FF00", "#FF00FF", "#6A1B9A", "#FFF59D"} & set(colours)
            assert "#D9622B" in colours

    def test_a_picture_gives_colours_and_nothing_it_cannot_know(self, measured, tmp_path):
        done = run("measure.py", measured["clean"] / "clean.png", "--out", tmp_path)
        assert done.returncode == 0, done.stderr
        page = json.loads((tmp_path / "measurements.json").read_text(encoding="utf-8"))["pages"]["clean"]
        assert page["colours"]["#FFFFFF"]["uses"]["area"] > 50 and page["colours"]["#D9622B"]["uses"]["area"] > 15
        assert "type" not in page and "roles" not in page
        assert set(page["colours"]) <= {"#FFFFFF", "#D9622B", "#F3EEE6", "#1D2B3A", "#D8D2C6", "#5C6B7A"}, "the soft edges of letters are not colours"
        report = run("compare.py", FIXTURE / "DESIGN.md", tmp_path)
        assert report.returncode == 0 and "#1D2B3A" not in report.stdout, "a colour that covers little is still seen"

    def test_nothing_to_read_is_an_error_not_an_empty_result(self, tmp_path):
        quiet = functools.partial(type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(FIXTURE))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), quiet)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with server:
            here = f"http://127.0.0.1:{server.server_address[1]}"
            assert run("measure.py", f"{here}/clean.html", "--out", tmp_path / "there").returncode == 0
            missing = run("measure.py", f"{here}/missing.html", "--out", tmp_path / "gone")
            server.shutdown()
        assert missing.returncode == 2 and "answered 404" in missing.stderr
        assert run("measure.py", "nowhere.html", "--out", tmp_path / "file").returncode == 2


class TestBoard:
    def test_shows_every_value_and_loads_nothing_from_outside(self, tmp_path):
        out = tmp_path / "board.html"
        done = run("board.py", FIXTURE / "DESIGN.md", "--out", out, "--font", f"Harbour Serif={FIXTURE / 'harbour.ttf'}")
        assert done.returncode == 0, done.stderr
        page = out.read_text(encoding="utf-8")
        for value in ("#D9622B", "#5C6B7A", "56px", "clamp(1.5rem, 1rem + 1.6vw, 2.5rem)", "96px", "200ms", "Which colours stand for success?", "Do close every page"):
            assert value in page, value
        assert not re.search(r"(src|href)=[\"'](?!data:)|url\((?!data:)|<script|@import", page)
        assert "shown only where they are installed: Verdana" in page

    def test_a_file_from_a_stranger_cannot_put_code_into_the_page(self, tmp_path):
        text = (FIXTURE / "DESIGN.md").read_text(encoding="utf-8")
        evil = tmp_path / "evil.md"
        evil.write_text(
            text.replace('name: "Harbour Bakery"', "name: \"<script>alert(1)</script>\"")
            .replace('fontFamily: "Verdana"', "fontFamily: \"x'}</style><script>alert(2)</script>\"")
            .replace('padding: "24px"', 'padding: "1px;background:url(https://example.com/a)"')
            .replace("clamp(1.5rem, 1rem + 1.6vw, 2.5rem)", "clamp(1rem, 1rem, url(https://example.com/b))")
            .replace("Nothing moves by itself.", "<img src=x onerror=alert(3)>"),
            encoding="utf-8",
        )
        assert run("board.py", evil, "--out", tmp_path / "b.html").returncode == 0
        page = (tmp_path / "b.html").read_text(encoding="utf-8")
        assert "<script" not in page and "<img src=x" not in page
        assert not re.search(r"style=\"[^\"]*url\(", page) and "url(" not in page.partition("</style>")[0]

    def test_a_file_without_values_is_refused(self, tmp_path):
        plain = tmp_path / "plain.md"
        plain.write_text("# Only words\n", encoding="utf-8")
        done = run("board.py", plain, "--out", tmp_path / "b.html")
        assert done.returncode == 2 and not (tmp_path / "b.html").exists()
