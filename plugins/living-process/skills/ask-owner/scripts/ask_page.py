#!/usr/bin/env python3
"""Check an ask (one question to a person) and turn it into a short chat message or a one-file page.

    ask_page.py lint <ask.md>   # exit 0 and print nothing, or exit 1 with one line per broken rule
    ask_page.py text <ask.md>   # print the chat message; refuses what lint refuses
    ask_page.py html <ask.md> [-o <page.html>] [--picture <steps.json>]
                                                # write the page and print its path; refuses what lint refuses

Standard library only, Python 3.12+. Reads the files it is given and makes no network call. Only `html`
writes a file: the page at -o/--out, or in a new temporary folder.
"""

import argparse
import math
import os
import re
import sys
import tempfile
import unicodedata
from html import escape

KINDS = ("plan", "card", "scope", "money", "security", "merge", "other")
REQUIRED_KEYS = ("ask", "kind", "title", "recommended")
OPTIONAL_KEYS = ("cost_usd", "risk", "risk_note", "scope")
CHOICES = {"kind": KINDS, "risk": ("low", "medium", "high"), "scope": ("inside", "outside", "new")}
SECTIONS = ("Problem", "Context", "Options", "Why", "Details")
WORD_LIMITS = {"Problem": 40, "Context": 40, "Why": 25}
CONSEQUENCE_LIMIT = 25
LEVEL_1_LIMIT = 150
MIN_OPTIONS, MAX_OPTIONS = 2, 4
DASH = " \u2014 "

# A phone first: one column, 390 px wide. tests/test_living_process_ask.py estimates the height of level 1
# from these rules, so keep the selectors to one tag or one class.
STYLE = """
*{box-sizing:border-box}
body{margin:0;padding:10px;background:#f3ece2;color:#1f1d1a;font-family:system-ui,sans-serif;font-size:15px;line-height:1.4;overflow-wrap:anywhere}
main{margin:0 auto;max-width:480px}
h1{margin:0 0 8px;padding:0;font-size:19px;line-height:1.25}
h2{margin:0;padding:0;font-size:14px}
p{margin:0;padding:0}
ul{margin:0;padding:0;list-style:none}
ol{margin:0;padding:0;list-style:none}
li{margin:0;padding:0}
.box{margin:0 0 8px;padding:6px 10px;border:2px solid #1f1d1a;border-radius:12px;box-shadow:3px 3px 0 #1f1d1a;background:#fbf8f3}
.problem{background:#f6d9d4}
.context{background:#d9e5f5}
.decision{background:#d6ead0}
.tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin:6px 0 0}
.tile{padding:3px 6px;border:1px solid #1f1d1a;border-radius:8px;background:#ffffff;font-size:14px;line-height:1.3}
.value{font-weight:700}
.opts{display:grid;gap:5px;margin:4px 0 0}
.opt{padding:3px 8px;border:1px solid #1f1d1a;border-radius:8px;background:#ffffff}
.rec{border:3px solid #2f612a}
.mark{color:#2f612a;font-weight:700;font-size:14px}
.why{margin:6px 0 0}
details{margin:8px 0 0}
summary{padding:10px 12px;border:2px solid #1f1d1a;border-radius:12px;background:#fbf8f3;font-weight:700;cursor:pointer}
summary:focus-visible{outline:3px solid #1d4f91;outline-offset:2px}
.text{margin:8px 4px 0;white-space:pre-wrap}
pre{margin:8px 4px 0;padding:8px;border:1px solid #1f1d1a;border-radius:8px;background:#ffffff;font-size:14px;white-space:pre-wrap}
a{color:#1d4f91}
@media (min-width:900px){
main{max-width:880px}
.level1{display:grid;grid-template-columns:1fr 1fr;column-gap:14px}
h1{grid-column:1/-1}
.decision{grid-column:1/-1}
}
"""
LINK = re.compile(r"\[([^\[\]]*)\]\(((?:[^()]|\([^()]*\))*)\)")
FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")


def words(text):
    return len(text.split())


def read_ask(path):
    """(header lines, body lines), or raise ValueError saying why the file is no ask."""
    try:
        with open(path, "rb") as fh:
            text = fh.read().decode("utf-8-sig")
    except OSError as exc:
        raise ValueError("file: cannot be read (%s)" % exc.strerror) from None
    except UnicodeDecodeError:
        raise ValueError("file: is not UTF-8") from None
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    marks = [i for i, line in enumerate(lines) if line.rstrip() == "---"]
    if len(marks) < 2 or marks[0] != 0:
        raise ValueError("header: the file must start with a header between two --- lines")
    return lines[1:marks[1]], lines[marks[1] + 1:]


