#!/usr/bin/env python3
"""The ask format and its script (plugins/living-process/skills/ask-owner).

Each test writes an ask into a temporary folder and runs the script as a session would. Text in other scripts
is written with escapes, because the repository holds English only.

    python3 tests/test_living_process_ask.py
"""

import hashlib
import importlib.util
import io
import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(REPO, "plugins", "living-process")
SKILL = os.path.join(PLUGIN, "skills", "ask-owner")
SCRIPT = os.path.join(SKILL, "scripts", "ask_page.py")
DASH = "\u2014"

HEADER = {"ask": "A-1", "kind": "merge", "title": "Merge the fix?", "recommended": "1"}
TILES = {"cost_usd": "5.00", "risk": "low", "risk_note": "no gate changes", "scope": "inside"}
ORDER = ("Problem", "Context", "Options", "Why", "Details")


def many(count, word="word"):
    return " ".join([word] * count)


def options(*consequences):
    return "\n".join("%d. Choice %s %s" % (i, DASH, text) for i, text in enumerate(consequences, 1))


BODY = {"Problem": "Orders fail.", "Context": "You approved the card.",
        "Options": options("it ships", "it waits"), "Why": "It is small.", "Details": "- The card."}


def ask(header=None, body=None, order=ORDER):
    """An ask's text. A None value drops the header key or the section."""
    head = dict(HEADER, **(header or {}))
    parts = dict(BODY, **(body or {}))
    lines = ["---"] + ["%s: %s" % item for item in head.items() if item[1] is not None] + ["---", ""]
    for name in order:
        if parts[name] is not None:
            lines += ["## " + name, parts[name], ""]
    return "\n".join(lines)


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as fh:
        return fh.read()


