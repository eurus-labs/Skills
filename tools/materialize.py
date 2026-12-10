#!/usr/bin/env python3
"""Copy shared/ sources into the skills that declare them.

A plugin installs standalone, so anything a SKILL.md references must live inside that
skill's own folder. Shared content is therefore authored once under shared/ and copied
into each skill that lists it in shared/materialization.json:

    {"skills": {"<plugin>/<skill>": [{"source": "shared/<path>", "destination": "<path>"}]}}

`source` is relative to the repository root and must lie under shared/. `destination`
is relative to plugins/<plugin>/skills/<skill>/. Skills are sorted by ID and entries by
destination. One source may go to several skills.

The whole map is checked before anything is written: a missing or out-of-tree source,
an unknown skill, a destination outside the skill folder or one that is an existing
directory, two entries for one file, a repeated key (a skill ID twice would silently drop
the first block), or a malformed map prints the skill and entry, writes nothing and
exits 1.

The copies are committed, because `copilot plugin marketplace add` reads the repository
directly -- a plugin missing its materialized files would install broken.

Usage:
    python3 tools/materialize.py            # write the copies
    python3 tools/materialize.py --check    # report drift, write nothing, exit 1 if stale
"""

import argparse
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP_REL = "shared/materialization.json"
NAME_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")

BANNER_MD = (
    "<!-- GENERATED FILE -- DO NOT EDIT.\n"
    "     Source: shared/{src}\n"
    "     Regenerate: python3 tools/materialize.py -->\n\n"
)
BANNER_PY = (
    "# GENERATED FILE -- DO NOT EDIT.\n"
    "# Source: shared/{src}\n"
    "# Regenerate: python3 tools/materialize.py\n"
)


def banner_for(rel):
    if rel.endswith(".md"):
        return BANNER_MD.format(src=rel)
    if rel.endswith(".py"):
        return BANNER_PY.format(src=rel)
    return ""


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def contained(root, *parts):
    """Resolve root/parts and return it only if it stays strictly inside root.

    A bad entry -- `../../AGENTS.md`, or an absolute path -- would otherwise make write
    mode clobber a file outside the skill, or copy a source from outside shared/.
    Refuse instead of trusting the path.
    """
    base = os.path.realpath(root)
    target = os.path.realpath(os.path.join(base, *parts))
    if target.startswith(base + os.sep):
        return target
    return None


def render(root, rel):
    """The exact bytes the materialized copy should contain.

    `rel` is the source path under shared/; load_map has already validated it.
    """
    body = read(os.path.join(root, "shared", rel))
    if rel.endswith(".py") and body.startswith("#!"):
        shebang, _, remainder = body.partition("\n")
        return shebang + "\n" + banner_for(rel) + remainder
    return banner_for(rel) + body


class DuplicateKey(ValueError):
    pass


def _no_duplicate_keys(pairs):
    """object_pairs_hook: json.loads would keep only the last of a repeated key."""
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise DuplicateKey("key %r appears more than once" % key)
        seen[key] = value
    return seen


