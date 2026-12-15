#!/usr/bin/env python3
"""Build fixtures/22-company-template/template.pptx: a fictional company's slide template.

The company, its colours, its mark and every word on its slides are invented for this fixture. The
template has a custom theme (colours and fonts), four layouts and three designed sample slides
(cover, bulleted content, two columns), each with decoration drawn on the slide itself, as a real
company template keeps its logo and bars on its sample slides.

    python3 tests/data/make_company_template.py            # writes the fixture
    python3 tests/data/make_company_template.py <out.pptx> # writes elsewhere

Requires python-pptx. The same file is imported by make_flawed_deck.py and the presentation tests.
"""
import copy
import os
import re
import sys

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_OUT = os.path.join(REPO, "fixtures", "22-company-template", "template.pptx")

PLUM, TEAL, AMBER, INK, SAND = "7A1F5C", "1F7A6B", "E0A526", "2B2340", "F4EFE6"
MAJOR_FONT, MINOR_FONT = "Georgia", "Arial"
KEEP_LAYOUTS = ("Title Slide", "Title and Content", "Two Content", "Title Only")

# (left, top, width, height) in inches
TITLE_BOX = (0.9, 0.45, 11.5, 1.2)
BODY_BOX = (0.9, 1.85, 11.5, 4.7)
LEFT_BOX = (0.9, 1.85, 5.6, 4.7)
RIGHT_BOX = (6.8, 1.85, 5.6, 4.7)
COVER_TITLE_BOX = (1.2, 2.2, 10.9, 1.7)
COVER_SUB_BOX = (1.2, 4.1, 10.9, 1.0)


def box(shape, spec):
    shape.left, shape.top, shape.width, shape.height = (Inches(v) for v in spec)


def theme_xml(xml):
    colours = {"dk2": INK, "lt2": SAND, "accent1": PLUM, "accent2": TEAL, "accent3": AMBER,
               "accent4": "4A5FA8", "accent5": "B5532E", "accent6": "6B7280"}
    for name, value in colours.items():
        xml = re.sub(r"(<a:%s>)<a:\w+Clr [^>]*/>(</a:%s>)" % (name, name),
                     r'\1<a:srgbClr val="%s"/>\2' % value, xml)
    xml = re.sub(r'(<a:majorFont><a:latin typeface=")[^"]*', r"\g<1>" + MAJOR_FONT, xml)
    xml = re.sub(r'(<a:minorFont><a:latin typeface=")[^"]*', r"\g<1>" + MINOR_FONT, xml)
    xml = re.sub(r'(<a:theme [^>]*name=")[^"]*', r"\g<1>Brindlemoor", xml, count=1)
    return xml


def set_size(element, size_pt, level=1):
    node = element.find(".//" + qn("a:lvl%dpPr" % level))
    if node is not None:
        defrpr = node.find(qn("a:defRPr"))
        if defrpr is not None:
            defrpr.set("sz", str(int(size_pt * 100)))


def set_list_style(shape, xml):
    """Replace the shape's list style with one level-1 paragraph style."""
    from lxml import etree
    style = shape._element.txBody.find(qn("a:lstStyle"))
    for child in list(style):
        style.remove(child)
    ns = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    style.append(etree.fromstring(xml.replace("<a:lvl1pPr", "<a:lvl1pPr " + ns, 1)))


def style_master(prs):
    master = prs.slide_masters[0]
    part = master.part.part_related_by(RT.THEME)
    part._blob = theme_xml(part.blob.decode("utf-8")).encode("utf-8")
    styles = master._element.find(qn("p:txStyles"))
    set_size(styles.find(qn("p:titleStyle")), 28)
    for level, size in enumerate((20, 18, 16, 16, 16), start=1):
        set_size(styles.find(qn("p:bodyStyle")), size, level)
    title_style = styles.find(qn("p:titleStyle")).find(qn("a:lvl1pPr"))
    title_style.set("algn", "l")
    # A fixed layout: no shrink-on-overflow, so a render and a size estimate agree.
    for shape in master.placeholders:
        body_pr = shape._element.txBody.find(qn("a:bodyPr"))
        for auto in body_pr.findall(qn("a:normAutofit")):
            body_pr.remove(auto)
            body_pr.append(body_pr.makeelement(qn("a:noAutofit"), {}))
    # The title takes the dark colour of the theme and is bold.
    title_def = styles.find(qn("p:titleStyle")).find(".//" + qn("a:defRPr"))
    title_def.set("b", "1")
    for fill in title_def.findall(qn("a:solidFill")):
        title_def.remove(fill)
    fill = copy.deepcopy(title_def.makeelement(qn("a:solidFill"), {}))
    fill.append(fill.makeelement(qn("a:schemeClr"), {"val": "tx2"}))
    title_def.insert(0, fill)
    for shape in master.placeholders:
        kind = shape.placeholder_format.type
        name = str(kind)
        if "TITLE" in name:
            box(shape, TITLE_BOX)
        elif "BODY" in name:
            box(shape, BODY_BOX)
        elif "DATE" in name:
            box(shape, (0.9, 6.95, 2.5, 0.35))
        elif "FOOTER" in name:
            box(shape, (4.4, 6.95, 4.5, 0.35))
        elif "SLIDE_NUMBER" in name:
            box(shape, (9.9, 6.95, 2.5, 0.35))


