#!/usr/bin/env python3
"""Write an internal version of this repository: no outside organization, person, host or history.

    python3 tools/export_internal.py --out <empty folder>

The export holds the tracked files at `HEAD` (read from git, never from the working tree), no `.git` folder and
no history. `tools/internal_export.json`, read from the same HEAD snapshot unless `--mapping` names a file on disk,
says what changes:

- `remove`, `remove_text`: files and exact blocks of text that are logs of this repository's own work;
- `rename`: a file whose name carries an outside term;
- `replace`: each outside value becomes a config key's neutral default (or fixed neutral text);
- `write`: a file replaced by a starter;
- `allowed_outside_hosts`: the only paths that may keep an outside host.

Every entry must match something. One that matches nothing means the source changed, and the exporter stops with the
entry named; update the mapping (`doc/internal-export.md`). After writing, the whole export is scanned, case
insensitively, for the forbidden terms and for outside hosts outside the allowed paths. A hit exits 1 with each path
and line. Nothing is left at `--out` on a failed run. A passing export is then checked inside a scratch copy:
`tools/validate.py`, `tools/materialize.py --check`, `tools/build_catalog.py --check`,
`tools/archive_eval_results.py --check`, every `tests/test_*.py` (unless `--no-tests`) and `node --test site/test/`
when node is installed. They run with the lowest supported Python found (`python3.12` on PATH when there is one);
the report says which interpreter ran, and says so when 3.12 is not found.

The same commit and mapping give the same files: sorted paths, no timestamps, no machine paths. The source commit
sha is written to `.internal-config.state.json` and nowhere else.

Standard library only. No network. Reads git (read-only). Writes only under `--out` and a scratch folder beside it.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import configure  # noqa: E402

MAPPING_PATH = "tools/internal_export.json"
MIN_PYTHON = (3, 12)
CHECK_PYTHONS = ("python3.12", "python3.13", "python3.14")
COMMAND_TIMEOUT = 900


class ExportError(Exception):
    """The export cannot be made; the message says which entry or file is at fault."""


def glob_regex(pattern):
    """`*` stays inside one folder, `**` crosses folders, `?` is one character."""
    out = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def matches(path, patterns):
    return any(glob_regex(p).match(path) for p in patterns)


def git(repo, *args, data=None):
    done = subprocess.run(["git", "-C", repo] + list(args), input=data, capture_output=True)
    if done.returncode != 0:
        raise ExportError("git %s failed: %s" % (" ".join(args), done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout


def head_files(repo):
    """Return (commit sha, {path: (mode, bytes)}) for the tracked files at HEAD."""
    sha = git(repo, "rev-parse", "HEAD").decode().strip()
    listing = git(repo, "ls-tree", "-r", "-z", "--full-tree", "HEAD")
    entries = []
    for raw in listing.split(b"\0"):
        if not raw:
            continue
        meta, _, path = raw.partition(b"\t")
        mode, kind, blob = meta.decode().split()
        path = path.decode("utf-8")
        if kind != "blob" or mode == "120000":
            raise ExportError("%s is a %s; the exporter copies regular files only" %
                              (path, "symlink" if mode == "120000" else "submodule"))
        entries.append((path, mode, blob))
    stream = git(repo, "cat-file", "--batch", data=("\n".join(b for _, _, b in entries) + "\n").encode())
    files = {}
    pos = 0
    for path, mode, blob in entries:
        end = stream.index(b"\n", pos)
        _sha, _kind, size = stream[pos:end].decode().split()
        start = end + 1
        files[path] = (mode, stream[start:start + int(size)])
        pos = start + int(size) + 1
    return sha, files


def load_mapping(path, data=None):
    """Read the mapping from `path`, or parse `data` (bytes from the HEAD snapshot) when it is given."""
    try:
        if data is None:
            with open(path, encoding="utf-8") as fh:
                mapping = json.load(fh)
        else:
            mapping = json.loads(data.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ExportError("the mapping %s is not readable JSON: %s" % (path, exc))
    if not isinstance(mapping, dict):
        raise ExportError("the mapping %s must hold a JSON object" % path)
    keys = mapping.get("keys")
    if not isinstance(keys, dict) or not keys:
        raise ExportError("the mapping has no `keys`")
    defaults = {}
    for key, info in sorted(keys.items()):
        for field in ("default", "rule", "meaning"):
            if not isinstance(info.get(field), str) or not info[field]:
                raise ExportError("config key %r has no %s" % (key, field))
        problem = configure.check_value(key, info["rule"], info["default"])
        if problem:
            raise ExportError("the default of %s is not valid: %s" % (key, problem))
        if info["default"] in defaults:
            raise ExportError("%s and %s share the default %r" % (defaults[info["default"]], key, info["default"]))
        defaults[info["default"]] = key
    if not isinstance(mapping.get("internal_guide"), str):
        raise ExportError("the mapping has no `internal_guide`")
    for section in ("remove", "remove_text", "rename", "replace", "write", "generated", "allowed_outside_hosts",
                    "forbidden_terms", "outside_host_patterns"):
        if section not in mapping:
            raise ExportError("the mapping has no `%s`" % section)
    for index, entry in enumerate(mapping["replace"]):
        if ("key" in entry) == ("new" in entry) or entry.get("key", "") not in ("",) + tuple(keys):
            raise ExportError("replace entry %d (%r) needs exactly one of a known `key` or a fixed `new`"
                              % (index, entry.get("old", "")[:40]))
    return mapping


def is_text(data):
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return b"\0" not in data


def apply_mapping(files, mapping):
    """Edit `files` in place. Return {key: {path: insertions}}. Raise when any entry matches nothing."""
    keys = mapping["keys"]
    for entry in mapping["remove"]:
        hit = [p for p in files if matches(p, entry["paths"])]
        if not hit:
            raise ExportError("remove entry matches no file: %s" % entry["paths"])
        for p in hit:
            del files[p]
    for entry in mapping["remove_text"]:
        hit = 0
        for p in sorted(files):
            if not glob_regex(entry["path"]).match(p):
                continue
            mode, data = files[p]
            if entry["text"].encode("utf-8") in data:
                files[p] = (mode, data.replace(entry["text"].encode("utf-8"), b""))
                hit += 1
        if not hit:
            raise ExportError("remove_text entry matches no text in %s: %r" % (entry["path"], entry["text"][:60]))
    for entry in mapping["rename"]:
        if entry["from"] not in files:
            raise ExportError("rename entry matches no file: %s" % entry["from"])
        if entry["to"] in files:
            raise ExportError("rename target already exists: %s" % entry["to"])
        files[entry["to"]] = files.pop(entry["from"])
    inserted = {}
    skipped = mapping["generated"]
    for entry in mapping["replace"]:
        old = entry["old"]
        new = keys[entry["key"]]["default"] if "key" in entry else entry["new"]
        # `within` narrows a replacement to `old` inside that longer text, for a value that means two things.
        within = entry.get("within", old)
        if old not in within:
            raise ExportError("replace entry: %r is not inside its `within` text" % old[:40])
        per = within.count(old)
        replaced = within.replace(old, new)
        count = 0
        for p in sorted(files):
            if matches(p, skipped) or not matches(p, entry["paths"]):
                continue
            mode, data = files[p]
            if not is_text(data):
                continue
            text = data.decode("utf-8")
            n = text.count(within)
            if not n:
                continue
            files[p] = (mode, text.replace(within, replaced).encode("utf-8"))
            count += n
            if "key" in entry:
                inserted.setdefault(entry["key"], {})
                inserted[entry["key"]][p] = inserted[entry["key"]].get(p, 0) + n * per
        if not count:
            raise ExportError("replace entry matches nothing: %r in %s" % (old[:60], entry["paths"]))
    for path, text in sorted(mapping["write"].items()):
        if path not in files:
            raise ExportError("write entry matches no file: %s" % path)
        files[path] = (files[path][0], text.encode("utf-8"))
    return inserted


def inside(root, full):
    """True when `full` resolves, through symlinks, to `root` or something under it."""
    root, full = os.path.realpath(root), os.path.realpath(full)
    return os.path.commonpath([root, full]) == root


def check_export_path(path):
    """Refuse a path that is empty, absolute, has an empty, `.` or `..` part, or holds a backslash or NUL."""
    parts = path.split("/")
    if not path or "\\" in path or "\0" in path or any(p in ("", ".", "..") for p in parts):
        raise ExportError("refusing to write the path %r: it is empty, absolute, or has an empty, `.` or `..` part, "
                          "or a backslash" % path)


def write_tree(root, files):
    for path in files:
        check_export_path(path)
    for path in sorted(files):
        mode, data = files[path]
        full = os.path.join(root, *path.split("/"))
        if not inside(root, os.path.dirname(full)) or os.path.islink(full):
            raise ExportError("refusing to write %r: it resolves outside the export folder" % path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if not inside(root, os.path.dirname(full)):
            raise ExportError("refusing to write %r: it resolves outside the export folder" % path)
        with open(full, "wb") as fh:
            fh.write(data)
        os.chmod(full, 0o755 if mode == "100755" else 0o644)


def run(cmd, cwd, timeout=COMMAND_TIMEOUT):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return 124, "timed out after %d s" % timeout
    except OSError as exc:
        return 127, str(exc)
    return done.returncode, (done.stdout + done.stderr)


def python_version(exe):
    code, out = run([exe, "-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])"], None, 30)
    parts = out.strip().split(".")
    if code != 0 or len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)


def find_python(which=shutil.which, version=python_version, current=sys.executable):
    """The lowest supported Python available: `python3.12` on PATH first. Return (path, version, note)."""
    for name in CHECK_PYTHONS:
        exe = which(name)
        if exe:
            found = version(exe)
            if found and found >= MIN_PYTHON:
                note = "" if found[:2] == MIN_PYTHON else "python3.12 was not found on PATH; used %s instead" % name
                return exe, found, note
    found = version(current)
    if found and found >= MIN_PYTHON:
        return current, found, "python3.12 was not found on PATH; used the interpreter running the exporter"
    return None, None, "python3.12 was not found on PATH, and no Python %d.%d or later could be run" % MIN_PYTHON


def self_check(tree, scratch, run_tests, say, finder=find_python):
    """Run the export's own checks in a scratch copy. Return the list of failures."""
    exe, found, note = finder()
    if exe is None:
        return ["self-check could not run: " + note]
    say("self-check interpreter: %s (Python %s)" % (exe, ".".join(map(str, found))))
    if note:
        say("self-check: " + note)
    copy = os.path.join(scratch, "check")
    shutil.copytree(tree, copy)
    commands = [
        ("tools/validate.py", [exe, "tools/validate.py"]),
        ("tools/materialize.py --check", [exe, "tools/materialize.py", "--check"]),
        ("tools/build_catalog.py --check", [exe, "tools/build_catalog.py", "--check"]),
        ("tools/archive_eval_results.py --check", [exe, "tools/archive_eval_results.py", "--check"]),
        ("tools/check_eval_definitions.py", [exe, "tools/check_eval_definitions.py"]),
        ("tools/configure.py --check", [exe, "tools/configure.py", "--check"]),
    ]
    failures = []
    for label, cmd in commands:
        code, out = run(cmd, copy)
        say("self-check: %s -> %s" % (label, "passed" if code == 0 else "FAILED (exit %d)" % code))
        if code != 0:
            failures.append("%s failed:\n%s" % (label, out.strip()[-1500:]))
    if run_tests:
        tests = sorted(t for t in os.listdir(os.path.join(copy, "tests")) if re.match(r"test_.*\.py$", t))
        bad = []
        for name in tests:
            code, out = run([exe, os.path.join("tests", name)], copy)
            if code != 0:
                bad.append("%s failed:\n%s" % (name, out.strip()[-1500:]))
        say("self-check: %d tests/test_*.py -> %s" % (len(tests), "passed" if not bad else "%d FAILED" % len(bad)))
        failures += bad
    else:
        say("self-check: tests/test_*.py not run (--no-tests)")
    node = shutil.which("node")
    if node and os.path.isdir(os.path.join(copy, "site", "test")):
        code, out = run([node, "--test", "site/test/"], copy)
        say("self-check: node --test site/test/ -> %s" % ("passed" if code == 0 else "FAILED (exit %d)" % code))
        if code != 0:
            failures.append("node --test site/test/ failed:\n%s" % out.strip()[-1500:])
    else:
        say("self-check: node --test site/test/ not run (node not found)")
    return failures


