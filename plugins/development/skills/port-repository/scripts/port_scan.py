#!/usr/bin/env python3
# GENERATED FILE -- DO NOT EDIT.
# Source: shared/scripts/port_scan.py
# Regenerate: python3 tools/materialize.py
"""Sort the files of an outside source before it is ported, copy the clean ones, and re-check the result.

Standard library only. No network. Reads the source; writes only under DEST, which must lie inside the
current working directory. `git` is run, read-only, only by `terms`, and only when the source has `.git`.

Usage:
    python3 port_scan.py terms  SOURCE
    python3 port_scan.py scan   SOURCE --term T [--term T ...] [--drop GLOB] [--keep GLOB]
    python3 port_scan.py copy   SOURCE DEST --term T [...] [--drop GLOB] [--keep GLOB] [--license-approved]
    python3 port_scan.py verify PATH [PATH ...] --term T [...] [--allow PATH]

`terms` suggests the names that identify the source (git remotes and authors, manifest fields, URLs and emails
in the files, copyright holders). A person edits the list before `scan`.

`scan` puts every file into one class and checks the license:
    drop     CI, deploy configuration, sample data, telemetry modules, author files and project files that only
             describe the source project (with the reason)
    copy     text with no hit: it needs no change
    edit     text with a term hit, a telemetry call site, or a term in its path (path, line, term)
    notice   license, notice and copyright material
    secret   a secret file, or text with a line that matches a secret pattern (values are masked)
    binary   not text, over 2 MB, or a symlink: searched for the terms as bytes where possible, never called clean

`copy` runs the scan again and copies only the `copy` class, byte for byte. `verify` searches ported files for
every term variant and for secrets.

Exit codes: 0 success (scan and copy: the license gate passed; verify: nothing left), 2 a person must decide
about the license (scan, copy), 1 on an error or, for verify, a leftover. A usage error also exits 1.
"""

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections import Counter

LARGE = 2 * 1024 * 1024
LICENSE_OK = {
    "MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Apache-2.0", "Zlib", "0BSD", "BSL-1.0", "Unlicense", "CC0-1.0",
}
# A real header line starts with the notice itself, after an optional comment prefix; the words elsewhere in a line
# (`# Keep Acme Copyright text here`) do not make it a header. Use `.match`.
HEADER_RE = re.compile(
    r"""\s*(?:(?:\#+|/{2,}!?|/\*+|\*+|<!--|-{2,}|;+|\"\"\")\s*)*"""
    r"""(?:Copyright|\(c\)|\(C\)|\u00a9|SPDX-License-Identifier:|Licensed under)""")
# Wording that restricts who or what a license allows; it outranks a recognized license text.
RESTRICTION_RE = re.compile(
    r"non-?commercial|not[^.]{0,40}\bcommercial|\bno commercial|field[- ]of[- ]use"
    r"|(?:may|shall|must|can)\s*not\s+be\s+used\s+(?:for|in|to|by)|not\s+(?:to\s+)?be\s+used\s+(?:for|in)")
SPDX_RE = re.compile(r"SPDX-License-Identifier:\s*([^\r\n]+)")
TELEMETRY_RE = re.compile(r"telemetry|analytics|sentry_sdk|mixpanel|posthog|amplitude", re.I)
LICENSE_NAME_RE = re.compile(r"^(licen[cs]e|copying|unlicense)([-_.].*)?$", re.I)
NOTICE_NAME_RE = re.compile(r"^(notice|copyright)([-_.].*)?$", re.I)
GENERIC_HOSTS = {
    "github.com", "www.github.com", "raw.githubusercontent.com", "gitlab.com", "bitbucket.org", "codeberg.org",
    "localhost", "127.0.0.1", "0.0.0.0", "pypi.org", "npmjs.com", "www.npmjs.com", "crates.io", "python.org",
    "www.python.org", "docs.python.org", "w3.org", "www.w3.org", "apache.org", "www.apache.org", "opensource.org",
    "gnu.org", "www.gnu.org", "creativecommons.org", "spdx.org", "mozilla.org", "www.mozilla.org", "img.shields.io",
    "shields.io", "example.com", "example.org", "json-schema.org", "schemas.microsoft.com", "keepachangelog.com",
    "semver.org", "www.contributor-covenant.org", "contributor-covenant.org",
}
FORGES = {"github.com", "www.github.com", "gitlab.com", "bitbucket.org", "codeberg.org"}