def run(command, content, encoding=None):
    """(exit code, stdout, stderr lines) of the script on a file holding `content` (text or bytes)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "ask.md")
        with open(path, "wb") as fh:
            fh.write(content.encode("utf-8") if isinstance(content, str) else content)
        return run_path(command, path, encoding)


def run_path(command, path, encoding=None):
    env = dict(os.environ, PYTHONIOENCODING=encoding) if encoding else None
    proc = subprocess.run([sys.executable, "-B", SCRIPT, command, path], capture_output=True, env=env)
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8").splitlines()


def load_script():
    spec = importlib.util.spec_from_file_location("ask_page", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "dont_write_bytecode", True):
        spec.loader.exec_module(module)
    return module


class LintTests(unittest.TestCase):
    def assert_passes(self, content):
        self.assertEqual(run("lint", content), (0, "", []), content)

    def assert_one_line(self, content, needle):
        code, out, lines = run("lint", content)
        self.assertEqual((code, out, len(lines)), (1, "", 1), (content, lines))
        self.assertIn(needle, lines[0])

    def test_valid_ask_passes(self):
        self.assert_passes(ask())
        self.assert_passes(ask(TILES, {"Details": "### How it works\n" + many(400)}))
        # A header comment as the format's own example writes it, and a "#" that is not one.
        self.assert_passes(ask({"kind": "merge   # plan | card", "title": "Merge PR #12?"}))

    def test_every_kind_and_optional_key_is_accepted(self):
        for kind in ("plan", "card", "scope", "money", "security", "merge", "other"):
            with self.subTest(kind):
                self.assert_passes(ask({"kind": kind}))
                self.assert_passes(ask(dict(TILES, kind=kind)))
        for key in ("cost_usd", "risk", "scope"):
            self.assert_passes(ask({key: TILES[key]}))

    def test_each_broken_rule_fails(self):
        level_1 = {name: many(count) for name, count in (("Problem", 40), ("Context", 40), ("Why", 25))}
        level_1["Options"] = options(many(25), many(25))
        cases = [
            ("Problem: 41 words, at most 40", ask(body={"Problem": many(41)})),
            ("Context: 41 words, at most 40", ask(body={"Context": many(41)})),
            ("option 2 has 26 words", ask(body={"Options": options("yes", many(26))})),
            ("Why: 26 words, at most 25", ask(body={"Why": many(26)})),
            ("level 1: 160 words, at most 150", ask(body=level_1)),
            ("1 options, 2 to 4", ask(body={"Options": options("yes")})),
            ("5 options, 2 to 4", ask(body={"Options": options(*"abcde")})),
            ("option 2 is not", ask(body={"Options": "1. Yes %s ships\n2. No" % DASH})),
            ("run 1, 2, 3", ask(body={"Options": "1. Yes %s a\n3. No %s b" % (DASH, DASH)})),
            ("recommended is not", ask({"recommended": "3"})),
            ("kind must be one of", ask({"kind": "bug"})),
            ("unknown key 'owner'", ask({"owner": "me"})),
            ("'title' is repeated", ask().replace("kind:", "title: Again?\nkind:")),
            ("cost_usd", ask({"cost_usd": "-1"})),
            ("cost_usd", ask({"cost_usd": "nan"})),
            ("cost_usd", ask({"cost_usd": "1e999"})),
            ("cost_usd", ask({"cost_usd": "five"})),
            ("cost_usd", ask({"cost_usd": ""})),
            ("risk must be one of", ask({"risk": "tiny"})),
            ("scope must be one of", ask({"scope": "beside"})),
            ("risk_note needs risk", ask({"risk_note": "no gates"})),
            ("risk_note is empty", ask({"risk": "low", "risk_note": ""})),
            ("Why: section is repeated", ask(order=ORDER[:4] + ("Why", "Details"))),
            ("unknown section", ask().replace("## Details", "## Notes\nx\n\n## Details")),
            ("text before the first section", ask().replace("## Problem", "Hello.\n\n## Problem")),
            ("order must be", ask(order=("Context", "Problem", "Options", "Why", "Details"))),
            ("order must be", ask(order=("Problem", "Context", "Options", "Details", "Why"))),
            ("order must be", ask(order=("Details", "Problem", "Context", "Options", "Why"))),
        ]
        cases += [("header: %s is missing" % key, ask({key: None})) for key in HEADER]
        cases += [("%s: section is missing" % name, ask(body={name: None})) for name in ORDER]
        cases += [("%s: section is empty" % name, ask(body={name: " "})) for name in ORDER]
        for needle, content in cases:
            with self.subTest(needle):
                self.assert_one_line(content, needle)

    def test_each_limit_itself_passes(self):
        self.assert_passes(ask(body={"Problem": many(40)}))
        self.assert_passes(ask(body={"Context": many(40)}))
        self.assert_passes(ask(body={"Why": many(25)}))
        self.assert_passes(ask(body={"Options": options(many(25), "it waits")}))
        self.assert_passes(ask(body={"Options": options(*"abcd")}))
        self.assert_passes(ask({"cost_usd": "0"}))
        # Title 3 + risk note 3 + Problem 40 + Context 40 + Why 25 + two labels and consequences 39 = 150.
        body = {"Problem": many(40), "Context": many(40), "Why": many(25), "Options": options(many(25), many(12))}
        self.assert_passes(ask(TILES, body))
        body["Options"] = options(many(25), many(13))
        self.assert_one_line(ask(TILES, body), "level 1: 151 words")

    def test_every_problem_is_listed_in_one_run(self):
        code, out, lines = run("lint", ask({"kind": "bug"}, {"Problem": many(41), "Why": None}))
        self.assertEqual((code, out, len(lines)), (1, "", 3), lines)

    def test_unreadable_file_is_one_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = [run_path("lint", os.path.join(tmp, "missing.md")), run_path("lint", tmp)]
        results += [run("lint", text) for text in ("## Problem\nx\n", "---\nask: A-1\n", "", b"\xff\xfe\x00")]
        for code, out, lines in results:
            self.assertEqual((code, out, len(lines)), (1, "", 1), lines)
            self.assertNotIn("Traceback", lines[0])

    def test_words_are_counted_the_same_in_any_language(self):
        accented = "caf\u00e9 cr\u00e8me br\u00fbl\u00e9e \u00e0 c\u00f4t\u00e9"  # 5 words
        japanese = "\u6ce8\u6587\u304c \u5931\u6557\u3057\u307e\u3059\u3002\u3000\u76f4\u3057\u307e\u3059\u304b"  # 3
        for text, count in ((accented, 5), (japanese, 3)):
            with self.subTest(count=count):
                filler = many(40 - count)
                good = ask(body={"Problem": filler + " " + text})
                self.assert_passes(good)
                self.assert_passes(b"\xef\xbb\xbf" + good.replace("\n", "\r\n").encode("utf-8"))
                self.assert_one_line(ask(body={"Problem": filler + " more " + text}), "Problem: 41 words")


class TextTests(unittest.TestCase):
    def test_largest_ask_fits_fifteen_lines(self):
        content = ask(TILES, {"Problem": "Orders fail\nfor old coupons,\n\nevery day.",
                              "Context": "You approved\nthe card.", "Options": options(*"abcd")})
        code, out, errors = run("text", content)
        self.assertEqual((code, errors), (0, []))
        lines = out.rstrip("\n").split("\n")
        self.assertLessEqual(len(lines), 15, out)
        self.assertIn("**Problem:** Orders fail for old coupons, every day.", lines)
        self.assertIn("**Context:** You approved the card.", lines)

    def test_every_part_is_there_in_order(self):
        code, out, errors = run("text", ask(dict(TILES, recommended="2")))
        self.assertEqual((code, errors), (0, []))
        parts = ["Merge the fix?", "Orders fail.", "You approved the card.", "Cost: $5.00", "Risk: low (no gate changes)",
                 "Scope: inside", "1. Choice %s it ships" % DASH, "2. Choice %s it waits **(recommended)**" % DASH,
                 "It is small."]
        places = [out.index(part) for part in parts]
        self.assertEqual(places, sorted(places), out)
        self.assertEqual(out.count("(recommended)"), 1)
        self.assertNotIn("The card.", out)

    def test_refused_ask_prints_no_message(self):
        content = ask({"kind": "bug"}, {"Problem": many(41)})
        code, out, lines = run("text", content)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(lines, run("lint", content)[2])
        self.assertEqual(len(lines), 2)

    def test_output_is_utf8_on_any_console(self):
        letters = "caf\u00e9 \u6ce8\u6587 \U0001f600"
        code, out, errors = run("text", ask(body={"Problem": letters + " \x1b[2J"}), encoding="cp1252")
        self.assertEqual((code, errors), (0, []))
        self.assertIn(letters, out)
        self.assertNotIn("\x1b", out)


FIXTURE = os.path.join(REPO, "tests", "fixtures", "ask-longest.md")
VOID = ("meta", "br", "hr", "img", "link", "input", "source", "base", "embed")


class Node:
    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, attrs or {}, parent, []

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def find(self, tag):
        return [node for node in self.walk() if node.tag == tag]

    def classes(self):
        return (self.attrs.get("class") or "").split()

    def text(self):
        return "".join(c.text() if isinstance(c, Node) else c for c in self.children)


class Tree(HTMLParser):
    """The page as a tree. A tag closed out of order is an error."""

    def __init__(self, text):
        super().__init__()
        self.root = self.here = Node("#root")
        self.feed(text)
        self.close()
        assert self.here is self.root, "unclosed <%s>" % self.here.tag

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs), self.here)
        self.here.children.append(node)
        if tag not in VOID:
            self.here = node

    def handle_endtag(self, tag):
        assert tag == self.here.tag, "</%s> closes <%s>" % (tag, self.here.tag)
        self.here = self.here.parent

    def handle_data(self, data):
        self.here.children.append(data)


def make_page(content):
    """(exit code, page or None, stderr lines) of `html` on an ask."""
    with tempfile.TemporaryDirectory() as tmp:
        source, out = os.path.join(tmp, "ask.md"), os.path.join(tmp, "page.html")
        with open(source, "wb") as fh:
            fh.write(content.encode("utf-8"))
        code, _, errors = run_html(source, "-o", out)
        return code, read(out) if os.path.exists(out) else None, errors


def run_html(source, *args):
    proc = subprocess.run([sys.executable, "-B", SCRIPT, "html", source] + list(args), capture_output=True)
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8").splitlines()


def style_of(page):
    return Tree(page).root.find("style")[0].text()


def css_rules(css):
    """[(selector, {property: value})] outside @media."""
    css = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*\s*\}", "", css)
    rules = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        declared = dict((k.strip(), v.strip()) for k, v in (d.split(":", 1) for d in body.split(";") if d.strip()))
        rules += [(selector.strip(), declared) for selector in selectors.split(",")]
    return rules


# What the height estimate reads, and what takes no room. Any other property in level 1 fails the test.
SIZES = {"margin", "padding", "border", "font-size", "line-height", "display", "gap", "grid-template-columns",
         "max-width", "width"}
PAINT = {"background", "color", "border-radius", "box-shadow", "font-family", "font-weight", "overflow-wrap",
         "list-style", "cursor", "box-sizing", "white-space", "outline", "outline-offset"}
INLINE = ("strong", "a")


def px(value):
    if value in ("0", "auto"):
        return 0.0
    assert value.endswith("px"), "a length the estimate cannot read: " + value
    return float(value[:-2])


def sides(value):
    """(top, right, bottom, left) of a margin or padding."""
    top, *rest = [px(v) for v in value.split()]
    right = rest[0] if rest else top
    bottom = rest[1] if len(rest) > 1 else top
    return top, right, bottom, rest[2] if len(rest) > 2 else right


def line_count(text, per_line):
    lines, used = 0, 0
    for word in text.split():
        if used and used + 1 + len(word) <= per_line:
            used += 1 + len(word)
        else:
            lines += max(1, math.ceil(len(word) / per_line))
            used = len(word) % per_line or per_line
    return lines


def level_one_bottom(page, width=390):
    """Where level 1 ends, in px, on a page `width` wide: a small box model over the page's own CSS.

    Character width is 0.52 of the type size. Margins are added up, never collapsed, so it errs upwards.
    """
    rules = css_rules(style_of(page))

    def style(node):
        found = {}
        for wanted in [node.tag] + ["." + name for name in node.classes()]:
            for selector, declared in rules:
                if selector == wanted:
                    unknown = set(declared) - SIZES - PAINT
                    assert not unknown, "%s: the estimate does not know %s" % (selector, unknown)
                    found.update(declared)
        return found

    def height(node, outer, size, leading):
        css = style(node)
        if node.tag in ("h1", "h2", "p", "ul", "ol", "body"):
            assert "margin" in css and "padding" in css, node.tag + " keeps the browser's own margin or padding"
        if node.tag in ("h1", "h2"):
            assert "font-size" in css, node.tag + " keeps the browser's own size"
        size = px(css["font-size"]) if "font-size" in css else size
        leading = float(css.get("line-height", leading))
        margin, padding = sides(css.get("margin", "0")), sides(css.get("padding", "0"))
        border = px(css["border"].split()[0]) if "border" in css else 0.0
        inner = outer - margin[1] - margin[3]
        if "max-width" in css:
            inner = min(inner, px(css["max-width"]))
        inner -= padding[1] + padding[3] + 2 * border
        blocks = [c for c in node.children if isinstance(c, Node) and c.tag not in INLINE + ("details",)]
        if blocks:
            assert not any(c.strip() for c in node.children if isinstance(c, str)), "text beside blocks"
            gap = px(css.get("gap", "0"))
            columns = re.match(r"repeat\((\d+),", css.get("grid-template-columns", ""))
            assert columns or "grid-template-columns" not in css, "columns the estimate cannot read"
            count = int(columns[1]) if columns else 1
            cell = (inner - gap * (count - 1)) / count
            rows = [max(height(child, cell, size, leading) for child in blocks[i:i + count])
                    for i in range(0, len(blocks), count)]
            content = sum(rows) + gap * (len(rows) - 1)
        else:
            content = line_count(node.text(), int(inner / (0.52 * size))) * size * leading
        return margin[0] + margin[2] + padding[0] + padding[2] + 2 * border + content

    body = Tree(page).root.find("body")[0]
    css = style(body)
    size, leading = px(css["font-size"]), float(css["line-height"])
    margin, padding = sides(css["margin"]), sides(css["padding"])
    main = body.find("main")[0]
    level = next(node for node in main.walk() if "level1" in node.classes())
    inner = width - margin[1] - margin[3] - padding[1] - padding[3]
    assert sides(style(main).get("padding", "0")) == (0, 0, 0, 0) and "border" not in style(main)
    inner = min(inner, px(style(main)["max-width"]))
    return margin[0] + padding[0] + height(level, inner, size, leading)


def scaled(page, prop, factor):
    """The page with every px value of one CSS property multiplied."""
    return re.sub(r"(?<=[{;])%s:[^;}]*" % prop,
                  lambda m: re.sub(r"[\d.]+(?=px)", lambda n: "%g" % (float(n[0]) * factor), m[0]), page)


def luminance(colour):
    digits = colour.lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    parts = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    red, green, blue = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


class HtmlTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = folder.name
        self.source = self.put("ask.md", ask(TILES))

    def put(self, name, content):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
        return path

    def page_of(self, content):
        code, page, errors = make_page(content)
        self.assertEqual((code, errors), (0, []))
        return page

    def test_page_is_written_where_asked(self):
        for flag in ("-o", "--out"):
            out = os.path.join(self.tmp, "page%s.html" % flag)
            before = set(os.listdir(self.tmp))
            self.assertEqual(run_html(self.source, flag, out), (0, out + "\n", []))
            self.assertEqual(set(os.listdir(self.tmp)) - before, {os.path.basename(out)})
            self.assertTrue(read(out).startswith("<!DOCTYPE html>"))
        # A second run replaces the page.
        self.assertEqual(run_html(self.put("new.md", ask({"title": "Again?"})), "-o", out)[0], 0)
        self.assertIn("Again?", read(out))

    def test_default_is_a_new_temporary_folder(self):
        paths = []
        with mock.patch.dict(os.environ, {"TMPDIR": self.tmp, "TEMP": self.tmp, "TMP": self.tmp}):
            for _ in range(2):
                code, out, errors = run_html(self.source)
                self.assertEqual((code, errors), (0, []))
                paths.append(out.rstrip("\n"))
        self.assertEqual(len({os.path.dirname(path) for path in paths}), 2)
        for path in paths:
            self.assertEqual(os.path.dirname(os.path.dirname(path)), self.tmp)
            self.assertEqual(os.listdir(os.path.dirname(path)), [os.path.basename(path)])
            self.assertIn("Merge the fix?", read(path))

    def test_the_commands_are_lint_text_and_html(self):
        proc = subprocess.run([sys.executable, "-B", SCRIPT, "--help"], capture_output=True, text=True)
        self.assertIn("{lint,text,html}", proc.stdout)
        for command in ("lint", "text"):
            refused = subprocess.run([sys.executable, "-B", SCRIPT, command, self.source, "-o", self.source],
                                     capture_output=True)
            self.assertEqual(refused.returncode, 2)
        clerk = read(REPO, "shared", "scripts", "clerk.py")
        self.assertNotRegex(clerk, r"add_parser\(\s*[\"']ask|ask_page")

    def test_page_has_no_script_and_loads_nothing(self):
        details = ("<script>x()</script> [a](javascript:x()) ![i](https://example.org/i.png)\n"
                   "<img src=x onerror=x()>")
        for page in (self.page_of(ask(TILES, {"Details": details})), self.page_of(read(FIXTURE))):
            for node in Tree(page).root.walk():
                self.assertNotIn(node.tag, ("script", "img", "link", "iframe", "frame", "object", "embed", "video",
                                            "audio", "source", "base", "form", "svg"))
                for name, value in node.attrs.items():
                    self.assertFalse(name.startswith("on") or name in ("src", "srcset", "action", "style"), name)
                    self.assertNotIn("javascript:", (value or "").lower())
                    self.assertNotIn(name, () if node.tag == "a" else ("href",))
                    self.assertNotIn("refresh", (value or "").lower())
            self.assertNotRegex(style_of(page), r"url\(|@import|@font-face")

    def test_level_one_is_open_and_in_order(self):
        page = self.page_of(ask(dict(TILES, recommended="2"), {"Details": "### How\nMore."}))
        root = Tree(page).root
        level = next(node for node in root.walk() if "level1" in node.classes())
        node = level
        while node.parent:
            self.assertNotEqual(node.tag, "details")
            node = node.parent
        self.assertEqual(level.find("details"), [])
        text = level.text()
        parts = ["Merge the fix?", "Orders fail.", "You approved the card.", "Cost", "$5.00", "Risk", "low",
                 "no gate changes", "Scope", "inside", "1. Choice %s it ships" % DASH, "Recommended",
                 "2. Choice %s it waits" % DASH, "It is small."]
        places = [text.index(part) for part in parts]
        self.assertEqual(places, sorted(places), text)
        marked = [n for n in level.walk() if "rec" in n.classes()]
        self.assertEqual(len(marked), 1)
        self.assertIn("2. Choice", marked[0].text())
        self.assertEqual(text.count("Recommended"), 1)
        self.assertNotIn('class="tiles"', self.page_of(ask()))

    def test_each_details_heading_is_one_closed_block(self):
        details = ("Before.\n\n### One\nfirst\n\n- a\n- b\n\n```text\n### not a heading\n  [x](y)\n```\n"
                   "### Two\n    indented\n~~~~\n~~~\n### still code\n~~~~\n#### deeper\n### Three")
        page = self.page_of(ask(body={"Details": details}))
        found = Tree(page).root.find("details")
        self.assertEqual([d.find("summary")[0].text() for d in found], ["Details", "One", "Two", "Three"])
        for node in found:
            self.assertNotIn("open", node.attrs)
            self.assertEqual(next(c.tag for c in node.children if isinstance(c, Node)), "summary")
        # Line breaks, blank lines and lists stay as typed; fenced code is literal.
        self.assertEqual([n.text() for n in found[1].find("div")], ["first\n\n- a\n- b"])
        self.assertEqual([n.text() for n in found[1].find("pre")], ["\n### not a heading\n  [x](y)"])
        self.assertEqual(found[1].find("a"), [])
        self.assertEqual(found[2].find("div")[0].text(), "    indented")
        self.assertEqual(found[2].find("pre")[0].text(), "\n~~~\n### still code")
        self.assertEqual(found[2].find("div")[1].text(), "#### deeper")
        rules = dict(css_rules(style_of(page)))
        self.assertEqual(rules[".text"]["white-space"], "pre-wrap")
        self.assertEqual(rules["pre"]["white-space"], "pre-wrap")
        only = Tree(self.page_of(ask(body={"Details": "### Only\nx"}))).root.find("summary")
        self.assertEqual([n.text() for n in only], ["Only"])

    def test_text_of_every_field_is_escaped(self):
        odd = "<b>&amp; \"q\" 'q' </details>"
        options_text = "1. %s %s %s\n2. No %s waits" % (odd, DASH, odd, DASH)
        page = self.page_of(ask(
            {"title": odd, "risk": "low", "risk_note": odd},
            {"Problem": odd + " \x1b[2J", "Context": odd, "Options": options_text, "Why": odd,
             "Details": "### %s\n%s\n```\n%s</pre>\n```\n[%s](a.md?x=\"<b>&y)" % (odd, odd, odd, odd)}))
        root = Tree(page).root
        self.assertEqual((root.find("b"), len(root.find("details"))), ([], 1))
        self.assertNotIn("\x1b", page)
        self.assertEqual(root.find("title")[0].text(), odd)
        self.assertEqual(root.find("h1")[0].text(), odd)
        self.assertEqual(root.find("summary")[0].text(), odd)
        self.assertEqual(root.find("div")[1].text(), odd)
        self.assertEqual(root.find("pre")[0].text(), "\n%s</pre>" % odd)
        self.assertEqual(root.find("a")[0].text(), odd)
        self.assertEqual(root.find("a")[0].attrs, {"href": "a.md?x=\"<b>&y"})
        # Problem, Context, two parts of the option, Why, the risk note, then title and h1.
        level = next(node for node in root.walk() if "level1" in node.classes())
        self.assertEqual(level.text().count(odd), 7, level.text())

    def test_only_safe_addresses_become_links(self):
        allowed = ["https://example.org/a_(b)?c=1&d=2#e", "HTTP://example.org", "a.md", "../doc/plan.md",
                   "/root/page", "#how"]
        refused = ["javascript:alert(1)", "JavaScript:alert(1)", "java\tscript:alert(1)", "java\nscript:alert(1)",
                   "data:text/html,x", "vbscript:x", "file:///etc/passwd", "mailto:a@example.org",
                   "//example.org", "/\\example.org", "\\\\example.org", "\\/example.org",
                   "\x01javascript:alert(1)", "\x00//example.org", " //example.org", "a b.md", "\u00a0x",
                   "\u200bjavascript:x", "https://example.org/\\x", "https://a b", ""]
        for address in allowed + refused:
            with self.subTest(ascii(address)):
                script = load_script()
                html = script.linked("see [here](%s) now" % address)
                links = Tree(html).root.find("a")
                if address in allowed:
                    self.assertEqual([n.attrs["href"] for n in links], [address])
                else:
                    self.assertEqual(links, [], html)
                    self.assertIn("[here](", html)
        page = self.page_of(ask(body={"Details": "[ok](a.md) [no](JavaScript:alert(1))",
                                      "Problem": "[x](https://example.org)"}))
        self.assertEqual([n.attrs["href"] for n in Tree(page).root.find("a")], ["a.md"])
        self.assertIn("[no](JavaScript:alert(1))", page)

    def test_layout_is_phone_first(self):
        page = self.page_of(read(FIXTURE))
        root = Tree(page).root
        self.assertIn({"name": "viewport", "content": "width=device-width,initial-scale=1"},
                      [n.attrs for n in root.find("meta")])
        # The ask may be in any language, so the page does not claim one.
        self.assertNotIn("lang", root.find("html")[0].attrs)
        css = style_of(page)
        rules = dict(css_rules(css))
        self.assertEqual(rules["body"]["font-family"], "system-ui,sans-serif")
        self.assertEqual(rules["body"]["overflow-wrap"], "anywhere")
        self.assertNotIn("grid-template-columns", rules.get(".level1", {}))
        self.assertIn("@media (min-width:900px)", css)
        self.assertIn("grid-template-columns", css.split("@media (min-width:900px)", 1)[1])
        self.assertNotIn("nowrap", css)
        for size in re.findall(r"font-size:([^;}]+)", css):
            self.assertGreaterEqual(px(size), 14)
        # WCAG AA: every text colour on every background the page uses.
        colours = set(re.findall(r"(?<![-\w])color:(#\w+)", css))
        for back in set(re.findall(r"background:(#\w+)", css)):
            for colour in colours:
                low, high = sorted((luminance(colour), luminance(back)))
                self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5, (colour, back))
        # Native closed blocks keep the keyboard, and the focus shows.
        self.assertIn("outline", rules["summary:focus-visible"])
        self.assertNotIn("tabindex", page)

    def test_longest_ask_fits_one_phone_screen(self):
        page = self.page_of(read(FIXTURE))
        self.assertLessEqual(level_one_bottom(page), 844)
        # The estimate follows the page's CSS: clearly more room around the text, or bigger text, does not fit.
        for prop, factor in (("padding", 3), ("margin", 5), ("font-size", 1.3), ("gap", 8), ("border", 8)):
            with self.subTest(prop):
                self.assertGreater(level_one_bottom(scaled(page, prop, factor)), 844)
        self.assertGreater(level_one_bottom(page.replace("line-height:1.4", "line-height:1.9")), 844)

    def test_refused_ask_leaves_the_old_page(self):
        content = ask({"kind": "bug"}, {"Problem": many(41)})
        source, out = self.put("bad.md", content), self.put("page.html", "old")
        self.assertEqual(run_html(source, "-o", out), (1, "", run("lint", content)[2]))
        self.assertEqual(read(out), "old")
        with mock.patch.dict(os.environ, {"TMPDIR": self.tmp, "TEMP": self.tmp, "TMP": self.tmp}):
            self.assertEqual(run_html(source)[:2], (1, ""))
        self.assertEqual(sorted(os.listdir(self.tmp)), ["ask.md", "bad.md", "page.html"])

    def test_bad_output_path_is_one_line(self):
        content = read(self.source)
        os.mkdir(os.path.join(self.tmp, "folder"))
        cases = [(self.source, "is the ask itself"),
                 (os.path.join(self.tmp, "folder", "..", ".", "ask.md"), "is the ask itself"),
                 (os.path.join(self.tmp, "folder"), "is a folder"),
                 (os.path.join(self.tmp, "none", "page.html"), "folder does not exist"),
                 (os.path.join(self.source, "page.html"), "folder does not exist"),
                 ("", "output:")]
        for name, make in (("hard.html", os.link), ("soft.html", os.symlink)):
            path = os.path.join(self.tmp, name)
            try:
                make(self.source, path)
            except OSError:  # a system without the right to make links
                continue
            cases.append((path, "is the ask itself"))
        before = sorted(os.listdir(self.tmp))
        for out, needle in cases:
            with self.subTest(out):
                code, printed, errors = run_html(self.source, "-o", out)
                self.assertEqual((code, printed, len(errors)), (1, "", 1), errors)
                self.assertIn(needle, errors[0])
        self.assertEqual(read(self.source), content)
        self.assertEqual(sorted(os.listdir(self.tmp)), before)

    def test_failed_write_leaves_no_half_page(self):
        script = load_script()
        old = "<!DOCTYPE html>old"
        out = self.put("page.html", old)

        def half(path, mode="r", *args, **kwargs):
            fh = open(path, mode, *args, **kwargs)
            if "x" not in mode:
                return fh
            write = fh.write

            def fail(data):
                write(data[:len(data) // 2])
                raise failure

            fh.write = fail
            return fh

        failure = OSError(28, "No space left on device")
        streams = [io.TextIOWrapper(io.BytesIO()), io.TextIOWrapper(io.BytesIO())]
        with mock.patch.object(script, "open", half, create=True), mock.patch.object(sys, "stdout", streams[0]), \
                mock.patch.object(sys, "stderr", streams[1]):
            self.assertEqual(script.main(["html", self.source, "-o", out]), 1)
            with mock.patch.object(script.tempfile, "tempdir", self.tmp):
                self.assertEqual(script.main(["html", self.source]), 1)
        printed, errors = [s.buffer.getvalue().decode("utf-8") for s in streams]
        self.assertEqual((printed, errors), ("", "output: cannot be written (No space left on device)\n" * 2))
        self.assertEqual(read(out), old)
        self.assertEqual(sorted(os.listdir(self.tmp)), ["ask.md", "page.html"])
        failure = KeyboardInterrupt()
        with mock.patch.object(script, "open", half, create=True), self.assertRaises(KeyboardInterrupt):
            script.main(["html", self.source, "-o", out])
        self.assertEqual(read(out), old)
        self.assertEqual(sorted(os.listdir(self.tmp)), ["ask.md", "page.html"])

    def test_longest_fixture_is_at_the_limit(self):
        self.assertEqual(run_path("lint", FIXTURE), (0, "", []))
        script = load_script()
        found, _ = script.load(FIXTURE)
        header = found["header"]
        level_1 = [header["title"], header["risk_note"]] + list(found["text"].values())
        level_1 += [part for _, label, consequence in found["options"] for part in (label, consequence)]
        self.assertEqual(sum(len(part.split()) for part in level_1), 150)
        self.assertEqual(len(found["options"]), 4)
        for key in ("cost_usd", "risk", "risk_note", "scope"):
            self.assertIn(key, header)
        self.assertEqual({c for c in read(FIXTURE) if ord(c) > 127}, {DASH})
        links = [n.attrs["href"] for n in Tree(self.page_of(read(FIXTURE))).root.find("a")]
        self.assertEqual(len(links), 2)
        for link in links:
            self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(FIXTURE), link)), link)

    def test_fixture_is_in_the_manifest_and_the_index(self):
        name = "tests/fixtures/ask-longest.md"
        verification = os.path.join(REPO, ".github", "verification")
        areas = json.loads(read(verification, "manifest.json"))["areas"]
        self.assertIn(name, next(a for a in areas if a["name"] == "plugin-living-process")["owns"])
        index = read(verification, "features", "README.md")
        line = next(ln for ln in index.split("\n") if ln.startswith("- [plugin-living-process]"))
        self.assertIn("`%s`" % name, line)


class ShownAsTypedTests(unittest.TestCase):
    def text_of(self, content):
        code, out, errors = run("text", content)
        self.assertEqual((code, errors), (0, []), content)
        return out.rstrip("\n").split("\n")

    def assert_refused(self, content, needle):
        code, out, lines = run("lint", content)
        self.assertEqual((code, out), (1, ""), (content, lines))
        self.assertTrue(any(needle in line for line in lines), (needle, lines))

    def test_markup_in_every_value_is_shown_as_typed(self):
        typed = "a\\b `c` *d* ~~e~~ <!-- f --> <g> [h](i) _j_ __k__ &lt; &#60; &#x3C;"
        shown = ("a\\\\b \\`c\\` \\*d\\* \\~\\~e\\~\\~ \\<!-- f --> \\<g> \\[h\\](i) \\_j\\_ \\_\\_k\\_\\_ "
                 "\\&lt; \\&#60; \\&#x3C;")
        lines = self.text_of(ask({"title": typed, "risk": "low", "risk_note": typed},
                                 {"Problem": typed, "Context": typed, "Why": typed,
                                  "Options": "1. %s %s %s\n2. No %s waits" % (typed, DASH, typed, DASH)}))
        for line in ("**%s**" % shown, "**Problem:** " + shown, "**Context:** " + shown, "**Why:** " + shown,
                     "Risk: low (%s)" % shown, "1. %s %s %s **(recommended)**" % (shown, DASH, shown)):
            self.assertIn(line, lines)

    def test_an_ordinary_ask_prints_as_typed(self):
        plain = "Run ask_page.py on my__file: R&D, a & b; 5 > 3 (C# #12) | 100% $5!"
        self.assertEqual(self.text_of(ask(body={"Problem": plain})), [
            "**Merge the fix?**", "", "**Problem:** " + plain, "", "**Context:** You approved the card.", "",
            "**Your decision**", "1. Choice %s it ships **(recommended)**" % DASH,
            "2. Choice %s it waits" % DASH, "", "**Why:** It is small."])

    def test_prose_between_fence_marks_opens_no_block(self):
        script = load_script()
        for prose in ("~~~ Rollback was never tested ~~~", "``` two words", "~~~text~~~", "~~~ a`b"):
            with self.subTest(prose):
                found = script.blocks([prose, "### Next", "[a](b.md)"])
                self.assertEqual([heading for heading, _ in found], ["Details", "Next"])
                self.assertEqual(found[0][1], [(False, prose)])
        for fence in ("```", "~~~~", "``` python", "~~~c++  "):
            with self.subTest(fence):
                found = script.blocks([fence, "### code", fence.split()[0][:4 if "~~~~" in fence else 3]])
                self.assertEqual(found, [("Details", [(True, "### code")])])

    def test_a_comment_needs_two_spaces(self):
        note = "see issue # 12 it is not reversible"
        self.assertIn("Risk: low (%s)" % note, self.text_of(ask({"risk": "low", "risk_note": note})))
        lines = self.text_of(ask({"risk": "low  # one", "risk_note": "kept # here\t # gone", "scope": "new \t# x",
                                  "title": "Keep  # this?"}))
        self.assertIn("Risk: low (kept # here) | Scope: new", lines)
        self.assertIn("**Keep # this?**", lines)
        self.assert_refused(ask({"kind": "merge # plan"}), "kind must be one of")
        self.assertIn("after two or more spaces", " ".join(read(SKILL, "references", "ask-format.md").split()))

    def test_direction_and_control_characters_reach_nobody(self):
        turns = "".join(map(chr, [0x61C, 0x200E, 0x200F] + list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A))))
        odd = "x%s\x1b\x07y\u200dz" % turns
        content = ask({"title": odd, "risk": "low", "risk_note": odd},
                      {"Problem": odd, "Context": odd, "Why": odd,
                       "Options": "1. %s %s %s\n2. No %s waits" % (odd, DASH, odd, DASH),
                       "Details": "### %s\n%s\n```\n%s\n```\n[%s](a%s.md)" % (odd, odd, odd, odd, turns)})
        message = "\n".join(self.text_of(content))
        code, page, errors = make_page(content)
        self.assertEqual((code, errors), (0, []))
        for shown in (message, page):
            self.assertIn("xy\u200dz", shown)
            self.assertEqual([c for c in turns + "\x1b\x07" if c in shown], [])
        self.assertEqual(Tree(page).root.find("a")[0].attrs["href"], "a.md")

    def test_a_value_with_nothing_visible_is_refused(self):
        for blank in ("\u200b", "\u2060 \u00a0\ufeff", "\x00\u202e", "\u200d"):
            with self.subTest(ascii(blank)):
                self.assert_refused(ask({"title": blank}), "header: title is missing")
                self.assert_refused(ask({"risk": "low", "risk_note": blank}), "header: risk_note is empty")
                for name in ORDER:
                    self.assert_refused(ask(body={name: blank}), "%s: section is empty" % name)
                for line in ("1. %s %s ships" % (blank, DASH), "1. Yes %s %s" % (DASH, blank)):
                    self.assert_refused(ask(body={"Options": line + "\n2. No %s waits" % DASH}), "option 1 is not")

    def test_cost_is_plain_digits(self):
        for cost in ("0", "5", "12.50", "007"):
            self.assertIn("Cost: $" + cost, self.text_of(ask({"cost_usd": cost})))
        for cost in ("1_000", "-0", "+1", "1e3", "5.", ".5", "1,5", "\u0665", "\uff15", "inf"):
            with self.subTest(ascii(cost)):
                self.assert_refused(ask({"cost_usd": cost}), "cost_usd must be")


class OutputFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = os.path.realpath(folder.name)
        self.source = os.path.join(self.tmp, "ask.md")
        with open(self.source, "w", encoding="utf-8") as fh:
            fh.write(ask())

    def test_only_an_empty_file_or_a_page_is_replaced(self):
        out = os.path.join(self.tmp, "out")
        for old in (b"notes", b"<html>", b" ", b"x<!doctype html>", b"\xff\xfe"):
            with self.subTest(old):
                with open(out, "wb") as fh:
                    fh.write(old)
                self.assertEqual(run_html(self.source, "-o", out),
                                 (1, "", ["output: is not an HTML page, so it is not replaced"]))
                with open(out, "rb") as fh:
                    self.assertEqual(fh.read(), old)
        for old in (b"", b"<!DOCTYPE html>", b"\xef\xbb\xbf \r\n\t<!doctype HTML><p>"):
            with self.subTest(old):
                with open(out, "wb") as fh:
                    fh.write(old)
                self.assertEqual(run_html(self.source, "-o", out)[0], 0)
                self.assertIn("Merge the fix?", read(out))
        self.assertIn("only when that file is empty or an HTML page", " ".join(read(SKILL, "SKILL.md").split()))

    def test_the_printed_path_is_absolute(self):
        proc = subprocess.run([sys.executable, "-B", SCRIPT, "html", "ask.md", "-o", "page.html"], cwd=self.tmp,
                              capture_output=True, text=True)
        self.assertEqual((proc.returncode, proc.stdout), (0, os.path.join(self.tmp, "page.html") + "\n"))


class SkillTextTests(unittest.TestCase):
    def test_skill_says_when_to_make_a_page(self):
        text = " ".join(read(SKILL, "SKILL.md").split())
        for needle in ("Make a page when", "ask_page.py html <ask.md> -o <page.html>", "outside the repository",
                       "no script", "writes only the page"):
            self.assertIn(needle, text)

    def test_reference_and_script_agree(self):
        script = load_script()
        text = read(SKILL, "references", "ask-format.md")
        self.assertIn("`spec/ask.md`", text)
        rows = dict(re.findall(r"^\| `(\w+)` \| (?:yes|no) \| (.*?) \|$", text, re.M))
        self.assertEqual(set(rows), set(script.REQUIRED_KEYS + script.OPTIONAL_KEYS))
        for key in script.REQUIRED_KEYS:
            self.assertIn("| `%s` | yes |" % key, text)
        for key, allowed in script.CHOICES.items():
            self.assertEqual(re.findall(r"`(\w+)`", rows[key]), list(allowed), key)
        self.assertEqual(tuple(re.findall(r"`## (\w+)`", text.split("In this order", 1)[1].split("\n", 1)[0])),
                         script.SECTIONS)
        limits = dict(re.findall(r"^\| ([^|`]+?) \| ([^|]*?(?:words|to \d|None)) \|$", text, re.M))
        expected = {name: "%d words" % limit for name, limit in script.WORD_LIMITS.items()}
        expected.update({"Options": "%d to %d" % (script.MIN_OPTIONS, script.MAX_OPTIONS),
                         "Consequence of an option": "%d words" % script.CONSEQUENCE_LIMIT,
                         "Level 1 as a whole": "%d words" % script.LEVEL_1_LIMIT, "Details": "None"})
        self.assertEqual(limits, expected)

    def test_the_example_in_the_reference_passes_lint(self):
        example = read(SKILL, "references", "ask-format.md").split("```markdown\n", 1)[1].split("\n```", 1)[0]
        self.assertEqual(run("lint", example), (0, "", []))

    def test_skill_is_listed_and_says_how_to_send(self):
        for folder in (".claude-plugin", os.path.join(".github", "plugin")):
            self.assertIn("./skills/ask-owner/", json.loads(read(PLUGIN, folder, "plugin.json"))["skills"])
        plugins = json.loads(read(REPO, "catalog.json"))["plugins"]
        entry = next(p for p in plugins if p["name"] == "living-process")
        self.assertIn("ask-owner", [skill["name"] for skill in entry["skills"]])
        text = " ".join(read(SKILL, "SKILL.md").split())
        for needle in ("ask_page.py lint", "ask_page.py text", "Run `lint` before sending",
                       "instead of free prose"):
            self.assertIn(needle, text)

    def test_verification_area_owns_and_runs_these_tests(self):
        name = "tests/test_living_process_ask.py"
        verification = os.path.join(REPO, ".github", "verification")
        areas = json.loads(read(verification, "manifest.json"))["areas"]
        area = next(a for a in areas if a["name"] == "plugin-living-process")
        self.assertIn(name, area["owns"])
        self.assertIn("ask-owner", area["summary"])
        index = read(verification, "features", "README.md")
        line = next(ln for ln in index.split("\n") if ln.startswith("- [plugin-living-process]"))
        self.assertIn("`%s`" % name, line)
        self.assertIn("ask-owner", line)
        page = read(verification, "features", "plugin-living-process.md")
        self.assertIn(name, page)
        self.assertIn("`ask-owner`", page.split("## Sub-features", 1)[0])
        probe = read(verification, "probes", "registry.py")
        probe = probe.split("def probe_plugin_living_process", 1)[1].split("\ndef ", 1)[0]
        self.assertIn('"%s"' % name, probe)

    def test_asks_stay_outside_the_repository(self):
        rules = " ".join(read(SKILL, "SKILL.md").split("## Hard rules", 1)[1].split("\n## ", 1)[0].split())
        self.assertIn("Keep ask files and pages outside the repository, in a temporary folder unless the person "
                      "names another, and never commit them.", rules)

    def test_board_line_has_every_required_option(self):
        steps = " ".join(read(SKILL, "SKILL.md").split("## Steps", 1)[1].split("\n## ", 1)[0].split())
        self.assertIn("Only where the status board is installed", steps)
        lines = re.findall(r"`(board\.py set [^`]*)`", " ".join(read(SKILL, "SKILL.md").split()))
        self.assertEqual(len(lines), 2, lines)
        found = [dict(re.findall(r"(--\w+) (<[^>]*>|\"<[^>]*>\"|\w+)", line)) for line in lines]
        asked, answered = found
        for options in found:
            for name in ("--source", "--id", "--title", "--state"):
                self.assertIn(name, options, lines)
            self.assertEqual(options["--source"], "<one of the sources that board.py set --help lists>")
        self.assertEqual((asked["--state"], asked["--link"]), ("needs_you", "<page.html>"))
        self.assertEqual(answered["--state"], "done")
        self.assertEqual((answered["--source"], answered["--id"]), (asked["--source"], asked["--id"]))
        self.assertIn("When the person has answered", steps)

    def test_board_title_is_safe_for_a_shell(self):
        text = " ".join(read(SKILL, "SKILL.md").split())
        self.assertIn("The `<title>` here is a few plain words without quotes, backticks, `$` or `\\`, "
                      "because a shell reads those.", text)

    def test_board_line_comes_between_sending_and_waiting(self):
        steps = " ".join(read(SKILL, "SKILL.md").split("## Steps", 1)[1].split("\n## ", 1)[0].split())
        places = [steps.index(part) for part in ("**Send the output**", "--state needs_you", "Wait for the answer",
                                                 "--state done")]
        self.assertEqual(places, sorted(places), steps)
        self.assertNotIn("wait for the answer", steps)

    def test_index_repeats_the_summary_of_the_area(self):
        verification = os.path.join(REPO, ".github", "verification")
        areas = json.loads(read(verification, "manifest.json"))["areas"]
        summary = next(a for a in areas if a["name"] == "plugin-living-process")["summary"]
        index = read(verification, "features", "README.md")
        line = next(ln for ln in index.split("\n") if ln.startswith("- [plugin-living-process]"))
        self.assertTrue(line.endswith(" \u2014 " + summary), line)

    def conductor(self):
        return read(PLUGIN, "skills", "run-living-process", "SKILL.md")

    def conductor_rule(self, start):
        rules = self.conductor().split("## Hard rules", 1)[1].split("\n## ", 1)[0]
        found = [" ".join(rule.split()) for rule in rules.split("\n- ") if rule.startswith(start)]
        self.assertEqual(len(found), 1, start)
        return found[0]

    def test_script_question_comes_before_each_step(self):
        rule = self.conductor_rule("**Could a script do this?**")
        for needle in ("Before each step", "the same action was done three or more times in this work",
                       "or is mechanical with a clear input and output", "propose a script",
                       "or a skill if it cannot be a script", "to the owner as an ask of kind `other`",
                       "create nothing until the owner agrees"):
            self.assertIn(needle, rule)
        self.assertEqual(self.conductor().count("Could a script do this?"), 1)

    def test_the_conductor_asks_through_ask_owner(self):
        rule = self.conductor_rule("**Ask with `ask-owner`.**")
        self.assertIn("Wherever this skill asks the person to approve or decide", rule)
        for place in ("steps 2, 4, 5, 7 and 8", "setup"):
            self.assertIn(place, rule)

    def test_new_files_are_english_only(self):
        for path in (SCRIPT, os.path.join(SKILL, "SKILL.md"), os.path.join(SKILL, "references", "ask-format.md"),
                     os.path.abspath(__file__)):
            other = {c for c in read(path) if ord(c) > 127} - {DASH}
            self.assertEqual(other, set(), path)


PICTURE_REFERENCE = os.path.join(SKILL, "references", "step-picture.md")
# The page of the longest fixture as the build before the picture wrote it.
PAGE_WITHOUT_PICTURE = "c8d834d390859a06d784b58cfc3cc5f94a870efb4d5f0c8e512c3b47160e8075"
SPOTS = [(x, y) for x in range(3) for y in range(3)]
WIDEST = ["W" * 14, "M" * 14, "WWWWWWW WWWWWW", "\u6ce8" * 14, "M W M W M W MW", "\U0001f600" * 14, "\ufdfd" * 14]


def box(name, x, y, **more):
    return dict({"id": name, "label": name.upper(), "x": x, "y": y}, **more)


def a_step(**more):
    return dict({"name": "Before", "title": "One title", "text": "One line of text."}, **more)


def a_picture(**changes):
    data = {"boxes": [box("a", 0, 0), box("b", 1, 0, shape="document"), box("c", 1, 1, shape="store")],
            "arrows": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}],
            "steps": [a_step(active=[["a", "b"]], states={"c": "hidden"}),
                      a_step(name="After", title="Two", states={"b": "new", "c": "good", "a": "bad"})]}
    data.update(changes)
    return data


def draw(data, content=None, command="html", extra=()):
    """(exit code, page or None, stderr lines) of `html --picture` on a picture (or on `content` as typed)."""
    with tempfile.TemporaryDirectory() as tmp:
        source, picture, out = (os.path.join(tmp, name) for name in ("ask.md", "steps.json", "page.html"))
        with open(source, "w", encoding="utf-8") as fh:
            fh.write(ask(TILES))
        if content is None:
            content = json.dumps(data).encode("utf-8")
        if content is not False:    # False: the picture file is missing
            with open(picture, "wb") as fh:
                fh.write(content)
        code, _, errors = run_html(source, "-o", out, "--picture", picture, *extra)
        return code, read(out) if os.path.exists(out) else None, errors


def load_pictures():
    spec = importlib.util.spec_from_file_location("step_picture", os.path.join(SKILL, "scripts", "step_picture.py"))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "dont_write_bytecode", True):
        spec.loader.exec_module(module)
    return module


def drawn(data):
    """The closed block of a picture as a tree, without starting the script."""
    module = load_pictures()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "steps.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return Tree("\n".join(module.block(module.load(path)))).root


def with_class(root, name):
    return [node for node in root.walk() if name in node.classes()]


def extent(group):
    """(left, top, right, bottom) of everything a box draws."""
    xs, ys = [], []
    for node in group.walk():
        attrs = node.attrs
        if node.tag == "polygon":
            for point in attrs["points"].split():
                x, y = point.split(",")
                xs.append(float(x))
                ys.append(float(y))
        elif node.tag == "rect":
            xs += [float(attrs["x"]), float(attrs["x"]) + float(attrs["width"])]
            ys += [float(attrs["y"]), float(attrs["y"]) + float(attrs["height"])]
        elif node.tag == "circle":
            x, y = (float(v) for v in re.findall(r"[\d.]+", attrs["transform"]))
            xs += [x - float(attrs["r"]), x + float(attrs["r"])]
            ys += [y - float(attrs["r"]), y + float(attrs["r"])]
    return min(xs), min(ys), max(xs), max(ys)


def runs_into(line, area):
    """Does a drawn line have a point inside the area? Sampled, apart from the script's own arithmetic."""
    x1, y1, x2, y2 = (float(line.attrs[name]) for name in ("x1", "y1", "x2", "y2"))
    return any(area[0] < x1 + (x2 - x1) * t / 400 < area[2] and area[1] < y1 + (y2 - y1) * t / 400 < area[3]
               for t in range(401))


