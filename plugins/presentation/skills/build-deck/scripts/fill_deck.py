#!/usr/bin/env python3
"""Fill the slides of a deck with the text of an outline, keeping the template's formatting.

Requires python-pptx and lxml, which this script never installs. `python3 fill_deck.py --check-deps`
reports whether they, and defusedxml (which the template scripts of this skill need), are present, and
works on a machine that lacks them.

    python3 fill_deck.py <deck.pptx> <outline.json> --out <file.pptx>

`outline.json` is {"slides": [{"title": str, "body": [str | {"text": str, "level": int}],
"right": [...], "notes": str, "kind": tag, "minutes": number, "slide": n | "layout": name}]}.
`slide` is the 1-based position, in <deck.pptx>, of the slide to fill (a template slide that
add_slide.py already duplicated); `layout` is the name of a slide layout to add a new slide from, for a
deck with no designed sample slides. The deck's slides end up in outline order; slides the outline does
not name stay after them.

Text goes in with run.text, into the first run of each paragraph, so the template's fonts, sizes,
colours and bullets are kept; the script never assigns text_frame.text. It never changes the theme,
masters or layouts. The input deck is not modified: the result is written to --out.

Exit 0 when every entry was filled; 1 when the file was written but something did not fit (no body
placeholder for body text, or an entry with no speaker notes, so none were written), each printed as a
`WARN slide <n>: ...` line, <n> being the slide's position in the written deck (outline order); 2 on a
bad argument, an unreadable file, or a slide number or layout name that does not exist (the message lists
what exists; nothing is written).
"""
import argparse
import copy
import json
import os
import sys


def check_deps():
    """Print which required packages are present; return 1 if any is missing."""
    import importlib
    missing = []
    for module, package in (("pptx", "python-pptx"), ("lxml", "lxml"), ("defusedxml", "defusedxml")):
        try:
            mod = importlib.import_module(module)
            print("ok      %s %s" % (package, getattr(mod, "__version__", "")))
        except ImportError:
            print("missing %s" % package)
            missing.append(package)
    if missing:
        print("install: python3 -m pip install %s" % " ".join(missing), file=sys.stderr)
        return 1
    return 0


if "--check-deps" in sys.argv[1:]:
    sys.exit(check_deps())

try:
    from pptx import Presentation
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.oxml.ns import qn
except ImportError as exc:  # a required dependency, never installed from here
    sys.exit("fill_deck: missing %s. Install python-pptx yourself "
             "(python3 -m pip install python-pptx), then run again." % (exc.name or exc))

TITLE_TYPES = (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE)
SKIP_TYPES = (PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE,
              PP_PLACEHOLDER.HEADER)
BODY_TYPES = (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE,
              PP_PLACEHOLDER.VERTICAL_BODY, PP_PLACEHOLDER.VERTICAL_OBJECT)


def items(value):
    """Normalise a body list to [(text, level)]; a bare string is one item."""
    if value is None:
        return []
    if isinstance(value, (str, dict)):
        value = [value]
    out = []
    for entry in value:
        if isinstance(entry, dict):
            out.append((str(entry.get("text", "")), int(entry.get("level", 0) or 0)))
        else:
            out.append((str(entry), 0))
    return out


def set_paragraphs(text_frame, entries):
    """Write entries into text_frame: each paragraph reuses a sample paragraph's formatting.

    The i-th entry takes the i-th existing paragraph (the last one is copied when there are more
    entries than paragraphs); extra sample paragraphs are removed. Text goes into the paragraph's
    first run via run.text; the other runs are dropped, so one sample run's formatting carries over.
    """
    body = text_frame._txBody
    paragraphs = body.findall(qn("a:p"))
    template = copy.deepcopy(paragraphs[-1]) if paragraphs else None
    for extra in paragraphs[1:]:
        body.remove(extra)
    if not entries:
        entries = [("", 0)]
    first = body.find(qn("a:p"))
    for index, (text, level) in enumerate(entries):
        if index == 0 and first is not None:
            element = first
        else:
            element = copy.deepcopy(template) if template is not None else None
            if element is None:
                text_frame.add_paragraph()
                element = body.findall(qn("a:p"))[-1]
            else:
                body.append(element)
        paragraph = next(p for p in text_frame.paragraphs if p._p is element)
        runs = list(paragraph.runs)
        for stale in runs[1:]:
            element.remove(stale._r)
        for stale in element.findall(qn("a:br")) + element.findall(qn("a:fld")):
            element.remove(stale)
        run = runs[0] if runs else paragraph.add_run()
        run.text = text
        # The level lives on a:pPr; set it for every item, 0 included, so a copied sample
        # paragraph's deeper level never carries over.
        paragraph.level = min(level, 8)


def placeholders(slide):
    """(title, bodies): the title placeholder and the body placeholders, left to right, top to bottom."""
    title, bodies = None, []
    for shape in slide.placeholders:
        kind = shape.placeholder_format.type
        if kind in TITLE_TYPES:
            title = title or shape
        elif kind in SKIP_TYPES:
            continue
        elif kind in BODY_TYPES or shape.has_text_frame:
            bodies.append(shape)
    bodies.sort(key=lambda s: (round((s.top or 0) / 91440 * 4), s.left or 0))
    return title, bodies