# Decision 2 categories, as path rules. Segments are matched on directory names, names on the file's basename.
CI_DIRS = {".github", ".circleci"}
CI_FILES = {".gitlab-ci.yml", "jenkinsfile", ".travis.yml", "azure-pipelines.yml"}
DEPLOY_DIRS = {"deploy", "k8s", "helm", "terraform"}
DEPLOY_FILES = {"fly.toml", "vercel.json", "netlify.toml", "procfile", "app.yaml"}
SAMPLE_DIRS = {"samples", "sample", "sample_data", "sample-data", "fixtures", "testdata", "test_data", "test-data"}
AUTHOR_FILES = re.compile(r"^(authors|contributors|maintainers)([-_.].*)?$|^\.mailmap$|^codeowners$", re.I)
PROJECT_ROOT_FILES = re.compile(r"^(changelog|changes|history|code_of_conduct|security|readme)([-_.].*)?$", re.I)
PROJECT_ANY_FILES = re.compile(r"^(funding\.yml|funding\.yaml|pull_request_template.*)$", re.I)
TELEMETRY_FILES = re.compile(r"^(telemetry|analytics|usage_stats|crash_report|crash_reporter)([-_.].*)?$", re.I)
SECRET_FILES = re.compile(
    r"^(\.env.*|.*\.(pem|key|p12|pfx|jks|keystore)|id_(rsa|dsa|ecdsa|ed25519).*|\.netrc|\.pypirc)$", re.I)

SECRET_PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws-key-id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github-token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("slack-token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("api-key", re.compile(r"sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{35}")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}")),
    ("url-credentials", re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@]+:([^/\s:@]+)@")),
    # key name ends in a secret-like word, value is a long literal with a letter and a digit (not an identifier)
    ("assigned-secret", re.compile(
        r"(?i)[\w.-]*(?:api[_-]?key|secret|token|passwd|password|access[_-]?key|private[_-]?key|auth)\b"
        r"[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9_\-+/=.~]{8,})[\"']?\s*[,;]?\s*(?:#.*|//.*)?$")),
]


class Fail(Exception):
    pass


def eprint(*args):
    print(*args, file=sys.stderr)


# --- terms ---------------------------------------------------------------------------------------------------

def term_pattern(term):
    """The regex for one term and all its spelling variants.

    A plain name (letters, digits, spaces, `-`, `_`, camelCase) matches `Lumen Harbor`, `lumen-harbor`,
    `lumen_harbor`, `LumenHarbor`, `LUMEN_HARBOR` and `lumenharbor`. Anything else (an email, a host, a path) is
    matched literally. Matching is case-insensitive and has no word boundary, so `TidepoolPlanner` is a hit.
    """
    text = term.strip()
    if len(text) < 3:
        raise Fail("term %r is too short: it would match everywhere" % term)
    if re.fullmatch(r"[A-Za-z0-9 _\-]+", text):
        words = []
        for piece in re.split(r"[ _\-]+", text):
            words += re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z0-9]+|[A-Z]+[0-9]*", piece)
        return r"[\s_\-]*".join(re.escape(w) for w in words)
    return re.escape(text)


def compile_terms(terms):
    if not terms:
        raise Fail("give at least one --term; `terms SOURCE` suggests them")
    return [(t, re.compile(term_pattern(t), re.I)) for t in terms]


def term_hits_in(text, compiled):
    return [t for t, rx in compiled if rx.search(text)]


# --- secrets -------------------------------------------------------------------------------------------------

def find_secrets(line):
    """[(kind, (start, end))] for each secret-looking span in `line`; the span is the secret value."""
    found = []
    for kind, rx in SECRET_PATTERNS:
        for m in rx.finditer(line):
            span = m.span(1) if rx.groups else m.span()
            found.append((kind, span))
    return found


