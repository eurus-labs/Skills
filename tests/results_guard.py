"""A guard for the tests that start tools/run_eval.py, and a throwaway checkout for them to run in.

`tools/run_eval.py` writes every run to `plugins/<plugin>/evals/results/<host>-<time>/` of the checkout it runs from,
and that folder shows on the eval board, in the catalog built with `include_local` and in the VS Code extension as a
developer's latest runs. A test must therefore never run it against the real checkout:

- `temp_checkout(root)` builds a small checkout under `root`: a copy of `plugins/` without any `results/` folder, the
  marketplace file, and links to `tools/`, `fixtures/` and `catalog.json`. A process started as
  `<checkout>/tools/skill_manager.py` (or `run_eval.py`) takes that folder as its repository, so its results land there.
- `snapshot()` lists the folders under the real `plugins/*/evals/results/`, and `check(before)` fails when one is new. A
  test module calls them from `tearDownModule`.

Run in a clean checkout, the listing before and after a full test run is identical.
"""

import glob
import os
import shutil

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def snapshot():
    """The folders (and files) now under the real checkout's plugins/*/evals/results/, as a sorted list."""
    return sorted(os.path.relpath(p, REPO).replace(os.sep, "/")
                  for p in glob.glob(os.path.join(REPO, "plugins", "*", "evals", "results", "*")))


def check(before):
    """Raise AssertionError naming every entry that appeared in the real results folders since `before`."""
    new = sorted(set(snapshot()) - set(before))
    if new:
        raise AssertionError("a test wrote run results into the real checkout (run it in a temporary one, see "
                             "tests/results_guard.py): %s" % ", ".join(new))


def temp_checkout(root):
    """A checkout under `root` that a run can write results into without touching the real one. Returns its path."""
    for rel in (os.path.join(".github", "plugin", "marketplace.json"),
                os.path.join(".claude-plugin", "marketplace.json")):
        source = os.path.join(REPO, rel)
        if os.path.isfile(source):
            os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
            shutil.copy(source, os.path.join(root, rel))
    shutil.copytree(os.path.join(REPO, "plugins"), os.path.join(root, "plugins"),
                    ignore=shutil.ignore_patterns("results", "__pycache__"))
    # fixtures/ is copied, not linked: a situation path that resolves outside the checkout is refused.
    shutil.copytree(os.path.join(REPO, "fixtures"), os.path.join(root, "fixtures"),
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    for name in ("tools", "catalog.json"):
        os.symlink(os.path.join(REPO, name), os.path.join(root, name))
    return root
