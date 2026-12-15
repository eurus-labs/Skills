#!/usr/bin/env python3
"""Check a .pptx against the slide rules, and optionally against its outline. Read-only.

Requires python-pptx, lxml and Pillow, which this script never installs. `python3 check_deck.py
--check-deps` reports whether they, and defusedxml (which the render script of this skill needs), are
present, and works on a machine that lacks them.

    python3 check_deck.py <deck.pptx> [--outline outline.json]

Per slide it prints one `WARN <CODE> slide <n>: <detail>` line for each finding:

    OVERFLOW          estimated text height exceeds the shape that holds the text
    TOO_MANY_BULLETS  more than 6 paragraphs in one body shape
    TOO_MANY_WORDS    more than 50 words of text on the slide (the rule is about 40)
    TOO_SMALL         body text under 14 pt (11 pt on a slide the outline tags `workflow`)
    LEFTOVER          template placeholder text such as lorem ipsum, xxx or "Click to add"
    NO_NOTES          the slide has no speaker notes

With --outline it also prints, comparing slide titles in order:

    MISSING_SLIDE     an outline slide that is not in the deck (n is the outline's number)
    TITLE_MISMATCH    a deck slide whose title differs from the outline's, or is not in the outline

The overflow estimate wraps the text with Liberation Sans or DejaVu Sans (what is installed under
/usr/share/fonts) in the shape's width, at 1.2 line height; other fonts and PowerPoint's own
wrapping differ, so check a flagged slide in PowerPoint. Exit 0 when clean, 1 on any warning, 2 when a
file cannot be read.
"""
import argparse
import difflib
import glob
import json
import re
import sys


def check_deps():
    """Print which required packages are present; return 1 if any is missing."""
    import importlib
    missing = []
    for module, package in (("pptx", "python-pptx"), ("lxml", "lxml"), ("PIL", "Pillow"), ("defusedxml", "defusedxml")):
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
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.oxml.ns import qn
    from PIL import ImageFont
except ImportError as exc:  # a required dependency, never installed from here
    sys.exit("check_deck: missing %s. Install python-pptx and Pillow yourself "
             "(python3 -m pip install python-pptx Pillow), then run again." % (exc.name or exc))

MAX_BULLETS, MAX_WORDS, MIN_BODY_PT, MIN_WORKFLOW_PT = 6, 50, 14, 11
LINE_HEIGHT = 1.2
EMU_PER_PT = 12700
TITLE_TYPES = (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE)
SKIP_TYPES = (PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE,
              PP_PLACEHOLDER.HEADER)
LEFTOVER = re.compile(
    r"lorem ipsum|dolor sit amet|\bx{3,}\b|click to (add|edit)|\b(add|insert|enter) (your |a )?"
    r"(title|text|subtitle|name)( here)?\b|\b(your|sample|placeholder) (text|title|content)\b|"
    r"\btext here\b", re.I)


def font_file(bold):
    for pattern in (("*LiberationSans-Bold.ttf" if bold else "*LiberationSans-Regular.ttf"),
                    ("*DejaVuSans-Bold.ttf" if bold else "*DejaVuSans.ttf")):
        hits = glob.glob("/usr/share/fonts/**/" + pattern, recursive=True)
        if hits:
            return hits[0]
    return None


_FONTS = {}


def measurer(size_pt, bold):
    """A function giving a string's width in points at size_pt."""
    key = (round(size_pt * 4), bool(bold))
    if key not in _FONTS:
        path = font_file(bold)
        scale = 4  # measure at 4x for sub-point resolution
        font = ImageFont.truetype(path, max(1, int(size_pt * scale))) if path else None
        _FONTS[key] = ((lambda t: font.getlength(t) / scale) if font
                       else (lambda t: len(t) * size_pt * 0.58))
    return _FONTS[key]


def wrap_lines(text, width_pt, size_pt, bold):
    """Number of lines `text` needs in width_pt (greedy word wrap)."""
    measure = measurer(size_pt, bold)
    lines = 0
    for part in text.split("\n"):
        lines += 1
        current = ""
        for word in part.split():
            trial = (current + " " + word).strip()
            if measure(trial) <= width_pt or not current:
                current = trial
            else:
                lines += 1
                current = word
    return max(lines, 1)


def style_size(element, level):
    """The size, in points, that an `a:lstStyle`-like element gives to a level, or None."""
    if element is None:
        return None
    node = element.find("%s/%s" % (qn("a:lvl%dpPr" % (level + 1)), qn("a:defRPr")))
    if node is not None and node.get("sz"):
        return int(node.get("sz")) / 100
    return None