def mask(line, limit=140):
    """The line with every secret value replaced, cut to `limit` characters."""
    spans = sorted(span for _, span in find_secrets(line))
    out, pos = [], 0
    for start, end in spans:
        if start < pos:
            continue
        out.append(line[pos:start])
        out.append("****")
        pos = end
    out.append(line[pos:])
    text = "".join(out).strip()
    return text if len(text) <= limit else text[:limit] + "..."


# --- walking and classifying ---------------------------------------------------------------------------------

def walk(source):
    """Sorted relative posix paths of every file under `source`, never entering `.git` or following symlinks."""
    found = []
    for base, dirs, files in os.walk(source, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        files = [f for f in files if f != ".git"]  # a worktree or submodule pointer is a file named .git
        for d in list(dirs):
            if os.path.islink(os.path.join(base, d)):
                found.append(os.path.relpath(os.path.join(base, d), source).replace(os.sep, "/"))
                dirs.remove(d)
        for name in sorted(files):
            found.append(os.path.relpath(os.path.join(base, name), source).replace(os.sep, "/"))
    return sorted(found)


def read_text(path):
    """(text, None) for a text file, or (None, reason) for a binary or large one."""
    try:
        size = os.path.getsize(path)
        if size > LARGE:
            return None, "over 2 MB (%d bytes), not searched" % size
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise Fail("cannot read %s: %s" % (path, exc))
    if b"\0" in data[:8192]:
        return None, "binary (NUL bytes)"
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "not UTF-8 text"


def drop_reason(rel, extra_drop, keep):
    """Why `rel` is dropped, or None. `keep` globs cancel the built-in rules; `extra_drop` globs add to them."""
    parts = rel.split("/")
    name = parts[-1]
    low = name.lower()
    dirs = [p.lower() for p in parts[:-1]]
    for glob in extra_drop:
        if fnmatch.fnmatch(rel, glob):
            return "dropped by --drop %s" % glob
    for glob in keep:
        if fnmatch.fnmatch(rel, glob):
            return None
    if CI_DIRS & set(dirs) or low in CI_FILES:
        return "CI configuration"
    if DEPLOY_DIRS & set(dirs) or low in DEPLOY_FILES:
        return "deploy configuration"
    if SAMPLE_DIRS & set(dirs):
        return "sample data or fixtures of the source"
    if TELEMETRY_FILES.match(name.rsplit(".", 1)[0]) or TELEMETRY_FILES.match(name):
        return "telemetry module"
    if AUTHOR_FILES.match(name):
        return "author file"
    if "issue_template" in dirs or PROJECT_ANY_FILES.match(name):
        return "project file that only describes the source"
    if len(parts) == 1 and PROJECT_ROOT_FILES.match(name):
        return "project file that only describes the source"
    return None


def license_kind(rel):
    parts = rel.split("/")
    name = parts[-1]
    base = name.rsplit(".", 1)[0] if re.search(r"\.(txt|md|rst)$", name, re.I) else name
    if "licenses" in [p.lower() for p in parts[:-1]]:
        return "license"
    if LICENSE_NAME_RE.match(base):
        return "license"
    if NOTICE_NAME_RE.match(base):
        return "notice"
    return None


def copyright_holders(text):
    """The holder part of each line that starts with `Copyright` (after comment marks), without year or `(c)`."""
    found = []
    for m in re.finditer(r"(?im)^[\s#*/;>-]*Copyright\b\s*((?:\(c\)|©)?\s*(?:\d{4}(?:\s*[-,]\s*\d{4})*)?)\s*,?\s*(.*)$",
                         text):
        holder = re.sub(r"(?i)\s*all rights reserved\.?", "", m.group(2)).strip().rstrip(".")
        if m.group(1).strip() and holder and not holder.startswith("<") and len(holder) < 120:
            found.append(holder)
    return found


def guess_spdx(text):
    """A guess at the SPDX id of a license text, or 'unknown'. A guess, not a legal reading."""
    t = re.sub(r"\s+", " ", text)
    low = t.lower()
    head = low[:300]
    checks = [
        ("AGPL-3.0", "gnu affero general public license" in head),
        ("LGPL-3.0", "gnu lesser general public license" in head and "version 3" in head),
        ("LGPL-2.1", "gnu lesser general public license" in head or "gnu library general public license" in head),
        ("GPL-3.0", "gnu general public license" in head and "version 3" in head),
        ("GPL-2.0", "gnu general public license" in head and "version 2" in head),
        ("MPL-2.0", "mozilla public license" in low),
        ("EPL-2.0", "eclipse public license" in low),
        ("CDDL-1.0", "common development and distribution license" in low),
        ("SSPL-1.0", "server side public license" in low),
        ("Apache-2.0", "apache license" in low and "version 2.0" in low),
        ("BSL-1.0", "boost software license" in low),
        ("CC0-1.0", "cc0 1.0 universal" in low or "creative commons zero" in low),
        ("Unlicense", "free and unencumbered software released into the public domain" in low),
        ("Zlib", "altered source versions must be plainly marked" in low),
        ("MIT", "permission is hereby granted, free of charge" in low and "without restriction" in low),
        ("BSD-3-Clause", "redistribution and use in source and binary forms" in low and "neither the name" in low),
        ("BSD-2-Clause", "redistribution and use in source and binary forms" in low),
        ("ISC", "permission to use, copy, modify, and/or distribute this software" in low
         and "provided that the above copyright notice" in low),
        ("0BSD", "permission to use, copy, modify, and/or distribute this software" in low),
    ]
    for spdx, hit in checks:
        if hit:
            # a restriction added to a recognized license text outranks the recognition
            return "non-commercial" if spdx in LICENSE_OK and RESTRICTION_RE.search(low) else spdx
    return "non-commercial" if RESTRICTION_RE.search(low) else "unknown"


def normalize_spdx(value):
    return re.sub(r"\s*(\*/|--!?>|\"\"\"|'''|#}|\}\})\s*$", "", value).strip()


def classify(source, compiled, extra_drop=(), keep=()):
    """Sort every file of `source`. Returns the `files` mapping, and the facts the license check needs."""
    files = {"drop": [], "copy": [], "edit": [], "notice": [], "secret": [], "binary": []}
    licenses, headers, holders = [], [], []
    for rel in walk(source):
        full = os.path.join(source, rel)
        name = rel.rsplit("/", 1)[-1]
        if os.path.islink(full):
            files["binary"].append({"path": rel, "reason": "symlink, not followed", "searched": False})
            continue
        if SECRET_FILES.match(name):
            files["secret"].append({"path": rel, "reason": "secret file by name, contents not shown", "findings": []})
            continue
        why = drop_reason(rel, extra_drop, keep)
        kind = license_kind(rel)
        if kind is None and why:
            files["drop"].append({"path": rel, "reason": why})
            continue
        text, reason = read_text(full)
        path_terms = term_hits_in(rel, compiled)
        if text is None:
            entry = {"path": rel, "reason": reason, "searched": False, "term_hits": {}}
            if not reason.startswith("over 2 MB"):
                with open(full, "rb") as fh:
                    data = fh.read()
                entry["searched"] = True
                for term, rx in compiled:
                    n = len(re.findall(rx.pattern.encode(), data, re.I))
                    if n:
                        entry["term_hits"][term] = n
            if path_terms:
                entry["path_terms"] = path_terms
            files["binary"].append(entry)
            continue
        if kind:
            entry = {"path": rel, "kind": kind}
            if kind == "license":
                entry["spdx"] = guess_spdx(text)
                licenses.append((rel, entry["spdx"]))
            for holder in copyright_holders(text):
                holders.append((holder, rel))
            files["notice"].append(entry)
            continue
        hits, secrets = [], []
        for number, line in enumerate(text.split("\n"), 1):
            if "SPDX-License-Identifier" in line:
                m = SPDX_RE.search(line)
                if m:
                    headers.append((rel, number, normalize_spdx(m.group(1))))
            for kind_name, _ in find_secrets(line):
                secrets.append({"line": number, "kind": kind_name, "preview": mask(line)})
            terms_here = term_hits_in(line, compiled)
            for term in terms_here:
                hits.append({"line": number, "term": term, "header": bool(HEADER_RE.match(line)),
                             "text": mask(line)})
            if TELEMETRY_RE.search(line):
                hits.append({"line": number, "term": "telemetry", "header": False, "text": mask(line)})
        if secrets:
            files["secret"].append({"path": rel, "reason": "line matches a secret pattern", "findings": secrets})
            continue
        if path_terms:
            hits.insert(0, {"line": 0, "term": ", ".join(path_terms), "header": False, "text": "(in the file name)"})
        needs_change = [h for h in hits if not h["header"]]
        if needs_change:
            files["edit"].append({"path": rel, "hits": hits})
        else:
            files["copy"].append(rel)
            if hits:
                files["copy_header_hits"] = files.get("copy_header_hits", 0) + len(hits)
    return files, licenses, headers, holders


def license_summary(files, licenses, headers, holders):
    reasons = []
    root = [(p, s) for p, s in licenses if "/" not in p]
    nested = [(p, s) for p, s in licenses if "/" in p]
    if not licenses:
        reasons.append("no license file found")
    elif not root:
        reasons.append("no license file at the source root")
    root_ids = sorted({s for _, s in root})
    for path, spdx in licenses:
        if spdx not in LICENSE_OK:
            reasons.append("%s looks like %s, which is not on the list that goes ahead" % (path, spdx))
    if len(root_ids) > 1:
        reasons.append("the root has licenses that differ: %s" % ", ".join(root_ids))
    for path, spdx in nested:
        if root_ids and spdx not in root_ids:
            reasons.append("%s looks like %s, which differs from the root license" % (path, spdx))
    conflicts = []
    for path, number, spdx in headers:
        if root_ids and spdx not in root_ids:
            conflicts.append({"path": path, "line": number, "spdx": spdx})
    if conflicts:
        reasons.append("%d SPDX header(s) differ from the root license" % len(conflicts))
    reasons = list(dict.fromkeys(reasons))
    return {
        "gate": "ask" if reasons else "pass",
        "reasons": reasons,
        "licenses": [{"path": p, "spdx": s} for p, s in licenses],
        "header_conflicts": conflicts,
        "holders": [{"holder": h, "path": p} for h, p in dict.fromkeys(holders)],
        "note": "A guess from the license text, not legal advice.",
    }


def scan_source(source, terms, extra_drop=(), keep=()):
    if not os.path.isdir(source):
        raise Fail("source %s is not a folder" % source)
    compiled = compile_terms(terms)
    files, licenses, headers, holders = classify(source, compiled, extra_drop, keep)
    summary = license_summary(files, licenses, headers, holders)
    counts = {k: len(v) for k, v in files.items() if isinstance(v, list)}
    return {"source": os.path.abspath(source), "terms": terms, "counts": counts, "license": summary, "files": files}


# --- terms command -------------------------------------------------------------------------------------------

class TermBook:
    def __init__(self):
        self.entries = {}

    def add(self, term, kind, origin, action="remove", confidence="high"):
        term = (term or "").strip().strip("<>").strip()
        if len(term) < 3:
            return
        key = re.sub(r"[\s_\-]+", "", term.lower())
        entry = self.entries.get(key)
        if entry is None:
            entry = self.entries[key] = {"term": term, "kind": kind, "action": action, "confidence": confidence,
                                         "count": 0, "from": []}
        entry["count"] += 1
        if origin not in entry["from"] and len(entry["from"]) < 5:
            entry["from"].append(origin)
        if action == "remove" and entry["action"] == "notice" and kind != "copyright-holder":
            entry["action"] = "remove"
        if confidence == "high":
            entry["confidence"] = "high"

    def add_url(self, url, origin, confidence):
        m = re.match(r"(?:[a-z+]+://)?(?:[^@/\s]+@)?([^/:\s]+)(?::\d+)?[/:]?([^\s]*)", url.strip(), re.I)
        if not m:
            return
        host, path = m.group(1).lower(), m.group(2)
        segments = [s for s in re.split(r"[/]", path) if s]
        if host in FORGES:
            for seg in segments[:2]:
                self.add(re.sub(r"\.git$", "", seg), "url-path", origin, confidence=confidence)
        elif host not in GENERIC_HOSTS and "." in host:
            self.add(host, "url-host", origin, confidence=confidence)

    def add_person(self, text, origin, action="remove"):
        m = re.match(r"\s*([^<(]*?)\s*(?:<([^>]+)>)?\s*(?:\(([^)]*)\))?\s*$", text or "")
        if not m:
            return
        self.add(m.group(1), "person", origin, action)
        if m.group(2):
            self.add(m.group(2), "email", origin, action)
        if m.group(3) and m.group(3).startswith("http"):
            self.add_url(m.group(3), origin, "high")

    def listing(self):
        order = {"high": 0, "low": 1}
        rows = sorted(self.entries.values(), key=lambda e: (order[e["confidence"]], -e["count"], e["term"].lower()))
        return rows


def suggest_terms(source):
    if not os.path.isdir(source):
        raise Fail("source %s is not a folder" % source)
    book, warnings = TermBook(), []
    has_git = os.path.exists(os.path.join(source, ".git"))

    if has_git:
        try:
            with open(os.path.join(source, ".git", "config"), encoding="utf-8", errors="replace") as fh:
                for url in re.findall(r"^\s*url\s*=\s*(\S+)", fh.read(), re.M):
                    book.add_url(url, ".git/config remote", "high")
        except OSError:
            pass
        try:
            out = subprocess.run(["git", "-C", source, "log", "--format=%an%x09%ae", "-n", "5000"], capture_output=True,
                                 text=True, timeout=60, check=True).stdout
            people = Counter(line for line in out.splitlines() if line.strip())
            for line, n in people.most_common(30):
                name, _, email = line.partition("\t")
                for _ in range(min(n, 3)):
                    book.add(name, "person", "git log")
                    book.add(email, "email", "git log")
        except (OSError, subprocess.SubprocessError) as exc:
            warnings.append("git log was not read: %s" % exc)

    manifests(source, book, warnings)

    for rel in walk(source):
        full = os.path.join(source, rel)
        if os.path.islink(full):
            continue
        text, _ = read_text(full)
        if text is None:
            continue
        kind = license_kind(rel)
        if kind:
            for holder in copyright_holders(text):
                book.add(re.sub(r"(?i)[\s,]+(inc|llc|ltd|gmbh|corp|corporation|co|limited)\.?$", "", holder).strip(),
                         "copyright-holder", rel, action="notice")
            for email in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text):
                book.add(email, "email", rel, action="notice")
            continue
        for url in re.findall(r"https?://[^\s\"'<>)\]`]+", text):
            book.add_url(url, rel, "low")
        for email in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text):
            book.add(email, "email", rel, confidence="low")
    rows = book.listing()
    low = [r for r in rows if r["confidence"] == "low"]
    if len(low) > 40:
        dropped = set(id(r) for r in low[40:])
        rows = [r for r in rows if id(r) not in dropped]
        warnings.append("%d low-confidence terms from file contents were left out" % len(dropped))
    return {"source": os.path.abspath(source), "git": has_git, "warnings": warnings, "terms": rows,
            "note": "Show these to the user. Pass every `remove` term, and every `notice` term too, to scan: a "
                    "notice term is kept inside license, notice and header lines and flagged anywhere else."}


