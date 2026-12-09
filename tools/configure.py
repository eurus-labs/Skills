#!/usr/bin/env python3
"""Apply `internal.config.json` to an internal export of this repository.

An export (`tools/export_internal.py`) carries neutral placeholder values for every organization, person, repository
and host name. `.internal-config.state.json` records, for each config key, the value now in the tree and the files
that hold it. This script replaces each key's current value with the one in `internal.config.json`, only in those
files, then rebuilds `catalog.json`. It can be run again any number of times.

    python3 tools/configure.py            # apply internal.config.json
    python3 tools/configure.py --check    # write nothing; exit 1 when the tree does not match the config

It refuses, and writes nothing, when
- a value is invalid (kebab-case names, `owner/name`, `https://` URLs, no quotes, backslashes, angle brackets, `&`
  in a value, and no control character in any value, a URL included);
- the config and the state file do not list the same keys, or two keys share a value (`marketplace_source`, the git
  URL of `plugin marketplace add`, follows the `https` rule: an `http://` URL or one with a space is refused);
- the state file lists a path that is absolute, has a `..` part or a backslash, or resolves outside the repository;
- a current value is missing from a file the state file lists for it (someone edited it by hand);
- a new value already occurs in a file being rewritten (a file the state file lists for a key that changes), so the
  replacement could not tell it from the real thing. The same text in a file the state file does not list is
  harmless: that file is never touched, so it does not block a name such as `platform`.

`--check` also fails while a default placeholder remains in a tree whose config sets a real value.

Standard library only. No network. Writes only inside the repository it runs in: the files the state file lists,
`.internal-config.state.json`, and `catalog.json` (rebuilt with `tools/build_catalog.py`).
"""

import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = "internal.config.json"
STATE = ".internal-config.state.json"
CATALOG_BUILDER = os.path.join("tools", "build_catalog.py")

# The files that hold the config itself never count as places a value occurs.
SKIP_FILES = {CONFIG, STATE}
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
MAX_BYTES = 8 * 1024 * 1024

KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
OWNER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
# Values land in JSON strings, JavaScript string literals, HTML and Markdown, so these never go in one.
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
UNSAFE = re.compile(r"[\x00-\x1f\x7f\"'`\\<>&]")


class ConfigureError(Exception):
    """The run cannot continue; the message says why and what to do. Nothing was written."""


class CatalogError(Exception):
    """The files were updated, but the catalog could not be rebuilt."""


def check_value(key, rule, value):
    """Return a problem with `value` for `key` under `rule`, or None."""
    if not isinstance(value, str) or not value.strip():
        return "%s must be a non-empty string" % key
    if CONTROL.search(value):
        return "%s must not contain control characters" % key
    if value != value.strip():
        return "%s must not start or end with a space" % key
    if rule != "https" and UNSAFE.search(value):
        return "%s must not contain quotes, backslashes, angle brackets, & or control characters" % key
    if rule == "kebab" and not KEBAB.match(value):
        return "%s must be lowercase kebab-case (letters, digits, single hyphens): %r" % (key, value)
    if rule == "owner/name" and not OWNER_NAME.match(value):
        return "%s must look like owner/name: %r" % (key, value)
    if rule == "https":
        if not value.startswith("https://") or len(value) <= len("https://"):
            return "%s must be an https:// URL: %r" % (key, value)
        if re.search(r"[\s\"'`\\<>]", value):
            return "%s must not contain spaces, quotes, backslashes or angle brackets: %r" % (key, value)
    return None


def read_json(path, what):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise ConfigureError("%s not found: %s" % (what, path))
    except (OSError, ValueError) as exc:
        raise ConfigureError("%s is not readable JSON: %s (%s)" % (what, path, exc))
    if not isinstance(data, dict):
        raise ConfigureError("%s must hold a JSON object: %s" % (what, path))
    return data


def load(root):
    """Read the config and the state; return (config values, state)."""
    config = read_json(os.path.join(root, CONFIG), CONFIG)
    state = read_json(os.path.join(root, STATE), STATE)
    keys = state.get("keys")
    if not isinstance(keys, dict) or not keys:
        raise ConfigureError("%s has no keys; take a fresh export" % STATE)
    values = config
    problems = []
    for key in sorted(set(values) - set(keys)):
        problems.append("%s sets %r, which the export does not know" % (CONFIG, key))
    for key in sorted(set(keys) - set(values)):
        problems.append("%s is missing %r" % (CONFIG, key))
    if problems:
        raise ConfigureError("\n".join(problems))
    for key in sorted(values):
        problem = check_value(key, keys[key].get("rule", "text"), values[key])
        if problem:
            problems.append("%s: %s" % (CONFIG, problem))
    if problems:
        raise ConfigureError("\n".join(problems))
    seen = {}
    for key in sorted(values):
        if values[key] in seen:
            problems.append("%s and %s share the value %r; each key needs its own" % (seen[values[key]], key, values[key]))
        seen[values[key]] = key
    if problems:
        raise ConfigureError("\n".join(problems))
    return values, state


