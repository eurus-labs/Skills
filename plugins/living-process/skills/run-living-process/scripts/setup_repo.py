#!/usr/bin/env python3
"""Set up, check, or update the LivingProcess gate files in a repository.

Standard library only, Python 3.12+. Writes only inside --root (writes nothing with --check).
Makes no network call. Setup, --update and --model-table write nothing when a path they would create or write,
or a folder between --root and it, is a symlink, or resolves outside --root.

--model-table is a mode of its own: it reads the given file and writes only .livingprocess/model-choice.md.
It opens no pull request.

    setup_repo.py --root <repo>           # create files and folders; refuse to overwrite a different file
    setup_repo.py --root <repo> --check   # write nothing; exit 1 when clerk.py or workflow differs or is missing
    setup_repo.py --root <repo> --update  # replace clerk.py and workflow; never touch config/cards/verdicts/records
    setup_repo.py --root <repo> --model-table <file>          # copy <file> over the model table
    setup_repo.py --root <repo> --model-table <file> --check  # write nothing; exit 1 when the copy differs or is missing
"""

import argparse
import contextlib
import os
import re
import stat
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
LP_DIR = ".livingprocess"
CONFIG_REL = LP_DIR + "/config.json"
CLERK_REL = LP_DIR + "/bin/clerk.py"
WORKFLOW_REL = ".github/workflows/living-process-check.yml"
DIRS = (LP_DIR + "/cards", LP_DIR + "/verdicts", LP_DIR + "/records")
TABLE_REL = LP_DIR + "/model-choice.md"
VERSION_RE = re.compile(rb"#\s*clerk-version:\s*(\S+)")

SOURCES = {
    CONFIG_REL: os.path.join(SKILL_DIR, "assets", "config.json"),
    CLERK_REL: os.path.join(SKILL_DIR, "scripts", "clerk.py"),
    WORKFLOW_REL: os.path.join(SKILL_DIR, "references", "living-process-check.yml"),
}
UPDATABLE = (CLERK_REL, WORKFLOW_REL)
CHECKLIST = (
    "Owner settings checklist:",
    '1. Confirm .livingprocess/config.json starts with "mode": "shadow"; change it to "enforce" only after '
    "one pull request shows the expected record.",
    "2. Set repository variable LP_OWNER_LOGINS (comma-separated logins) so owner approvals of the head commit "
    "clear the gate.",
    "3. Mark living-process-check / clerk as a required status check in branch protection or ruleset.",
    "4. Add a CODEOWNERS entry with required code-owner review for .github/workflows/**, "
    ".livingprocess/config.json, and .livingprocess/bin/**.",
)


def read_bytes(path):
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as fh:
        return fh.read()


