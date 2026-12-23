"""The step-by-step picture of an ask page: a small JSON file becomes one isometric drawing per step.

Imported by ask_page.py for `html --picture`. references/step-picture.md describes the file.
Standard library only, Python 3.12+. Reads the one file it is given, writes nothing and uses no network.
"""

import json
import math
import unicodedata
from html import escape

BOXES, ARROWS, STEPS = (1, 7), (0, 10), (2, 6)
LABEL_LIMIT, NAME_LIMIT = 14, 12     # characters
TITLE_LIMIT, TEXT_LIMIT = 8, 30      # words
SPOTS = (0, 1, 2)
SHAPES = ("box", "document", "store")
STATES = ("normal", "new", "good", "bad", "hidden")

# The drawing is as wide as the column of a phone page, so one unit is about one pixel there.
WIDTH, COLUMN, ROW = 370, 61, 96     # half the step between two spots of one row; step between two rows
FONT, LINE, TEXT_WIDTH = 13, 15, 104
HALF, ABOVE, BELOW = 56, 38, 48      # the room of one box and its label around the box's point

# Added to the page's own style, and only on a page with a picture.
STYLE = """
.pic{max-width:480px;margin:0 auto}
.pic section{display:none;margin:8px 0 0;scroll-margin-top:8px}
.pic section.s1{display:block}
.pic section:target{display:block}
.pic:has(:target) section.s1:not(:target){display:none}
.pic nav{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 8px}
.pic a,.off{display:block;min-width:40px;padding:8px 12px;border:2px solid #1f1d1a;border-radius:20px;background:#ffffff;color:#1f1d1a;font-weight:700;text-align:center;text-decoration:none}
.pic a[aria-current]{background:#1f1d1a;color:#ffffff}
.pic a:focus-visible{outline:3px solid #1d4f91;outline-offset:2px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.draw{display:block;width:100%;height:auto;border:1px solid #1f1d1a;border-radius:12px;background:#fbf8f3}
.draw text{font:700 13px system-ui,sans-serif;fill:#1f1d1a;text-anchor:middle}
.shape{stroke:#1f1d1a;stroke-width:1.5;stroke-linejoin:round}
.normal{--top:#f4e3bd;--left:#dcbd7c;--right:#c49f58}
.new{--top:#cfe0f7;--left:#94b8e8;--right:#6c97d2}
.good{--top:#d3ecc8;--left:#9bcb8b;--right:#72ab62}
.bad{--top:#f7d2cc;--left:#e99c91;--right:#d4756a}
.top{fill:var(--top)}
.left{fill:var(--left)}
.right{fill:var(--right)}
.chip{fill:#ffffff;stroke:#1f1d1a}
.sign{stroke:#ffffff;stroke-width:1.5}
.new .sign{fill:#1d4f91}
.good .sign{fill:#2f612a}
.bad .sign{fill:#9b1c1c}
.mark{stroke:#ffffff;stroke-width:2.5;fill:none}
.bad .chip{stroke:#9b1c1c;stroke-width:2;stroke-dasharray:5 3}
.new .chip{stroke:#1d4f91;stroke-width:2}
.good .chip{stroke:#2f612a;stroke-width:2}
.arrow line{stroke:#5f5a52;stroke-width:2}
.arrow polygon{fill:#5f5a52}
.arrow.on line{stroke:#1d4f91;stroke-width:3.5;stroke-dasharray:8 5;animation:move 0.8s linear infinite}
.arrow.on polygon{fill:#1d4f91}
.pic h2{margin:8px 4px 2px;font-size:16px}
.pic section>p{margin:0 4px}
.pic section>p.move{display:flex;justify-content:space-between;align-items:center;margin:10px 0 0}
.off{border-style:dashed;color:#5f5a52;background:none}
@keyframes move{to{stroke-dashoffset:-13}}
@media (prefers-reduced-motion:reduce){.arrow.on line{animation:none}}
"""