def pattern_for(values):
    """One pattern for several values, longest first, so a value inside a longer one is not mistaken for it."""
    ordered = sorted(set(values), key=lambda v: (-len(v), v))
    return re.compile("|".join(re.escape(v) for v in ordered))


def tokens(text, pattern, owners):
    """Count, per key, the occurrences in `text`. `owners` maps a value to its key."""
    counts = {}
    for match in pattern.finditer(text):
        key = owners[match.group(0)]
        counts[key] = counts.get(key, 0) + 1
    return counts


def tree_files(root):
    """Yield (relative path, text) for every text file under root, in sorted order."""
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if rel in SKIP_FILES or os.path.islink(full):
                continue
            try:
                if os.path.getsize(full) > MAX_BYTES:
                    continue
                with open(full, "rb") as fh:
                    text = fh.read().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            yield rel, text


def safe_path(root, rel):
    """The full path of a state-file entry, or ConfigureError when it could leave the root.

    The entry is input: it must be a plain relative path with `/` separators, and what it resolves to (through any
    symlink) must stay inside the root."""
    plain = (isinstance(rel, str) and rel and not rel.startswith("/") and "\\" not in rel and "\0" not in rel
             and not re.match(r"^[A-Za-z]:", rel) and all(part not in ("", ".", "..") for part in rel.split("/")))
    full = os.path.join(root, *rel.split("/")) if plain else None
    if full is not None:
        real_root, real = os.path.realpath(root), os.path.realpath(full)
        plain = os.path.commonpath([real_root, real]) == real_root
    if not plain:
        raise ConfigureError("refusing the path %r from %s: it is not a plain relative path that stays inside the "
                             "repository (it is absolute, has an empty, `.` or `..` part or a backslash, or resolves "
                             "outside)" % (rel, STATE))
    return full


def read_text(root, rel):
    path = safe_path(root, rel)
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8")
    except FileNotFoundError:
        raise ConfigureError("%s is listed in %s but does not exist" % (rel, STATE))
    except UnicodeDecodeError:
        raise ConfigureError("%s is listed in %s but is not UTF-8 text" % (rel, STATE))


def write_text(root, rel, text):
    path = safe_path(root, rel)
    tmp = path + ".configure-tmp"
    with open(tmp, "wb") as fh:
        fh.write(text.encode("utf-8"))
    try:
        os.chmod(tmp, os.stat(path).st_mode & 0o7777)
    except OSError:
        pass
    os.replace(tmp, path)


def count_tree(root, pattern, owners):
    """Per key, per file: how many times its value occurs."""
    found = {}
    for rel, text in tree_files(root):
        for key, count in tokens(text, pattern, owners).items():
            found.setdefault(key, {})[rel] = count
    return found


def current_values(state):
    return {key: info["value"] for key, info in state["keys"].items()}


def missing_from_files(root, state, keys):
    """Listed files that hold a key's current value fewer times than recorded."""
    values = current_values(state)
    pattern = pattern_for(values.values())
    owners = {v: k for k, v in values.items()}
    problems = []
    cache = {}
    for key in sorted(keys):
        for rel, expected in sorted(state["keys"][key].get("files", {}).items()):
            if rel not in cache:
                cache[rel] = tokens(read_text(root, rel), pattern, owners)
            actual = cache[rel].get(key, 0)
            if actual < expected:
                problems.append("%s: %s %r occurs %d time(s), the state file records %d; it was edited by hand"
                                % (rel, key, values[key], actual, expected))
    return problems


def plan(root, config, state):
    """Work out the new text of every file that changes, or raise before anything is written."""
    keys = state["keys"]
    cur = current_values(state)
    changed = sorted(k for k in keys if config[k] != cur[k])
    if not changed:
        return changed, {}, {}
    problems = missing_from_files(root, state, changed)
    if problems:
        raise ConfigureError("\n".join(problems))

    pattern = pattern_for(cur.values())
    owners = {v: k for k, v in cur.items()}
    files = sorted({rel for k in changed for rel in keys[k].get("files", {})})
    inserted = {k: 0 for k in changed}
    put = {}
    new_text = {}
    for rel in files:
        text = read_text(root, rel)

        def swap(match, rel=rel):
            key = owners[match.group(0)]
            if key in changed and rel in keys[key].get("files", {}):
                inserted[key] += 1
                put[(key, rel)] = put.get((key, rel), 0) + 1
                return config[key]
            return match.group(0)

        replaced = pattern.sub(swap, text)
        if replaced != text:
            new_text[rel] = replaced

    # A new value that already occurs in a file being rewritten could not be told from a real use of it later.
    # Files the state file does not list for a changed key are never touched, so what they hold cannot matter.
    after = {k: config[k] if k in changed else cur[k] for k in keys}
    after_pattern = pattern_for(after.values())
    after_owners = {v: k for k, v in after.items()}
    extra = {}
    for rel in files:
        text = new_text.get(rel)
        if text is None:
            text = read_text(root, rel)
        for key, count in tokens(text, after_pattern, after_owners).items():
            if key in changed and count > put.get((key, rel), 0):
                extra.setdefault(key, {})[rel] = count - put.get((key, rel), 0)
    problems = []
    for key in changed:
        if key in extra:
            problems.append("%s: the new value %r already occurs %d time(s) in a file being rewritten, outside the "
                            "places being replaced (in %s)"
                            % (key, config[key], sum(extra[key].values()), ", ".join(sorted(extra[key])[:3])))
    if problems:
        raise ConfigureError("\n".join(problems))
    return changed, new_text, inserted