def inherited_size(shape, level):
    """Size from the shape's own list style, its layout and master placeholders, then the master's text styles."""
    ph = shape
    while ph is not None:
        size = style_size(ph._element.find(".//" + qn("a:lstStyle")), level)
        if size:
            return size
        ph = getattr(ph, "_base_placeholder", None)
    part = shape.part
    try:
        master = part.slide_layout.slide_master if hasattr(part, "slide_layout") else part.slide_master
        styles = master._element.find(qn("p:txStyles"))
    except (AttributeError, KeyError):
        styles = None
    if styles is not None:
        if shape.is_placeholder and shape.placeholder_format.type in TITLE_TYPES:
            name = "p:titleStyle"
        elif shape.is_placeholder:
            name = "p:bodyStyle"
        else:
            name = "p:otherStyle"
        size = style_size(styles.find(qn(name)), level)
        if size:
            return size
    default = part.package.presentation_part.presentation._element.find(qn("p:defaultTextStyle"))
    return style_size(default, level) or 18.0


def autofit_scale(shape):
    body = shape._element.find(".//" + qn("a:bodyPr"))
    fit = body.find(qn("a:normAutofit")) if body is not None else None
    if fit is not None and fit.get("fontScale"):
        return int(fit.get("fontScale")) / 100000
    return 1.0


def paragraph_size(paragraph, shape):
    """The font size in points of the paragraph's smallest run (the one a reader struggles with).

    Runs without a size inherit the size of the placeholder, layout or master, as before.
    """
    scale = autofit_scale(shape)
    inherited = None
    sizes = []
    for run in paragraph.runs:
        if run.font.size is not None:
            sizes.append(run.font.size.pt)
        else:
            if inherited is None:
                inherited = inherited_size(shape, paragraph.level)
            sizes.append(inherited)
    size = min(sizes) if sizes else inherited_size(shape, paragraph.level)
    return size * scale


def paragraph_bold(paragraph, shape):
    return any(run.font.bold for run in paragraph.runs) or (
        shape.is_placeholder and shape.placeholder_format.type in TITLE_TYPES)


class CellBox:
    """A table cell shaped like a text shape, so the same checks read it.

    OVERFLOW is not measured for a cell (`fixed_height` is False): PowerPoint grows a table row to fit
    its text, so a cell never overflows its own box. Its text counts for TOO_SMALL, LEFTOVER and the
    word count, which is where it escaped before.
    """
    is_placeholder = False
    has_text_frame = True
    fixed_height = False

    def __init__(self, cell, frame, column, row):
        self.text_frame = cell.text_frame
        self.part = frame.part
        self._element = cell._tc
        self.name = "%s r%dc%d" % (frame.name, row + 1, column + 1)
        self.width = frame.table.columns[column].width
        self.height = frame.table.rows[row].height


def iter_text_shapes(shapes):
    """Every shape that can hold text: group members recursively, and the cells of each table.

    A group member's size is read in the group's own coordinates, which equal the slide's unless the
    group is scaled; OVERFLOW on a scaled group is therefore approximate.
    """
    for shape in shapes:
        if shape.is_placeholder and shape.placeholder_format.type in SKIP_TYPES:
            continue
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from iter_text_shapes(shape.shapes)
        elif getattr(shape, "has_table", False) and shape.has_table:
            for r, row in enumerate(shape.table.rows):
                for c, cell in enumerate(row.cells):
                    if cell.is_spanned:
                        continue
                    yield CellBox(cell, shape, c, r)
        elif shape.has_text_frame:
            yield shape


def text_shapes(slide):
    for shape in iter_text_shapes(slide.shapes):
        if shape.text_frame.text.strip():
            yield shape


def is_title(shape):
    return shape.is_placeholder and shape.placeholder_format.type in TITLE_TYPES


def slide_title(slide):
    for shape in slide.shapes:
        if is_title(shape) and shape.has_text_frame:
            return " ".join(shape.text_frame.text.split())
    return ""


def estimate_height(shape):
    """Estimated height in points of the text in `shape` at its width, with spacing and insets."""
    frame = shape.text_frame
    width = (shape.width or 0) / EMU_PER_PT
    left = (frame.margin_left if frame.margin_left is not None else 91440) / EMU_PER_PT
    right = (frame.margin_right if frame.margin_right is not None else 91440) / EMU_PER_PT
    top = (frame.margin_top if frame.margin_top is not None else 45720) / EMU_PER_PT
    bottom = (frame.margin_bottom if frame.margin_bottom is not None else 45720) / EMU_PER_PT
    total = top + bottom
    body = shape.is_placeholder and not is_title(shape)
    for paragraph in frame.paragraphs:
        text = "".join(run.text for run in paragraph.runs)
        size = paragraph_size(paragraph, shape)
        if not text.strip():
            total += size * LINE_HEIGHT
            continue
        indent = (paragraph.level + 1) * 18 if body else 0
        usable = max(width - left - right - indent, size)
        total += wrap_lines(text, usable, size, paragraph_bold(paragraph, shape)) * size * LINE_HEIGHT
    return total


