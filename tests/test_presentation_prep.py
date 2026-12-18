#!/usr/bin/env python3
"""Behavioural tests for the presentation plugin's deck-preparation scripts (plan 48).

Covers build-deck (add_slide.py, clean.py, fill_deck.py) and verify-deck (check_deck.py,
check_pptx.py --original), on the fictional template and the flawed deck under fixtures/. They need
python-pptx, Pillow, lxml and defusedxml, the named file-format requirement in
.github/instructions/domain/scripts.instructions.md; where one is missing the tests that need it are
skipped with a message, and CI installs them. The missing-dependency path is always tested.

Stdlib only, no test framework -- see tests/test_check_env.py for why.

    python3 tests/test_presentation_prep.py
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(REPO, "plugins", "presentation", "skills")
BUILD = os.path.join(SKILLS, "build-deck", "scripts")
VERIFY = os.path.join(SKILLS, "verify-deck", "scripts")
TEMPLATE = os.path.join(REPO, "fixtures", "22-company-template", "template.pptx")
OUTLINE = os.path.join(REPO, "fixtures", "22-company-template", "outline.json")
FLAWED = os.path.join(REPO, "fixtures", "23-flawed-deck")

FAILURES = []


def check(name, condition, detail=""):
    if condition:
        print("ok   %s" % name)
    else:
        print("FAIL %s %s" % (name, detail))
        FAILURES.append(name)


def run(script, *args):
    return subprocess.run([sys.executable, script] + [str(a) for a in args],
                          capture_output=True, text=True)


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def have_requirements():
    try:
        import pptx, PIL, lxml, defusedxml  # noqa: F401
    except ImportError:
        return False
    return True


def missing_dependency_tests():
    # Block python-pptx whether or not it is installed: --check-deps must report it and exit 1.
    for folder, script in ((BUILD, "fill_deck.py"), (VERIFY, "check_deck.py")):
        code = ("import sys, runpy; sys.modules['pptx'] = None; sys.argv = [%r, '--check-deps'];"
                " runpy.run_path(%r, run_name='__main__')" % (script, os.path.join(folder, script)))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        check("%s --check-deps reports python-pptx missing, prints the install command and exits 1" % script,
              out.returncode == 1 and "missing python-pptx" in out.stdout
              and "pip install" in out.stderr and "python-pptx" in out.stderr, out.stdout + out.stderr)
        code = ("import sys; sys.modules['pptx'] = None; sys.argv = [%r, 'x', 'y', '--out', 'z'];"
                " import runpy; runpy.run_path(%r, run_name='__main__')"
                % (script, os.path.join(folder, script)))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        check("%s stops at import with the install command when python-pptx is missing" % script,
              out.returncode != 0 and "pip install python-pptx" in out.stderr
              and "Traceback" not in out.stderr, out.stderr)


def unpack_drop_clean(tmp, deck, samples):
    """The documented step 3 of references/template-workflow.md: drop the first `samples` slides."""
    sys.path.insert(0, BUILD)
    from pathlib import Path
    from office.helpers import rezip, safe_extract
    work = Path(tmp) / "unpacked"
    with zipfile.ZipFile(deck) as z:
        safe_extract(z, work)
    pres = work / "ppt" / "presentation.xml"
    xml = pres.read_text(encoding="utf-8")
    for entry in re.findall(r"<p:sldId\b[^>]*/>", xml)[:samples]:
        xml = xml.replace(entry, "", 1)
    pres.write_text(xml, encoding="utf-8")
    cleaned = run(os.path.join(BUILD, "clean.py"), work)
    out = os.path.join(tmp, "trimmed.pptx")
    rezip(work, Path(out))
    sys.path.remove(BUILD)
    return out, cleaned


def duplicate(tmp, template, parts):
    work = os.path.join(tmp, "work.pptx")
    with open(template, "rb") as src, open(work, "wb") as dst:
        dst.write(src.read())
    for part in parts:
        done = run(os.path.join(BUILD, "add_slide.py"), work, part)
        if done.returncode != 0:
            return None, done
    return work, None


def template_flow_tests(tmp):
    before = sha(TEMPLATE)
    work, failed = duplicate(tmp, TEMPLATE, ["slide2.xml", "slide3.xml"])
    check("add_slide.py duplicates two sample slides of the template",
          work is not None, failed.stderr if failed else "")
    trimmed, cleaned = unpack_drop_clean(tmp, work, samples=3)
    check("clean.py removes the dropped samples", cleaned.returncode == 0
          and "ppt/slides/slide1.xml" in cleaned.stdout, cleaned.stdout + cleaned.stderr)
    outline = {"slides": [
        {"kind": "text", "title": "We shipped faster because pick lists were rebuilt", "slide": 1,
         "body": ["Average delivery time fell to [DATA NEEDED] days",
                  {"text": "Walking distance per order dropped", "level": 1}],
         "notes": "The pick lists are the main reason."},
        {"kind": "two-column", "title": "Two options remain for the last mile", "slide": 2,
         "body": ["Option A: a regional hub"], "right": ["Option B: a second carrier"],
         "notes": "Present both evenly."}]}
    path = os.path.join(tmp, "outline2.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(outline, fh)
    out = os.path.join(tmp, "two-deck.pptx")
    done = run(os.path.join(BUILD, "fill_deck.py"), trimmed, path, "--out", out)
    check("fill_deck.py fills the duplicated slides", done.returncode == 0, done.stdout + done.stderr)

    package = run(os.path.join(VERIFY, "check_pptx.py"), out, "--original", TEMPLATE)
    check("check_pptx.py --original prints package OK", "package OK" in package.stdout, package.stdout)
    check("no theme, master or layout part changed", "changed parts: none" in package.stdout, package.stdout)

    from pptx import Presentation
    prs = Presentation(out)
    check("only the two new slides remain", len(prs.slides) == 2, str(len(prs.slides)))
    texts = [" ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame) for slide in prs.slides]
    check("no template sample text is left", not any("Sample" in t for t in texts), str(texts))
    check("the sample's decoration was kept on the new slides",
          all(any(s.name == "Side bar" for s in slide.shapes) for slide in prs.slides))
    check("the notes were written", prs.slides[0].notes_slide.notes_text_frame.text.startswith("The pick"))
    placeholder = prs.slides[0].placeholders[1]
    check("a sub-point keeps its level", placeholder.text_frame.paragraphs[1].level == 1)
    checked = run(os.path.join(VERIFY, "check_deck.py"), out, "--outline", path)
    check("check_deck.py --outline exits 0 on the built deck", checked.returncode == 0,
          checked.stdout + checked.stderr)
    check("the original template is untouched", sha(TEMPLATE) == before)

    # The whole fixture outline: five slides from three samples, with the cover used twice.
    with open(OUTLINE, encoding="utf-8") as fh:
        full = json.load(fh)
    sources = {"title": "slide1.xml", "closing": "slide1.xml", "text": "slide2.xml",
               "two-column": "slide3.xml"}
    os.makedirs(os.path.join(tmp, "full"), exist_ok=True)
    work2, failed = duplicate(os.path.join(tmp, "full"), TEMPLATE,
                              [sources[e["kind"]] for e in full["slides"]])
    trimmed2, _ = unpack_drop_clean(os.path.join(tmp, "full"), work2, samples=3)
    for number, entry in enumerate(full["slides"], start=1):
        entry["slide"] = number
    full_path = os.path.join(tmp, "full-outline.json")
    with open(full_path, "w", encoding="utf-8") as fh:
        json.dump(full, fh)
    out2 = os.path.join(tmp, "full-deck.pptx")
    done = run(os.path.join(BUILD, "fill_deck.py"), trimmed2, full_path, "--out", out2)
    check("the five-slide fixture outline fills", done.returncode == 0, done.stdout + done.stderr)
    checked = run(os.path.join(VERIFY, "check_deck.py"), out2, "--outline", full_path)
    check("the five-slide deck passes check_deck.py --outline", checked.returncode == 0, checked.stdout)
    # Its one [DATA NEEDED] is carried through as written.
    listing = run(os.path.join(SKILLS, "verify-deck", "scripts", "slide_text.py"), out2)
    check("[DATA NEEDED] is kept as written", listing.stdout.count("[DATA NEEDED]") == 1, listing.stdout)
    package = run(os.path.join(VERIFY, "check_pptx.py"), out2, "--original", TEMPLATE)
    check("the five-slide deck passes check_pptx.py with the template",
          "package OK" in package.stdout and "changed parts: none" in package.stdout, package.stdout)


def changed_theme_test(tmp):
    # --original must name a changed theme part, so the rule "the template's look wins" is checkable.
    broken = os.path.join(tmp, "retheme.pptx")
    with zipfile.ZipFile(TEMPLATE) as src, zipfile.ZipFile(broken, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "ppt/theme/theme1.xml":
                data = data.replace(b"7A1F5C", b"112233")
            dst.writestr(item, data)
    out = run(os.path.join(VERIFY, "check_pptx.py"), broken, "--original", TEMPLATE)
    check("check_pptx.py --original names a changed theme part",
          "changed parts: ppt/theme/theme1.xml" in out.stdout, out.stdout)


def no_template_test(tmp):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    fresh = os.path.join(tmp, "fresh.pptx")
    prs.save(fresh)
    outline = {"slides": [
        {"kind": "title", "layout": "Title Slide", "title": "Kế hoạch giao hàng quý ba",
         "body": ["Báo cáo cho ban quản lý"], "notes": "Chào mừng quý vị."},
        {"kind": "text", "layout": "Title and Content", "title": "Thời gian giao hàng giảm nhờ danh sách lấy hàng mới",
         "body": ["Trung bình giảm còn [DATA NEEDED] ngày", {"text": "Quãng đường đi bộ giảm", "level": 1}],
         "notes": "Nhấn mạnh danh sách mới."}]}
    path = os.path.join(tmp, "vi.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(outline, fh, ensure_ascii=False)
    out = os.path.join(tmp, "vi-deck.pptx")
    done = run(os.path.join(BUILD, "fill_deck.py"), fresh, path, "--out", out)
    check("fill_deck.py with layout entries fills a fresh deck", done.returncode == 0, done.stdout + done.stderr)
    package = run(os.path.join(VERIFY, "check_pptx.py"), out)
    check("the fresh deck passes check_pptx.py", package.returncode == 0 and "package OK" in package.stdout,
          package.stdout)
    prs = Presentation(out)
    check("the fresh deck keeps the 16:9 size", prs.slide_width == Inches(13.333))
    check("Vietnamese diacritics survive the fill",
          prs.slides[1].shapes.title.text_frame.text == outline["slides"][1]["title"])
    checked = run(os.path.join(VERIFY, "check_deck.py"), out, "--outline", path)
    check("Vietnamese text checks without error", checked.returncode in (0, 1)
          and "Traceback" not in checked.stderr, checked.stdout + checked.stderr)
    listing = run(os.path.join(BUILD, "slide_text.py"), out)
    check("Vietnamese text reads back through slide_text.py", "Kế hoạch giao hàng quý ba" in listing.stdout)


def failure_tests(tmp):
    before = sha(TEMPLATE)
    out = os.path.join(tmp, "never.pptx")
    for key, value, word in (("slide", 9, "slide 1, slide 2, slide 3"),
                             ("layout", "No Such Layout", "Title Slide")):
        path = os.path.join(tmp, "bad-%s.json" % key)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"slides": [{"title": "x", key: value}]}, fh)
        done = run(os.path.join(BUILD, "fill_deck.py"), TEMPLATE, path, "--out", out)
        check("an unknown %s makes fill_deck.py exit 2 and list what exists" % key,
              done.returncode == 2 and word in done.stderr and not os.path.exists(out),
              done.stdout + done.stderr)
    check("the input deck is untouched after a refused fill", sha(TEMPLATE) == before)
    done = run(os.path.join(BUILD, "fill_deck.py"), TEMPLATE, path, "--out", TEMPLATE)
    check("fill_deck.py refuses to write over its input", done.returncode == 2 and sha(TEMPLATE) == before)
    done = run(os.path.join(VERIFY, "check_deck.py"), os.path.join(tmp, "missing.pptx"))
    check("check_deck.py exits 2 on a file it cannot read", done.returncode == 2
          and "not a readable .pptx" in done.stderr and "Traceback" not in done.stderr, done.stderr)


def flawed_deck_test():
    deck = os.path.join(FLAWED, "deck.pptx")
    before = sha(deck)
    done = run(os.path.join(VERIFY, "check_deck.py"), deck, "--outline", os.path.join(FLAWED, "outline.json"))
    lines = done.stdout.splitlines()
    check("check_deck.py exits 1 on the flawed deck", done.returncode == 1, done.stdout + done.stderr)
    for code, slide in (("OVERFLOW", 3), ("LEFTOVER", 2), ("MISSING_SLIDE", 4), ("NO_NOTES", 5)):
        check("the flawed deck reports %s on slide %d" % (code, slide),
              any(l.startswith("WARN %s slide %d:" % (code, slide)) for l in lines), done.stdout)
    check("the flawed deck reports only the four planted faults",
          sum(1 for l in lines if l.startswith("WARN ")) == 4, done.stdout)
    check("check_deck.py leaves the deck byte-identical", sha(deck) == before)


def order_test(tmp):
    from pptx import Presentation
    deck = os.path.join(FLAWED, "deck.pptx")
    with open(os.path.join(FLAWED, "outline.json"), encoding="utf-8") as fh:
        outline = json.load(fh)
    outline["slides"][1]["title"] = "A different title"
    path = os.path.join(tmp, "changed-outline.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(outline, fh)
    done = run(os.path.join(VERIFY, "check_deck.py"), deck, "--outline", path)
    check("a changed title is reported as TITLE_MISMATCH on its deck slide",
          "WARN TITLE_MISMATCH slide 2:" in done.stdout, done.stdout)
    # A slide in the deck that the outline does not have.
    del outline["slides"][2:4]
    outline["slides"][1]["title"] = "Deliveries take longer than customers expect"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(outline, fh)
    done = run(os.path.join(VERIFY, "check_deck.py"), deck, "--outline", path)
    check("a deck slide missing from the outline is reported as TITLE_MISMATCH",
          "TITLE_MISMATCH slide 3:" in done.stdout and "not in the outline" in done.stdout, done.stdout)


def fixtures_match_builders_test(tmp):
    """The committed fixture decks are what the builder scripts in tests/data write."""
    sys.path.insert(0, os.path.join(REPO, "tests", "data"))
    import make_company_template, make_flawed_deck
    make_company_template.build(os.path.join(tmp, "template.pptx"))
    make_flawed_deck.build(os.path.join(tmp, "flawed"))
    script = os.path.join(BUILD, "slide_text.py")
    check("fixtures/22 template.pptx is what make_company_template.py writes",
          run(script, os.path.join(tmp, "template.pptx")).stdout == run(script, TEMPLATE).stdout)
    check("fixtures/23 deck.pptx is what make_flawed_deck.py writes",
          run(script, os.path.join(tmp, "flawed", "deck.pptx")).stdout
          == run(script, os.path.join(FLAWED, "deck.pptx")).stdout)
    with open(os.path.join(tmp, "flawed", "outline.json"), encoding="utf-8") as a, \
            open(os.path.join(FLAWED, "outline.json"), encoding="utf-8") as b:
        check("fixtures/23 outline.json is what make_flawed_deck.py writes", a.read() == b.read())


def fill(tmp, name, entries, source=TEMPLATE):
    path = os.path.join(tmp, name + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"slides": entries}, fh)
    out = os.path.join(tmp, name + ".pptx")
    done = run(os.path.join(BUILD, "fill_deck.py"), source, path, "--out", out)
    return out, done


def fill_gap_tests(tmp):
    from pptx import Presentation
    from pptx.util import Pt  # noqa: F401
    # Gap 3: level 0 is reset on a:pPr, also when the sample's last paragraph is a deep one.
    deep = os.path.join(tmp, "deep.pptx")
    prs = Presentation(TEMPLATE)
    body = [s for s in prs.slides[1].placeholders if s.placeholder_format.idx == 1][0]
    body.text_frame.paragraphs[-1].level = 2
    prs.save(deep)
    out, done = fill(tmp, "levels", [{"slide": 2, "title": "Levels", "body": ["one", "two", "three"],
                                      "notes": "Notes."}], deep)
    levels = [p.level for s in Presentation(out).slides[0].placeholders if s.placeholder_format.idx == 1
              for p in s.text_frame.paragraphs]
    check("every outline item at level 0 ends at level 0, whatever the sample paragraph's level",
          done.returncode == 0 and levels == [0, 0, 0], "%s %s" % (levels, done.stderr))
    # Gap 4: an empty body with a non-empty right clears slot 0 as well as the unused slots.
    out, done = fill(tmp, "right-only", [{"slide": 3, "title": "Right only", "right": ["Only the right"],
                                          "notes": "Notes."}])
    slide = Presentation(out).slides[0]
    texts = [s.text_frame.text for s in slide.placeholders
             if s.placeholder_format.idx in (1, 2) and s.has_text_frame]
    check("an entry with an empty body and a right column leaves no sample text in the first slot",
          done.returncode == 0 and "Sample" not in " ".join(texts), "%s %s" % (texts, done.stderr))


def missing_notes_tests(tmp):
    from pptx import Presentation
    # An entry with no notes, empty notes or blank-only notes is reported by slide, and the deck is
    # still written; the entry with notes is not reported. Before, fill_deck exited 0 in silence.
    entries = [{"slide": 1, "title": "Has notes", "notes": "Say this."},
               {"slide": 2, "title": "No notes key", "body": ["one"]},
               {"slide": 3, "title": "Blank notes", "body": ["two"], "right": ["three"], "notes": "  \n "},
               {"layout": "Title Only", "title": "Empty notes", "notes": ""}]
    out, done = fill(tmp, "no-notes", entries)
    warned = sorted(int(m) for m in re.findall(r"^WARN slide (\d+): the outline gives no speaker notes",
                                               done.stdout, re.M))
    check("fill_deck.py exits 1 and still writes the deck when an entry has no speaker notes",
          done.returncode == 1 and os.path.exists(out), done.stdout + done.stderr)
    check("each slide without speaker notes gets one WARN line, and only those slides",
          warned == [2, 3, 4], done.stdout)
    check("the summary line counts the missing-notes warnings", "3 warning(s)" in done.stdout, done.stdout)
    if os.path.exists(out):
        notes = [s.notes_slide.notes_text_frame.text.strip() if s.has_notes_slide else ""
                 for s in Presentation(out).slides]
        check("notes are written where given and nothing is written where missing",
              notes == ["Say this.", "", "", ""], str(notes))
        # The warnings name the same slides that verify-deck later reports as NO_NOTES.
        checked = run(os.path.join(VERIFY, "check_deck.py"), out)
        flagged = sorted(int(m) for m in re.findall(r"^WARN NO_NOTES slide (\d+):", checked.stdout, re.M))
        check("fill_deck.py warns on the slides check_deck.py reports as NO_NOTES", flagged == warned,
              "%s %s" % (flagged, checked.stdout))


def deck_gap_tests(tmp):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation(TEMPLATE)
    layout = [l for l in prs.slide_layouts if l.name == "Title Only"][0]
    slide = prs.slides.add_slide(layout)
    slide.shapes.title.text = "A gap deck"
    slide.notes_slide.notes_text_frame.text = "Notes."
    # Gap 1: one 10 pt run beside a larger run is still a 10 pt paragraph.
    box = slide.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(8), Inches(1))
    box.name = "Mixed sizes"
    para = box.text_frame.paragraphs[0]
    for text, size in (("small print ", 10), ("large heading", 24)):
        piece = para.add_run()
        piece.text = text
        piece.font.size = Pt(size)
    # Gap 2: text inside a group, and inside a table cell.
    group = slide.shapes.add_group_shape()
    inner = group.shapes.add_textbox(Inches(0.5), Inches(3), Inches(4), Inches(1))
    inner.name = "Grouped"
    inner.text_frame.text = "Lorem ipsum dolor"
    inner.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
    table = slide.shapes.add_table(1, 2, Inches(5), Inches(3), Inches(4), Inches(1)).table
    table.cell(0, 0).text = "xxx"
    table.cell(0, 1).text = "tiny cell text"
    table.cell(0, 1).text_frame.paragraphs[0].runs[0].font.size = Pt(9)
    deck = os.path.join(tmp, "gaps.pptx")
    prs.save(deck)
    done = run(os.path.join(VERIFY, "check_deck.py"), deck)
    out = done.stdout
    check("a paragraph with one run below 14 pt is TOO_SMALL even beside a larger run",
          re.search(r"TOO_SMALL slide 4: 'Mixed sizes'.*10 pt", out) is not None, out)
    check("template text inside a group is LEFTOVER",
          re.search(r"LEFTOVER slide 4: 'Grouped'", out) is not None, out)
    check("template text inside a table cell is LEFTOVER",
          re.search(r"LEFTOVER slide 4: '[^']*r1c1'", out) is not None, out)
    check("small text inside a table cell is TOO_SMALL",
          re.search(r"TOO_SMALL slide 4: '[^']*r1c2'.*9 pt", out) is not None, out)
    # The word count includes the group and the table.
    many = Presentation(deck)
    s4 = many.slides[3]
    for shape in s4.shapes:
        if shape.has_table:
            shape.table.cell(0, 1).text = " ".join(["word"] * 45)
    many.save(deck)
    out = run(os.path.join(VERIFY, "check_deck.py"), deck).stdout
    check("words in a table cell count towards TOO_MANY_WORDS",
          "TOO_MANY_WORDS slide 4" in out, out)


def package_gap_tests(tmp):
    script = os.path.join(VERIFY, "check_pptx.py")
    # Gap 5: a malformed [Content_Types].xml is a package error, not a traceback.
    bad = os.path.join(tmp, "bad-types.pptx")
    with zipfile.ZipFile(TEMPLATE) as src, zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = b"<Types><broken" if item.filename == "[Content_Types].xml" else src.read(item.filename)
            dst.writestr(item, data)
    done = run(script, bad)
    check("a malformed [Content_Types].xml is reported as a package error without a traceback",
          done.returncode != 0 and "Traceback" not in done.stderr and "Content_Types" in done.stdout,
          done.stdout + done.stderr)
    # Gap 6: a package-absolute relationship target still resolves, so --original sees the change.
    absolute = os.path.join(tmp, "absolute.pptx")
    with zipfile.ZipFile(TEMPLATE) as src, zipfile.ZipFile(absolute, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "ppt/_rels/presentation.xml.rels":
                data = re.sub(rb'Target="slides/', b'Target="/ppt/slides/', data)
            if item.filename == "ppt/slides/slide2.xml":
                data = data.replace(b"</p:sld>", b"<!-- changed --></p:sld>")
            dst.writestr(item, data)
    done = run(script, absolute, "--original", TEMPLATE)
    check("a package-absolute slide target resolves and --original reports the changed slide",
          "package OK" in done.stdout and "changed slides: 2" in done.stdout, done.stdout + done.stderr)


def main():
    missing_dependency_tests()
    if not have_requirements():
        print("skip: python-pptx, Pillow, lxml or defusedxml not installed; CI installs them")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            for step in (template_flow_tests, changed_theme_test, no_template_test, failure_tests,
                         order_test, fixtures_match_builders_test, fill_gap_tests, missing_notes_tests,
                         deck_gap_tests, package_gap_tests):
                sub = os.path.join(tmp, step.__name__)
                os.makedirs(sub)
                step(sub)
            flawed_deck_test()
    if FAILURES:
        print("\n%d failure(s): %s" % (len(FAILURES), ", ".join(FAILURES)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