SIGNS = {"new": "M-4 0H4M0 -4V4", "good": "M-4 0L-1 3L4 -3", "bad": "M0 -4V1M0 3V5"}


def fail(where, why):
    raise ValueError("picture: %s: %s" % (where, why))


def pairs(found):
    value = {}
    for key, item in found:
        if key in value:
            fail("file", "repeated key %s" % ascii(key))
        value[key] = item
    return value


def constant(name):
    fail("file", "is not strict JSON (%s)" % name)


def read(path):
    try:
        with open(path, "rb") as fh:
            text = fh.read().decode("utf-8-sig")
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except OSError as exc:
        fail("file", "cannot be read (%s)" % exc.strerror)
    except UnicodeDecodeError:
        fail("file", "is not UTF-8")
    except RecursionError:
        fail("file", "is nested too deeply")
    except json.JSONDecodeError as exc:
        fail("file", "is not strict JSON (line %d)" % exc.lineno)
    except ValueError as exc:
        if str(exc).startswith("picture: "):
            raise
        fail("file", "is not strict JSON")


def fields(value, where, required, optional=()):
    if not isinstance(value, dict):
        fail(where, "must be an object")
    for key in value:
        if key not in required + optional:
            fail(where, "unknown field %s" % ascii(key))
    for key in required:
        if key not in value:
            fail(where, "missing field %s" % key)


def listed(value, where, limits):
    if not isinstance(value, list):
        fail(where, "must be a list")
    if not limits[0] <= len(value) <= limits[1]:
        fail(where, "%d entries, %d to %d are allowed" % ((len(value),) + limits))
    return value


def string(value, where):
    """The text on one line, without control characters, lone surrogates or direction overrides."""
    if not isinstance(value, str):
        fail(where, "must be a string")
    value = "".join(c for c in " ".join(value.split()) if unicodedata.category(c) not in ("Cc", "Cs")
                    and unicodedata.bidirectional(c) not in ("LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI",
                                                             "FSI", "PDI"))
    if not value.strip():
        fail(where, "is empty")
    return value.strip()


def short(value, where, limit, words=False):
    value = string(value, where)
    count = len(value.split()) if words else len(value)
    if count > limit:
        fail(where, "%d %s, at most %d" % (count, "words" if words else "characters", limit))
    return value