def view(svg):
    return [float(v) for v in svg.attrs["viewbox"].split()]


class PictureTests(unittest.TestCase):
    def page_of(self, data):
        code, page, errors = draw(data)
        self.assertEqual((code, errors), (0, []))
        return page

    def test_picture_is_the_first_closed_block(self):
        page = self.page_of(a_picture())
        found = Tree(page).root.find("details")
        self.assertEqual([d.find("summary")[0].text() for d in found], ["Step by step", "Details"])
        self.assertNotIn("open", found[0].attrs)
        self.assertEqual(len(found[0].find("svg")), 2)
        # Level 1 is the one of the page without a picture, and still fits a phone.
        plain = make_page(ask(TILES))[1]
        level = re.compile(r'<div class="level1">.*?</div>\n(?=<details>)', re.S)
        self.assertEqual(level.search(page)[0], level.search(plain)[0])
        self.assertLessEqual(level_one_bottom(page), 844)
        # Taking the picture's style and block away leaves the page without a picture.
        rest = re.sub(r"\n<style>\n\.pic\{.*?</style>", "", page, flags=re.S)
        rest = re.sub(r"<details>\n<summary>Step by step</summary>.*?</details>\n", "", rest, flags=re.S)
        self.assertEqual(rest, plain)

    def test_each_step_has_its_own_drawing(self):
        sections = drawn(a_picture()).find("section")
        self.assertEqual([len(s.find("svg")) for s in sections], [1, 1])
        for section, step in zip(sections, a_picture()["steps"]):
            self.assertEqual(section.find("h2")[0].text(), step["title"])
            self.assertIn(step["text"], section.text())
        before, after = (s.find("svg")[0] for s in sections)
        # Before: c is hidden, and with it its arrow; a to b moves.
        self.assertEqual([t.text() for t in before.find("text")], ["A", "B"])
        self.assertEqual([n.classes() for n in with_class(before, "arrow")], [["arrow", "on"]])
        self.assertEqual([n.classes()[1] for n in with_class(before, "node")], ["normal", "normal"])
        self.assertEqual([t.text() for t in after.find("text")], ["A", "B", "C"])
        self.assertEqual([n.classes() for n in with_class(after, "arrow")], [["arrow"], ["arrow"]])
        self.assertEqual([n.classes()[1] for n in with_class(after, "node")], ["bad", "new", "good"])
        # A state shows as a sign as well as a colour, each its own.
        signs = {n.classes()[1]: [m.attrs["d"] for m in with_class(n, "mark")] for n in with_class(after, "node")}
        self.assertEqual(len({tuple(v) for v in signs.values()}), 3)
        self.assertTrue(all(len(v) == 1 for v in signs.values()), signs)
        self.assertEqual(with_class(before, "mark"), [])
        # Every drawing says in words what it shows.
        self.assertEqual((before.attrs["role"], before.attrs["aria-label"]),
                         ("img", "Drawing. Boxes: A, B. Arrows: A to B (moving)."))
        self.assertEqual(after.attrs["aria-label"],
                         "Drawing. Boxes: A (bad), B (new), C (good). Arrows: A to B, B to C.")
        # Three shapes are three drawings.
        shapes = [tuple(len(p.attrs["points"].split()) for p in n.find("polygon")) for n in with_class(after, "node")]
        self.assertEqual(len(set(shapes)), 3)

    def test_page_without_a_picture_is_unchanged(self):
        code, page, errors = make_page(read(FIXTURE))
        self.assertEqual((code, errors), (0, []))
        self.assertEqual(hashlib.sha256(page.encode("utf-8")).hexdigest(), PAGE_WITHOUT_PICTURE)
        self.assertEqual(load_script().page(load_script().load(FIXTURE)[0]), page)

    def test_every_step_can_be_reached_without_a_script(self):
        steps = [a_step(name="Name %d" % k) for k in range(1, 7)]
        page = self.page_of(a_picture(steps=steps))
        root = Tree(page).root
        for node in root.walk():
            self.assertNotIn(node.tag, ("script", "img", "link", "iframe", "object", "embed", "image", "use"))
            for name, value in node.attrs.items():
                self.assertFalse(name.startswith("on") or name in ("src", "style", "tabindex"), name)
                if name == "href":
                    self.assertRegex(value, r"^#step[1-6]$")
        self.assertNotRegex(page, r"url\(|@import|@font-face")
        sections = root.find("section")[-6:]
        self.assertEqual([s.attrs["id"] for s in sections], ["step%d" % k for k in range(1, 7)])
        for here, section in enumerate(sections, 1):
            numbers = section.find("nav")[0].find("a")
            self.assertEqual([a.attrs["href"] for a in numbers], ["#step%d" % k for k in range(1, 7)])
            # Each number has its step's name, seen or read aloud.
            self.assertEqual([a.text() for a in numbers], ["%d Name %d" % (k, k) for k in range(1, 7)])
            self.assertEqual([a.attrs.get("aria-current") for a in numbers].index("step"), here - 1)
            move = {a.text().strip("\u2190\u2192 "): a.attrs["href"] for a in with_class(section, "move")[0].find("a")}
            expected = {"Back": "#step%d" % (here - 1), "Next": "#step%d" % (here + 1)}
            if here == 1:
                del expected["Back"]
            if here == 6:
                del expected["Next"]
            self.assertEqual(move, expected)
        # The first step shows at once; a followed link shows its step instead.
        css = root.find("style")[1].text()
        for rule in (".pic section{display:none;", ".pic section.s1{display:block}",
                     ".pic section:target{display:block}", ".pic:has(:target) section.s1:not(:target){display:none}"):
            self.assertIn(rule, css)
        self.assertEqual(sections[0].classes(), ["s1"])
        self.assertIn(".pic a:focus-visible{outline:", css)

    def test_reduced_motion_is_respected(self):
        css = Tree(self.page_of(a_picture())).root.find("style")[1].text()
        self.assertEqual(re.findall(r"animation:[^;}]+", css),
                         ["animation:move 0.8s linear infinite", "animation:none"])
        reduced = css.split("@media (prefers-reduced-motion:reduce){", 1)[1]
        self.assertIn(".arrow.on line{animation:none}", reduced)
        # Standing still, a moving arrow still differs from the others.
        self.assertIn(".arrow.on line{stroke:#1d4f91;stroke-width:3.5;stroke-dasharray:8 5;", css)

    def test_colours_of_text_reach_contrast(self):
        css = load_pictures().STYLE
        for pair in (("#1f1d1a", "#ffffff"), ("#ffffff", "#1f1d1a"), ("#5f5a52", "#f3ece2")):
            low, high = sorted(map(luminance, pair))
            self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5, pair)
        self.assertEqual(set(re.findall(r"(?<![-\w])color:(#\w+)", css)), {"#1f1d1a", "#ffffff", "#5f5a52"})
        self.assertIn(".draw text{font:700 13px system-ui,sans-serif;fill:#1f1d1a;", css)
        self.assertIn(".chip{fill:#ffffff;", css)

    def test_each_broken_picture_is_refused(self):
        def changed(*path_and_value):
            *path, value = path_and_value
            data = a_picture()
            here = data
            for key in path[:-1]:
                here = here[key]
            if value is Ellipsis:
                del here[path[-1]]
            else:
                here[path[-1]] = value
            return data

        def raw(old, new):
            return json.dumps(a_picture()).replace(old, new, 1).encode("utf-8")

        full = [box("n%d" % i, x, y) for i, (x, y) in enumerate(SPOTS)]
        ring = [{"from": full[i]["id"], "to": full[j]["id"]}
                for i, j in ((0, 1), (1, 0), (0, 3), (3, 0), (1, 2), (2, 1), (3, 4), (4, 3), (1, 3), (3, 1), (2, 4))]
        cases = [
            ("boxes: 8 entries, 1 to 7", changed("boxes", full[:8])),
            ("boxes: 0 entries", changed("boxes", [])),
            ("steps: 7 entries, 2 to 6", changed("steps", [a_step()] * 7)),
            ("steps: 1 entries", changed("steps", [a_step()])),
            ("arrows: 11 entries, 0 to 10", a_picture(boxes=full[:6], arrows=ring)),
            ("top level: unknown field 'title'", changed("title", "x")),
            ("boxes[0]: unknown field 'colour'", changed("boxes", 0, "colour", "red")),
            ("arrows[0]: unknown field 'label'", changed("arrows", 0, "label", "x")),
            ("steps[0]: unknown field 'badges'", changed("steps", 0, "badges", [])),
            ("boxes[1]: two boxes are on the spot x 0, y 0", changed("boxes", 1, "x", 0)),
            ("boxes[1].id: two boxes have the id 'a'", changed("boxes", 1, "id", "a")),
            ("boxes[0].x: must be 0, 1 or 2", changed("boxes", 0, "x", 3)),
            ("boxes[0].y: must be 0, 1 or 2", changed("boxes", 0, "y", -1)),
            ("boxes[0].x: must be 0, 1 or 2", changed("boxes", 0, "x", True)),
            ("boxes[0].x: must be 0, 1 or 2", changed("boxes", 0, "x", 1.0)),
            ("boxes[0].x: must be 0, 1 or 2", changed("boxes", 0, "x", "0")),
            ("boxes[0].label: 15 characters, at most 14", changed("boxes", 0, "label", "x" * 15)),
            ("steps[0].name: 13 characters, at most 12", changed("steps", 0, "name", "x" * 13)),
            ("steps[0].title: 9 words, at most 8", changed("steps", 0, "title", many(9))),
            ("steps[0].text: 31 words, at most 30", changed("steps", 0, "text", many(31))),
            ("boxes[0].shape: must be one of", changed("boxes", 0, "shape", "person")),
            ("boxes[0].shape: must be one of", changed("boxes", 0, "shape", ["box"])),
            ("arrows[0].from: unknown box 'z'", changed("arrows", 0, "from", "z")),
            ("arrows[0].to: unknown box 'z'", changed("arrows", 0, "to", "z")),
            ("arrows[0].to: must be a string", changed("arrows", 0, "to", 1)),
            ("arrows[1]: a second arrow from 'a' to 'b'", changed("arrows", 1, {"from": "a", "to": "b"})),
            ("arrows[0]: an arrow goes from the box 'a' to itself", changed("arrows", 0, "to", "a")),
            ("steps[0].states: unknown box 'C'", changed("steps", 0, "states", {"C": "new"})),
            ("steps[0].states: the state of 'a' must be one of", changed("steps", 0, "states", {"a": "old"})),
            ("steps[0].states: the state of 'a' must be one of", changed("steps", 0, "states", {"a": 1})),
            ("steps[0].states: must be an object", changed("steps", 0, "states", [])),
            ("steps[0].active: unknown box 'z'", changed("steps", 0, "active", [["a", "z"]])),
            ("steps[0].active: no arrow from 'b' to 'a'", changed("steps", 0, "active", [["b", "a"]])),
            ("steps[0].active: the arrow from 'b' to 'c' has a hidden end",
             changed("steps", 0, "active", [["b", "c"]])),
            ("steps[0].active: must be a list", changed("steps", 0, "active", "a")),
            ("steps[0].active: an entry must be [from, to]", changed("steps", 0, "active", ["ab"])),
            ("steps[0].active: an entry must be [from, to]", changed("steps", 0, "active", [["a"]])),
            ("top level: must be an object", []),
            ("boxes: must be a list", changed("boxes", "a")),
            ("arrows: must be a list", changed("arrows", {})),
            ("steps: must be a list", changed("steps", "ab")),
            ("boxes[0]: must be an object", changed("boxes", 0, "a")),
            ("arrows[0]: must be an object", changed("arrows", 0, ["a", "b"])),
            ("steps[0]: must be an object", changed("steps", 0, None)),
        ]
        cases += [("top level: missing field %s" % key, changed(key, ...)) for key in ("boxes", "arrows", "steps")]
        cases += [("boxes[0]: missing field %s" % k, changed("boxes", 0, k, ...)) for k in ("id", "label", "x", "y")]
        cases += [("arrows[0]: missing field %s" % k, changed("arrows", 0, k, ...)) for k in ("from", "to")]
        cases += [("steps[0]: missing field %s" % k, changed("steps", 0, k, ...)) for k in ("name", "title", "text")]
        for where, path in (("boxes[0].id", ("boxes", 0, "id")), ("boxes[0].label", ("boxes", 0, "label")),
                            ("steps[0].name", ("steps", 0, "name")), ("steps[0].title", ("steps", 0, "title")),
                            ("steps[0].text", ("steps", 0, "text"))):
            cases.append((where + ": is empty", changed(*path, "")))
            cases.append((where + ": is empty", changed(*path, " \x00\t")))
            cases.append((where + ": must be a string", changed(*path, ["x"])))
        cases = [(needle, json.dumps(data).encode("utf-8")) for needle, data in cases]
        cases += [
            ("file: is not strict JSON (NaN)", raw('"x": 0', '"x": NaN')),
            ("file: is not strict JSON (Infinity)", raw('"x": 0', '"x": Infinity')),
            ("file: is not strict JSON (line 1)", raw("}", "},")),
            ("file: is not strict JSON", b""),
            ("file: is not strict JSON", raw('"x": 0', '"x": ' + "1" * 5000)),
            ("file: repeated key 'x'", raw('"x": 0', '"x": 0, "x": 0')),
            ("file: repeated key 'c'", raw('"c": "hidden"', '"c": "hidden", "c": "new"')),
            ("file: is nested too deeply", b"[" * 100000 + b"]" * 100000),
            ("file: is not UTF-8", raw('"A"', '"A"').replace(b'"A"', b'"\xff"')),
            ("file: cannot be read", False),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            source, out, picture = (os.path.join(tmp, name) for name in ("ask.md", "page.html", "steps.json"))
            for path, text in ((source, ask()), (out, "old")):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            for needle, content in cases:
                with self.subTest(needle, content=(content or b"")[:80]):
                    if content is False:
                        os.remove(picture)
                    else:
                        with open(picture, "wb") as fh:
                            fh.write(content)
                    code, printed, errors = run_html(source, "-o", out, "--picture", picture)
                    self.assertEqual((code, printed, len(errors)), (1, "", 1), errors)
                    self.assertTrue(errors[0].startswith("picture: "), errors)
                    self.assertIn(needle, errors[0])
                    self.assertEqual(read(out), "old")
            self.assertEqual(sorted(os.listdir(tmp)), ["ask.md", "page.html"])
        self.assertEqual(draw(None, content=False)[:2], (1, None))

    def test_a_box_never_shown_with_both_ends_blocks_no_arrow(self):
        def picture(*hidden):
            return {"boxes": [box("a", 0, 0), box("b", 1, 1), box("c", 2, 2)], "arrows": [{"from": "a", "to": "c"}],
                    "steps": [a_step(states={name: "hidden"} if name else {}) for name in hidden]}

        for hidden in (("b", "b"), ("b", "a"), ("c", "b")):
            with self.subTest(hidden):
                self.assertEqual(len(drawn(picture(*hidden)).find("svg")), 2)
        for hidden in (("b", ""), ("", "a")):
            with self.subTest(hidden), self.assertRaises(ValueError):
                drawn(picture(*hidden))
        self.assertIn("at least one step shows both ends", " ".join(read(PICTURE_REFERENCE).split()))

    def test_seven_boxes_and_six_steps_pass(self):
        boxes = [box("n%d" % i, x, y) for i, (x, y) in enumerate(SPOTS[:7])]
        boxes[0]["label"] = "x" * 14
        arrows = [{"from": "n%d" % i, "to": "n%d" % j}
                  for i, j in ((0, 1), (1, 0), (0, 3), (3, 0), (1, 2), (2, 1), (3, 4), (4, 3), (1, 4), (4, 1))]
        step = a_step(name="x" * 12, title=many(8), text=many(30))
        page = self.page_of({"boxes": boxes, "arrows": arrows, "steps": [step] * 6})
        self.assertEqual(len(Tree(page).root.find("svg")), 6)
        self.page_of({"boxes": boxes[:1], "arrows": [], "steps": [a_step()] * 2})
        code, page, errors = draw(None, content=b"\xef\xbb\xbf" + json.dumps(a_picture()).encode("utf-8"))
        self.assertEqual((code, errors), (0, []))

    def test_nothing_overlaps_on_any_seven_spots(self):
        module = load_pictures()
        choices = list(itertools.combinations(SPOTS, 7))
        self.assertEqual(len(choices), 36)
        for spots in choices:
            boxes = [box("n%d" % i, x, y, label=WIDEST[i], shape=("box", "document", "store")[i % 3])
                     for i, (x, y) in enumerate(spots)]
            steps = [a_step(states={"n%d" % i: ("new", "good", "bad")[i % 3] for i in range(7)})] * 2
            svg = drawn({"boxes": boxes, "arrows": [], "steps": steps}).find("svg")[0]
            _, _, wide, high = view(svg)
            areas = [extent(group) for group in with_class(svg, "node")]
            self.assertEqual(len(areas), 7)
            for area in areas:
                self.assertTrue(area[0] >= 0 and area[1] >= 0 and area[2] <= wide and area[3] <= high, (spots, area))
            for a, b in itertools.combinations(areas, 2):
                self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3], (spots, a, b))
            # Each line of a label stays in its frame: by its fitted length, else by its estimated width.
            for group in with_class(svg, "node"):
                frame = float(group.find("rect")[0].attrs["width"])
                lines = group.find("text")
                self.assertIn(len(lines), (1, 2))
                for text in lines:
                    length = float(text.attrs.get("textlength", 0)) or module.width(text.text())
                    self.assertLessEqual(length, frame - 7.9, text.text())
                    # A bold W is at most about 1.11 of the type size wide, and an M less.
                    if set(text.text()) <= set("WM"):
                        self.assertLessEqual(len(text.text()) * 13 * 1.11, frame + 0.5, text.text())
                self.assertEqual("".join(t.text() for t in lines).replace(" ", ""),
                                 next(b["label"] for b, g in zip(boxes, with_class(svg, "node")) if g is group)
                                 .replace(" ", ""))
        self.assertEqual(module.wrap("Clerk checks"), ["Clerk", "checks"])
        self.assertEqual(module.wrap("Coder"), ["Coder"])
        # A label of one long word is never cut between a letter and its mark.
        for pair in ("\u0e01\u0e33", "\u0905\u093f"):
            self.assertEqual([line[0] for line in module.wrap(pair * 7)], [pair[0]] * 2)

    def test_arrow_through_a_box_is_refused(self):
        rows = [[(x, y) for x in range(3)] for y in range(3)]
        lines = rows + [list(column) for column in zip(*rows)] + [[(0, 0), (1, 1), (2, 2)], [(2, 0), (1, 1), (0, 2)]]
        for first, middle, last in lines:
            for start, end in ((first, last), (last, first)):
                data = {"boxes": [box("from", *start), box("mid", *middle), box("to", *end)],
                        "arrows": [{"from": "from", "to": "to"}], "steps": [a_step()] * 2}
                with self.subTest((start, end)):
                    with self.assertRaises(ValueError) as caught:
                        drawn(data)
                    self.assertEqual(str(caught.exception), "picture: arrows[0]: the arrow from 'from' to 'to' runs "
                                     "through the box 'mid'; choose another spot for one of them")
        code, page, errors = draw(data)
        self.assertEqual((code, page, len(errors)), (1, None, 1), errors)
        # Neighbours, straight or diagonal, are always joined, both ways, whatever stands around them; and no
        # accepted arrow is drawn through another box.
        for start, end in itertools.permutations(SPOTS, 2):
            near = max(abs(start[0] - end[0]), abs(start[1] - end[1])) == 1
            for third in [spot for spot in SPOTS if spot not in (start, end)]:
                data = {"boxes": [box("a", *start, label="W" * 14), box("b", *end, label="W" * 14),
                                  box("c", *third, label="W" * 14)],
                        "arrows": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}], "steps": [a_step()] * 2}
                try:
                    svg = drawn(data).find("svg")[0]
                except ValueError:
                    self.assertFalse(near, (start, end, third))
                    continue
                other = extent(with_class(svg, "node")[2])
                for line in svg.find("line"):
                    self.assertFalse(runs_into(line, other), (start, end, third))
                    ends = [float(line.attrs[name]) for name in ("x1", "y1", "x2", "y2")]
                    self.assertGreater(math.dist(ends[:2], ends[2:]), 20, (start, end))
                    _, _, wide, high = view(svg)
                    self.assertTrue(0 <= min(ends[0::2]) and max(ends[0::2]) <= wide, ends)
                    self.assertTrue(0 <= min(ends[1::2]) and max(ends[1::2]) <= high, ends)

    def test_text_is_readable_on_a_phone(self):
        page = self.page_of(a_picture())
        plain, css = (node.text() for node in Tree(page).root.find("style"))
        rules = dict(css_rules(plain))
        room = 390 - 2 * sides(rules["body"]["padding"])[1]
        picture = dict(css_rules(re.sub(r"@keyframes[^{]*\{[^{}]*\{[^{}]*\}\}", "", css)))
        self.assertEqual((picture[".draw"]["width"], picture[".draw"]["height"]), ("100%", "auto"))
        room -= 2 * px(picture[".draw"]["border"].split()[0])
        # Nothing around the drawing takes room from its sides.
        for selector in (".pic", ".pic section"):
            self.assertIn(picture[selector].get("margin", "0").split()[-1], ("0", "auto"))
            self.assertNotIn("padding", picture[selector])
        self.assertNotIn("padding", rules.get("details", {}))
        size = float(re.search(r"(\d+)px", picture[".draw text"]["font"])[1])
        for svg in Tree(page).root.find("svg"):
            self.assertGreaterEqual(size * room / view(svg)[2], 11)
            self.assertEqual([n for n in svg.walk() if "font-size" in n.attrs], [])

    def test_text_is_escaped(self):
        odd = '<b>&"\'</b>'
        data = a_picture()
        data["boxes"][0].update(id=odd, label=odd + "\x1b\u202e\ud800\x00")
        data["arrows"][0]["from"] = odd
        for step in data["steps"]:
            step.update(name=odd, title=odd + "\x1b", text="</details><script>x()</script>\x07\n" + odd)
        data["steps"][0]["active"] = [[odd, "b"]]
        data["steps"][1]["states"] = {odd: "bad"}
        page = self.page_of(data)
        root = Tree(page).root
        self.assertEqual((root.find("b"), root.find("script"), len(root.find("details"))), ([], [], 2))
        for bad in ("\x1b", "\u202e", "\x00", "\x07"):
            self.assertNotIn(bad, page)
        first = root.find("section")[-2]
        self.assertEqual("".join(t.text() for t in with_class(first, "node")[0].find("text")), odd)
        self.assertEqual(first.find("h2")[0].text(), odd)
        self.assertEqual(first.find("p")[0].text(), "</details><script>x()</script> " + odd)
        self.assertEqual(first.find("a")[0].text(), "1 " + odd)
        self.assertIn(odd + " to B (moving)", first.find("svg")[0].attrs["aria-label"])
        # An id is never written, so it cannot become an id, a class or a selector of the page.
        data = a_picture()
        for name, part in zip(("zz-first", "zz-second", "zz-third"), data["boxes"]):
            part["id"], part["label"] = name, "L"
        data.update(arrows=[{"from": "zz-first", "to": "zz-second"}],
                    steps=[a_step(states={"zz-third": "new"}, active=[["zz-first", "zz-second"]])] * 2)
        self.assertNotIn("zz-", self.page_of(data))
        # A name from the file is quoted in the one line of a refusal.
        data["boxes"][0]["id"] = "a\nb\x1b[2J"
        code, page, errors = draw(data)
        self.assertEqual((code, page, len(errors)), (1, None, 1), errors)
        self.assertNotIn("\x1b", errors[0])

    def test_picture_option_is_only_for_html_and_never_the_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, picture = os.path.join(tmp, "ask.md"), os.path.join(tmp, "steps.json")
            for path, text in ((source, ask()), (picture, json.dumps(a_picture()))):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            for command in ("lint", "text"):
                proc = subprocess.run([sys.executable, "-B", SCRIPT, command, source, "--picture", picture],
                                      capture_output=True, text=True)
                self.assertEqual((proc.returncode, proc.stdout), (2, ""))
                self.assertIn("--picture is only for html", proc.stderr)
            self.assertEqual(run_html(source, "-o", picture, "--picture", picture),
                             (1, "", ["output: is the picture file"]))
            self.assertEqual(json.loads(read(picture)), a_picture())
            # Started from another folder, without -B: the module is found and no __pycache__ appears.
            env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
            # A copy of the two scripts, because the checkout may already hold a __pycache__ (CI compiles first).
            scripts = os.path.join(tmp, "scripts")
            os.mkdir(scripts)
            for name in ("ask_page.py", "step_picture.py"):
                shutil.copy(os.path.join(SKILL, "scripts", name), scripts)
            proc = subprocess.run([sys.executable, os.path.join("scripts", "ask_page.py"), "html", "ask.md", "-o",
                                   "p.html", "--picture", "steps.json"], cwd=tmp, env=env, capture_output=True,
                                  text=True)
            self.assertEqual((proc.returncode, proc.stderr), (0, ""))
            self.assertFalse(os.path.exists(os.path.join(scripts, "__pycache__")))

    def test_skill_says_when_a_picture_helps(self):
        text = " ".join(read(SKILL, "SKILL.md").split())
        for needle in ("A step-by-step picture is optional, for plans and new designs only, and never required for a "
                       "card.", "references/step-picture.md", "--picture <steps.json>"):
            self.assertIn(needle, text)

    def test_reference_and_script_agree(self):
        module = load_pictures()
        text = read(PICTURE_REFERENCE)
        rows = {(where, field): (required, value) for where, field, required, value in re.findall(
            r"^\| (\w+) \| (`[^|]+?) \| (yes|no) \| (.*?) \|$", text, re.M)}
        fields = {("top", "`boxes`"), ("top", "`arrows`"), ("top", "`steps`"), ("box", "`id`"), ("box", "`label`"),
                  ("box", "`x`, `y`"), ("box", "`shape`"), ("arrow", "`from`, `to`"), ("step", "`name`"),
                  ("step", "`title`"), ("step", "`text`"), ("step", "`states`"), ("step", "`active`")}
        self.assertEqual(set(rows), fields)
        self.assertEqual({key for key, row in rows.items() if row[0] == "no"},
                         {("box", "`shape`"), ("step", "`states`"), ("step", "`active`")})
        for key, limit in (("boxes", module.BOXES), ("arrows", module.ARROWS), ("steps", module.STEPS)):
            self.assertIn("%d to %d" % limit, rows["top", "`%s`" % key][1])
        for key, limit in ((("box", "`label`"), "%d characters" % module.LABEL_LIMIT),
                           (("step", "`name`"), "%d characters" % module.NAME_LIMIT),
                           (("step", "`title`"), "%d words" % module.TITLE_LIMIT),
                           (("step", "`text`"), "%d words" % module.TEXT_LIMIT)):
            self.assertIn("at most " + limit, rows[key][1])
        self.assertEqual(re.findall(r"`(\w+)`", rows["box", "`shape`"][1]), list(module.SHAPES))
        self.assertEqual(re.findall(r"`(\w+)`", rows["step", "`states`"][1]), list(module.STATES))
        self.assertEqual(module.SPOTS, (0, 1, 2))
        self.assertIn("each 0, 1 or 2", rows["box", "`x`, `y`"][1])
        self.assertEqual(re.findall(r"^\| `(\w+)` \|", text.split("## States", 1)[1], re.M), list(module.STATES))
        example = json.loads(text.split("```json\n", 1)[1].split("\n```", 1)[0])
        page = self.page_of(example)
        self.assertEqual(len(Tree(page).root.find("svg")), len(example["steps"]))


