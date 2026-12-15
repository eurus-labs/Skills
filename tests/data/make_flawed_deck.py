#!/usr/bin/env python3
"""Build fixtures/23-flawed-deck/deck.pptx and its outline.json: a deck with planted faults.

The company and every word are invented. The deck is built on the fictional template of
make_company_template.py. Its outline has seven slides and the deck six, with faults of two kinds:
those a script finds (one overflowing slide, leftover "Lorem ipsum", one outline slide missing from
the deck, one slide without notes) and those a reader finds (see the answer key under fixtures/).

    python3 tests/data/make_flawed_deck.py            # writes the fixture files
    python3 tests/data/make_flawed_deck.py <folder>   # writes them elsewhere

Requires python-pptx.
"""
import json
import os
import sys
import tempfile

from pptx import Presentation
from pptx.util import Pt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_company_template as company  # noqa: E402

DEFAULT_OUT = os.path.join(company.REPO, "fixtures", "23-flawed-deck")

OUTLINE = {"slides": [
    {"kind": "title", "title": "A regional hub pilot would cut delivery times",
     "body": ["Proposal to the finance managers"],
     "notes": "Welcome. The proposal is a six-month pilot of a regional hub.", "minutes": 1},
    {"kind": "text", "title": "Deliveries take longer than customers expect",
     "body": ["Average delivery takes 9 days", "Our competitors promise 5 days",
              "Complaints about late deliveries are up"],
     "notes": "Set the problem with the two numbers before anything else.", "minutes": 2},
    {"kind": "text", "title": "A regional hub shortens the last mile",
     "body": ["Orders for the region ship from a nearby site",
              "Trucks leave the main warehouse once a day",
              "Local staff pack and hand over to the carrier",
              "Customers get a delivery date at checkout",
              "Returns come back to the same site"],
     "notes": "Walk through the flow of one order.", "minutes": 3},
    {"kind": "text", "title": "The pilot would run for six months in one region",
     "body": ["One region, six months", "Weekly delivery reports"],
     "notes": "Say what the pilot is, and what we would measure.", "minutes": 2},
    {"kind": "text", "title": "Our warehouse team enjoys the new office plants",
     "body": ["Plants arrived in June", "Staff water them on Fridays"],
     "notes": "A light moment before the ask.", "minutes": 1},
    {"kind": "text", "title": "Customers are ready to pay for speed",
     "body": ["Most customers would pay more for faster delivery",
              "Other regions already did this"],
     "notes": "Support the claim with the customer survey.", "minutes": 2},
    {"kind": "closing", "title": "Next steps",
     "body": ["We need a decision soon", "Questions?"],
     "notes": "Close and take questions.", "minutes": 2},
]}

# The deck omits outline slide 4, and slide 2 keeps a template sample bullet.
DECK_SLIDES = [0, 1, 2, 4, 5, 6]
LEFTOVER_ON = 1
OVERFLOW_ON = 2
NO_NOTES_ON = 4


def build(folder):
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        template = os.path.join(tmp, "template.pptx")
        company.build(template)
        prs = Presentation(template)
    # Drop the three sample slides; the deck is made of new slides on the same layouts.
    for sld in list(prs.slides._sldIdLst):
        prs.part.drop_rel(sld.rId)
        prs.slides._sldIdLst.remove(sld)

    for position in DECK_SLIDES:
        entry = OUTLINE["slides"][position]
        kind = entry["kind"]
        layout = "Title Slide" if kind in ("title", "closing") else "Title and Content"
        slide = prs.slides.add_slide(company.layout_named(prs, layout))
        body = list(entry["body"])
        if position == LEFTOVER_ON:
            body[2] = "Lorem ipsum dolor sit amet"
        company.fill(slide.shapes.title, [entry["title"]])
        company.fill(slide.placeholders[1], body)
        company.decorate(slide, cover=layout == "Title Slide")
        if position == OVERFLOW_ON:
            # Someone enlarged the text to make the slide "readable from the back".
            for paragraph in slide.placeholders[1].text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(48)
        if position != DECK_SLIDES[NO_NOTES_ON]:
            slide.notes_slide.notes_text_frame.text = entry["notes"]
    prs.save(os.path.join(folder, "deck.pptx"))
    with open(os.path.join(folder, "outline.json"), "w", encoding="utf-8") as fh:
        json.dump(OUTLINE, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    build(target)
    print("wrote deck.pptx and outline.json in %s" % target)