def parse_header(lines, problems):
    header = {}
    for number, line in enumerate(lines, 2):
        if not line.strip():
            continue
        key, colon, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if not colon:
            problems.append("header: line %d is not `key: value`" % number)
        elif key not in REQUIRED_KEYS + OPTIONAL_KEYS:
            problems.append("header: unknown key %s" % ascii(key))
        elif key in header:
            problems.append("header: key %s is repeated" % ascii(key))
        else:
            # "# " starts a comment. A title is kept whole, and "#12" is not a comment anywhere.
            header[key] = value if key == "title" else re.split(r"(?:^|\s+)#(?:\s|$)", value)[0]
    return header


def check_header(header, problems):
    for key in REQUIRED_KEYS:
        if not header.get(key):
            problems.append("header: %s is missing" % key)
    for key, allowed in CHOICES.items():
        if key in header and header[key] not in allowed and (header[key] or key not in REQUIRED_KEYS):
            problems.append("header: %s must be one of %s" % (key, ", ".join(allowed)))
    if "cost_usd" in header:
        try:
            cost = float(header["cost_usd"])
        except ValueError:
            cost = -1.0
        if not (math.isfinite(cost) and cost >= 0):
            problems.append("header: cost_usd must be a number of 0 or more")
    if "risk_note" in header:
        if not header["risk_note"]:
            problems.append("header: risk_note is empty")
        if "risk" not in header:
            problems.append("header: risk_note needs risk")


def parse_sections(lines, problems):
    """{section name: its lines}. Everything after `## Details` belongs to it."""
    found, order, current = {}, [], None
    for line in lines:
        heading = re.match(r"##\s+(.*?)\s*$", line)
        name = heading.group(1) if heading else None
        # A section still unseen after Details means that Details stands too early.
        if heading and (current != "Details" or (name in SECTIONS and name not in found)):
            current = name
            if name not in SECTIONS:
                problems.append("body: unknown section %s" % ascii(name))
            elif name in found:
                problems.append("%s: section is repeated" % name)
                current = None
            else:
                found[name] = []
                order.append(name)
        elif current in found:
            found[current].append(line)
        elif current is None and not order and line.strip():
            problems.append("body: text before the first section")
            order.append(None)
    for name in SECTIONS:
        if name not in found:
            problems.append("%s: section is missing" % name)
        elif not "".join(found[name]).strip():
            problems.append("%s: section is empty" % name)
    known = [name for name in order if name]
    if known != sorted(known, key=SECTIONS.index):
        problems.append("sections: the order must be %s" % ", ".join(SECTIONS))
    return found


def parse_options(lines, problems):
    """[(number, label, consequence)] of the numbered lines."""
    options = []
    for line in filter(str.strip, lines):
        match = re.match(r"\s*([0-9]+)\.\s+(.*?)\s*$", line)
        if not match:
            problems.append("Options: a line is not `number. label \u2014 consequence`")
            continue
        number, rest = match.groups()
        label, dash, consequence = rest.partition(DASH)
        if not (dash and label.strip() and consequence.strip()):
            problems.append("Options: option %s is not `label \u2014 consequence`" % number)
            label, consequence = rest, ""
        options.append((number, label.strip(), consequence.strip()))
    return options


def load(path):
    """(ask, problems). The ask is usable only when there are no problems."""
    try:
        header_lines, body_lines = read_ask(path)
    except ValueError as exc:
        return None, [str(exc)]
    problems = []
    header = parse_header(header_lines, problems)
    check_header(header, problems)
    sections = parse_sections(body_lines, problems)
    text = {name: " ".join(" ".join(sections.get(name, [])).split()) for name in WORD_LIMITS}
    for name, limit in WORD_LIMITS.items():
        if words(text[name]) > limit:
            problems.append("%s: %d words, at most %d" % (name, words(text[name]), limit))

    options = parse_options(sections.get("Options", []), problems)
    if "".join(sections.get("Options", [])).strip():
        if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
            problems.append("Options: %d options, %d to %d are allowed" % (len(options), MIN_OPTIONS, MAX_OPTIONS))
        numbers = [number for number, _, _ in options]
        if numbers != [str(i) for i in range(1, len(numbers) + 1)]:
            problems.append("Options: the numbers must run 1, 2, 3")
        if header.get("recommended") and header["recommended"] not in numbers:
            problems.append("header: recommended is not the number of an option")
        for number, _, consequence in options:
            if words(consequence) > CONSEQUENCE_LIMIT:
                problems.append("Options: the consequence of option %s has %d words, at most %d"
                                % (number, words(consequence), CONSEQUENCE_LIMIT))

    level_1 = [header.get("title", ""), header.get("risk_note", "")] + list(text.values())
    level_1 += [part for _, label, consequence in options for part in (label, consequence)]
    total = sum(map(words, level_1))
    if total > LEVEL_1_LIMIT:
        problems.append("level 1: %d words, at most %d" % (total, LEVEL_1_LIMIT))
    return {"header": header, "text": text, "options": options, "details": sections.get("Details", [])}, problems