class ReleaseTests(unittest.TestCase):
    def test_every_list_names_the_new_skill(self):
        does = "a short message or a one-screen page"
        texts = {}
        for folder in (".claude-plugin", os.path.join(".github", "plugin")):
            texts[folder + " plugin.json"] = json.loads(read(PLUGIN, folder, "plugin.json"))["description"]
            plugins = json.loads(read(REPO, folder, "marketplace.json"))["plugins"]
            texts[folder + " marketplace.json"] = next(p for p in plugins if p["name"] == "living-process")["description"]
        readme = read(PLUGIN, "README.md")
        texts["plugin README"] = next(ln for ln in readme.split("\n\n## Skills\n", 1)[1].split("\n- ")
                                      if ln.startswith("**`ask-owner`**"))
        row = next(ln for ln in read(REPO, "README.md").split("\n") if ln.startswith("| [`living-process`]"))
        self.assertIn("`ask-owner`", row.split("|")[2])
        texts["root README row"] = row.split("|")[3]
        verification = os.path.join(REPO, ".github", "verification")
        areas = json.loads(read(verification, "manifest.json"))["areas"]
        texts["area summary"] = next(a for a in areas if a["name"] == "plugin-living-process")["summary"]
        page = read(verification, "features", "plugin-living-process.md")
        texts["area page intro"] = page.split("## Sub-features", 1)[0]
        texts["area page skill list"] = next(ln for ln in page.split("\n") if ln.startswith("- ask-owner:"))
        for name, text in texts.items():
            with self.subTest(name):
                self.assertIn("ask-owner", text)
                self.assertIn(does, " ".join(text.split()))

    def test_changelog_entry_of_0_6_0(self):
        text = read(REPO, "CHANGELOG.md").split("## [Unreleased]", 1)[1].split("\n## ", 1)[0]
        entries = [" ".join(e.split()) for e in re.split(r"\n(?=- |### )", text) if "plan 58" in e]
        self.assertEqual(len(entries), 1)
        for needle in ("plan 58", "`living-process` 0.6.0", "`ask-owner`", "`lint`", "`text`", "`html`",
                       "Could a script do this?"):
            with self.subTest(needle):
                self.assertIn(needle, entries[0])

    def test_picture_is_named_in_readme_and_changelog(self):
        readme = read(PLUGIN, "README.md").split("\n## Skills\n", 1)[1]
        self.assertIn("--picture", next(e for e in readme.split("\n- ") if e.startswith("**`ask-owner`**")))
        text = read(REPO, "CHANGELOG.md").split("## [Unreleased]", 1)[1].split("\n## ", 1)[0]
        entry = next(e for e in re.split(r"\n(?=- |### )", text) if "plan 58" in e)
        self.assertIn("--picture <steps.json>", " ".join(entry.split()))


if __name__ == "__main__":
    unittest.main()