def load(path):
    """The checked picture, or ValueError with one line that names the place of the first problem."""
    data = read(path)
    fields(data, "top level", ("boxes", "arrows", "steps"))
    boxes, spots = {}, set()
    for number, box in enumerate(listed(data["boxes"], "boxes", BOXES)):
        where = "boxes[%d]" % number
        fields(box, where, ("id", "label", "x", "y"), ("shape",))
        string(box["id"], where + ".id")
        if box["id"] in boxes:
            fail(where + ".id", "two boxes have the id %s" % ascii(box["id"]))
        for axis in "xy":
            # type(), because true is not a number here although Python counts it as one.
            if type(box[axis]) is not int or box[axis] not in SPOTS:
                fail("%s.%s" % (where, axis), "must be 0, 1 or 2")
        if (box["x"], box["y"]) in spots:
            fail(where, "two boxes are on the spot x %d, y %d" % (box["x"], box["y"]))
        spots.add((box["x"], box["y"]))
        shape = box.get("shape", "box")
        if not isinstance(shape, str) or shape not in SHAPES:
            fail(where + ".shape", "must be one of %s" % ", ".join(SHAPES))
        boxes[box["id"]] = {"label": short(box["label"], where + ".label", LABEL_LIMIT), "shape": shape,
                            "column": box["x"] - box["y"], "row": box["x"] + box["y"]}

    def known(value, where):
        if not isinstance(value, str):
            fail(where, "must be a string")
        if value not in boxes:
            fail(where, "unknown box %s" % ascii(value))
        return value

    arrows = []
    for number, arrow in enumerate(listed(data["arrows"], "arrows", ARROWS)):
        where = "arrows[%d]" % number
        fields(arrow, where, ("from", "to"))
        pair = known(arrow["from"], where + ".from"), known(arrow["to"], where + ".to")
        if pair[0] == pair[1]:
            fail(where, "an arrow goes from the box %s to itself" % ascii(pair[0]))
        if pair in arrows:
            fail(where, "a second arrow from %s to %s" % (ascii(pair[0]), ascii(pair[1])))
        arrows.append(pair)

    steps = []
    for number, step in enumerate(listed(data["steps"], "steps", STEPS)):
        where = "steps[%d]" % number
        fields(step, where, ("name", "title", "text"), ("states", "active"))
        states = step.get("states", {})
        if not isinstance(states, dict):
            fail(where + ".states", "must be an object")
        for box, state in states.items():
            known(box, where + ".states")
            if not isinstance(state, str) or state not in STATES:
                fail(where + ".states", "the state of %s must be one of %s" % (ascii(box), ", ".join(STATES)))
        active = []
        for entry in listed(step.get("active", []), where + ".active", ARROWS):
            if not isinstance(entry, list) or len(entry) != 2:
                fail(where + ".active", "an entry must be [from, to]")
            pair = known(entry[0], where + ".active"), known(entry[1], where + ".active")
            if pair not in arrows:
                fail(where + ".active", "no arrow from %s to %s" % (ascii(pair[0]), ascii(pair[1])))
            if "hidden" in (states.get(pair[0]), states.get(pair[1])):
                fail(where + ".active", "the arrow from %s to %s has a hidden end"
                     % (ascii(pair[0]), ascii(pair[1])))
            active.append(pair)
        steps.append({"name": short(step["name"], where + ".name", NAME_LIMIT),
                      "title": short(step["title"], where + ".title", TITLE_LIMIT, words=True),
                      "text": short(step["text"], where + ".text", TEXT_LIMIT, words=True),
                      "states": states, "active": active})

    for number, pair in enumerate(arrows):
        line = segment(boxes, arrows, pair)
        for other, box in boxes.items():
            # Only a step that shows both ends and the third box draws the arrow through it.
            together = any(all(step["states"].get(name) != "hidden" for name in pair + (other,)) for step in steps)
            if other not in pair and together and crosses(line, point(box, 0)):
                fail("arrows[%d]" % number, "the arrow from %s to %s runs through the box %s; choose another spot "
                     "for one of them" % (ascii(pair[0]), ascii(pair[1]), ascii(other)))
    return {"boxes": boxes, "arrows": arrows, "steps": steps}


def point(box, first_row):
    """Where a box stands in the drawing."""
    return WIDTH / 2 + box["column"] * COLUMN, ABOVE + 2 + (box["row"] - first_row) * ROW


def segment(boxes, arrows, pair, first_row=0):
    """The line of an arrow: from the side, top or foot of one box to that of the other."""
    start, end = (point(boxes[name], first_row) for name in pair)
    ends = []
    for (x, y), (other_x, other_y) in ((start, end), (end, start)):
        side = (other_x > x) - (other_x < x)
        if other_y > y and side:    # down and aside: leave by the side
            ends.append((x + 30 * side, y - 10))
        elif other_y < y:           # upwards: arrive at, or leave by, the top
            ends.append((x, y - 37))
        elif other_y > y:           # straight down: below the label
            ends.append((x, y + BELOW + 2))
        else:
            ends.append((x + 30 * side, y - 10))
    (x1, y1), (x2, y2) = ends
    if pair[::-1] in arrows:        # two arrows of one pair run side by side
        length = math.hypot(x2 - x1, y2 - y1)
        dx, dy = 4 * (y1 - y2) / length, 4 * (x2 - x1) / length
        x1, y1, x2, y2 = x1 + dx, y1 + dy, x2 + dx, y2 + dy
    return x1, y1, x2, y2