def check_slide(slide, number, kind):
    findings = []
    words = 0
    min_pt = MIN_WORKFLOW_PT if kind == "workflow" else MIN_BODY_PT
    for shape in text_shapes(slide):
        text = shape.text_frame.text
        words += len(text.split())
        height = (shape.height or 0) / EMU_PER_PT
        if height and getattr(shape, "fixed_height", True):
            needed = estimate_height(shape)
            if needed > height:
                findings.append(("OVERFLOW", number, "%r needs about %d pt of height but its shape "
                                 "has %d pt" % (name_of(shape), needed, height)))
        paragraphs = [p for p in shape.text_frame.paragraphs if "".join(r.text for r in p.runs).strip()]
        if shape.is_placeholder and not is_title(shape) and len(paragraphs) > MAX_BULLETS:
            findings.append(("TOO_MANY_BULLETS", number, "%r has %d paragraphs, the limit is %d"
                             % (name_of(shape), len(paragraphs), MAX_BULLETS)))
        if not is_title(shape):
            small = min((paragraph_size(p, shape) for p in paragraphs), default=None)
            if small is not None and small < min_pt:
                findings.append(("TOO_SMALL", number, "%r has text at %g pt, the minimum is %d pt"
                                 % (name_of(shape), small, min_pt)))
        if LEFTOVER.search(text):
            findings.append(("LEFTOVER", number, "%r still holds template text: %r"
                             % (name_of(shape), LEFTOVER.search(text).group(0))))
    if words > MAX_WORDS:
        findings.append(("TOO_MANY_WORDS", number, "%d words of text, the rule is about 40" % words))
    notes = slide.notes_slide.notes_text_frame.text.strip() if slide.has_notes_slide else ""
    if not notes:
        findings.append(("NO_NOTES", number, "no speaker notes"))
    elif LEFTOVER.search(notes):
        findings.append(("LEFTOVER", number, "the notes still hold template text: %r"
                         % LEFTOVER.search(notes).group(0)))
    return findings


def name_of(shape):
    return shape.name


def norm(title):
    return " ".join(title.casefold().split())


def check_outline(titles, entries):
    """Compare deck titles with outline titles in order; returns findings."""
    findings = []
    outline = [norm(e.get("title", "")) for e in entries]
    deck = [norm(t) for t in titles]
    matcher = difflib.SequenceMatcher(a=outline, b=deck, autojunk=False)
    for tag, a1, a2, b1, b2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        pairs = min(a2 - a1, b2 - b1) if tag == "replace" else 0
        for k in range(pairs):
            findings.append(("TITLE_MISMATCH", b1 + k + 1, "deck title %r, outline slide %d says %r"
                             % (titles[b1 + k], a1 + k + 1, entries[a1 + k].get("title", ""))))
        for i in range(a1 + pairs, a2):
            findings.append(("MISSING_SLIDE", i + 1, "outline slide %d %r is not in the deck"
                             % (i + 1, entries[i].get("title", ""))))
        for j in range(b1 + pairs, b2):
            findings.append(("TITLE_MISMATCH", j + 1, "deck slide %r is not in the outline" % titles[j]))
    return findings


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("deck")
    parser.add_argument("--outline")
    args = parser.parse_args(argv)
    entries = None
    if args.outline:
        try:
            with open(args.outline, encoding="utf-8") as fh:
                entries = json.load(fh)["slides"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print("check_deck: %s is not a usable outline: %s" % (args.outline, exc), file=sys.stderr)
            return 2
    try:
        prs = Presentation(args.deck)
    except Exception as exc:  # python-pptx raises several types for a bad package
        print("check_deck: %s is not a readable .pptx: %s" % (args.deck, exc), file=sys.stderr)
        return 2

    kinds = {}
    if entries:
        for index, entry in enumerate(entries, start=1):
            kinds[index] = entry.get("kind", "")
    findings, titles = [], []
    for number, slide in enumerate(prs.slides, start=1):
        titles.append(slide_title(slide))
        # An outline tags slides by position; apply the tag only while the deck follows the outline.
        kind = kinds.get(number, "") if entries and number <= len(entries) and \
            norm(titles[-1]) == norm(entries[number - 1].get("title", "")) else ""
        findings.extend(check_slide(slide, number, kind))
    if entries is not None:
        findings.extend(check_outline(titles, entries))
    findings.sort(key=lambda f: (f[1], f[0]))
    for code, number, detail in findings:
        print("WARN %s slide %d: %s" % (code, number, detail))
    print("check_deck: %d slide(s), %s" % (
        len(prs.slides), "clean" if not findings else "%d warning(s)" % len(findings)))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
