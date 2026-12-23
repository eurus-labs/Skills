#!/usr/bin/env python3
"""Set up, check, or update the LivingProcess gate files in a repository.

Standard library only, Python 3.12+. Writes only inside --root (writes nothing with --check).
Makes no network call. Setup and --update write nothing when a path they would create or write, or a folder
between --root and it, is a symlink, or resolves outside --root.

    setup_repo.py --root <repo>           # create files and folders; refuse to overwrite a different file
    setup_repo.py --root <repo> --check   # write nothing; exit 1 when clerk.py or workflow differs or is missing
    setup_repo.py --root <repo> --update  # replace clerk.py and workflow; never touch config/cards/verdicts/records
"""

import argparse
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
LP_DIR = ".livingprocess"
CONFIG_REL = LP_DIR + "/config.json"
CLERK_REL = LP_DIR + "/bin/clerk.py"
WORKFLOW_REL = ".github/workflows/living-process-check.yml"
DIRS = (LP_DIR + "/cards", LP_DIR + "/verdicts", LP_DIR + "/records")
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


def unsafe_paths(root):
    """(rel, problem) for every path setup may create or write, and every folder above it, that leaves --root.

    A symlink is refused even when it points inside the root; the resolved-path test also catches what is not
    a symlink but still leads elsewhere, such as a Windows directory junction.
    """
    rels = set()
    for rel in tuple(SOURCES) + DIRS:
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


def build_parser():
    p = argparse.ArgumentParser(prog="setup_repo.py", description=__doc__.split("\n")[0])
    p.add_argument("--root", default=".", help="repository root (default: the current folder)")
    p.add_argument("--check", action="store_true",
                   help="write nothing; exit 1 when clerk.py or workflow differs from the plugin copy")
    p.add_argument("--update", action="store_true",
                   help="replace clerk.py and workflow; never touch config.json, cards/, verdicts/, or records/")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.check and args.update:
        print("setup_repo: --check and --update cannot be used together", file=sys.stderr)
        return 2
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print("setup_repo: root directory does not exist: %s" % root, file=sys.stderr)
        return 2
    sources = load_sources()
    if sources is None:
        return 2
    if args.check:
        return check_repo(root, sources)
    unsafe = unsafe_paths(root)
    if unsafe:
        for rel, problem in unsafe:
            print("REFUSED %s: %s; nothing was written" % (rel, problem))
        return 1
    if args.update:
        return update_repo(root, sources)
    return setup_repo(root, sources)


if __name__ == "__main__":
    sys.exit(main())