def crosses(line, centre):
    """Does the line run through the room of the box at `centre`? The line is cut to the room, side by side."""
    x1, y1, x2, y2 = line
    x, y = centre
    first, last = 0.0, 1.0
    for start, delta, low, high in ((x1, x2 - x1, x - HALF, x + HALF), (y1, y2 - y1, y - ABOVE, y + BELOW)):
        if not delta:
            if not low < start < high:
                return False
            continue
        near, far = sorted(((low - start) / delta, (high - start) / delta))
        first, last = max(first, near), min(last, far)
    return first < last


def em(c):
    """The width of a character in a bold sans-serif, as a share of the type size; a little generous."""
    if unicodedata.category(c) in ("Mn", "Me", "Cf"):
        return 0.0
    if unicodedata.east_asian_width(c) in "WF":
        return 1.0
    c = unicodedata.normalize("NFD", c)[0]
    if c in "mwMW@%":
        return 1.12
    if c in " .,:;'!|iIjlftr()[]{}-/\\\"`":
        return 0.5
    return 0.86 if c.isupper() or c in "&#+=<>~^" else 0.73


def width(text):
    return FONT * sum(map(em, text))


def wrap(label):
    """One or two lines: at a space where that fits, else in the middle of the width."""
    if width(label) <= TEXT_WIDTH:
        return [label]
    at = [i for i, c in enumerate(label) if c == " "]
    fitting = [i for i in at if max(width(label[:i]), width(label[i + 1:])) <= TEXT_WIDTH]
    # Never between a letter and the mark, joiner or vowel sign that belongs to it.
    cuts = fitting or [i for i in range(1, len(label)) if label[i - 1] != "\u200d" and label[i] not in "\u0e33\u0eb3"
                       and unicodedata.category(label[i]) not in ("Mn", "Mc", "Me", "Cf")] or range(1, len(label))
    cut = min(cuts, key=lambda i: max(width(label[:i]), width(label[i:].lstrip())))
    return [label[:cut].rstrip(), label[cut:].lstrip()]


def number(value):
    return "%g" % round(value, 1)


def polygon(css, x, y, corners):
    found = " ".join("%s,%s" % (number(x + dx), number(y + dy)) for dx, dy in corners)
    return '<polygon class="shape %s" points="%s"/>' % (css, found)


def oval(cy, start, end):
    """Points of the cylinder's ellipse, from one angle to another in steps of 20 degrees."""
    return [(24 * math.cos(math.radians(a)), cy + 11 * math.sin(math.radians(a))) for a in range(start, end + 1, 20)]


def shape(kind, x, y):
    if kind == "document":
        return [polygon("top", x, y, ((-20, -33), (10, -18), (20, -3), (20, 12), (-20, -8))),
                polygon("right", x, y, ((10, -18), (10, -8), (20, -3))),
                polygon("left", x, y, ((-13, -21), (3, -13), (3, -10), (-13, -18))),
                polygon("left", x, y, ((-13, -14), (10, -2.5), (10, 0.5), (-13, -11)))]
    if kind == "store":
        return [polygon("left", x, y, [(-24, -22)] + oval(1, 0, 180)[::-1] + [(24, -22)]),
                polygon("top", x, y, oval(-22, 0, 340))]
    return [polygon("top", x, y, ((0, -34), (26, -21), (0, -8), (-26, -21))),
            polygon("left", x, y, ((-26, -21), (0, -8), (0, 12), (-26, -1))),
            polygon("right", x, y, ((0, -8), (26, -21), (26, -1), (0, 12)))]


def node(box, state, first_row):
    x, y = point(box, first_row)
    lines = wrap(box["label"])
    wide = min(TEXT_WIDTH, max(map(width, lines))) + 8
    out = ['<g class="node %s">' % state] + shape(box["shape"], x, y)
    out.append('<rect class="chip" x="%s" y="%s" width="%s" height="%d" rx="6"/>'
               % (number(x - wide / 2), number(y + 14), number(wide), len(lines) * LINE + 4))
    for row, line in enumerate(lines):
        # A character of unknown width (another script) or a line still too wide is fitted to its room.
        fit = ""
        if width(line) > TEXT_WIDTH or any(not unicodedata.normalize("NFD", c)[0].isascii() for c in line):
            fit = ' textLength="%s" lengthAdjust="spacingAndGlyphs"' % number(min(TEXT_WIDTH, width(line)))
        out.append('<text x="%s" y="%s"%s>%s</text>' % (number(x), number(y + 27 + row * LINE), fit, escape(line)))
    if state in SIGNS:
        # A sign as well as a colour: plus for new, tick for good, exclamation mark for bad.
        move = "translate(%s %s)" % (number(x + 24), number(y - 29))
        out.append('<circle class="sign" cx="0" cy="0" r="8" transform="%s"/>' % move)
        out.append('<path class="mark" d="%s" transform="%s"/>' % (SIGNS[state], move))
    return out + ["</g>"]