def rebuild_catalog(root):
    builder = os.path.join(root, CATALOG_BUILDER)
    if not os.path.isfile(builder):
        return "skipped (no %s)" % CATALOG_BUILDER.replace(os.sep, "/")
    done = subprocess.run([sys.executable, builder], cwd=root, capture_output=True, text=True)
    if done.returncode != 0:
        raise CatalogError("the files were updated but the catalog could not be rebuilt; fix it and run "
                           "`python3 %s`:\n%s" % (CATALOG_BUILDER.replace(os.sep, "/"), (done.stderr or done.stdout).strip()))
    return "rebuilt"


def apply(root):
    config, state = load(root)
    changed, new_text, inserted = plan(root, config, state)
    if not changed:
        problems = check(root, quiet=True)
        if problems:
            raise ConfigureError("nothing to change, but the tree does not match the config:\n" + "\n".join(problems))
        print("configure: nothing to change; the tree already matches %s" % CONFIG)
        return 0
    cur = current_values(state)
    for rel in sorted(new_text):
        write_text(root, rel, new_text[rel])
    values = {k: config[k] if k in changed else cur[k] for k in state["keys"]}
    pattern = pattern_for(values.values())
    owners = {v: k for k, v in values.items()}
    # Recount only in the files already listed, so an unlisted file that happens to hold a value never joins a list.
    counts = {rel: tokens(read_text(root, rel), pattern, owners)
              for rel in {r for info in state["keys"].values() for r in info.get("files", {})}}
    for key, info in state["keys"].items():
        listed = info.get("files", {})
        info["value"] = values[key]
        info["files"] = {rel: counts[rel][key] for rel in sorted(listed) if counts[rel].get(key, 0)}
    with open(os.path.join(root, STATE), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
        fh.write("\n")
    for key in changed:
        print("configure: %s: %r -> %r (%d place(s) in %d file(s))"
              % (key, cur[key], config[key], inserted[key], len(state["keys"][key]["files"])))
    print("configure: updated %d file(s)" % len(new_text))
    print("configure: catalog.json %s" % rebuild_catalog(root))
    return 0


def check(root, quiet=False):
    """Return the ways the tree differs from the config; empty when it matches."""
    config, state = load(root)
    keys = state["keys"]
    cur = current_values(state)
    problems = []
    for key in sorted(keys):
        if config[key] != cur[key]:
            problems.append("%s: the config says %r but the tree holds %r; run python3 tools/configure.py"
                            % (key, config[key], cur[key]))
    problems += missing_from_files(root, state, keys)
    # A default placeholder left behind where a real value was set.
    stale = {keys[k]["default"]: k for k in keys if cur[k] != keys[k]["default"] and "default" in keys[k]}
    if stale:
        owners = {v: k for k, v in cur.items()}
        owners.update(stale)
        pattern = pattern_for(owners.keys())
        for rel, text in tree_files(root):
            for match in pattern.finditer(text):
                if match.group(0) in stale and match.group(0) not in cur.values():
                    line = text.count("\n", 0, match.start()) + 1
                    problems.append("%s:%d: the default placeholder %r for %s is still here"
                                    % (rel, line, match.group(0), stale[match.group(0)]))
    if not quiet:
        if problems:
            for line in problems:
                print("configure --check: " + line, file=sys.stderr)
            print("configure --check: FAILED (%d problem(s))" % len(problems), file=sys.stderr)
        else:
            print("configure --check: ok -- the tree matches %s" % CONFIG)
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Apply internal.config.json to this internal copy.")
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 when the tree does not match the config")
    parser.add_argument("--root", default=ROOT, help="the repository to configure (default: the one holding this script)")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    try:
        if args.check:
            return 1 if check(root) else 0
        return apply(root)
    except ConfigureError as exc:
        if args.check:
            print("configure --check: %s" % exc, file=sys.stderr)
        else:
            print("configure: refused, nothing was written\n%s" % exc, file=sys.stderr)
        return 1
    except CatalogError as exc:
        print("configure: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