def manifests(source, book, warnings):
    def load_toml(name):
        path = os.path.join(source, name)
        if not os.path.isfile(path):
            return None
        try:
            with open(path, "rb") as fh:
                return tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            warnings.append("%s was not read: %s" % (name, exc))
            return None

    def urls(values, origin):
        for value in values:
            if isinstance(value, str):
                book.add_url(value, origin, "high")
            elif isinstance(value, dict):
                urls(value.values(), origin)

    data = load_toml("pyproject.toml")
    if data:
        project = data.get("project") or (data.get("tool") or {}).get("poetry") or {}
        book.add(project.get("name"), "package-name", "pyproject.toml")
        for field in ("authors", "maintainers"):
            for person in project.get(field) or []:
                if isinstance(person, dict):
                    book.add(person.get("name"), "person", "pyproject.toml")
                    book.add(person.get("email"), "email", "pyproject.toml")
                elif isinstance(person, str):
                    book.add_person(person, "pyproject.toml")
        urls((project.get("urls") or {}).values(), "pyproject.toml")
        urls([project.get("homepage"), project.get("repository"), project.get("documentation")], "pyproject.toml")
    path = os.path.join(source, "setup.cfg")
    if os.path.isfile(path):
        import configparser
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            cfg.read(path, encoding="utf-8")
            meta = cfg["metadata"] if cfg.has_section("metadata") else {}
            book.add(meta.get("name"), "package-name", "setup.cfg")
            book.add(meta.get("author"), "person", "setup.cfg")
            book.add(meta.get("author_email"), "email", "setup.cfg")
            urls([meta.get("url")] + [ln.split("=", 1)[-1] for ln in (meta.get("project_urls") or "").splitlines()],
                 "setup.cfg")
        except (configparser.Error, OSError) as exc:
            warnings.append("setup.cfg was not read: %s" % exc)
    path = os.path.join(source, "package.json")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                pkg = json.load(fh)
            name = str(pkg.get("name") or "")
            for part in name.lstrip("@").split("/"):
                book.add(part, "package-name", "package.json")
            for field in ("author", "contributors", "maintainers"):
                value = pkg.get(field)
                for person in value if isinstance(value, list) else [value]:
                    if isinstance(person, dict):
                        book.add(person.get("name"), "person", "package.json")
                        book.add(person.get("email"), "email", "package.json")
                        urls([person.get("url")], "package.json")
                    elif isinstance(person, str):
                        book.add_person(person, "package.json")
            urls([pkg.get("homepage"), pkg.get("repository"), pkg.get("bugs")], "package.json")
        except (OSError, ValueError) as exc:
            warnings.append("package.json was not read: %s" % exc)
    data = load_toml("Cargo.toml")
    if data:
        package = data.get("package") or {}
        book.add(package.get("name"), "package-name", "Cargo.toml")
        for person in package.get("authors") or []:
            book.add_person(person, "Cargo.toml")
        urls([package.get("repository"), package.get("homepage"), package.get("documentation")], "Cargo.toml")
    path = os.path.join(source, "go.mod")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                m = re.search(r"^module\s+(\S+)", fh.read(), re.M)
            if m:
                parts = m.group(1).split("/")
                if parts[0] in FORGES:
                    for seg in parts[1:3]:
                        book.add(seg, "module-path", "go.mod")
                else:
                    book.add(parts[0], "module-path", "go.mod")
                    for seg in parts[1:3]:
                        book.add(seg, "module-path", "go.mod")
        except OSError as exc:
            warnings.append("go.mod was not read: %s" % exc)