def arrow(line, moving):
    x1, y1, x2, y2 = line
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    base_x, base_y = x2 - 9 * ux, y2 - 9 * uy
    head = ((x2, y2), (base_x - 5 * uy, base_y + 5 * ux), (base_x + 5 * uy, base_y - 5 * ux))
    return ['<g class="arrow%s">' % (" on" if moving else ""),
            '<line x1="%s" y1="%s" x2="%s" y2="%s"/>' % tuple(map(number, (x1, y1, base_x, base_y))),
            '<polygon points="%s"/>' % " ".join("%s,%s" % (number(x), number(y)) for x, y in head), "</g>"]


def drawing(picture, step):
    boxes = picture["boxes"]
    states = {name: step["states"].get(name, "normal") for name in boxes}
    rows = [box["row"] for box in boxes.values()]
    height = ABOVE + 2 + (max(rows) - min(rows)) * ROW + BELOW + 2
    shown = [pair for pair in picture["arrows"] if "hidden" not in (states[pair[0]], states[pair[1]])]
    # The same content in words, for a reader who cannot see the drawing.
    said = [box["label"] + ("" if states[name] == "normal" else " (%s)" % states[name])
            for name, box in boxes.items() if states[name] != "hidden"]
    links = ["%s to %s%s" % (boxes[a]["label"], boxes[b]["label"], " (moving)" if (a, b) in step["active"] else "")
             for a, b in shown]
    alternative = "Drawing. Boxes: %s." % (", ".join(said) or "none")
    if links:
        alternative += " Arrows: %s." % ", ".join(links)
    out = ['<svg class="draw" viewBox="0 0 %d %d" role="img" aria-label="%s">'
           % (WIDTH, height, escape(alternative))]
    for pair in shown:
        out += arrow(segment(boxes, picture["arrows"], pair, min(rows)), pair in step["active"])
    for name, box in boxes.items():
        if states[name] != "hidden":
            out += node(box, states[name], min(rows))
    return out + ["</svg>"]


def block(picture):
    """The closed block of the page. Links and :target switch the step, so no script is needed."""
    steps = picture["steps"]
    out = ["<details>", "<summary>Step by step</summary>", '<div class="pic">']
    for here, step in enumerate(steps, 1):
        out += ['<section class="s%d" id="step%d">' % (here, here), '<nav aria-label="Steps">']
        for there, other in enumerate(steps, 1):
            current = ' aria-current="step"' if there == here else ""
            hidden = "" if there == here else ' class="sr"'
            out.append('<a href="#step%d"%s>%d<span%s> %s</span></a>'
                       % (there, current, there, hidden, escape(other["name"])))
        out.append("</nav>")
        out += drawing(picture, step)
        out += ["<h2>%s</h2>" % escape(step["title"]), "<p>%s</p>" % escape(step["text"])]
        back = '<a href="#step%d">\u2190 Back</a>' % (here - 1) if here > 1 else '<span class="off">\u2190 Back</span>'
        ahead = ('<a href="#step%d">Next \u2192</a>' % (here + 1) if here < len(steps)
                 else '<span class="off">Next \u2192</span>')
        out += ['<p class="move">%s<span>%d / %d</span>%s</p>' % (back, here, len(steps), ahead), "</section>"]
    return out + ["</div>", "</details>"]