def write_bytes(path, data, executable=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    if executable:
        os.chmod(path, 0o755)


def clerk_version(data):
    match = VERSION_RE.search(data or b"")
    return match.group(1).decode("utf-8", "replace") if match else "unknown"


def target_path(root, rel):
    return os.path.join(root, *rel.split("/"))


def unsafe_paths(root, targets):
    """(rel, problem) for every path of targets (those a mode may create or write), and every folder above it,
    that leaves --root.

    A symlink is refused even when it points inside the root; the resolved-path test also catches what is not
    a symlink but still leads elsewhere, such as a Windows directory junction.
    """
    rels = set()
    for rel in targets:
        parts = rel.split("/")
        rels.update("/".join(parts[:n]) for n in range(1, len(parts) + 1))
    base = os.path.normcase(os.path.realpath(root))
    found = []
    for rel in sorted(rels):
        path = target_path(root, rel)
        if os.path.islink(path):
            found.append((rel, "is a symlink"))
            continue
        real = os.path.normcase(os.path.realpath(path))
        if not real.startswith(os.path.join(base, "")):
            found.append((rel, "resolves outside --root"))
    return found


def load_sources():
    loaded = {}
    for rel, src in SOURCES.items():
        data = read_bytes(src)
        if data is None:
            print("setup_repo: missing plugin file %s" % src, file=sys.stderr)
            return None
        loaded[rel] = data
    return loaded


def check_repo(root, sources):
    stale = False
    for rel in UPDATABLE:
        dst = target_path(root, rel)
        current = read_bytes(dst)
        expected = sources[rel]
        if current is None:
            print("MISSING %s" % rel)
            stale = True
        elif current != expected:
            if rel == CLERK_REL:
                print("MISMATCH %s (found version %s; plugin version %s)"
                      % (rel, clerk_version(current), clerk_version(expected)))
            else:
                print("MISMATCH %s (differs from plugin template)" % rel)
            stale = True
        else:
            print("OK %s" % rel)
    return 1 if stale else 0


def update_repo(root, sources):
    for rel in UPDATABLE:
        dst = target_path(root, rel)
        current = read_bytes(dst)
        expected = sources[rel]
        if current == expected:
            print("unchanged %s" % rel)
            continue
        write_bytes(dst, expected, executable=(rel == CLERK_REL))
        print("created %s" % rel if current is None else "updated %s" % rel)
    for line in CHECKLIST:
        print(line)
    return 0


def setup_repo(root, sources):
    conflicts = []
    for rel, expected in sources.items():
        current = read_bytes(target_path(root, rel))
        if current is not None and current != expected:
            conflicts.append(rel)
    if conflicts:
        for rel in conflicts:
            print("REFUSED %s: exists with different content (use --update for clerk.py and workflow; "
                  "config.json is never overwritten)" % rel)
        return 1
    for rel_dir in DIRS:
        path = target_path(root, rel_dir)
        existed = os.path.isdir(path)
        os.makedirs(path, exist_ok=True)
        print("unchanged %s/" % rel_dir if existed else "created %s/" % rel_dir)
    for rel, expected in sources.items():
        dst = target_path(root, rel)
        current = read_bytes(dst)
        if current == expected:
            print("unchanged %s" % rel)
            continue
        write_bytes(dst, expected, executable=(rel == CLERK_REL))
        print("created %s" % rel)
    for line in CHECKLIST:
        print(line)
    return 0


def shown(path):
    """A path the caller gave, on one line and with forward slashes."""
    return " ".join(path.replace(os.sep, "/").splitlines())


def fail(code, message):
    print("setup_repo: %s" % message, file=sys.stderr)
    return code


def refuse(problems):
    for rel, problem in problems:
        print("REFUSED %s: %s; nothing was written" % (rel, problem))
    return 1


def replace_file(path, data):
    """Write data to a new file beside path and move it over path: path keeps its old bytes or gets all of data.

    The folder of path is made when it is missing, and removed again when the write fails.
    """
    folder = os.path.dirname(path)
    temp = "%s.%s.tmp" % (path, os.urandom(8).hex())
    made = done = False
    try:
        if not os.path.isdir(folder):
            os.mkdir(folder)
            made = True
        with open(temp, "xb") as fh:
            fh.write(data)
        if os.path.isfile(path):
            os.chmod(temp, stat.S_IMODE(os.stat(path).st_mode))
        os.replace(temp, path)
        done = True
    finally:
        if not done:
            with contextlib.suppress(OSError):
                os.remove(temp)
            if made:
                with contextlib.suppress(OSError):
                    os.rmdir(folder)


def model_table(root, source, check):
    """--model-table: copy the file source over the table in root, or with check only compare the two."""
    if not source:
        return fail(2, "--model-table needs a file, got an empty text")
    try:
        wanted = read_bytes(source)
    except OSError as exc:
        return fail(2, "cannot read %s: %s" % (shown(source), exc.strerror))
    if wanted is None:
        why = "is not a file" if os.path.exists(source) else "does not exist"
        return fail(2, "the model table %s: %s" % (why, shown(source)))
    if not wanted:
        return fail(2, "the model table is empty: %s" % shown(source))
    path = target_path(root, TABLE_REL)
    if not check:
        problems = unsafe_paths(root, (TABLE_REL,))
        folder = target_path(root, LP_DIR)
        if not problems and os.path.exists(folder) and not os.path.isdir(folder):
            problems = [(LP_DIR, "is not a folder")]
        if not problems and os.path.exists(path) and not os.path.isfile(path):
            problems = [(TABLE_REL, "is not a file")]
        if problems:
            return refuse(problems)
    try:
        current = read_bytes(path)
    except OSError as exc:
        return fail(2 if check else 1, "cannot read %s: %s" % (TABLE_REL, exc.strerror))
    if check:
        if current is None:
            print("MISSING %s" % TABLE_REL)
        elif current != wanted:
            print("MISMATCH %s (differs from the given table)" % TABLE_REL)
        else:
            print("OK %s" % TABLE_REL)
        return 0 if current == wanted else 1
    if current == wanted:
        print("unchanged %s" % TABLE_REL)
        return 0
    try:
        # Moving a file over a read-only one works on some systems, so a read-only copy is refused here.
        if current is not None and not (os.access(path, os.W_OK) and os.stat(path).st_mode & 0o222):
            return refuse([(TABLE_REL, "is read-only")])
        replace_file(path, wanted)
    except OSError as exc:
        return fail(1, "cannot write %s: %s" % (TABLE_REL, exc.strerror))
    print("%s %s" % ("created" if current is None else "updated", TABLE_REL))
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="setup_repo.py", description=__doc__.split("\n")[0])
    p.add_argument("--root", default=".", help="repository root (default: the current folder)")
    p.add_argument("--check", action="store_true",
                   help="write nothing; exit 1 when clerk.py or workflow differs from the plugin copy, or with "
                        "--model-table when the copy of the table differs or is missing")
    p.add_argument("--update", action="store_true",
                   help="replace clerk.py and workflow; never touch config.json, cards/, verdicts/, or records/")
    p.add_argument("--model-table", metavar="FILE",
                   help="copy a model table: reads FILE and writes only .livingprocess/model-choice.md in --root; "
                        "with --check writes nothing and exits 1 when the copy differs or is missing; not with "
                        "--update; makes no network call and opens no pull request")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.check and args.update:
        print("setup_repo: --check and --update cannot be used together", file=sys.stderr)
        return 2
    if args.model_table is not None and args.update:
        return fail(2, "--model-table and --update cannot be used together")
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print("setup_repo: root directory does not exist: %s" % root, file=sys.stderr)
        return 2
    if args.model_table is not None:
        return model_table(root, args.model_table, args.check)
    sources = load_sources()
    if sources is None:
        return 2
    if args.check:
        return check_repo(root, sources)
    unsafe = unsafe_paths(root, tuple(SOURCES) + DIRS)
    if unsafe:
        return refuse(unsafe)
    if args.update:
        return update_repo(root, sources)
    return setup_repo(root, sources)


if __name__ == "__main__":
    sys.exit(main())