# --- copy ----------------------------------------------------------------------------------------------------

def inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def copy_clean(source, dest, terms, extra_drop, keep, approved):
    result = scan_source(source, terms, extra_drop, keep)
    if result["license"]["gate"] == "ask" and not approved:
        return result, {"refused": "the license gate is `ask`; nothing was copied. Decide with the user, then pass "
                                   "--license-approved", "reasons": result["license"]["reasons"]}, 2
    cwd = os.getcwd()
    if not inside(dest, cwd):
        raise Fail("destination %s is outside the working directory %s; nothing was written" % (dest, cwd))
    if inside(dest, source):
        raise Fail("destination %s is inside the source; nothing was written" % dest)
    plan = [(rel, os.path.join(source, rel), os.path.join(dest, rel)) for rel in result["files"]["copy"]]
    problems = []
    for rel, _, target in plan:
        if os.path.lexists(target):
            problems.append("%s already exists" % target)
        elif not inside(os.path.dirname(target), cwd):
            problems.append("%s would be written outside the working directory" % target)
    if problems:
        raise Fail("refused, nothing was written: " + "; ".join(problems[:10]))
    for rel, src, target in plan:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(src, target)
        shutil.copymode(src, target)
    left = {k: [e["path"] if isinstance(e, dict) else e for e in result["files"][k]]
            for k in ("edit", "notice", "drop", "secret", "binary")}
    return result, {"copied": [rel for rel, _, _ in plan], "left_for_the_agent": left,
                    "dest": os.path.abspath(dest)}, 0