def scan(files, mapping):
    """Return the hits: forbidden terms anywhere (content and path), outside hosts outside the allowed paths."""
    hits = []
    terms = [(t, re.compile(re.escape(t.encode("utf-8")), re.I)) for t in mapping["forbidden_terms"]]
    hosts = [re.compile(p.encode("utf-8"), re.I) for p in mapping["outside_host_patterns"]]
    allowed = mapping["allowed_outside_hosts"]
    used = set()
    for path in sorted(files):
        _mode, data = files[path]
        for term, pattern in terms:
            if pattern.search(path.encode("utf-8")):
                hits.append("%s: the path holds the forbidden term %r" % (path, term))
            for m in pattern.finditer(data):
                hits.append("%s:%d: forbidden term %r" % (path, data.count(b"\n", 0, m.start()) + 1, term))
        for pattern in hosts:
            for m in pattern.finditer(data):
                owner = [i for i, a in enumerate(allowed) if glob_regex(a["path"]).match(path)]
                if owner:
                    used.update(owner)
                else:
                    hits.append("%s:%d: outside host %s" % (path, data.count(b"\n", 0, m.start()) + 1,
                                                          m.group(0).decode("utf-8", "replace")))
    for i, entry in enumerate(allowed):
        if i not in used:
            hits.append("allowed_outside_hosts entry matches no outside host: %s" % entry["path"])
    return list(dict.fromkeys(hits))