def style_layouts(prs):
    for layout in list(prs.slide_layouts):
        if layout.name not in KEEP_LAYOUTS:
            prs.slide_layouts.remove(layout)
    for layout in prs.slide_layouts:
        for shape in layout.placeholders:
            name = str(shape.placeholder_format.type)
            idx = shape.placeholder_format.idx
            if layout.name == "Title Slide":
                if "CENTER_TITLE" in name:
                    box(shape, COVER_TITLE_BOX)
                    set_list_style(shape, '<a:lvl1pPr algn="l"><a:defRPr sz="3600"/></a:lvl1pPr>')
                elif "SUBTITLE" in name:
                    box(shape, COVER_SUB_BOX)
                    set_list_style(shape, '<a:lvl1pPr marL="0" indent="0" algn="l"><a:buNone/>'
                                          '<a:defRPr sz="2000"/></a:lvl1pPr>')
            elif layout.name == "Two Content" and "OBJECT" in name:
                box(shape, LEFT_BOX if idx == 1 else RIGHT_BOX)
            elif "TITLE" in name:
                box(shape, TITLE_BOX)
            elif "OBJECT" in name or "BODY" in name:
                box(shape, BODY_BOX)
            elif "DATE" in name:
                box(shape, (0.9, 6.95, 2.5, 0.35))
            elif "FOOTER" in name:
                box(shape, (4.4, 6.95, 4.5, 0.35))
            elif "SLIDE_NUMBER" in name:
                box(shape, (9.9, 6.95, 2.5, 0.35))


def fix_autofit(prs):
    """Every layout body states noAutofit itself, so renderers do not shrink the sample text."""
    for layout in prs.slide_layouts:
        for shape in layout.placeholders:
            body_pr = shape._element.txBody.find(qn("a:bodyPr"))
            if not body_pr.findall(qn("a:noAutofit")):
                body_pr.append(body_pr.makeelement(qn("a:noAutofit"), {}))


def decorate(slide, cover=False):
    """The designed part of a sample slide: a side bar and a drawn mark, with no text in them."""
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.35 if not cover else 0.7),
                                 Inches(7.5))
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor.from_string(PLUM)
    bar.line.fill.background()
    bar.name = "Side bar"
    mark = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(12.0), Inches(0.2), Inches(0.6), Inches(0.6))
    mark.fill.solid()
    mark.fill.fore_color.rgb = RGBColor.from_string(AMBER)
    mark.line.fill.background()
    mark.name = "Mark outer"
    inner = slide.shapes.add_shape(MSO_SHAPE.ISOSCELES_TRIANGLE, Inches(12.15), Inches(0.33),
                                   Inches(0.3), Inches(0.28))
    inner.fill.solid()
    inner.fill.fore_color.rgb = RGBColor.from_string(INK)
    inner.line.fill.background()
    inner.name = "Mark inner"
    # Keep the decoration behind the text placeholders.
    tree = slide.shapes._spTree
    for shape in (inner, mark, bar):
        tree.remove(shape._element)
        tree.insert(2, shape._element)


def layout_named(prs, name):
    return next(layout for layout in prs.slide_layouts if layout.name == name)


def fill(shape, lines):
    frame = shape.text_frame
    frame.text = lines[0][0] if isinstance(lines[0], tuple) else lines[0]
    for line in lines[1:]:
        text, level = line if isinstance(line, tuple) else (line, 0)
        paragraph = frame.add_paragraph()
        paragraph.text = text
        paragraph.level = level
    first = lines[0]
    if isinstance(first, tuple) and first[1]:
        frame.paragraphs[0].level = first[1]


def build(path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    style_master(prs)
    style_layouts(prs)
    fix_autofit(prs)

    cover = prs.slides.add_slide(layout_named(prs, "Title Slide"))
    fill(cover.shapes.title, ["Sample title"])
    fill(cover.placeholders[1], ["Sample subtitle, date and presenter"])
    decorate(cover, cover=True)

    content = prs.slides.add_slide(layout_named(prs, "Title and Content"))
    fill(content.shapes.title, ["Sample title with one clear takeaway"])
    fill(content.placeholders[1], ["Sample text, first point", "Sample text, second point",
                                   ("Sample sub-point", 1), "Sample text, third point"])
    decorate(content)

    columns = prs.slides.add_slide(layout_named(prs, "Two Content"))
    fill(columns.shapes.title, ["Sample title for two columns"])
    fill(columns.placeholders[1], ["Sample text, left column", ("Sample sub-point", 1)])
    fill(columns.placeholders[2], ["Sample text, right column", ("Sample sub-point", 1)])
    decorate(columns)

    prs.save(path)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    build(target)
    print("wrote %s" % target)
