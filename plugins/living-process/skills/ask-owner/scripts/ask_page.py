#!/usr/bin/env python3
"""Check an ask (one question to a person) and turn it into a short chat message.

    ask_page.py lint <ask.md>   # exit 0 and print nothing, or exit 1 with one line per broken rule
    ask_page.py text <ask.md>   # print the chat message; refuses what lint refuses

Standard library only, Python 3.12+. Reads the one file it is given, writes no file, makes no network call.
"""

import argparse
import math
import re
import sys
import unicodedata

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
    return {"header": header, "text": text, "options": options}, problems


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


def write(stream, text):
    """UTF-8 whatever the console's encoding is."""
    stream.buffer.write((text + "\n").encode("utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check an ask and turn it into a short chat message.")
    parser.add_argument("command", choices=("lint", "text"))
    parser.add_argument("ask", help="the ask file (Markdown with a header)")
    args = parser.parse_args(argv)
    ask, problems = load(args.ask)
    if problems:
        write(sys.stderr, "\n".join(problems))
        return 1
    if args.command == "text":
        write(sys.stdout, message(ask))
    return 0


if __name__ == "__main__":
    sys.exit(main())