def message(ask):
    """The chat message as Markdown: at most 15 lines."""
    header, text = ask["header"], ask["text"]
    tiles = []
    if "cost_usd" in header:
        tiles.append("Cost: $%s" % header["cost_usd"])
    if "risk" in header:
        note = " (%s)" % header["risk_note"] if "risk_note" in header else ""
        tiles.append("Risk: " + header["risk"] + note)
    if "scope" in header:
        tiles.append("Scope: " + header["scope"])
    lines = ["**%s**" % header["title"], "", "**Problem:** " + text["Problem"], "",
             "**Context:** " + text["Context"], ""]
    if tiles:
        lines += [" | ".join(tiles), ""]
    lines.append("**Your decision**")
    for number, label, consequence in ask["options"]:
        mark = " **(recommended)**" if number == header["recommended"] else ""
        lines.append(number + ". " + label + DASH + consequence + mark)
    lines += ["", "**Why:** " + text["Why"]]
    # Control characters from the file must not reach a terminal or a chat.
    return "\n".join("".join(c for c in " ".join(line.split()) if unicodedata.category(c) != "Cc")
                     for line in lines)


def clean(text):
    """Text from the ask, safe inside the page: no control characters but line breaks and tabs, no markup."""
    return escape("".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc"))


def safe_address(address):
    """https://, http:// or a relative path. A browser reads \\ as / and drops some characters, so none pass."""
    if not address or any(c == "\\" or c.isspace() or unicodedata.category(c)[0] == "C" for c in address):
        return False
    if address.lower().startswith(("https://", "http://")):
        return True
    return ":" not in address and not address.startswith("//")


def linked(text):
    """Prose of Details as HTML: a Markdown link with a safe address is a link, all else stays as typed."""
    out, done = [], 0
    for match in LINK.finditer(text):
        label, address = match.groups()
        if safe_address(address):
            out += [clean(text[done:match.start()]),
                    '<a href="%s">%s</a>' % (escape(address), clean(label.strip() or address))]
            done = match.end()
    return "".join(out) + clean(text[done:])


def blocks(lines):
    """[(heading, [(is code, text)])] of Details: one block per `### ` heading outside fenced code."""
    found = [("Details", [(False, [])])]
    fence = None
    for line in lines:
        parts = found[-1][1]
        mark = FENCE.match(line)
        if fence:
            if mark and mark[1].startswith(fence) and not line[mark.end():].strip():
                fence = None
                parts.append((False, []))
            else:
                parts[-1][1].append(line)
        elif mark:
            fence = mark[1]
            parts.append((True, []))
        elif line.startswith("### "):
            found.append((line[4:].strip() or "Details", [(False, [])]))
        else:
            parts[-1][1].append(line)
    result = []
    for number, (heading, parts) in enumerate(found):
        texts = []
        for code, content in parts:
            text = "\n".join(content)
            if text.strip():
                # Blank lines around a part go; the indent of its first line stays.
                texts.append((code, text if code else re.sub(r"\A(?:[ \t]*\n)+", "", text).rstrip()))
        # Text before the first heading is a block of its own only when there is some.
        if number or texts:
            result.append((heading, texts))
    return result


def picture_module():
    """step_picture.py from the folder of this script, wherever the script is started from."""
    folder, keep = os.path.dirname(os.path.realpath(__file__)), sys.dont_write_bytecode
    sys.path.insert(0, folder)
    sys.dont_write_bytecode = True      # no __pycache__ in the installed skill
    try:
        import step_picture
    finally:
        sys.path.remove(folder)
        sys.dont_write_bytecode = keep
    return step_picture


def page(ask, picture=None):
    """The whole page: level 1 open, then the picture if there is one and one closed block per Details heading.
    No script, nothing loaded."""
    header, text = ask["header"], ask["text"]
    tiles = [(name, value, note) for key, name, value, note in (
        ("cost_usd", "Cost", "$%s" % header.get("cost_usd"), ""),
        ("risk", "Risk", header.get("risk"), header.get("risk_note", "")),
        ("scope", "Scope", header.get("scope"), "")) if key in header]
    # No lang attribute: an ask may be written in any language.
    out = ["<!DOCTYPE html>", "<html>", "<head>", '<meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           "<title>%s</title>" % clean(header["title"]), "<style>%s</style>" % STYLE]
    if picture:
        steps = picture_module()
        out.append("<style>%s</style>" % steps.STYLE)
    out += ["</head>", "<body>", "<main>", '<div class="level1">', "<h1>%s</h1>" % clean(header["title"]),
           '<section class="box problem">', "<h2>Problem</h2>", "<p>%s</p>" % clean(text["Problem"]), "</section>",
           '<section class="box context">', "<h2>Context</h2>", "<p>%s</p>" % clean(text["Context"])]
    if tiles:
        out.append('<ul class="tiles">')
        for name, value, note in tiles:
            note = "<p>%s</p>" % clean(note) if note else ""
            out.append('<li class="tile"><p>%s</p><p class="value">%s</p>%s</li>' % (name, clean(value), note))
        out.append("</ul>")
    out += ["</section>", '<section class="box decision">', "<h2>Your decision</h2>", '<ol class="opts">']
    for number, label, consequence in ask["options"]:
        recommended = number == header["recommended"]
        mark = '<p class="mark">Recommended</p>' if recommended else ""
        out.append('<li class="opt%s">%s<p><strong>%s. %s</strong>%s%s</p></li>'
                   % (" rec" if recommended else "", mark, number, clean(label), DASH, clean(consequence)))
    out += ["</ol>", '<p class="why"><strong>Why:</strong> %s</p>' % clean(text["Why"]), "</section>", "</div>"]
    if picture:
        out += steps.block(picture)
    for heading, parts in blocks(ask["details"]):
        out += ["<details>", "<summary>%s</summary>" % clean(heading)]
        for code, part in parts:
            # A newline right after <pre> is dropped by the browser, so one is added for it to drop.
            out.append("<pre>\n%s</pre>" % clean(part) if code else '<div class="text">%s</div>' % linked(part))
        out.append("</details>")
    return "\n".join(out + ["</main>", "</body>", "</html>"]) + "\n"


def save(ask_path, content, out, picture_path=None):
    """Write the page and return its path. The old page stays whole unless the new one is complete."""
    made = None
    if out is None:
        made = tempfile.mkdtemp(prefix="ask-")
        out = os.path.join(made, "ask.html")
    if os.path.isdir(out):
        raise ValueError("output: is a folder")
    if not os.path.isdir(os.path.dirname(out) or "."):
        raise ValueError("output: its folder does not exist")
    if os.path.exists(out):
        # samefile also sees through a symlink, a hard link and another spelling of the path.
        if os.path.samefile(ask_path, out):
            raise ValueError("output: is the ask itself")
        if picture_path is not None and os.path.samefile(picture_path, out):
            raise ValueError("output: is the picture file")
        if not os.path.isfile(out):
            raise ValueError("output: is not a file")
    temporary = os.path.join(os.path.dirname(out), ".ask-%s.tmp" % os.urandom(8).hex())
    try:
        with open(temporary, "xb") as fh:
            fh.write(content.encode("utf-8"))
        os.replace(temporary, out)
        made = None
    finally:
        if os.path.lexists(temporary):
            os.remove(temporary)
        if made:
            os.rmdir(made)
    return out


def write(stream, text):
    """UTF-8 whatever the console's encoding is."""
    stream.buffer.write((text + "\n").encode("utf-8", "backslashreplace"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check an ask and turn it into a chat message or a page.")
    parser.add_argument("command", choices=("lint", "text", "html"))
    parser.add_argument("ask", help="the ask file (Markdown with a header)")
    parser.add_argument("-o", "--out", help="html only: the page to write (default: in a new temporary folder)")
    parser.add_argument("--picture", help="html only: a step-by-step picture (JSON) to add to the page")
    args = parser.parse_args(argv)
    if args.out is not None and args.command != "html":
        parser.error("-o/--out is only for html")
    if args.picture is not None and args.command != "html":
        parser.error("--picture is only for html")
    ask, problems = load(args.ask)
    if problems:
        write(sys.stderr, "\n".join(problems))
        return 1
    if args.command == "text":
        write(sys.stdout, message(ask))
    elif args.command == "html":
        try:
            picture = None if args.picture is None else picture_module().load(args.picture)
            path = save(args.ask, page(ask, picture), args.out, args.picture)
        except ValueError as exc:
            write(sys.stderr, str(exc))
            return 1
        except OSError as exc:
            write(sys.stderr, "output: cannot be written (%s)" % (exc.strerror or type(exc).__name__))
            return 1
        write(sys.stdout, path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
