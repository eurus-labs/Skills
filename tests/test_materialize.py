#!/usr/bin/env python3
"""materialize.py validates the whole map first, writes nothing on error, and reports drift.

Every case builds a throwaway repository tree, so the real plugins are never touched.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import materialize

failures = []


def check(label, ok, detail=""):
    print("%s   %s" % ("ok " if ok else "FAIL", label))
    if not ok:
        failures.append("%s: %s" % (label, detail))


def write(root, rel, text):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_repo(skills):
    """A tree with two skills, two shared sources and the given map; returns its root."""
    root = tempfile.mkdtemp()
    write(root, "shared/scripts/tool.py", "#!/usr/bin/env python3\nprint('hi')\n")
    write(root, "shared/references/guide.md", "# Guide\n")
    write(root, "plugins/alpha/skills/one/SKILL.md", "one\n")
    write(root, "plugins/alpha/skills/two/SKILL.md", "two\n")
    write(root, "outside.txt", "keep\n")
    raw = skills if isinstance(skills, str) else json.dumps({"skills": skills})
    write(root, "shared/materialization.json", raw)
    return root


def tree(root):
    """Every file under root with its bytes, to prove a run wrote nothing."""
    seen = {}
    for dirpath, _, names in os.walk(root):
        for name in names:
            path = os.path.join(dirpath, name)
            with open(path, "rb") as fh:
                seen[os.path.relpath(path, root)] = fh.read()
    return seen


def run(root, check_mode):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = materialize.run(check_mode, root=root)
    return code, out.getvalue()


def entry(source, destination):
    return {"source": source, "destination": destination}


GOOD = {"alpha/one": [entry("shared/references/guide.md", "references/guide.md"),
                      entry("shared/scripts/tool.py", "scripts/tool.py")],
        "alpha/two": [entry("shared/scripts/tool.py", "scripts/tool.py")]}


def rejects(label, skills, needle, existing=None):
    """Both modes exit 1, name the offending part, and leave the tree untouched.

    `existing` is a file to create first, so a destination can name a directory or a file.
    """
    root = make_repo(skills)
    if existing:
        write(root, existing, "already here\n")
    try:
        before = tree(root)
        for mode in (False, True):
            code, out = run(root, mode)
            name = "%s (%s)" % (label, "--check" if mode else "write")
            check(name + ": exit 1", code == 1, "exit %s" % code)
            check(name + ": names %r" % needle, needle in out, out)
        check(label + ": writes nothing", tree(root) == before)
    finally:
        shutil.rmtree(root)


# A good map writes every copy, with the banner, the shebang first, and mode 0755 on .py.
root = make_repo(GOOD)
try:
    code, out = run(root, False)
    check("a good map writes and exits 0", code == 0, out)
    py = os.path.join(root, "plugins/alpha/skills/one/scripts/tool.py")
    md = os.path.join(root, "plugins/alpha/skills/one/references/guide.md")
    with open(py, encoding="utf-8") as fh:
        text = fh.read()
    check("the .py copy keeps the shebang first, then the banner",
          text.startswith("#!/usr/bin/env python3\n# GENERATED FILE -- DO NOT EDIT.\n"
                          "# Source: shared/scripts/tool.py\n"
                          "# Regenerate: python3 tools/materialize.py\nprint('hi')"), text)
    check("the .py copy is mode 0755", os.stat(py).st_mode & 0o777 == 0o755)
    with open(md, encoding="utf-8") as fh:
        check("the .md copy has the HTML banner",
              fh.read().startswith("<!-- GENERATED FILE -- DO NOT EDIT.\n"
                                   "     Source: shared/references/guide.md\n"))
    check("one source goes to two skills",
          os.path.isfile(os.path.join(root, "plugins/alpha/skills/two/scripts/tool.py")))

    after_first = tree(root)
    code, out = run(root, False)
    check("a second run writes nothing", code == 0 and "0 file(s) written" in out
          and tree(root) == after_first, out)
    code, out = run(root, True)
    check("--check passes on a fresh tree", code == 0, out)

    with open(py, "a", encoding="utf-8") as fh:
        fh.write("# hand edit\n")
    edited = tree(root)
    code, out = run(root, True)
    check("--check reports a hand-edited copy as out of date",
          code == 1 and "STALE alpha/one/scripts/tool.py (out of date)" in out, out)
    check("--check does not rewrite it", tree(root) == edited)

    os.remove(md)
    code, out = run(root, True)
    check("--check reports a missing copy as missing",
          code == 1 and "alpha/one/references/guide.md (missing)" in out, out)
    check("--check does not recreate it", not os.path.exists(md))
finally:
    shutil.rmtree(root)

# Each rejection in the plan, with the skill and entry named.
rejects("a source that does not exist",
        {"alpha/one": [entry("shared/scripts/nope.py", "scripts/nope.py")]},
        "shared/scripts/nope.py")
rejects("a source outside shared/",
        {"alpha/one": [entry("outside.txt", "outside.txt")]}, "source is outside shared/")
rejects("a source that climbs out of shared/",
        {"alpha/one": [entry("shared/../outside.txt", "outside.txt")]},
        "source is outside shared/")
rejects("a skill with no SKILL.md",
        {"alpha/ghost": [entry("shared/scripts/tool.py", "scripts/tool.py")]}, "alpha/ghost")
rejects("a skill ID that is not plugin/skill",
        {"alpha": [entry("shared/scripts/tool.py", "scripts/tool.py")]}, "<plugin>/<skill>")
rejects("a destination with ..",
        {"alpha/one": [entry("shared/scripts/tool.py", "../../../../outside.txt")]},
        "destination is outside the skill folder")
rejects("a destination that is absolute",
        {"alpha/one": [entry("shared/scripts/tool.py", "/tmp/materialize-escape.py")]},
        "destination is outside the skill folder")
rejects("a destination that is an existing directory",
        {"alpha/two": [entry("shared/scripts/tool.py", "scripts/tool.py")],
         "alpha/one": [entry("shared/references/guide.md", "references/guide.md"),
                       entry("shared/scripts/tool.py", "scripts/analyze")]},
        "skill 'alpha/one' entry 2", existing="plugins/alpha/skills/one/scripts/analyze/x.txt")
rejects("a destination under a path component that is a file",
        {"alpha/one": [entry("shared/scripts/tool.py", "blocker/tool.py")]},
        "a parent of the destination is a file", existing="plugins/alpha/skills/one/blocker")
rejects("an ID with a backslash",
        {"..\\..\\outside/one": [entry("shared/scripts/tool.py", "scripts/tool.py")]},
        "kebab-case")
rejects("an ID with uppercase letters",
        {"Alpha/one": [entry("shared/scripts/tool.py", "scripts/tool.py")]}, "kebab-case")
rejects("an ID with a trailing newline",
        {"alpha/one\n": [entry("shared/scripts/tool.py", "scripts/tool.py")]}, "kebab-case")
rejects("a destination that is the skill folder itself",
        {"alpha/one": [entry("shared/scripts/tool.py", ".")]},
        "destination is outside the skill folder")
rejects("two entries for the same final file",
        {"alpha/one": [entry("shared/scripts/tool.py", "scripts/tool.py"),
                       entry("shared/references/guide.md", "scripts/./tool.py")]},
        "same final file")
rejects("a map that is not valid JSON", "{not json", "not valid JSON")
rejects("a skill ID that appears twice",
        '{"skills": {"alpha/one": [{"source": "shared/scripts/tool.py", "destination": '
        '"scripts/tool.py"}], "alpha/one": [{"source": "shared/references/guide.md", '
        '"destination": "references/guide.md"}]}}', "key 'alpha/one' appears more than once")
rejects("a repeated key inside an entry",
        '{"skills": {"alpha/one": [{"source": "shared/scripts/tool.py", "source": '
        '"shared/references/guide.md", "destination": "a.md"}]}}',
        "key 'source' appears more than once")
rejects("a map with an unknown top-level key",
        '{"skills": {}, "extra": 1}', 'exactly one key, "skills"')
rejects("a map with no skills key", "{}", 'exactly one key, "skills"')
rejects("skills that is not an object", '{"skills": []}', "must be an object")
rejects("a skill whose value is not a list",
        {"alpha/one": {"source": "shared/scripts/tool.py"}}, "must be a list")
rejects("an entry missing a key",
        {"alpha/one": [{"source": "shared/scripts/tool.py"}]}, "entry 1")
rejects("an entry with a non-string value",
        {"alpha/one": [{"source": "shared/scripts/tool.py", "destination": 3}]}, "entry 1")
rejects("an entry with an unknown key",
        {"alpha/one": [{"source": "shared/scripts/tool.py", "destination": "a.py",
                        "mode": "0644"}]}, "entry 1")

# One bad entry among good ones still writes none of the good ones.
bad_mix = dict(GOOD)
bad_mix["alpha/two"] = [entry("shared/scripts/tool.py", "scripts/tool.py"),
                        entry("shared/scripts/missing.py", "scripts/missing.py")]
rejects("a bad entry beside good ones", bad_mix, "alpha/two")

# The command line: --help and an unknown flag run no write, whatever drifted before.
import subprocess  # noqa: E402

root = make_repo(GOOD)
try:
    write(root, "tools/materialize.py", open(materialize.__file__, encoding="utf-8").read())
    script = os.path.join(root, "tools", "materialize.py")

    def cli(*argv):
        done = subprocess.run([sys.executable, script, *argv], cwd=root, capture_output=True, text=True)
        return done.returncode, done.stdout, done.stderr

    check("the write form creates the copies", cli()[0] == 0)
    drifted = os.path.join(root, "plugins", "alpha", "skills", "one", "references", "guide.md")
    write(root, "plugins/alpha/skills/one/references/guide.md", "drifted by hand\n")
    before = tree(root)
    for flag in ("--help", "-h"):
        code, out, _ = cli(flag)
        check("%s prints usage, exits 0 and writes nothing" % flag,
              code == 0 and "usage:" in out and "--check" in out and tree(root) == before, "%s %r" % (code, out))
    for flag in ("--chek", "--nope", "extra"):
        code, out, err = cli(flag)
        check("%s exits 2 with usage and writes nothing" % flag,
              code == 2 and "usage:" in err and out == "" and tree(root) == before, "%s %r" % (code, err))
    code, out, _ = cli("--check")
    check("--check still reports the drift, writes nothing and exits 1",
          code == 1 and "STALE" in out and tree(root) == before, "%s %r" % (code, out))
    repair = cli()
    check("no argument still repairs the drift", repair[0] == 0 and "drifted by hand" not in open(drifted).read(), repr(repair))
    check("--check passes once the copies are current", cli("--check")[0] == 0)
finally:
    shutil.rmtree(root, ignore_errors=True)

if failures:
    print("\n%d failure(s):" % len(failures))
    for line in failures:
        print("  " + line)
    sys.exit(1)
print("\nall materialize checks passed")
