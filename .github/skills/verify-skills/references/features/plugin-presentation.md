# Plugin: presentation

The `presentation` plugin: `workflow-slides-blocks`, which makes or refines a workflow slide on the user's own `.pptx` with `python-pptx` and Pillow. Those two packages are a named, declared requirement; the plugin never installs them.

## Sub-features
- slide-text: `scripts/slide_text.py <deck.pptx>` prints every slide's text in deck order, with the notes, standard library only.
- check-pptx: `scripts/check_pptx.py` checks a package for dangling relationships and missing content types and lists the slides that changed, standard library only.
- wfslides: `scripts/wfslides.py` draws the blocks and checks the layout; it needs `python-pptx`, and `--check-deps` reports what is missing.

## How to get to it (user POV)
- Install with `<host> plugin install presentation@<marketplace>`, install `python-pptx` and Pillow yourself, then hand the agent a `.pptx` with a text-heavy or process slide and ask it to redraw the slide.

## Driving it
- `$V capture deps -- python3.13 plugins/presentation/skills/workflow-slides-blocks/scripts/wfslides.py --check-deps` → expect `ok` lines and exit 0 where the packages are installed; under an interpreter without them, `missing python-pptx`, the install command and exit 1.
- `$V capture nodeck -- python3 plugins/presentation/skills/workflow-slides-blocks/scripts/slide_text.py nonexistent.pptx` → expect `is not a readable .pptx` and exit 1.
- `$V capture tests -- python3.13 tests/test_workflow_slides.py` runs the area's tests; its drawing cases run only where `python-pptx` is installed.

## Expected behavior
- `slide_text.py` on a file that is not a readable `.pptx` exits 1 with `slide_text: <file> is not a readable .pptx` and no traceback. [confirmed: test tests/test_workflow_slides.py::slide_text fails loudly on a file that is not a .pptx]
- `wfslides.py --check-deps` reports each package as `ok` or `missing`, prints the install command, and exits 1 when one is missing. [confirmed: test tests/test_workflow_slides.py::wfslides --check-deps reports the missing package and exits 1]
- Importing `wfslides` without `python-pptx` stops with the install command. [confirmed: test tests/test_workflow_slides.py::wfslides stops at import with the install command when python-pptx is missing]
- `check_pptx.py` fails a relationship to a part that does not exist and a part with no content type. [confirmed: test tests/test_workflow_slides.py::check_pptx fails a relationship to a part that does not exist]
- A deck saved through `wfslides` passes `check_pptx`. [confirmed: test tests/test_workflow_slides.py::a deck saved through wfslides passes check_pptx]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- `python-pptx` and Pillow are installed under `python3.13` here and absent under `python3.12`. Under 3.12 the drawing tests print `skip: python-pptx or Pillow not installed; CI installs them`, so a green `tests-py312` on this machine does not prove the drawing code on 3.12. The `pptx-py312` row says so.
- Never `pip install` them from a verification run.