def load_map(root):
    """Return ([(skill_id, destination, source_under_shared, dest_path)], [problem]).

    Checks the shape and every path before anything is written.
    """
    path = os.path.join(root, *MAP_REL.split("/"))
    if not os.path.isfile(path):
        return [], ["%s does not exist" % MAP_REL]
    try:
        data = json.loads(read(path), object_pairs_hook=_no_duplicate_keys)
    except DuplicateKey as exc:
        return [], ["%s: %s" % (MAP_REL, exc)]
    except ValueError as exc:
        return [], ["%s is not valid JSON: %s" % (MAP_REL, exc)]
    if not isinstance(data, dict) or set(data) != {"skills"}:
        return [], ['%s must be an object with exactly one key, "skills"' % MAP_REL]
    skills = data["skills"]
    if not isinstance(skills, dict):
        return [], ['%s: "skills" must be an object keyed by <plugin>/<skill>' % MAP_REL]

    problems, entries, seen = [], [], {}
    for skill_id, items in skills.items():
        parts = skill_id.split("/")
        if len(parts) != 2 or not all(NAME_RE.fullmatch(part) for part in parts):
            problems.append("skill %r: the ID must be <plugin>/<skill>, each a "
                            "lowercase kebab-case name" % skill_id)
            continue
        skill_dir = contained(os.path.join(root, "plugins"), parts[0], "skills", parts[1])
        if skill_dir is None:
            problems.append("skill %r: the skill folder is outside plugins/" % skill_id)
            continue
        if not os.path.isfile(os.path.join(skill_dir, "SKILL.md")):
            problems.append("skill %r: plugins/%s/skills/%s/SKILL.md does not exist"
                            % (skill_id, parts[0], parts[1]))
            continue
        if not isinstance(items, list):
            problems.append("skill %r: the value must be a list of entries" % skill_id)
            continue
        for number, item in enumerate(items, 1):
            label = "skill %r entry %d" % (skill_id, number)
            if (not isinstance(item, dict) or set(item) != {"source", "destination"}
                    or not all(isinstance(v, str) and v for v in item.values())):
                problems.append('%s: must be {"source": "...", "destination": "..."} '
                                "with two non-empty strings and no other key (got %r)"
                                % (label, item))
                continue
            source, destination = item["source"], item["destination"]
            label = "%s (%s -> %s)" % (label, source, destination)
            under = source[len("shared/"):]
            if (not source.startswith("shared/")
                    or contained(os.path.join(root, "shared"), under) is None):
                problems.append("%s: source is outside shared/" % label)
                continue
            if not os.path.isfile(os.path.join(root, "shared", under)):
                problems.append("%s: source does not exist" % label)
                continue
            dest = contained(skill_dir, destination)
            if dest is None:
                problems.append("%s: destination is outside the skill folder" % label)
                continue
            if os.path.lexists(dest) and not os.path.isfile(dest):
                problems.append("%s: destination exists and is not a regular file" % label)
                continue
            parent = os.path.dirname(dest)
            while not os.path.lexists(parent):
                parent = os.path.dirname(parent)
            if not os.path.isdir(parent):
                problems.append("%s: a parent of the destination is a file, not a "
                                "directory" % label)
                continue
            if dest in seen:
                problems.append("%s: same final file as %s" % (label, seen[dest]))
                continue
            seen[dest] = label
            entries.append((skill_id, destination, under, dest))
    return entries, problems


def run(check, root=REPO):
    entries, problems = load_map(root)
    if problems:
        for line in problems:
            print("ERROR %s" % line)
        print("\n%d error(s) in %s; nothing written." % (len(problems), MAP_REL))
        return 1

    stale, written = [], []
    for skill_id, destination, under, dest in entries:
        expected = render(root, under)
        current = read(dest) if os.path.isfile(dest) else None
        if current == expected:
            continue

        if check:
            reason = "missing" if current is None else "out of date"
            stale.append("%s/%s (%s)" % (skill_id, destination, reason))
        else:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write(expected)
            if destination.endswith(".py"):
                os.chmod(dest, 0o755)
            written.append("%s/%s" % (skill_id, destination))

    if check:
        for line in stale:
            print("STALE %s" % line)
        if stale:
            print("\n%d stale. Run: python3 tools/materialize.py" % len(stale))
            return 1
        print("materialize: all copies up to date")
        return 0

    for line in written:
        print("wrote %s" % line)
    print("materialize: %d file(s) written" % len(written))
    return 0


def main(argv=None):
    # Parse before reading or writing anything: an unknown flag exits 2 and touches no file.
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n")[0],
        epilog="Without --check the copies are written; with it, drift is reported and nothing is written.")
    parser.add_argument("--check", action="store_true",
                        help="report drift, write nothing, exit 1 if a copy is stale or missing")
    args = parser.parse_args(argv)
    return run(check=args.check)


if __name__ == "__main__":
    sys.exit(main())
