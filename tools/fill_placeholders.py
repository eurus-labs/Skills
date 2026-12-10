#!/usr/bin/env python3
"""Fill the {{PLACEHOLDER}} names in this repository from one config file.

This repository ships with no real organization, repository or product name. Every such value is a
placeholder such as {{ORG_NAME}}. Write your values once in a TOML file (start from
config.example.toml), then run this script.

    # recommended: write a filled copy and keep this checkout untouched (so you can re-run it)
    python3 tools/fill_placeholders.py my-config.toml --out ../my-skills

    # or fill this checkout itself (run `git checkout .` to get the placeholders back)
    python3 tools/fill_placeholders.py my-config.toml --in-place

    # list placeholders that are still unfilled (no config needed); exit 1 if any are left
    python3 tools/fill_placeholders.py --check [DIR]

Add --verify to run the repository's own checks on the result (tools/validate.py,
tools/materialize.py --check, tools/build_catalog.py --check).

The names, what they mean and an example value are in doc/placeholders.md.

Standard library only (Python 3.11+, for tomllib). No network call. With --out it writes only under
that folder; with --in-place it rewrites text files in this checkout and nothing else.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# key -> (rule, meaning). The key is also the placeholder name: {{KEY}}.
KEYS = {
    "ORG_NAME": ("kebab", "The organization that owns the marketplace (owner.name in marketplace.json)."),
    "MARKETPLACE_NAME": ("kebab", "The marketplace name, the part after @ in `plugin install <plugin>@<marketplace>`."),
    "AUTHOR_NAME": ("text", "The plugin author (author.name in plugin.json)."),
    "PRODUCT_NAME": ("text", "The product name shown on the web page."),
    "REPO_SLUG": ("owner/name", "The repository as owner/name, used in `marketplace add` and in the catalog."),
    "REPO_URL": ("https", "The https URL of the repository (no trailing slash)."),
    "PAGES_URL": ("https", "The https URL of the published web page."),
    "CATALOG_URL": ("https", "The https URL of the raw catalog.json the page reads."),
}

# Files that talk about the placeholders and must keep them.
SKIP_FILES = {
    "tools/fill_placeholders.py",
    "tests/test_fill_placeholders.py",
    "config.example.toml",
    "doc/placeholders.md",
}
SKIP_DIRS = {".git", "node_modules", "__pycache__", "_site", ".verify"}

TOKEN = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SLUG = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
# A value ends up inside JSON, JavaScript, Python and HTML text, so none of these may appear in it.
UNSAFE = set("\"'`\\<>{}\n\r\t$")


class ConfigError(Exception):
    """The config cannot be used; the message says which key and why."""


def load_config(path):
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except OSError as exc:
        raise ConfigError("cannot read %s: %s" % (path, exc))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError("%s is not valid TOML: %s" % (path, exc))
    problems = []
    for key in sorted(set(data) - set(KEYS)):
        problems.append("unknown key %s (known keys: %s)" % (key, ", ".join(KEYS)))
    for key, (rule, _meaning) in KEYS.items():
        if key not in data:
            problems.append("missing key %s" % key)
            continue
        value = data[key]
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            problems.append("%s must be a non-empty text with no space at either end" % key)
        elif UNSAFE & set(value):
            problems.append("%s must not contain quotes, backslash, < > { } $ or a line break" % key)
        elif rule == "kebab" and not KEBAB.match(value):
            problems.append("%s must be lowercase words joined by '-', like my-team (got %r)" % (key, value))
        elif rule == "owner/name" and not SLUG.match(value):
            problems.append("%s must look like owner/name (got %r)" % (key, value))
        elif rule == "https" and (not value.startswith("https://") or value.endswith("/") and key == "REPO_URL"):
            problems.append("%s must start with https://%s (got %r)" % (key, " and have no trailing /" if key == "REPO_URL" else "", value))
    if problems:
        raise ConfigError("%s:\n  - %s" % (path, "\n  - ".join(problems)))
    return data


def text_files(root):
    """Yield (relative path with /, absolute path) of every file under root, skipping tool folders."""
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            path = os.path.join(base, name)
            if os.path.islink(path):
                continue
            yield os.path.relpath(path, root).replace(os.sep, "/"), path


def read_text(path):
    """The file's text, or None when it is not UTF-8 text (an image, an archive)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        if b"\0" in raw:
            return None
        return raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def find_tokens(root):
    """{relative path: sorted placeholder names} for every file that still holds a placeholder."""
    found = {}
    for rel, path in text_files(root):
        if rel in SKIP_FILES:
            continue
        text = read_text(path)
        if text is None:
            continue
        names = sorted(set(TOKEN.findall(text)))
        if names:
            found[rel] = names
    return found