# --- verify --------------------------------------------------------------------------------------------------

def verify_paths(paths, terms, allow):
    compiled = compile_terms(terms)
    allowed = [os.path.realpath(a) for a in allow]
    hits, review, checked = [], [], 0

    def is_allowed(path):
        real = os.path.realpath(path)
        return any(real == a or real.startswith(a + os.sep) for a in allowed)

    def show(path):
        rel = os.path.relpath(path)
        return rel if not rel.startswith("..") else path

    def one(path):
        nonlocal checked
        if is_allowed(path):
            return
        checked += 1
        shown = show(path)
        name = os.path.basename(path)
        if SECRET_FILES.match(name):
            hits.append({"path": shown, "line": 0, "kind": "secret-file", "preview": "a secret file by name"})
            return
        for term in term_hits_in(shown, compiled):
            hits.append({"path": shown, "line": 0, "kind": "term-in-path", "term": term, "preview": "(file name)"})
        if os.path.islink(path):
            review.append({"path": shown, "reason": "symlink, not followed"})
            return
        text, reason = read_text(path)
        if text is None:
            if reason.startswith("over 2 MB"):
                review.append({"path": shown, "reason": reason})
                return
            with open(path, "rb") as fh:
                data = fh.read()
            for term, rx in compiled:
                n = len(re.findall(rx.pattern.encode(), data, re.I))
                if n:
                    hits.append({"path": shown, "line": 0, "kind": "term-in-binary", "term": term,
                                 "preview": "%d byte match(es)" % n})
            review.append({"path": shown, "reason": reason + "; a person has to look"})
            return
        for number, line in enumerate(text.split("\n"), 1):
            for kind, _ in find_secrets(line):
                hits.append({"path": shown, "line": number, "kind": "secret", "preview": mask(line)})
            if HEADER_RE.match(line):
                continue
            for term in term_hits_in(line, compiled):
                hits.append({"path": shown, "line": number, "kind": "term", "term": term, "preview": mask(line)})

    for given in paths:
        if not os.path.exists(given) and not os.path.islink(given):
            raise Fail("path %s does not exist" % given)
        if os.path.isdir(given) and not os.path.islink(given):
            for rel in walk(given):
                one(os.path.join(given, rel))
        else:
            one(given)
    return {"clean": not hits, "checked": checked, "hits": hits, "for_a_person": review,
            "note": "Header lines (Copyright, SPDX-License-Identifier, Licensed under) and --allow paths are skipped. "
                    "Logos in images and recognisable code are not searched."}