def fill_slide(slide, entry, number):
    """Fill one slide from one outline entry; returns the list of problems."""
    problems = []
    title, bodies = placeholders(slide)
    if entry.get("title"):
        if title is None:
            problems.append("slide %d: no title placeholder for the title" % number)
        else:
            set_paragraphs(title.text_frame, [(entry["title"], 0)])
    kind = entry.get("kind", "")
    left, right = items(entry.get("body")), items(entry.get("right"))
    if kind in ("workflow", "chart-placeholder"):
        left, right = [], []  # drawn or placed later, not filled as text
    targets = [(left, 0)] + ([(right, 1)] if right else [])
    filled = set()
    for content, slot in targets:
        if not content:
            continue
        if slot >= len(bodies):
            problems.append("slide %d: no %s body placeholder for %d item(s) of text"
                            % (number, "second" if slot else "first", len(content)))
            continue
        set_paragraphs(bodies[slot].text_frame, content)
        filled.add(slot)
    # An unused body placeholder keeps its sample text otherwise: empty it, by slot.
    if kind not in ("workflow", "chart-placeholder"):
        for slot, spare in enumerate(bodies):
            if slot not in filled:
                set_paragraphs(spare.text_frame, [])
    # Speaker notes: a missing, empty or blank-only `notes` writes nothing and is reported, because a
    # talk slide without notes leaves the presenter without a script (verify-deck flags it as NO_NOTES).
    lines = [line for line in str(entry.get("notes") or "").split("\n") if line.strip()]
    if lines:
        set_paragraphs(slide.notes_slide.notes_text_frame, [(line, 0) for line in lines])
    else:
        problems.append("slide %d: the outline gives no speaker notes, so none were written" % number)
    return problems


def describe(prs):
    slides = ["slide %d" % (i + 1) for i in range(len(prs.slides))]
    layouts = [layout.name for layout in prs.slide_layouts]
    return "slides: %s; layouts: %s" % (", ".join(slides) or "none", ", ".join(layouts) or "none")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("deck")
    parser.add_argument("outline")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        with open(args.outline, encoding="utf-8") as fh:
            outline = json.load(fh)
        entries = outline["slides"]
        if not isinstance(entries, list) or not entries:
            raise ValueError("`slides` must be a non-empty list")
    except (OSError, ValueError, KeyError) as exc:
        print("fill_deck: %s is not a usable outline: %s" % (args.outline, exc), file=sys.stderr)
        return 2
    if os.path.abspath(args.out) == os.path.abspath(args.deck):
        print("fill_deck: --out must not be the input deck", file=sys.stderr)
        return 2
    try:
        prs = Presentation(args.deck)
    except Exception as exc:  # python-pptx raises several types for a bad package
        print("fill_deck: %s is not a readable .pptx: %s" % (args.deck, exc), file=sys.stderr)
        return 2

    # Resolve every source before writing anything, so a bad entry changes nothing.
    existing = list(prs.slides)
    layouts = {layout.name: layout for layout in prs.slide_layouts}
    for number, entry in enumerate(entries, start=1):
        if "slide" in entry:
            if not isinstance(entry["slide"], int) or not 1 <= entry["slide"] <= len(existing):
                print("fill_deck: outline entry %d names slide %r, which does not exist. %s"
                      % (number, entry["slide"], describe(prs)), file=sys.stderr)
                return 2
        elif entry.get("layout") not in layouts:
            print("fill_deck: outline entry %d names layout %r, which does not exist. %s"
                  % (number, entry.get("layout"), describe(prs)), file=sys.stderr)
            return 2
    used = [e["slide"] for e in entries if "slide" in e]
    if len(set(used)) != len(used):
        print("fill_deck: two outline entries name the same slide. %s" % describe(prs), file=sys.stderr)
        return 2

    problems, ordered = [], []
    for number, entry in enumerate(entries, start=1):
        if "slide" in entry:
            slide = existing[entry["slide"] - 1]
        else:
            slide = prs.slides.add_slide(layouts[entry["layout"]])
        problems.extend(fill_slide(slide, entry, number))
        ordered.append(slide)

    # Slides end up in outline order; slides the outline did not name follow them.
    id_list = prs.slides._sldIdLst
    by_slide = {sld.rId: sld for sld in id_list}
    ids = []
    for slide in ordered + [s for s in existing if s not in ordered]:
        for rid, rel in prs.part.rels.items():
            if rel.reltype.endswith("/slide") and rel.target_part is slide.part:
                ids.append(by_slide[rid])
                break
    for sld in list(id_list):
        id_list.remove(sld)
    for sld in ids:
        id_list.append(sld)

    prs.save(args.out)
    for line in problems:
        print("WARN " + line)
    print("fill_deck: wrote %s, %d slide(s) filled%s" % (
        args.out, len(entries), ", %d warning(s)" % len(problems) if problems else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
