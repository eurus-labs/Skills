# Template workflow

Unpack, duplicate, drop the samples, clean, repack. Work on a copy of the template named `work.pptx`; every
command runs from the skill folder (`scripts/...`) with the files in the working folder.

## 1. Look at the template

```bash
python3 scripts/thumbnail.py work.pptx grid      # grid.jpg: each slide labelled with its part name
python3 scripts/slide_text.py work.pptx          # the sample text of each slide
```

`thumbnail.py` labels a slide `slide2.xml`; that label is the `source` argument of `add_slide.py`.

## 2. Duplicate the chosen samples

One call per outline slide, in outline order (a sample used twice is duplicated twice). Each call appends the
copy at the end of the deck and prints the new part name (`slide4.xml`, `slide5.xml`, ...):

```bash
python3 scripts/add_slide.py work.pptx slide2.xml
python3 scripts/add_slide.py work.pptx slide3.xml
```

The copy has no speaker notes. A duplicated slide shares chart and embedded-object parts with its source;
the script says so when it does.

## 3. Drop the samples and clean

Unpack, remove the sample slides' `<p:sldId>` entries from `ppt/presentation.xml` (the first N, N being the
template's slide count), run `clean.py` (it deletes the orphaned slides, their relationships and notes,
unused media, and the content-type entries of what it deleted), and pack again:

```bash
python3 - <<'PY'
import re, sys, zipfile
from pathlib import Path
sys.path.insert(0, "scripts")
from office.helpers import safe_extract
N = 3                      # the number of sample slides in the template
with zipfile.ZipFile("work.pptx") as z:
    safe_extract(z, Path("unpacked"))
pres = Path("unpacked/ppt/presentation.xml")
xml = pres.read_text(encoding="utf-8")
for entry in re.findall(r"<p:sldId\b[^>]*/>", xml)[:N]:
    xml = xml.replace(entry, "", 1)
pres.write_text(xml, encoding="utf-8")
PY
python3 scripts/clean.py unpacked
python3 - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "scripts")
from office.helpers import rezip
rezip(Path("unpacked"), Path("trimmed.pptx"))
PY
```

`clean.py` refuses to delete when its parsing finds no listed slide on disk; it then says "Nothing was
deleted". Run it only on the unpacked folder.

## 4. Fill

`trimmed.pptx` now holds only the new slides, in outline order. Give each outline entry `"slide": <position>`
(1 for the first new slide, and so on) and run `fill_deck.py` (SKILL.md, step 5).

## Notes

- A template saved as `.potx` is copied and renamed `.pptx` first; `add_slide.py` accepts both.
- If a sample slide holds a logo or decoration as a picture, it is kept: duplication copies the relationship.
- Never edit `ppt/theme/`, `ppt/slideMasters/` or `ppt/slideLayouts/` while the deck is unpacked.