def fill(root, config):
    """Replace every known placeholder under root. Returns (files changed, replacements made)."""
    files = count = 0
    for rel, path in text_files(root):
        if rel in SKIP_FILES:
            continue
        text = read_text(path)
        if text is None:
            continue
        changed = TOKEN.sub(lambda m: config.get(m.group(1), m.group(0)), text)
        if changed != text:
            count += sum(1 for m in TOKEN.finditer(text) if m.group(1) in config)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(changed)
            files += 1
    return files, count


def copy_tree(src, dst):
    if os.path.exists(dst) and os.listdir(dst):
        raise ConfigError("--out %s already exists and is not empty" % dst)
    here = os.path.realpath(src)
    there = os.path.realpath(dst)
    if there == here or there.startswith(here + os.sep):
        raise ConfigError("--out must be outside this repository")
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*SKIP_DIRS), dirs_exist_ok=True)


def verify(root):
    """Run the repository's own checks on root. Returns True when all pass."""
    steps = [
        ("structure", ["tools/validate.py"]),
        ("shared copies", ["tools/materialize.py", "--check"]),
        ("catalog.json", ["tools/build_catalog.py", "--check"]),
    ]
    ok = True
    for label, args in steps:
        proc = subprocess.run([sys.executable, "-I"] + args, cwd=root, capture_output=True, text=True)
        print("%s  %s" % ("ok  " if proc.returncode == 0 else "FAIL", label))
        if proc.returncode != 0:
            ok = False
            print((proc.stdout + proc.stderr).strip()[-2000:])
    return ok


def report_left(root):
    left = find_tokens(root)
    for rel, names in left.items():
        print("  %s: %s" % (rel, ", ".join("{{%s}}" % n for n in names)))
    return left


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fill {{PLACEHOLDER}} names from a TOML config file.")
    parser.add_argument("config", nargs="?", help="the TOML file (see config.example.toml); not needed with --check")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--out", metavar="DIR", help="copy the repository to this new or empty folder and fill the copy")
    where.add_argument("--in-place", action="store_true", help="fill this checkout itself")
    parser.add_argument("--check", nargs="?", const=REPO, metavar="DIR",
                        help="only list placeholders still unfilled in DIR (default: this checkout); exit 1 if any")
    parser.add_argument("--verify", action="store_true", help="after filling, run validate, materialize --check and build_catalog --check")
    args = parser.parse_args(argv)

    try:
        if args.check is not None:
            left = report_left(args.check)
            print("%d file(s) still hold a placeholder." % len(left) if left else "No placeholder is left.")
            return 1 if left else 0
        if not args.config:
            parser.error("give the config file, or use --check")
        if not (args.out or args.in_place):
            parser.error("choose --out DIR (a filled copy) or --in-place (fill this checkout)")
        config = load_config(args.config)
        target = REPO
        if args.out:
            target = os.path.abspath(args.out)
            copy_tree(REPO, target)
        files, count = fill(target, config)
        print("Filled %d placeholder(s) in %d file(s) under %s" % (count, files, target))
        left = report_left(target)
        if left:
            print("Some placeholders are not in the config. Add them or remove them from the files above.")
            return 1
        if args.verify and not verify(target):
            return 1
        return 0
    except ConfigError as exc:
        print("ERROR %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