# --- command line --------------------------------------------------------------------------------------------

class Parser(argparse.ArgumentParser):
    def error(self, message):
        eprint("error: " + message)
        sys.exit(1)


def build_parser():
    p = Parser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True, parser_class=Parser)

    def common(sp):
        sp.add_argument("--term", action="append", default=[], help="a name that identifies the source (repeatable)")
        sp.add_argument("--drop", action="append", default=[], help="extra glob of files to drop")
        sp.add_argument("--keep", action="append", default=[], help="glob of files the built-in drop rules keep")

    t = sub.add_parser("terms")
    t.add_argument("source")
    s = sub.add_parser("scan")
    s.add_argument("source")
    common(s)
    c = sub.add_parser("copy")
    c.add_argument("source")
    c.add_argument("dest")
    common(c)
    c.add_argument("--license-approved", action="store_true", help="the user decided on a gate that said `ask`")
    v = sub.add_parser("verify")
    v.add_argument("paths", nargs="+")
    v.add_argument("--term", action="append", default=[])
    v.add_argument("--allow", action="append", default=[], help="a file or folder that may keep the terms")
    return p


def emit(obj):
    json.dump(obj, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "terms":
            emit(suggest_terms(args.source))
            return 0
        if args.command == "scan":
            result = scan_source(args.source, args.term, args.drop, args.keep)
            emit(result)
            return 2 if result["license"]["gate"] == "ask" else 0
        if args.command == "copy":
            scanned, outcome, code = copy_clean(args.source, args.dest, args.term, args.drop, args.keep,
                                                args.license_approved)
            emit({"license": scanned["license"], "counts": scanned["counts"], **outcome})
            return code
        result = verify_paths(args.paths, args.term, args.allow)
        emit(result)
        return 0 if result["clean"] else 1
    except Fail as exc:
        eprint("error: %s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