def check_defaults(root, mapping, inserted):
    """Each default must occur only where the mapping put it. Return (problems, {key: {path: count}})."""
    keys = mapping["keys"]
    values = {k: v["default"] for k, v in keys.items()}
    pattern = configure.pattern_for(values.values())
    owners = {v: k for k, v in values.items()}
    found = configure.count_tree(root, pattern, owners)
    problems = []
    for key in sorted(keys):
        if key not in found:
            problems.append("config key %s is not used anywhere; drop it from the mapping or add a replace entry" % key)
            continue
        for path, count in sorted(found[key].items()):
            put = inserted.get(key, {}).get(path, 0)
            if path in mapping["generated"]:
                continue
            if count != put:
                problems.append("%s: the default %r of %s occurs %d time(s), the mapping put %d; configure.py could "
                                "not replace it safely" % (path, values[key], key, count, put))
    return problems, found


def build(repo, mapping_path, out, no_self_check, no_tests, keep, say):
    repo = os.path.realpath(repo)
    out = os.path.realpath(out)
    if out == repo or out.startswith(repo + os.sep):
        raise ExportError("--out lies inside the repository: %s" % out)
    if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
        raise ExportError("--out exists and is not an empty folder: %s" % out)
    sha, files = head_files(repo)
    if mapping_path is None:
        # The default mapping is part of the snapshot being exported, so an uncommitted edit cannot change the export
        # or weaken the final scan. Only an explicit --mapping is read from disk.
        if MAPPING_PATH not in files:
            raise ExportError("HEAD does not hold %s; commit it or pass --mapping" % MAPPING_PATH)
        mapping = load_mapping(MAPPING_PATH + " at HEAD", files[MAPPING_PATH][1])
    else:
        mapping = load_mapping(mapping_path)
    dirty = git(repo, "status", "--porcelain", "-uno").decode().strip()
    if dirty:
        say("warning: uncommitted changes are not exported; the export is HEAD (%s)" % sha[:12])

    inserted = apply_mapping(files, mapping)

    guide_path = mapping["internal_guide"]
    if guide_path not in files:
        raise ExportError("internal_guide %s is not tracked" % guide_path)
    files["INTERNAL.md"] = (files[guide_path][0], files[guide_path][1])
    del files[guide_path]

    parent = os.path.dirname(out)
    os.makedirs(parent, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix=".export-", dir=parent)
    try:
        tree = os.path.join(scratch, "tree")
        os.makedirs(tree)
        write_tree(tree, files)
        for generated in mapping["generated"]:
            if generated == "catalog.json":
                exe, _found, _note = find_python()
                code, text = run([exe or sys.executable, os.path.join("tools", "build_catalog.py")], tree)
                if code != 0:
                    raise ExportError("catalog.json could not be rebuilt in the export:\n" + text.strip())
        problems, found = check_defaults(tree, mapping, inserted)
        if problems:
            raise ExportError("\n".join(problems))

        # The config, and the state that tells configure.py which files hold which key.
        defaults = {k: v["default"] for k, v in mapping["keys"].items()}
        state = {"source_commit": sha, "keys": {}}
        for key, info in sorted(mapping["keys"].items()):
            state["keys"][key] = {"default": info["default"], "value": info["default"], "rule": info["rule"],
                                  "files": dict(sorted(found.get(key, {}).items()))}
        with open(os.path.join(tree, configure.CONFIG), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(defaults, fh, indent=2, sort_keys=True)
            fh.write("\n")
        with open(os.path.join(tree, configure.STATE), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(state, fh, indent=2, sort_keys=True)
            fh.write("\n")

        final = {}
        for base, _dirs, names in os.walk(tree):
            for name in names:
                full = os.path.join(base, name)
                with open(full, "rb") as fh:
                    final[os.path.relpath(full, tree).replace(os.sep, "/")] = (None, fh.read())
        hits = scan(final, mapping)
        if hits:
            raise ExportError("the export still holds outside data (%d hit(s)); fix the mapping:\n%s"
                              % (len(hits), "\n".join(hits[:200])))
        say("scan: no forbidden term and no outside host outside the allowed paths in %d files" % len(final))

        if not no_self_check:
            failures = self_check(tree, scratch, not no_tests, say)
            if failures:
                raise ExportError("the self-check failed:\n" + "\n\n".join(failures))
        else:
            say("self-check: skipped (--no-self-check)")

        if os.path.isdir(out):
            os.rmdir(out)
        os.replace(tree, out)
        say("wrote %d files to %s (source commit %s)" % (len(final), out, sha[:12]))
    except BaseException:
        if keep and os.path.isdir(os.path.join(scratch, "tree")):
            say("kept the incomplete export at %s (--keep-on-failure)" % os.path.join(scratch, "tree"))
        else:
            shutil.rmtree(scratch, ignore_errors=True)
        raise
    shutil.rmtree(scratch, ignore_errors=True)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write the internal version of this repository.")
    parser.add_argument("--out", required=True, help="an empty or missing folder outside the repository")
    parser.add_argument("--repo", default=ROOT, help="the git repository to export (default: this one)")
    parser.add_argument("--mapping", help="a mapping file read from disk (default: tools/internal_export.json as committed at HEAD)")
    parser.add_argument("--no-self-check", action="store_true", help="skip the checks run inside the export")
    parser.add_argument("--no-tests", action="store_true", help="in the self-check, skip tests/test_*.py")
    parser.add_argument("--keep-on-failure", action="store_true", help="keep the incomplete export for inspection")
    args = parser.parse_args(argv)
    mapping_path = args.mapping

    def say(text):
        print(text, flush=True)

    try:
        return build(args.repo, mapping_path, args.out, args.no_self_check, args.no_tests, args.keep_on_failure, say)
    except ExportError as exc:
        print("export_internal: %s\nexport_internal: nothing was written to %s" % (exc, args.out), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
