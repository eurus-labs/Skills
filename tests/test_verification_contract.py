#!/usr/bin/env python3
"""The verification skills must speak one language.

`verify` judges a change, a full codebase, or a feature area; `setup-verification` writes a project's
code-first verification harness under `.github/verification/` that `verify` and `implement` use. These
checks keep the three skills' text from drifting apart.

Stdlib only, no test framework -- see tests/test_check_env.py for why.

    python3 tests/test_verification_contract.py
"""

import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = {
    "verify": "plugins/verification/skills/verify/SKILL.md",
    "setup-verification": "plugins/verification/skills/setup-verification/SKILL.md",
    "implement": "plugins/development/skills/implement/SKILL.md",
}
RESULTS = ("`passed`", "`failed`", "`not applicable`", "`not run`")
VERDICTS = ("`verified`", "`verification incomplete`", "`failed`")

FAILURES = []


def check(name, condition, detail=""):
    if condition:
        print("ok   %s" % name)
    else:
        print("FAIL %s %s" % (name, detail))
        FAILURES.append(name)


def read(name):
    with open(os.path.join(REPO, SKILLS[name]), encoding="utf-8") as fh:
        return fh.read()


def template(text):
    """The generated README.md template inside setup-verification."""
    start = text.index("### The generated `README.md`")
    return text[start:text.index("### Feature spec files and optional", start)]


def main():
    vc, sv, im = read("verify"), read("setup-verification"), read("implement")
    vc_norm = " ".join(vc.split())
    sv_norm = " ".join(sv.split())
    im_norm = " ".join(im.split())
    gen = template(sv)
    gen_norm = " ".join(gen.split())

    for word in RESULTS:
        check("verify names the result %s" % word, word in vc)
        check("setup-verification names the result %s" % word, word in sv)
    for word in VERDICTS:
        check("verify names the verdict %s" % word, word in vc)

    check("the generated harness has no verdicts of its own",
          not re.search(r"`met`|`not met`|conflicts with observed|touches suspected bug", sv + im),
          "old review-table vocabulary is back")
    check("the generated harness hands verdicts to verify", "verify" in gen)
    check("the generated README has no YAML frontmatter",
          not re.search(r"^---\s*\nname:", gen, re.M))
    check("setup-verification targets .github/verification/ with manifest and probes",
          ".github/verification/" in sv and "manifest.json" in sv and "probes/" in sv and "verify run" in sv)
    check("verify supports change mode and no-diff mode",
          '"mode":' in vc and "Change mode" in vc and "No-diff mode" in vc)
    check("verify forbids stash and reset over the working tree, and the harness does not repeat it",
          re.search(r"[Nn]ever stash, reset", vc) is not None and re.search(r"[Nn]ever stash, reset", gen) is None)
    check("required never depends on whether a check can run here",
          "never from whether it can run here" in vc_norm and "never from whether it can run here" in sv_norm)
    check("a known failure is a hint until confirmed on the base",
          "Known failures" in sv and "hint, not evidence" in vc_norm)
    check("skipped tests are not evidence", "skipped test" in vc_norm and "skipped prove nothing" in im_norm)
    check("check must print every row and fail on an unreadable one",
          "**every row**" in sv and "never skipped" in sv_norm)
    check("affected accepts a commit range", "<a>..<b>" in sv)
    check("the fingerprint never includes the evidence it guards",
          "always excluding `.verify/`" in sv_norm)
    check("verify passes a commit range's own endpoints, not HEAD",
          "`<a>..<b>` for a commit range" in vc_norm and "<base>..HEAD` for a commit range" not in vc_norm)
    check("verify ends with a JSON verdict", '"verdict":' in vc)
    check("affected follows shared code through uses:, and marks those areas",
          "`uses:`" in sv and "via <path>" in sv)
    check("verify and implement turn unmapped paths into criteria or gaps",
          "`unmapped:`" in vc and "**Not verified**" in vc and "`unmapped:`" in im)
    check("runs are isolated: own port and data, a url command, no fixed port in drive lines",
          "One run never touches another's" in sv and "| `url` |" in sv
          and "## Isolation" in gen and "localhost:8000" not in sv)
    check("old runs can be cleaned without touching a live one",
          "| `clean [--keep <n>] [--yes]` |" in sv and "nothing outside `.verify/`" in sv)
    check("cleaning deletes only after the user agrees to the list",
          "only with `--yes`" in sv and "only after the user agrees" in sv_norm
          and "after the user agrees to the list" in gen_norm)
    check("a server never outlives its run",
          "also after a failed step" in gen_norm and "also when a step failed" in vc_norm
          and "even after a failed step" in im_norm)
    check("implement no longer reads a review table from the project skill",
          "review-against-the-goal" not in im)

    print()
    if FAILURES:
        print("%d failure(s): %s" % (len(FAILURES), ", ".join(FAILURES)))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
