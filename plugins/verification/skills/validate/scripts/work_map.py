#!/usr/bin/env python3
"""Follow every problem of a work map to its plan, pull request and evidence, and write one HTML page.

    work_map.py check <work-map.md> [--offline FILE] [--save FILE] [--out DIR]

The rules (R1 to R8) and the problem status are checked here, so two runs on the same answers agree.
Side effects: `gh api --method GET` calls (read-only, only repositories the work map names), one file
`work-map.html`, and the `--save` file when asked. The work map is never written. Standard library only.

Exit codes: 0 `validated`, 1 `failed`, 2 `validation incomplete`, 3 nothing could be checked.

Every text from GitHub or from the map is data: types are checked before use and it is escaped where it
is shown. An answer that cannot be understood is "could not be read", never `passed`.
"""

import argparse
import base64
import bisect
import codecs
import datetime
import html
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import quote

PASSED, FAILED, NOT_RUN = "passed", "failed", "not run"
WAITING, NA = "waiting (person)", "not applicable"
SOLVED, BROKEN, NOT_PROVEN, IN_PROGRESS = "solved", "broken", "not proven", "in progress"
EXIT_CODES = {"failed": 1, "validated": 0, "validation incomplete": 2}
EXIT_ERROR = 3
SAVE_FORMAT = "work-map.responses/1"
GH_TIMEOUT = 60
PAGE_SIZE = 100
PR_FILES_LIMIT = 3000        # GitHub lists no more files of a pull request than this
COMPARE_FILES_LIMIT = 300    # nor more files of a comparison than this
KEYS = ("Problem", "Done when", "Plans", "No plan", "PRs", "Confirmed")
PLAN_WORDS = ("draft", "approved", "implemented")
VERIFY_WORDS = ("verified", "verification incomplete", "failed")
GOOD_CONCLUSIONS = ("success", "neutral", "skipped")
CHECK_STATUSES = ("queued", "in_progress", "completed", "waiting", "requested", "pending")
FILE_STATUSES = ("added", "removed", "modified", "renamed", "copied", "changed", "unchanged")
COMPARE_STATUSES = ("ahead", "behind", "identical", "diverged")
LP = ".livingprocess/"
MISSING = object()

OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*)\Z")
REPO_NAME = re.compile(r"[A-Za-z0-9._-]+\Z")
SAFE_VALUE = re.compile(r"[A-Za-z0-9._/+-]+\Z")
SHA = re.compile(r"[0-9a-fA-F]{7,40}\Z")
HEAD_SHA = re.compile(r"[0-9a-fA-F]{40}\Z")
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z")
FENCE = re.compile(r"([ \t]*)(`{3,}|~{3,})(.*)\Z")     # any indentation: a fence inside a list item
COMMENT = re.compile(r" {0,3}<!--")
COMMENT_TOKEN = re.compile(r"\\[\\`]|`+|<!--")     # an escape, a run of backticks or an opener
MARKERS = re.compile(r"[ \t]*(?:(?:>|(?:[-*+]|[0-9]{1,9}[.)])(?=[ \t]))[ \t]*)+")     # of quotes and lists
PROBLEM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
CARD_FILE = re.compile(r"\.livingprocess/cards/([^/]+)\.md\Z")
VERDICT_FILE = re.compile(r"\.livingprocess/verdicts/([^/]+)/change-judge-[^/]*\.json\Z")


class UsageError(Exception):
    """Nothing can be checked: exit 3."""


class Unreadable(Exception):
    """Something needed could not be read."""


class NotText(Unreadable):
    """The file was read, but its bytes are not UTF-8 text."""


def clean(text):
    """One line of printable text: no control, format, surrogate or line-separator character."""
    out = []
    for char in str(text):
        kind = unicodedata.category(char)
        if char in "\t\n\r" or kind in ("Zl", "Zp"):
            out.append(" ")
        elif kind not in ("Cc", "Cf", "Cs", "Cn"):
            out.append(char)
    return "".join(out)


def strict_json(text):
    """JSON without `NaN` and `Infinity`; any failure, deep nesting included, is a ValueError."""
    def refuse(name):
        raise ValueError("%s is not JSON" % name)

    def finite(number):
        value = float(number)
        if not math.isfinite(value):          # `1e999` would be saved again as `Infinity`
            raise ValueError("%s is out of range" % number[:40])
        return value
    try:
        return json.loads(text, parse_constant=refuse, parse_float=finite)
    except RecursionError as exc:
        raise ValueError("nested too deeply") from exc


def safe_value(value):
    """A branch, ref or path that may go into a request (decision 6)."""
    return (isinstance(value, str) and bool(SAFE_VALUE.match(value)) and ".." not in value
            and not value.startswith(("-", "/")) and not value.endswith("/") and "//" not in value
            and "." not in value.split("/"))


def split_lines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def comment_open(line, is_open):
    """Whether an HTML comment is open after `line`. An opener inside an inline code span is literal text."""
    at = 0
    if is_open:
        end = line.find("-->")
        if end < 0:
            return True
        at = end + 3
    if "<!--" not in line:
        return False
    runs = {}                # where the backtick runs of each length start: only one of them closes a span
    for run in re.finditer("`+", line):
        runs.setdefault(len(run.group()), []).append(run.start())
    while True:
        token = COMMENT_TOKEN.search(line, at)
        if not token:
            return False
        at = token.end()
        if token.group() == "<!--":
            end = line.find("-->", at)
            if end < 0:
                return True
            at = end + 3
        elif token.group()[0] == "`":
            starts = runs.get(len(token.group()), [])     # none for a run cut short by an escape
            closer = bisect.bisect_left(starts, at)
            if closer < len(starts):
                at = starts[closer] + len(token.group())


def markdown_parts(text):
    """(kind, text, hidden) for each part of a Markdown text.

    `line` is a line outside a fence, `block` the content of a closed fenced block and `open` that of a
    block the text ends in. A fence may be indented by spaces and tabs, which are taken off its content. It
    closes only with its own character, at least as long, and nothing but spaces and tabs after it.
    Outside a fence, the lines of an HTML comment block are none of these: it starts where a line starts with
    `<!--` and ends with the line that holds `-->`, or with the text. A `<!--` anywhere else that its line
    does not close (indented further, or after other text) may hide what follows, so a block after it is
    `hidden` until `-->`.
    """
    fence, indent, body, comment, shadow, hidden = "", "", [], False, False, False
    for line in split_lines(text):
        if not fence:
            opened = None if comment else COMMENT.match(line)
            if comment or opened:
                shadow = comment_open(line, comment or shadow)     # `<!-- a --> <!--` is still open
                comment = "-->" not in line[opened.end() if opened else 0:]
                continue
        mark = FENCE.match(line)
        if not fence:
            if mark and not (mark.group(2)[0] == "`" and "`" in mark.group(3)):
                indent, fence, body, hidden = mark.group(1), mark.group(2), [], shadow
                continue
            shadow = comment_open(line, shadow)
            yield "line", line, False
        elif mark and mark.group(2).startswith(fence) and not mark.group(3).strip(" \t"):
            fence = ""
            yield "block", "\n".join(body), hidden
        else:
            body.append(line[len(indent):] if line.startswith(indent) else line.lstrip(" \t"))
    if fence:
        yield "open", "\n".join(body), hidden


# ---------------------------------------------------------------------------------------------------------
# The work map


@dataclass(frozen=True)
class PlanRef:
    repo: str
    path: str
    ref: str = ""

    def __str__(self):
        return "%s:%s%s" % (self.repo, self.path, "@" + self.ref if self.ref else "")

    def url(self, used_ref=""):
        return "https://github.com/%s/blob/%s/%s" % (self.repo, quote(used_ref or self.ref or "HEAD", safe="/"),
                                                     quote(self.path, safe="/"))


@dataclass(frozen=True)
class PrRef:
    repo: str
    number: int

    def __str__(self):
        return "%s#%d" % (self.repo, self.number)

    @property
    def url(self):
        return "https://github.com/%s/pull/%d" % (self.repo, self.number)


@dataclass
class Problem:
    id: str
    title: str
    quote: str = ""
    done_when: str = ""
    plans: list = field(default_factory=list)
    no_plan: str = ""
    prs: list = field(default_factory=list)
    confirmed: str = ""


def parse_repo(text):
    owner, slash, name = text.partition("/")
    if not (slash and OWNER.match(owner) and REPO_NAME.match(name)) or ".." in name or name in (".",) \
            or name.startswith("-"):
        raise ValueError("bad repository %r" % text)
    return text


def parse_plan_ref(text):
    repo, colon, rest = text.partition(":")
    path, at, ref = rest.partition("@")
    if not colon or not safe_value(path) or (at and not safe_value(ref)):
        raise ValueError("bad plan ref %r (use <owner>/<repo>:<path>[@<ref>])" % text)
    return PlanRef(parse_repo(repo), path, ref)


def parse_pr_ref(text):
    repo, _, number = text.partition("#")
    if not re.match(r"[1-9][0-9]{0,9}\Z", number):
        raise ValueError("bad PR ref %r (use <owner>/<repo>#<number>)" % text)
    return PrRef(parse_repo(repo), int(number))


def parse_map(text):
    """The problems of a work map, or UsageError naming the line."""
    problems, seen_keys, current, start, titled = [], set(), None, 0, False

    def fail(number, why):
        raise UsageError("work map line %d: %s" % (number, why))

    def close():
        if current and not current.quote:
            fail(start, "%s has no `Problem:`" % current.id)

    for number, raw in enumerate(split_lines(text), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# ") and current is None and not titled:
            titled = True
            continue
        if line.startswith("## "):
            close()
            pid, _, title = line[3:].strip().partition(" ")
            if not PROBLEM_ID.match(pid) or not title.strip():
                fail(number, "a problem heading is `## <id> <title>`")
            if any(p.id == pid for p in problems):
                fail(number, "repeated id %s" % pid)
            current, seen_keys, start = Problem(pid, title.strip()), set(), number
            problems.append(current)
            continue
        key, colon, value = line.partition(":")
        value = value.strip()
        if not colon or key not in KEYS:
            fail(number, "unknown key or line %r" % clean(line[:60]))
        if current is None:
            fail(number, "`%s:` before the first problem" % key)
        if key in seen_keys:
            fail(number, "repeated key `%s:`" % key)
        if not value:
            fail(number, "`%s:` has nothing after it" % key)
        seen_keys.add(key)
        if {"Plans", "No plan"} <= seen_keys:
            fail(number, "`Plans:` together with `No plan:`")
        try:
            store_key(current, key, value)
        except ValueError as exc:
            fail(number, str(exc))
    close()
    if not problems:
        fail(1, "no problem (`## <id> <title>`)")
    return problems


def store_key(problem, key, value):
    if key == "Plans":
        problem.plans = list(dict.fromkeys(parse_plan_ref(v.strip()) for v in value.split(",")))
    elif key == "PRs":
        problem.prs = list(dict.fromkeys(parse_pr_ref(v.strip()) for v in value.split(",")))
    else:
        attribute = {"Problem": "quote", "Done when": "done_when", "No plan": "no_plan",
                     "Confirmed": "confirmed"}[key]
        setattr(problem, attribute, value)


# ---------------------------------------------------------------------------------------------------------
# GitHub: live `gh api`, or a saved file


def find_gh():
    path = shutil.which("gh")
    # A relative path means a file in the current folder; a .cmd or .bat runs through cmd.exe.
    if not path or not os.path.isabs(path):
        return None, "gh is not installed"
    if path.lower().endswith((".cmd", ".bat")):
        return None, "gh is a .cmd or .bat file, which is not run"
    return path, ""


def call_gh(path):
    """One GET. The record holds a status and a body, or an error in our own words (never gh's text)."""
    gh, why = find_gh()
    if not gh:
        return {"error": why}
    env = dict(os.environ, GH_HOST="github.com", GH_PROMPT_DISABLED="1")
    try:
        proc = subprocess.Popen([gh, "api", "--method", "GET", path], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    except OSError:
        return {"error": "gh could not be started"}
    try:
        out, err = proc.communicate(timeout=GH_TIMEOUT)
    except subprocess.TimeoutExpired:
        proc.kill()          # no second communicate(): a grandchild may hold the pipes open
        proc.wait()
        return {"error": "gh took longer than %d s" % GH_TIMEOUT}
    except BaseException:
        proc.kill()
        raise
    return gh_record(proc.returncode, out, err)


def gh_record(code, out, err):
    """The record of one `gh` run; `out` and `err` are its bytes."""
    if code == 0:
        try:
            return {"status": 200, "body": strict_json(out.decode("utf-8"))}
        except UnicodeDecodeError:
            return {"error": "the answer is not UTF-8 text"}
        except ValueError:
            return {"error": "the answer is not JSON"}
    err = err.decode("utf-8", "replace")     # only searched for the HTTP status, never shown
    status = re.search(r"HTTP (\d{3})", err)
    if code == 4 or "gh auth login" in err or (status and status.group(1) == "401"):
        return {"error": "gh is not signed in"}
    if status:
        return {"status": int(status.group(1))}
    return {"error": "gh api failed (exit %d)" % code}


class GitHub:
    """Answers by request path. Every answer is kept, so `--save` writes what the run saw."""

    def __init__(self, saved=None):
        self.saved = saved
        self.responses = {}

    def get(self, path):
        if path not in self.responses:
            if self.saved is None:
                record = call_gh(path)
            else:
                record = self.saved.get(path, {"error": "not in the saved file"})
            self.responses[path] = record
        return self.responses[path]

    def body(self, path, repo):
        """The answer, MISSING for a 404 in a readable repository, else Unreadable."""
        record = self.get(path)
        status = record.get("status") if isinstance(record, dict) else None
        if status == 200 and "body" in record:
            return record["body"]
        if status == 404 and repo is not None:
            self.repo(repo)          # raises when the repository itself cannot be read
            return MISSING
        if type(status) is int:
            raise Unreadable("GitHub refused the request (HTTP %d)" % status)
        reason = record.get("error") if isinstance(record, dict) else None
        raise Unreadable(reason if isinstance(reason, str) else "the saved answer is malformed")

    def repo(self, name):
        """The repository's default branch."""
        try:
            data = self.body("repos/%s" % name, None)
        except Unreadable as exc:
            hint = "; it may be private or not exist" if "404" in str(exc) else ""
            raise Unreadable("%s is not readable: %s%s" % (name, exc, hint))
        branch = data.get("default_branch") if isinstance(data, dict) else None
        if not safe_value(branch):
            raise Unreadable("%s is not readable: malformed answer" % name)
        return branch

    def file_text(self, repo, path, ref):
        """A file's text at a ref, or MISSING."""
        data = self.body("repos/%s/contents/%s?ref=%s" % (repo, quote(path, safe="/"), quote(ref, safe="/")), repo)
        if data is MISSING:
            return MISSING
        if not isinstance(data, dict) or data.get("type") != "file" or data.get("encoding") != "base64" \
                or not isinstance(data.get("content"), str):
            raise Unreadable("%s is not a readable file" % path)
        try:
            return base64.b64decode("".join(data["content"].split()), validate=True).decode("utf-8-sig")
        except ValueError:
            raise NotText("%s is not UTF-8 text" % path)

    def pages(self, path, repo, identity, key=None):
        """(items, problem): every page of a list. `problem` is non-empty when the list is not complete.

        `identity` names the field that tells items apart, and its type. An item read twice means the list
        changed between two pages, so another one may have been skipped.
        """
        name, kind = identity
        items, totals, seen, known, twice, page = [], [], [], set(), False, 1
        joiner = "&" if "?" in path else "?"
        try:
            while True:
                data = self.body("%s%sper_page=%d&page=%d" % (path, joiner, PAGE_SIZE, page), repo)
                data, total = read_page(data, key)
                if len(data) >= PAGE_SIZE and data in seen:     # or a broken server would loop for ever
                    raise Unreadable("a page of the list repeats an earlier one")
                items += data
                totals.append(total)
                for value in (field_of(item, name) for item in data):
                    if type(value) is kind:          # an item without one is refused by its reader
                        twice = twice or value in known
                        known.add(value)
                if len(data) < PAGE_SIZE:
                    break
                seen.append(data)
                page += 1
            if twice:
                raise Unreadable("the list changed while it was read: an item is in it twice")
            if key is not None and any(total != len(items) for total in totals):
                raise Unreadable("the list is shorter than GitHub says, or its count is wrong")
        except Unreadable as exc:
            return items, str(exc)
        return items, ""


# ---------------------------------------------------------------------------------------------------------
# Readers: one for each kind of answer. What does not fit its shape is Unreadable, never guessed.


def field_of(data, key):
    return data.get(key) if isinstance(data, dict) else None


def read_page(data, key):
    """(items, total_count or None) of one page of a list."""
    total = None
    if key is not None:
        total, data = field_of(data, "total_count"), field_of(data, key)
        if type(total) is not int or total < 0:
            raise Unreadable("malformed answer: no usable `total_count`")
    if not isinstance(data, list):
        raise Unreadable("malformed answer")
    return data, total


def is_timestamp(value):
    if not (isinstance(value, str) and TIMESTAMP.match(value)):
        return False
    try:
        datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def read_pull(data, repo, branch=None):
    """A Pull from one GitHub object; with `branch`, from an answer to the search for that branch."""
    head, number, state = field_of(data, "head"), field_of(data, "number"), field_of(data, "state")
    sha = field_of(head, "sha")
    good = (isinstance(sha, str) and HEAD_SHA.match(sha) and type(number) is int and number > 0
            and state in ("open", "closed") and all(k in data for k in ("merged_at", "title", "body"))
            and all(data[k] is None or isinstance(data[k], str) for k in ("title", "body"))
            and (branch is None or field_of(head, "ref") == branch))
    merged = data["merged_at"] if good else None
    if not good or not (merged is None or (state == "closed" and is_timestamp(merged))):
        raise Unreadable("malformed pull request answer")
    return Pull(PrRef(repo, number), data["title"] or "", data["body"] or "", "merged" if merged else state,
                merged or "", sha.lower())


@dataclass(frozen=True)
class Entry:
    """One changed file of a pull request or a comparison."""
    name: str
    status: str
    paths: tuple         # every path the entry touched: a rename touches the old name too


def read_entry(item):
    name, status, old = field_of(item, "filename"), field_of(item, "status"), field_of(item, "previous_filename")
    if not (isinstance(name, str) and name and status in FILE_STATUSES):
        raise Unreadable("malformed file entry")
    if status != "renamed":
        return Entry(name, status, (name,))
    if not (isinstance(old, str) and old):
        raise Unreadable("a renamed file comes without its old name")
    return Entry(name, status, (old, name))


def read_compare(data):
    """(status, entries) of a comparison."""
    status, files = field_of(data, "status"), field_of(data, "files")
    if status not in COMPARE_STATUSES or not isinstance(files, list):
        raise Unreadable("malformed compare answer")
    return status, [read_entry(item) for item in files]


def read_check(item, head):
    """(`running`, `good` or `bad`, name) of a check run on the commit `head`."""
    status, commit, name = field_of(item, "status"), field_of(item, "head_sha"), field_of(item, "name")
    if type(field_of(item, "id")) is not int or status not in CHECK_STATUSES or not isinstance(commit, str) \
            or commit.lower() != head:
        raise Unreadable("malformed check run")
    state = "running" if status != "completed" else \
        "good" if item.get("conclusion") in GOOD_CONCLUSIONS else "bad"
    return state, clean(name)[:60] if isinstance(name, str) else "a check"


# ---------------------------------------------------------------------------------------------------------
# Plans


@dataclass
class Plan:
    ref: PlanRef
    used_ref: str = "HEAD"
    found: bool = False
    title: str = ""
    status: str = ""
    branch: str = ""
    branch_note: str = ""
    scope: list = field(default_factory=list)
    criteria: int = 0
    decisions: int = 0

    @property
    def url(self):
        return self.ref.url(self.used_ref)


def prose_lines(text):
    """The lines outside fenced blocks, so an example in a plan is not read as the plan's own key."""
    return (part for kind, part, _ in markdown_parts(text) if kind == "line")


def plan_status(text):
    """The known word on the first `Status:` line, else ""."""
    for line in prose_lines(text):
        if line.startswith("Status:"):
            word = re.match(r"Status:\s*([\w-]*)", line).group(1).lower()     # the whole word
            return word if word in PLAN_WORDS else ""
    return ""


def plan_branch(text):
    """The first backticked word of the `Branch:` line, or its first word when none is backticked."""
    for line in prose_lines(text):
        if line.startswith("Branch:"):
            rest = line[len("Branch:"):]
            ticked = re.search(r"`([^`]*)`", rest)
            if ticked:
                return ticked.group(1)          # as written; a value that fails the pattern is no branch
            words = rest.split()
            return words[0] if words else ""
    return ""


def scope_paths(text):
    """Backticked paths on the `Target:` line and in `## Scope` before the first line starting with Out."""
    found, section, out = [], "", False
    for line in prose_lines(text):
        if line.startswith("## "):
            section = line[3:].strip()
        if section == "Scope" and line.startswith("Out"):
            out = True
        if line.startswith("Target:") or (section == "Scope" and not out):
            found += [w for w in re.findall(r"`([^`\s]+)`", line) if "/" in w or "." in w]
    return list(dict.fromkeys(found))


def fill_plan(plan, text):
    lines = list(prose_lines(text))
    plan.found = True
    plan.title = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), plan.ref.path.rsplit("/", 1)[-1])
    plan.status = plan_status(text)
    branch = plan_branch(text)
    if safe_value(branch):
        plan.branch = branch
    elif branch:
        plan.branch_note = "its `Branch:` value %r is not a usable branch name" % clean(branch[:80])
    plan.scope = scope_paths(text)
    section = ""
    for line in lines:
        if line.startswith("## "):
            section = line[3:].strip().lower()
        elif section == "acceptance criteria" and line.startswith("- "):
            plan.criteria += 1
        elif section == "decisions" and re.match(r"\d+\.\s", line):
            plan.decisions += 1


def covers(pattern, path):
    """A scope path covers itself and everything under it; `*` stays in one folder, `**` crosses folders."""
    reached = {0}       # the positions of `path` the pattern can be at; no backtracking
    for token in re.split(r"(\*\*/|\*\*|\*)", pattern.rstrip("/")):
        if token not in ("*", "**", "**/"):
            reached = {at + len(token) for at in reached if path.startswith(token, at)}
            continue
        stop = "/" if token == "*" else "\n"
        ends, inside = set(reached) if token == "**/" else set(), False
        for at in range(len(path) + 1):
            inside = inside or at in reached
            char = path[at:at + 1]
            if inside:
                if token != "**/":
                    ends.add(at)
                elif char == "/":
                    ends.add(at + 1)
                inside = char != stop
        reached = ends
    return any(at == len(path) or (path[at] == "/" and "\n" not in path[at:]) for at in reached)


def outside_scope(plan, entries):
    """(how many files touch a path outside the plan, those paths)."""
    count, paths = 0, []
    for entry in entries:
        outside = [f for f in entry.paths if f != plan.ref.path and not f.startswith(LP)
                   and not any(covers(p, f) for p in plan.scope)]
        count += 1 if outside else 0
        paths += outside
    return count, list(dict.fromkeys(paths))


# ---------------------------------------------------------------------------------------------------------
# Pull requests


@dataclass
class Pull:
    ref: PrRef
    title: str
    body: str
    state: str           # "open", "merged" or "closed"
    merged_at: str
    head: str


@dataclass
class PullFiles:
    entries: list        # Entry, one per file
    problem: str = ""

    @property
    def names(self):
        return [entry.name for entry in self.entries]


def listed_pull(github, ref):
    """A PR named in `PRs:`: (Pull or MISSING, reason it could not be read)."""
    try:
        data = github.body("repos/%s/pulls/%d" % (ref.repo, ref.number), ref.repo)
        if data is MISSING:
            return MISSING, ""
        pull = read_pull(data, ref.repo)
        if pull.ref != ref:
            raise Unreadable("the answer is about another pull request")
        return pull, ""
    except Unreadable as exc:
        return None, "PR %s is not readable: %s" % (ref, exc)


def branch_search(github, repo, branch):
    """(pulls on the branch, reason the search is not complete)."""
    head = "%s:%s" % (repo.split("/")[0], branch)
    items, problem = github.pages("repos/%s/pulls?state=all&head=%s" % (repo, quote(head, safe=":/")), repo,
                                  ("number", int))
    pulls = []
    for item in items:
        try:
            pulls.append(read_pull(item, repo, branch))
        except Unreadable as exc:
            problem = problem or str(exc)
    return pulls, ("the branch search for `%s` is not readable: %s" % (branch, problem)) if problem else ""


def pull_files(github, pull):
    ref = pull.ref
    items, problem = github.pages("repos/%s/pulls/%d/files" % (ref.repo, ref.number), ref.repo, ("filename", str))
    entries = {}
    for item in items:
        try:
            entry = read_entry(item)
        except Unreadable as exc:
            problem = problem or str(exc)
            continue
        entries.setdefault(entry.name, entry)        # one that is in it twice makes the list unread
    if len(items) >= PR_FILES_LIMIT:
        problem = problem or "GitHub lists no more than %d files" % PR_FILES_LIMIT
    if problem:
        problem = "the file list of %s is not readable: %s" % (ref, problem)
    return PullFiles(list(entries.values()), problem)


def select_candidates(candidates, carries):
    """Decision 7, "which PR belongs to a plan": (the PRs the plan takes, the PRs it drops).

    `carries` maps a PR to True, False or None (its file list was not read, so it may carry the plan).
    """
    carriers = [p for p in candidates if carries[p.ref] is True]
    counting = [p for p in candidates if carries[p.ref] is not False] if carriers else list(candidates)
    deciding = carriers or counting
    if not any(p.state != "closed" for p in deciding):
        return counting, []
    return ([p for p in counting if p.state != "closed"],
            [p.ref for p in candidates if p.state == "closed"])


# ---------------------------------------------------------------------------------------------------------
# Links and rules


@dataclass
class Link:
    rule: str
    source: list          # [(label, url or "")]
    target: list
    result: str
    evidence: str = ""
    gaps: list = field(default_factory=list)    # one reason each; a reason may hold `; ` itself
    unread: bool = False  # GitHub was not readable
    plan: object = None
    pull: object = None
    head_status: str = "unknown"      # R5: the plan's status at the PR head, for the picture
    repair: list = field(default_factory=list)     # R7: files in the PR that an agent has to repair
    taken: bool = False                            # R4: a PR was found for it
    absent: list = field(default_factory=list)     # R4: (PrRef, result) of listed PRs not there or not read

    def record(self):
        return {"rule": self.rule, "from": clean(", ".join(t for t, _ in self.source)),
                "to": clean(", ".join(t for t, _ in self.target)), "result": self.result,
                "evidence": clean(self.evidence), "gap": clean(self.gap)}

    @property
    def gap(self):
        """The reasons as one text, for the JSON and the table."""
        return "; ".join(self.gaps)


def decide(failed=(), waiting=(), not_run=()):
    """When two columns fit, `failed` wins, then `waiting (person)`, then `not run`."""
    if failed:
        return FAILED
    if waiting:
        return WAITING
    return NOT_RUN if not_run else PASSED


def rule_r1(problem):
    names = [(str(p), p.url()) for p in problem.plans] or [("No plan: " + problem.no_plan if problem.no_plan
                                                       else "no plan", "")]
    source = [(problem.id, "")]
    if problem.plans:
        return Link("R1", source, names, PASSED, "%d plan ref(s)" % len(problem.plans))
    if problem.no_plan and problem.prs:
        return Link("R1", source, names, PASSED, "`No plan:` with `PRs:` (%s)" % problem.no_plan)
    why = "`No plan:` without `PRs:`" if problem.no_plan else "the problem has no plan and no `No plan:`"
    return Link("R1", source, names, FAILED, gaps=[why])


def rule_r2(github, problem, ref):
    """Resolve a plan ref: (plan, link)."""
    plan = Plan(ref, ref.ref or "HEAD")
    source = [(problem.id, "")]
    try:
        plan.used_ref = ref.ref or github.repo(ref.repo)
        text = github.file_text(ref.repo, ref.path, plan.used_ref)
    except Unreadable as exc:
        return plan, Link("R2", source, [(str(ref), plan.url)], NOT_RUN, gaps=[str(exc)], unread=True, plan=plan)
    if text is MISSING:
        return plan, Link("R2", source, [(str(ref), plan.url)], FAILED, plan=plan,
                          gaps=["broken link: %s does not exist at %s" % (ref.path, plan.used_ref)])
    fill_plan(plan, text)
    return plan, Link("R2", source, [(str(ref), plan.url)], PASSED, "found at %s" % plan.used_ref, plan=plan)


def rule_r3(plan):
    source = [(str(plan.ref), plan.url)]
    target = [("Status: " + (plan.status or "none"), "")]
    if not plan.status:
        return Link("R3", source, target, FAILED, gaps=["no `Status:` line with a known word"], plan=plan)
    if plan.status == "draft":
        return Link("R3", source, target, WAITING, gaps=["the plan is a draft: owner approval"], plan=plan)
    return Link("R3", source, target, PASSED, "Status: " + plan.status, plan=plan)


def rule_r4(plan, taken, gone, lost, unread):
    """`gone` are listed PRs that do not exist, `lost` those not read, `unread` the reasons something was not."""
    found = {p.ref for p in taken}
    absent = [(ref, FAILED) for ref in gone] + [(ref, NOT_RUN) for ref in lost if ref not in found]
    failed = ["listed PR %s does not exist" % ref for ref in gone]
    notes = [plan.branch_note] if plan.branch_note else []
    target = [(str(ref), ref.url) for ref in [p.ref for p in taken] + [ref for ref, _ in absent]] \
        or [("no PR", "")]
    evidence = ", ".join("%s (%s)" % (p.ref, p.state) for p in taken)
    if taken:
        result = decide(failed, not_run=unread)
    elif failed:
        result = FAILED
    elif unread:
        result = NOT_RUN
    elif plan.status == "draft":
        result, notes = NA, notes + ["a draft plan needs no PR yet"]
    elif plan.status == "implemented" and plan.branch:
        result = FAILED
        failed = ["no PR: the plan is implemented, but no PR is on `%s`" % plan.branch]
    else:
        result = NOT_RUN
        notes.append("no PR on `%s` yet" % plan.branch if plan.branch
                     else "no PR, and without a `Branch:` nobody can search")
    return Link("R4", [(str(plan.ref), plan.url)], target, result, evidence,
                failed + list(unread) + notes, bool(unread), plan=plan, taken=bool(taken), absent=absent)


def status_at_head(github, plan, pull):
    """The plan's status word at the PR head, or MISSING when the file is not there."""
    text = github.file_text(plan.ref.repo, plan.ref.path, pull.head)
    return MISSING if text is MISSING else plan_status(text)


def rule_r5(github, plan, pull, files):
    """PR follows plan: carries the file, `implemented` at its head; files outside are a warning."""
    failed, not_run, seen, warnings, unread = [], [], [], [], False
    carries = plan.ref.path in files.names
    if files.problem:
        unread = True
        not_run.append(files.problem)
    if not files.problem or carries:
        if carries:
            seen.append("carries the plan file")
        else:
            failed.append("the PR does not carry the plan file %s" % plan.ref.path)
    try:
        head = status_at_head(github, plan, pull)
    except Unreadable as exc:
        head, unread = None, True
        not_run.append("the plan at the PR head is not readable: %s" % exc)
    shown = "unknown" if head is None else "missing" if head is MISSING else head or "none"
    if head is MISSING:
        failed.append("the plan file is missing at the PR head")
    elif head is not None:
        seen.append("Status at the head: %s" % (head or "none"))
        being_built = pull.state == "open" and head == "approved"
        if being_built and carries:
            not_run.append("the PR is open and the plan is still `approved`: being built")
        elif head != "implemented" and not being_built:
            failed.append("plan `Status` at the PR head is `%s`, not `implemented`" % (head or "none"))
    if not plan.scope:
        not_run.append("the plan names no scope path")
    elif not files.problem:
        count, outside = outside_scope(plan, files.entries)
        seen.append("%d file(s), %d outside the plan" % (len(files.entries), count))
        warnings = ["warning: %s is outside the plan" % name for name in outside]
    return Link("R5", [(str(pull.ref), pull.ref.url)], [(str(plan.ref), plan.url)], decide(failed, not_run=not_run),
                "; ".join(seen), failed + not_run + warnings, unread, plan=plan, pull=pull,
                head_status=shown)


def rule_r6(pull):
    source, target = [(str(pull.ref), pull.ref.url)], [("merge", "")]
    if pull.state == "merged":
        return Link("R6", source, target, PASSED, "merged %s" % pull.merged_at, pull=pull)
    if pull.state == "closed":
        return Link("R6", source, target, FAILED, gaps=["closed without merge"], pull=pull)
    return Link("R6", source, target, WAITING, gaps=["open: waits for review or merge"], pull=pull)


# ---------------------------------------------------------------------------------------------------------
# R7: evidence


@dataclass
class Evidence:
    """One source of proof: its state is passed, failed, running or missing.

    `unread` holds what GitHub did not give, `repair` (path, reason) a card or verdict that is itself wrong.
    """
    state: str = "missing"
    note: str = ""
    unread: list = field(default_factory=list)
    repair: list = field(default_factory=list)
    named: list = field(default_factory=list)     # verdicts that do not count, named whatever the result

    @property
    def proven(self):
        """Passed, with nothing of this source unread or in need of repair."""
        return self.state == "passed" and not self.unread and not self.repair


def ci_evidence(github, pull):
    ref = pull.ref
    items, problem = github.pages("repos/%s/commits/%s/check-runs" % (ref.repo, pull.head), ref.repo, ("id", int),
                                  "check_runs")
    bad, running, good = [], 0, 0
    for item in items:
        try:
            state, name = read_check(item, pull.head)
        except Unreadable as exc:
            problem = problem or str(exc)
            continue
        running += state == "running"
        good += state == "good"
        if state == "bad":
            bad.append(name)
    found = Evidence()
    if problem:
        found.unread.append("the check runs are not readable: %s" % problem)
    count = "%d/%d checks passed @%s" % (good, len(items), pull.head[:7])
    if bad:
        found.state, found.note = "failed", "%s (failed: %s)" % (count, ", ".join(bad))
    elif running:
        found.state = "running"
        found.note = "running (%d of %d done), %s" % (len(items) - running, len(items), count)
    elif items:
        found.state, found.note = "passed", count
    else:
        found.note = "no checks on head %s" % pull.head[:7]
    return found


def lp_text(github, pull, entry, found):
    """A card or verdict file at the PR head; MISSING when removed, None when it could not be read."""
    path = entry.name
    if not safe_value(path):
        return None                   # never requested; `unsafe_paths` names it
    try:
        text = github.file_text(pull.ref.repo, path, pull.head)
    except NotText as exc:
        found.repair.append((path, str(exc)))
    except Unreadable as exc:
        found.unread.append("%s is not readable: %s" % (path, exc))
    else:
        if text is not MISSING or entry.status == "removed":
            return text
        found.unread.append("%s is not found at the PR head, though the PR lists it" % path)
    return None


def unsafe_paths(files):
    """(path, reason) of every card or verdict file whose path may not be requested, whatever it belongs to."""
    return [(path, "the path %r is not requested: it fails the pattern" % clean(path[:120]))
            for path in files.names
            if (CARD_FILE.match(path) or VERDICT_FILE.match(path)) and not safe_value(path)]


def unquoted(value):
    """A front-matter value without its spaces and its own quotes."""
    value = value.strip()
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'" else value


def in_loop(card, named):
    """Whether the `supersedes:` names lead from `card` back to it, through the cards of `named`."""
    seen, todo = set(), list(named.get(card, ()))
    while todo:
        other = todo.pop()
        if other == card:
            return True
        if other not in seen:
            seen.add(other)
            todo.extend(named.get(other, ()))
    return False


def card_names(github, pull, files, evidence):
    """(cards, superseded): the cards among the PR's files without the superseded ones, and the names whose
    verdicts do not count. A card of a `supersedes:` loop (one naming itself included) is kept."""
    cards, named = [], {}
    for entry in files.entries:
        found = CARD_FILE.match(entry.name)
        if not found:
            continue
        text = lp_text(github, pull, entry, evidence)
        if text is MISSING:
            continue
        cards.append(found.group(1))
        if text is None:
            continue
        lines = split_lines(text)
        if lines and lines[0].strip() == "---":
            for line in lines[1:]:
                if line.strip() == "---":
                    break
                if line.startswith("supersedes:"):
                    value = re.split(r"\s#", line.partition(":")[2])[0]
                    named.setdefault(found.group(1), set()).update(
                        unquoted(v) for v in value.split(",") if v.strip())
    superseded = {name for names in named.values() for name in names if not in_loop(name, named)}
    return [c for c in cards if c not in superseded], superseded


def verdict_is_current(github, pull, commit, allowed):
    """Only `.livingprocess/` and the plan file changed after the verdict's commit, which is behind the head."""
    repo = pull.ref.repo
    data = github.body("repos/%s/compare/%s...%s" % (repo, commit.lower(), pull.head), repo)
    if data is MISSING:
        return False
    status, entries = read_compare(data)
    return (status in ("ahead", "identical") and len(entries) < COMPARE_FILES_LIMIT
            and all(name.startswith(LP) or name in allowed for entry in entries for name in entry.paths))


def read_verdict(github, pull, entry, found):
    """A verdict file's JSON object, or None."""
    text = lp_text(github, pull, entry, found)
    if text is MISSING or text is None:
        return None
    try:
        verdict = strict_json(text)
    except ValueError:
        verdict = None
    if not isinstance(verdict, dict):
        found.repair.append((entry.name, "%s is not a JSON object" % entry.name))
        return None
    return verdict


def why_not_counted(verdict, card):
    """Why a verdict in `card`'s folder is neither a pass nor a hold for it, or "" when it is one of them."""
    if verdict.get("card") != card:
        return "its `card` is not `%s`" % card
    commit = verdict.get("commit")
    if not (isinstance(commit, str) and SHA.match(commit)):
        return "its `commit` is not a commit id"
    if field_of(verdict.get("judge"), "role") != "change-judge":
        return "its `judge.role` is not `change-judge`"
    return "" if verdict.get("verdict") in ("pass", "hold") else "its `verdict` is not `pass` or `hold`"


def judge_evidence(github, pull, files, plan_paths):
    found = Evidence(note="not run", repair=unsafe_paths(files))
    if files.problem:
        found.unread.append(files.problem)
    cards, superseded = card_names(github, pull, files, found)
    passes, holds, stale = set(), [], {}   # stale: one reason per card
    for entry in files.entries:
        match = VERDICT_FILE.match(entry.name)
        if not match or match.group(1) in superseded:
            continue
        card = match.group(1)
        verdict = read_verdict(github, pull, entry, found)       # read it even when the card is not here
        if verdict is None:
            continue
        if card not in cards:
            found.named.append("the verdict %s does not count: `%s` is not a card of this pull request"
                               % (entry.name, card))
            continue
        why = why_not_counted(verdict, card)
        if why:
            found.named.append("the verdict %s does not count: %s" % (entry.name, why))
            continue
        commit = verdict["commit"]
        try:
            current = verdict_is_current(github, pull, commit, plan_paths)
        except Unreadable as exc:
            found.unread.append("the comparison for %s is not readable: %s" % (card, exc))
            continue
        if not current:
            stale.setdefault(card, "the verdict is not current (code changed after %s)" % commit[:7])
        elif verdict["verdict"] == "hold":
            holds.append(card)
        else:
            passes.add(card)
    if holds:
        found.state, found.note = "failed", "hold on %s" % ", ".join(sorted(set(holds)))
    elif cards and all(c in passes for c in cards):
        found.state, found.note = "passed", "pass on %s" % ", ".join(cards)
    elif cards:
        missing = [c for c in cards if c not in passes]
        notes = ["%s: %s" % (c, stale[c]) for c in missing if c in stale]
        unjudged = [c for c in missing if c not in stale]
        if unjudged:
            notes.append("no current pass for %s" % ", ".join(unjudged))
        found.note = "; ".join(notes)
    return found


def names_head(value, head):
    return isinstance(value, str) and bool(SHA.match(value)) and head.startswith(value.lower())


def looks_like_verdict(block, head):
    """A block that cannot be read as JSON but names a `verify` verdict for this head."""
    return ('"verdict"' in block and any(word in block for word in VERIFY_WORDS)
            and any(names_head(word, head) for word in re.findall(r"\b[0-9a-fA-F]{7,40}\b", block)))


def last_verdict(body, head):
    """The verdict word of the last block that names the PR head; "" when that block is no proof."""
    word = ""
    for kind, block, hidden in markdown_parts(body):
        if kind == "line":
            continue
        try:
            data = strict_json(block)
        except ValueError:
            data = None
        if (isinstance(data, dict) and data.get("verdict") in VERIFY_WORDS
                and names_head(field_of(data.get("change"), "head"), head)):
            # a hidden or unclosed block can take a pass away or fail the change, never give a pass
            sure = kind == "block" and not hidden
            word = data["verdict"] if sure or data["verdict"] == "failed" else ""
        elif (kind == "open" or data is None) and looks_like_verdict(block, head):
            word = ""                       # not closed or not JSON: an earlier pass does not stand
    return word


def verify_block(body, head):
    """The verdict word of the last `verify` JSON block in the PR body that names the PR head.

    The body is read a second time without the markers of quotes and lists. A block found only that way
    can take a pass away or fail the change, never give a pass.
    """
    plain = last_verdict(body, head)
    lines = ((line, MARKERS.match(line)) for line in split_lines(body))
    unmarked = last_verdict("\n".join(line[found.end():] if found else line for line, found in lines), head)
    if "failed" in (plain, unmarked):
        return "failed"
    return plain if plain == unmarked else ""


def verify_evidence(pull):
    word = verify_block(pull.body, pull.head)
    state = {"verified": "passed", "failed": "failed"}.get(word, "missing")
    return Evidence(state, word or "not run")


def rule_r7(github, pull, files, plan_paths):
    """CI and (change-judge or verify), nothing failed. Returns (link, {source: Evidence})."""
    sources = {"CI": ci_evidence(github, pull),
               "change-judge": judge_evidence(github, pull, files, plan_paths),
               "verify": verify_evidence(pull)}
    failed = ["%s failed: %s" % (n, e.note) for n, e in sources.items() if e.state == "failed"]
    waiting = ["CI is running"] if sources["CI"].state == "running" else []
    unread = list(dict.fromkeys(r for e in sources.values() for r in e.unread))
    repair = dict(r for e in sources.values() for r in e.repair)
    missing = []
    if sources["CI"].state == "missing":
        missing.append("CI is missing (%s)" % sources["CI"].note)
    if "passed" not in (sources["change-judge"].state, sources["verify"].state):
        missing.append("no change-judge pass (%s) and no `verify` pass (%s)"
                       % (sources["change-judge"].note, sources["verify"].note))
    if pull.state == "merged" and all(e.state == "missing" for e in sources.values()):
        missing.insert(0, "merged without evidence")
    result = decide(failed, waiting, unread + list(repair.values()) + missing)
    passed = ["%s: %s" % (n, e.note) for n, e in sources.items() if e.proven]
    named = ["warning: " + reason for e in sources.values() for reason in e.named]
    gap = failed + waiting + unread + list(repair.values()) + (missing if result != PASSED else []) + named
    link = Link("R7", [(str(pull.ref), pull.ref.url)], [("CI checks", pull.ref.url + "/checks")], result,
                "; ".join(passed), gap, bool(unread), pull=pull, repair=list(repair))
    return link, sources


def rule_r8(problem, links):
    source, target = [(problem.id, "")], [("solved", "")]
    if any(link.result not in (PASSED, NA) for link in links):
        return Link("R8", source, target, NOT_RUN, gaps=["an earlier link is not passed"])
    if not problem.confirmed:
        return Link("R8", source, target, WAITING, gaps=["no `Confirmed:` line: a person confirms the pain is gone"])
    return Link("R8", source, target, PASSED, "Confirmed: " + problem.confirmed)


# ---------------------------------------------------------------------------------------------------------
# One problem


@dataclass
class Report:
    problem: Problem
    links: list = field(default_factory=list)
    plans: list = field(default_factory=list)
    pulls: list = field(default_factory=list)      # Pull, in the order they were found
    files: dict = field(default_factory=dict)      # PrRef -> PullFiles
    sources: dict = field(default_factory=dict)    # PrRef -> R7 sources
    standalone: set = field(default_factory=set)
    status: str = ""
    next_step: str = ""

    def of(self, rule, plan=None, pull=None):
        return [x for x in self.links if x.rule == rule and (plan is None or x.plan is plan)
                and (pull is None or (x.pull is not None and x.pull.ref == pull.ref))]


def follow(github, problem):
    """Apply R1 to R8 to one problem."""
    report = Report(problem)
    report.links.append(rule_r1(problem))
    for ref in problem.plans:
        plan, link = rule_r2(github, problem, ref)
        report.plans.append(plan)
        report.links.append(link)
        if plan.found:
            report.links.append(rule_r3(plan))
    listed = {ref: listed_pull(github, ref) for ref in problem.prs}
    taken, dropped = follow_plans(github, report, listed)
    for ref, (pull, reason) in listed.items():
        in_plan_repo = any(p.found and p.ref.repo == ref.repo for p in report.plans)
        if ref in taken or ref in dropped or (pull in (MISSING, None) and in_plan_repo):
            continue
        source = [(problem.id, "")]
        if pull is MISSING:
            report.links.append(Link("R4", source, [(str(ref), ref.url)], FAILED,
                                     gaps=["listed PR %s does not exist" % ref], absent=[(ref, FAILED)]))
        elif pull is None:
            report.links.append(Link("R4", source, [(str(ref), ref.url)], NOT_RUN, gaps=[reason], unread=True,
                                     absent=[(ref, NOT_RUN)]))
        else:
            report.standalone.add(ref)
            taken[ref] = pull
            report.links.append(Link("R4", source, [(str(ref), ref.url)], PASSED,
                                     "listed in `PRs:`", pull=pull))
    for ref, pull in taken.items():
        follow_pull(github, report, pull)
    for rule in ("R2", "R3", "R4", "R5", "R6", "R7"):
        if not report.of(rule):
            why = "no plan to follow" if rule in ("R2", "R3") else "no plan or PR to follow"
            report.links.append(Link(rule, [(problem.id, "")], [("nothing", "")], NA, why))
    report.links.sort(key=lambda link: link.rule)
    report.links.append(rule_r8(problem, report.links))
    report.status = problem_status(report)
    report.next_step = next_step(report)
    return report


def follow_plans(github, report, listed):
    """R4 and R5 for every plan that was found. Returns (PRs taken by a plan, PRs dropped by one)."""
    taken, dropped = {}, set()
    for plan in (p for p in report.plans if p.found):
        candidates, unread = {}, []
        if plan.branch:
            pulls, problem = branch_search(github, plan.ref.repo, plan.branch)
            candidates.update((p.ref, p) for p in pulls)
            if problem:
                unread.append(problem)
        gone, lost = [], []
        for ref, (pull, reason) in listed.items():
            if ref.repo != plan.ref.repo:
                continue
            if pull is MISSING:
                gone.append(ref)
            elif pull is None:
                lost.append(ref)
                unread.append(reason)
            else:
                candidates.setdefault(ref, pull)
        carries = {}
        for ref, pull in candidates.items():
            files = report.files.setdefault(ref, pull_files(github, pull))
            carries[ref] = True if plan.ref.path in files.names else None if files.problem else False
        mine, drops = select_candidates(list(candidates.values()), carries)
        dropped.update(drops)
        # A listed PR that carries another plan stays outside this one and is checked on its own.
        report.links.append(rule_r4(plan, mine, gone, lost, unread))
        for pull in mine:
            taken[pull.ref] = pull
            report.links.append(rule_r5(github, plan, pull, report.files[pull.ref]))
    return taken, dropped - set(taken)


def follow_pull(github, report, pull):
    """R6 and R7 for a PR that a plan takes or that stands alone."""
    report.pulls.append(pull)
    report.links.append(rule_r6(pull))
    source = [(str(pull.ref), pull.ref.url)]
    if pull.ref not in report.files:                 # also when closed: its card shows the files changed
        report.files[pull.ref] = pull_files(github, pull)
    if pull.state == "closed":
        report.links.append(Link("R7", source, [("evidence", "")], NA, "closed without merge", pull=pull))
        return
    plan_paths = {x.plan.ref.path for x in report.of("R5", pull=pull)}
    link, report.sources[pull.ref] = rule_r7(github, pull, report.files[pull.ref], plan_paths)
    report.links.append(link)


def problem_status(report):
    """The first that fits: broken, not proven, waiting (person), in progress, solved (decision 8)."""
    links = report.links
    if any(x.result == FAILED for x in links):
        return BROKEN
    merged_unproven = any(x.rule in ("R5", "R7") and x.result == NOT_RUN and x.pull is not None
                          and x.pull.state == "merged" for x in links)
    if merged_unproven or any(x.result == NOT_RUN and (x.unread or x.repair) for x in links):
        return NOT_PROVEN
    if any(x.result == WAITING for x in links):
        return WAITING
    if any(x.result == NOT_RUN for x in links if x.rule != "R8"):
        return IN_PROGRESS
    return SOLVED if any(x.rule == "R8" and x.result == PASSED for x in links) else IN_PROGRESS


def map_verdict(statuses):
    if BROKEN in statuses:
        return "failed"
    return "validated" if all(s == SOLVED for s in statuses) else "validation incomplete"


def first(report, result, *rules):
    return next((x for x in report.links if x.result == result and (not rules or x.rule in rules)), None)


def next_step(report):
    """One line naming who acts."""
    if report.status == SOLVED:
        return "Nobody, solved and confirmed."
    if report.status == BROKEN:
        link = first(report, FAILED)
        return "Agent: fix %s (%s)." % (link.rule, link.gaps[0])
    if report.status == NOT_PROVEN:
        unread = next((x for x in report.links if x.result == NOT_RUN and x.unread), None)
        if unread:
            return "Owner: make GitHub readable (gh sign-in and access), then run again."
        repair = ["%s in %s" % (path, x.source[0][0]) for x in report.links if x.result == NOT_RUN
                  for path in x.repair]
        if repair:
            return "Agent: repair %s, then run again." % ", ".join(repair)
        link = first(report, NOT_RUN, "R5", "R7")
        return "Agent: supply the missing proof for %s (%s)." % (link.source[0][0], link.rule)
    if report.status == WAITING:
        link = first(report, WAITING)
        if link.rule == "R3":
            return "Owner: approve %s." % link.plan.ref.path
        if link.rule == "R6":
            return "Owner: review and merge %s." % link.source[0][0]
        if link.rule == "R7":
            return "Nobody yet: wait for CI on %s." % link.source[0][0]
        return "Owner: add `Confirmed:` when the problem is gone."
    link = first(report, NOT_RUN)
    if link.rule == "R4":
        return "Agent: build %s and open a pull request." % link.plan.ref.path
    return "Agent: finish %s (%s)." % (link.source[0][0], link.rule)


def check(github, problems, generated_at, source):
    """(verdict document, reports)."""
    reports = [follow(github, p) for p in problems]
    document = {"verdict": map_verdict([r.status for r in reports]), "generated_at": clean(generated_at),
                "source": clean(source),
                "problems": [{"id": r.problem.id, "title": clean(r.problem.title), "status": r.status,
                              "links": [x.record() for x in r.links], "next_step": clean(r.next_step)}
                             for r in reports]}
    return document, reports


# ---------------------------------------------------------------------------------------------------------
# The picture


COLOURS = {PASSED: ("#1e8e3e", "#e6f4ea", "\u2713"), FAILED: ("#d93025", "#fce8e6", "\u2717"),
           NOT_RUN: ("#5f6368", "#f1f3f4", "\u25cb"), WAITING: ("#e37400", "#fef7e0", "\u23f3"),
           NA: ("#9aa0a6", "#ffffff", "\u2013")}
STATUS_COLOURS = {SOLVED: PASSED, BROKEN: FAILED, WAITING: WAITING, IN_PROGRESS: NOT_RUN, NOT_PROVEN: NOT_RUN}
COLUMNS = ((20, 340, "Problem (what hurts, in the owner's words)"), (380, 340, "Plan (how we decided to fix it)"),
           (740, 340, "Pull request (the change)"), (1100, 320, "Evidence (proof it works)"),
           (1440, 340, "Gaps and next step"))
WIDTH = 1800
CHAR = 6.9           # px per character unit at 12.5 px: generous, because no font is measured
LINE = 17


def units(char):
    """A character's width in units; capitals and wide letters take more room than the average."""
    if unicodedata.east_asian_width(char) in ("W", "F"):
        return 2.0
    if char in "MW@%m\u2014\u2026":
        return 1.6
    return 1.3 if char.isupper() else 1.0


def measure(text):
    return sum(units(c) for c in text)


def fitting(word, limit, start=0):
    """Where the longest part of `word` from `start` that fits `limit` units ends."""
    width, end = 0.0, start
    while end < len(word):
        width += units(word[end])
        if width > limit:
            break
        end += 1
    return end


def shorten(text, limit):
    text = clean(text)
    if fitting(text, limit) == len(text):
        return text
    return text[:fitting(text, limit - units("\u2026"))].rstrip() + "\u2026"


def split_word(word, limit):
    """Parts of a word that each fit, cut after a `/` where one is near; each character is read once or twice."""
    parts, start, end = [], 0, fitting(word, limit)
    while end < len(word):
        cut = max(end - start, 1)
        slash = word.rfind("/", start, start + cut) - start
        cut = slash + 1 if slash > cut // 3 else cut
        parts.append(word[start:start + cut])
        start += cut
        end = fitting(word, limit, start)
    return parts + [word[start:]]


def wrap(text, limit, lines=3):
    """Lines of `limit` units, at most `lines` of them unless that is None; a cut ends in an ellipsis."""
    out = []
    for word in [part for word in clean(text).split() for part in split_word(word, limit)]:
        joined = out[-1] + ("" if out[-1].endswith("/") and measure(word) > limit / 2 else " ") + word if out else ""
        if out and measure(joined) <= limit:
            out[-1] = joined
        else:
            out.append(word)
    if lines and len(out) > lines:
        out = out[:lines]
        out[-1] = shorten(out[-1] + " \u2026", limit)
    return out


def esc(text):
    return html.escape(clean(text), quote=True)


@dataclass
class Row:
    text: str
    size: float = 12.5
    colour: str = "#3c4043"
    weight: str = ""
    mark: str = ""           # a result whose mark is drawn before the text
    indent: int = 0
    italic: bool = False
    url: str = ""


@dataclass
class Box:
    rows: list
    stroke: str = "#9aa0a6"
    fill: str = "#ffffff"

    @property
    def height(self):
        return 20 + LINE * len(self.rows)


def rows(width, text, lines=3, size=12.5, indent=0, mark="", **style):
    """Rows of wrapped text that fit a box of `width` px; the mark goes on the first row."""
    limit = (width - 24 - indent - (20 if mark else 0)) / (CHAR * size / 12.5)
    if style.get("weight"):
        limit *= 0.93
    out = []
    for number, line in enumerate(wrap(text, limit, lines)):
        out.append(Row(line, size, indent=indent + (20 if mark and number else 0),
                       mark=mark if not number else "", **style))
    return out


def heading(width, text, url="", lines=2, mark=""):
    return rows(width, text, lines, 14, mark=mark, weight="700", colour="#202124", url=url)


def worst(links):
    results = [x.result for x in links]
    for result in (FAILED, WAITING, NOT_RUN, PASSED):
        if result in results:
            return result
    return NA


def problem_box(report):
    problem, width = report.problem, COLUMNS[0][1]
    repos = list(dict.fromkeys(x.repo for x in problem.plans + problem.prs))
    out = heading(width, "%s  %s" % (problem.id, problem.title), "#problem-" + problem.id, 3)
    out += rows(width, problem.quote, 6)
    if repos:
        out += rows(width, ("Repo: " if len(repos) == 1 else "Repos: ") + ", ".join(repos), 3)
    if problem.done_when:
        out += rows(width, "Done when: " + problem.done_when, 4)
    return Box(out)


def badge_text(report):
    short = {SOLVED: "confirmed", BROKEN: "a link failed", NOT_PROVEN: "proof is missing",
             WAITING: "a person acts", IN_PROGRESS: "not built yet"}[report.status]
    link = first(report, FAILED) if report.status == BROKEN else None
    if link:
        short = "%s failed" % link.rule
    return "%s \u2014 %s" % (report.status.upper(), short)


def link_box(width, head, body, result):
    stroke, fill, _ = COLOURS[result]
    return Box(head + body, stroke, fill)


def numbered(plan, name):
    """The plan's card title, with the number from its file name when the title does not hold one."""
    number = re.match(r"plan-0*([0-9]+)(?![0-9])", plan.ref.path.rsplit("/", 1)[-1])
    if not number or re.search(r"\bplan[\s#-]*[0-9]", name, re.I) and plan.found:
        return name
    return "Plan %s \u2014 %s" % (number.group(1), name)


def plan_boxes(report):
    problem, width = report.problem, COLUMNS[1][1]
    if not report.plans:
        r1 = report.of("R1")[0]
        allowed = r1.result == PASSED
        head = heading(width, "No plan (allowed)" if allowed else "No plan", mark=r1.result)
        body = rows(width, "Reason: " + problem.no_plan) if problem.no_plan else []
        return [link_box(width, head, body + rows(width, "Link problem\u2192plan: " + r1.result), r1.result)]
    boxes = []
    for plan in report.plans:
        links = report.of("R2", plan) + report.of("R3", plan)
        result = worst(links)
        name = plan.title if plan.found else plan.ref.path
        head = heading(width, numbered(plan, name), plan.url, mark=result)
        if plan.found:
            body = rows(width, "Status: " + (plan.status or "none"))
            body += rows(width, "Branch: " + (plan.branch or "none named"), 2)
            body += rows(width, "Criteria: %d \u00b7 Decisions: %d" % (plan.criteria, plan.decisions))
        else:
            body = rows(width, "%s not found or not readable" % plan.ref, 3)
        boxes.append(link_box(width, head, body + rows(width, "Link problem\u2192plan: " + result), result))
    return boxes


def pull_box(report, pull):
    width, ref = COLUMNS[2][1], pull.ref
    r5 = report.of("R5", pull=pull)
    related = [x for x in report.of("R4") if x.plan in [y.plan for y in r5] or x.pull is pull]
    result = worst(related + r5 + report.of("R6", pull=pull))
    state = "merged %s" % pull.merged_at[:16].replace("T", " ") if pull.state == "merged" else \
        "closed without merge" if pull.state == "closed" else "open"
    body = rows(width, "PR #%d \u2014 %s" % (ref.number, state), 2, 14, weight="700", colour="#202124",
                mark=result, url=ref.url)
    body += rows(width, "%s \u00b7 %s" % (ref.repo, pull.title), 2)
    files = report.files.get(ref)
    if files is not None:
        known = not files.problem
        if not r5:
            body += rows(width, "Files: %s" % (len(files.names) if known else "not readable"))
        for link in r5:
            plan = link.plan
            carries = "yes" if plan.ref.path in files.names else "no" if known else "unknown"
            body += rows(width, "Carries %s: %s" % (plan.ref.path.rsplit("/", 1)[-1], carries), None)
            body += rows(width, "Plan Status at head: " + link.head_status)
            changed, outside = outside_scope(plan, files.entries) if plan.scope and known else (0, [])
            count = "not readable" if not known else str(len(files.entries))
            if not plan.scope:
                body += rows(width, "Files: %s; the plan names no scope path" % count, 2)
            elif not outside:
                body += rows(width, "Files: %s%s" % (count, ", all inside the plan" if known else ""))
            else:
                body += rows(width, "Files: %s, %d outside the plan:" % (count, changed))
                for name in outside:
                    body += rows(width, name, None, indent=10)
    for link in r5:
        body += rows(width, "Link plan\u2192PR: %s" % link.result)
    if not r5:
        body += rows(width, "Link problem\u2192PR: %s" % worst(related))
    return link_box(width, [], body, result)


def absent_box(width, ref, mark, link):
    """A PR named in `PRs:` that does not exist or could not be read."""
    head = heading(width, "PR %s not found or not readable" % ref, ref.url, mark=mark)
    body = rows(width, "Link %s\u2192PR: %s" % ("plan" if link.plan is not None else "problem", link.result))
    return link_box(width, head, body, mark)


def no_pull_box(width, link):
    """A plan for which no PR was found."""
    head = heading(width, "Not expected yet" if link.result == NA else "No PR found", mark=link.result)
    if link.plan.branch:
        body = rows(width, "Searched head branch: " + link.plan.branch, 3)
    else:
        body = rows(width, "%s: no branch to search" % link.plan.ref.path, 2)
    return link_box(width, head, body + rows(width, "Link plan\u2192PR: " + link.result), link.result)


def pull_boxes(report):
    width, links = COLUMNS[2][1], report.of("R4")
    boxes = [pull_box(report, pull) for pull in report.pulls]
    drawn, absent = {pull.ref for pull in report.pulls}, {}
    for link in links:
        for ref, mark in link.absent:
            if ref not in drawn:
                absent.setdefault(ref, (mark, link))
    boxes += [absent_box(width, ref, mark, link) for ref, (mark, link) in absent.items()]
    boxes += [no_pull_box(width, link) for link in links if link.plan is not None and not link.taken]
    if not boxes:
        body = rows(width, "Nothing to follow")
        boxes.append(link_box(width, heading(width, "No PR", mark=NA), body, NA))
    return boxes


def evidence_box(report):
    width, out = COLUMNS[3][1], []
    out += heading(width, "Evidence")
    for pull in report.pulls:
        number = pull.ref.number
        if pull.ref not in report.sources:
            out += rows(width, "PR #%d closed: no evidence needed" % number, 2, mark=NA)
            continue
        for name, found in report.sources[pull.ref].items():
            mark = {"passed": PASSED, "failed": FAILED, "running": WAITING}.get(found.state, NOT_RUN)
            note = found.note
            if (found.unread or found.repair) and found.state != "failed":
                mark, note = NOT_RUN, "not readable" if found.unread else "needs repair"
            if name == "verify" and found.state == "missing" and note != "not run":
                note += " (PR body)"
            out += rows(width, "%s #%d: %s" % (name, number, note), 3, mark=mark,
                        url=pull.ref.url + "/checks" if name == "CI" else "")
    if not report.pulls:
        out += rows(width, "No evidence yet (no PR)", mark=NOT_RUN)
    return Box(out)


def gaps_box(report):
    width, out, items = COLUMNS[4][1], [], []
    for link in report.links:
        for part in link.gaps:
            note = part.startswith("warning: ") or link.result in (PASSED, NA)
            items.append((note, NOT_RUN if note else link.result, part))
    # Real gaps first, then the warnings and the notes on links that hold.
    items = sorted(dict.fromkeys(items), key=lambda x: (x[0], (FAILED, WAITING, NOT_RUN).index(x[1])))
    out += heading(width, "Gaps and next step")
    for _, mark, text in items:
        out += rows(width, text, None, mark=mark)     # every gap, in full
    if not items:
        out += rows(width, "No gap", mark=PASSED)
    out += rows(width, "Next: " + report.next_step, 4, italic=True, colour="#202124")
    return Box(out)


def svg_text(x, y, text, size=12.5, colour="#3c4043", weight="", italic=False, url=""):
    extra = (' font-weight="%s"' % weight if weight else "") + (' font-style="italic"' if italic else "")
    element = '<text x="%g" y="%g" font-size="%g" fill="%s"%s>%s</text>' % (x, y, size, colour, extra, esc(text))
    return '<a href="%s">%s</a>' % (esc(url), element) if url else element


def svg_rect(x, y, w, h, fill, stroke="none", rx=8, extra=""):
    return '<rect x="%g" y="%g" width="%g" height="%g" rx="%g" fill="%s" stroke="%s"%s/>' % (
        x, y, w, h, rx, fill, stroke, extra)


def draw_box(x, y, width, box):
    parts = ['<g class="card">', svg_rect(x, y, width, box.height, box.fill, box.stroke, extra=' stroke-width="1.5"')]
    for number, row in enumerate(box.rows):
        base = y + 24 + LINE * number
        left = x + 12 + row.indent
        if row.mark:
            colour, _, sign = COLOURS[row.mark]
            parts.append(svg_text(left, base, sign, 13, colour, "700"))
            left += 20
        parts.append(svg_text(left, base, row.text, row.size, row.colour, row.weight, row.italic, row.url))
    parts.append("</g>")
    return "".join(parts)


def draw_lane(report, top):
    """(SVG of one problem's lane, its height)."""
    columns = [[problem_box(report)], plan_boxes(report), pull_boxes(report), [evidence_box(report)],
               [gaps_box(report)]]
    heights = [sum(b.height for b in boxes) + 10 * (len(boxes) - 1) for boxes in columns]
    heights[0] += 30          # the status badge under the problem
    height = max(heights) + 20
    colour, fill, _ = COLOURS[STATUS_COLOURS[report.status]]
    parts = ['<g class="lane" data-problem="%s">' % esc(report.problem.id),
             svg_rect(10, top, WIDTH - 20, height, "#fafafa", "#dadce0", 10),
             svg_rect(10, top, 8, height, colour, rx=3, extra=' class="bar"')]
    for (x, width, _), boxes in zip(COLUMNS, columns):
        y = top + 10
        for box in boxes:
            parts.append(draw_box(x, y, width, box))
            y += box.height + 10
    x, width = COLUMNS[0][0], COLUMNS[0][1]
    badge_top = top + 16 + columns[0][0].height
    parts.append('<g class="card badge">%s%s</g>' % (
        svg_rect(x, badge_top, width, 22, fill, colour, 11),
        svg_text(x + 12, badge_top + 15, shorten(badge_text(report), 38), 12, colour, "700")))
    for x, width, _ in COLUMNS[:-1]:
        parts.append('<path d="M%d %g L%d %g" stroke="#80868b" stroke-width="2" marker-end="url(#arrow)"/>'
                     % (x + width + 3, top + 40, x + width + 17, top + 40))
    parts.append("</g>")
    return "".join(parts), height


def picture(document, reports):
    statuses = [r.status for r in reports]
    counts = ", ".join("%d %s" % (statuses.count(s), s)
                       for s in (BROKEN, NOT_PROVEN, IN_PROGRESS, WAITING, SOLVED))
    plans = len({p.ref for r in reports for p in r.plans})
    pulls = len({p.ref for r in reports for p in r.pulls})
    verdict = document["verdict"]
    tone = {"failed": FAILED, "validated": PASSED}.get(verdict, NOT_RUN)
    parts = [svg_text(20, 36, "Work map", 24, "#202124", "700"),
             svg_text(20, 60, shorten("%s \u00b7 source: %s \u00b7 %d problems, %d plans, %d PRs" % (
                 document["generated_at"], document["source"], len(reports), plans, pulls), 250),
                      13, "#5f6368"),
             svg_rect(20, 74, 1060, 30, COLOURS[tone][1], COLOURS[tone][0], 6),
             # Never shortened: the box holds the longest verdict with three-digit counts.
             svg_text(32, 94, "Verdict: %s \u2014 %s" % (verdict, counts), 14,
                      COLOURS[tone][0], "700")]
    for number, result in enumerate((PASSED, FAILED, NOT_RUN, WAITING)):
        colour, fill, sign = COLOURS[result]
        x = 1100 + 165 * number
        parts.append(svg_rect(x, 76, 150, 26, fill, colour, 6))
        parts.append(svg_text(x + 10, 94, "%s %s" % (sign, result), 13, colour, "700"))
    for x, _, title in COLUMNS:
        parts.append(svg_text(x, 136, title, 14, "#1a73e8", "700"))
    top = 150
    for report in reports:
        lane, height = draw_lane(report, top)
        parts.append(lane)
        top += height + 16
    head = ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
            'font-family="Segoe UI, Helvetica, Arial, sans-serif">' % (WIDTH, top, WIDTH, top))
    defs = ('<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            'orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="#80868b"/></marker></defs>')
    return head + defs + svg_rect(0, 0, WIDTH, top, "#ffffff", rx=0) + "".join(parts) + "</svg>"


# ---------------------------------------------------------------------------------------------------------
# The page


STYLE = """
body{margin:0;font-family:"Segoe UI",Helvetica,Arial,sans-serif;color:#202124;background:#fff}
main{padding:0 20px 40px;width:1760px}
svg{display:block}
h2{font-size:18px;margin:28px 0 8px}
table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:13px}
th,td{border:1px solid #dadce0;padding:5px 8px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
th{background:#f1f3f4}
.next{margin-top:-1px}
.next th{height:0;padding-top:0;padding-bottom:0;border-top:0;border-bottom:0;font-size:0;line-height:0}
pre{background:#f8f9fa;border:1px solid #dadce0;padding:10px;font-size:12px;white-space:pre-wrap;
overflow-wrap:anywhere}
.passed{color:#1e8e3e}.failed{color:#d93025}.not-run{color:#5f6368}.waiting{color:#e37400}
.not-applicable{color:#80868b}
"""


def css_class(value):
    return {SOLVED: "passed", BROKEN: "failed", NOT_PROVEN: "not-run", IN_PROGRESS: "not-run",
            WAITING: "waiting", NOT_RUN: "not-run", NA: "not-applicable"}.get(value, value)


def anchor(parts):
    return ", ".join('<a href="%s">%s</a>' % (esc(url), esc(text)) if url else esc(text) for text, url in parts)


def table(head, widths, body, follows=False):
    """A table; one that `follows` another sits under it, its header cells there for screen readers only."""
    cols = "".join('<col style="width:%s">' % w for w in widths)
    titles = "".join("<th>%s</th>" % esc(h) for h in head)
    lines = "".join("<tr>%s</tr>" % "".join(cells) for cells in body)
    return '<table%s><colgroup>%s</colgroup><thead><tr>%s</tr></thead>%s</table>' % (
        ' class="next"' if follows else "", cols, titles, lines)


def link_tables(links):
    """One table for each link, with the same widths, so that a problem's tables read as one grid."""
    out = []
    for number, x in enumerate(links):
        cells = [cell(esc(x.rule)), cell(anchor(x.source)), cell(anchor(x.target)), cell(esc(x.result), x.result),
                 cell(esc(x.evidence)), cell(esc(x.gap))]
        out.append(table(("Rule", "From", "To", "Result", "Evidence", "Gap"),
                         ("4%", "17%", "17%", "9%", "23%", "30%"), [cells], number > 0))
    return "".join(out)


def cell(content, value=""):
    return '<td class="%s">%s</td>' % (css_class(value), content) if value else "<td>%s</td>" % content


def page(document, reports):
    summary = [[cell(esc(r.problem.id)), cell(esc(r.problem.title)), cell(esc(r.status), r.status),
                cell(esc(r.next_step))] for r in reports]
    sections = []
    for report in reports:
        sections.append('<section id="problem-%s"><h2>%s %s</h2>%s</section>' % (
            esc(report.problem.id), esc(report.problem.id), esc(report.problem.title), link_tables(report.links)))
    text = json.dumps(document, indent=1, ensure_ascii=False)
    return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
            '<title>Work map</title><style>%s</style></head><body>\n%s\n<main>\n'
            '<h2>Summary</h2>\n%s\n%s\n<h2>Result as JSON</h2>\n<pre id="verdict-json">%s</pre>\n'
            '</main></body></html>\n') % (
        STYLE, picture(document, reports),
        table(("Id", "Title", "Status", "Next step"), ("6%", "34%", "10%", "50%"), summary),
        "\n".join(sections), html.escape(text, quote=False))


# ---------------------------------------------------------------------------------------------------------
# Files and the command line


def is_link(path):
    return os.path.islink(path) or os.path.isjunction(path)


def refuse_symlink(*paths):
    for path in paths:
        if is_link(path):
            raise UsageError("%s is a symlink; not writing through it" % path)


def is_within(folder, root):
    """`folder` is `root` or lies under it, wherever links lead."""
    folder = os.path.realpath(folder)
    while not (os.path.exists(folder) and os.path.samefile(folder, root)):
        parent = os.path.dirname(folder)
        if parent == folder:
            return False
        folder = parent
    return True


def refuse_linked_way(path):
    """No folder on the way to `path` may be a link inside the repository, or the current folder without one.

    Links further up, such as `/tmp` or `/var` on macOS, are the system's own and stay allowed.
    """
    root = git_root(os.getcwd()) or os.getcwd()
    at = os.path.abspath(path)
    while os.path.dirname(at) != at:
        if is_link(at) and is_within(os.path.dirname(at), root):
            raise UsageError("%s is a symlink; not writing through it" % at)
        at = os.path.dirname(at)


def refuse_unsafe_file(path):
    """The file, its folder, and every folder on the way: none of them a link to write through."""
    refuse_symlink(path, os.path.dirname(os.path.abspath(path)))
    refuse_linked_way(path)


def is_same_file(first, second):
    """Also two names that differ only in letter case, which some file systems hold as one file."""
    if os.path.exists(first) and os.path.exists(second) and os.path.samefile(first, second):
        return True
    folders = [os.path.dirname(os.path.abspath(p)) for p in (first, second)]
    names = [unicodedata.normalize("NFC", os.path.basename(p)).casefold() for p in (first, second)]
    return names[0] == names[1] and all(map(os.path.isdir, folders)) and os.path.samefile(*folders)


def check_target(path, forbidden):
    """Refuse a place that cannot be written safely, before any GitHub call is made."""
    folder = os.path.dirname(os.path.abspath(path))
    refuse_unsafe_file(path)
    if not os.path.isdir(folder) or os.path.isdir(path):
        raise UsageError("cannot write %s" % path)
    for other in forbidden:
        if os.path.exists(path) and os.path.exists(other) and os.path.samefile(path, other):
            raise UsageError("%s is an input file; not overwriting it" % path)


def write_file(path, text):
    """Write beside the target and rename, so an interrupted run leaves no half file."""
    refuse_unsafe_file(path)
    temporary = "%s.%s.tmp" % (path, secrets.token_hex(4))
    try:
        with open(temporary, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except OSError as exc:
        raise UsageError("cannot write %s: %s" % (path, exc.strerror or exc))
    finally:
        if os.path.lexists(temporary):
            os.remove(temporary)


def git_root(folder):
    folder = os.path.abspath(folder)
    while not os.path.exists(os.path.join(folder, ".git")):
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent
    return folder


def output_folder(out):
    """Where `work-map.html` goes (decision 9)."""
    try:
        if out:
            out = os.path.abspath(out)        # `..` is taken away here, not through a link later
            refuse_symlink(out)
            refuse_linked_way(out)
            os.makedirs(out, exist_ok=True)
            return out
        root = git_root(os.getcwd())
        if root and os.path.isfile(os.path.join(root, ".github", "verification", "manifest.json")):
            run = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(3)
            verify = os.path.join(root, ".verify")
            folder = os.path.join(verify, "validate-" + run)
            refuse_symlink(verify, folder)
            refuse_linked_way(folder)
            os.makedirs(folder)
            return folder
        return tempfile.mkdtemp(prefix="work-map-")
    except OSError as exc:
        raise UsageError("cannot make the output folder: %s" % (exc.strerror or exc))


def load_saved(path):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = strict_json(handle.read())
    except (OSError, ValueError) as exc:
        raise UsageError("cannot read the --offline file %s: %s" % (path, exc))
    if not (isinstance(data, dict) and data.get("format") == SAVE_FORMAT
            and isinstance(data.get("generated_at"), str) and isinstance(data.get("responses"), dict)):
        raise UsageError("the --offline file %s is not a %s file" % (path, SAVE_FORMAT))
    return data


def read_map(path):
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        raise UsageError("cannot read the work map %s: %s" % (path, exc.strerror or exc))
    data = raw[len(codecs.BOM_UTF8):] if raw.startswith(codecs.BOM_UTF8) else raw
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        before = data[:exc.start].decode("utf-8")          # its lines are counted as the parser counts them
        raise UsageError("work map line %d: not UTF-8 text" % len(split_lines(before)))


def refuse_page_as_save(save, target):
    if save and is_same_file(save, target):
        raise UsageError("--save cannot be the page itself")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def run(argv):
    parser = Parser(prog="work_map.py", description="Check that every problem of a work map is linked and proven.")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    command = commands.add_parser("check", help="follow every link and write work-map.html")
    command.add_argument("work_map")
    command.add_argument("--offline", help="replay a --save file instead of calling gh")
    command.add_argument("--save", help="record every GitHub answer in this file")
    command.add_argument("--out", help="folder for work-map.html")
    args = parser.parse_args(argv)
    for name in ("offline", "save", "out"):
        if getattr(args, name) == "":        # given, but naming nothing: not the same as not given
            raise UsageError("--%s is empty: name a %s" % (name, "folder" if name == "out" else "file"))

    problems = parse_map(read_map(args.work_map))
    saved = load_saved(args.offline) if args.offline else None
    inputs = [p for p in (args.work_map, args.offline) if p]
    if args.save:
        args.save = os.path.abspath(args.save)
        check_target(args.save, inputs[:1])
    folder = output_folder(args.out)
    target = os.path.join(folder, "work-map.html")
    check_target(target, inputs)
    refuse_page_as_save(args.save, target)

    github = GitHub(saved["responses"] if saved else None)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    generated_at = saved["generated_at"] if saved else now
    document, reports = check(github, problems, generated_at, args.work_map)
    if args.save:
        record = {"format": SAVE_FORMAT, "generated_at": generated_at, "responses": github.responses}
        write_file(args.save, json.dumps(record, indent=1, sort_keys=True) + "\n")
        refuse_page_as_save(args.save, target)       # now that both names can be compared as files
    write_file(target, page(document, reports))
    print(json.dumps(document, separators=(",", ":")))
    print(target)
    return EXIT_CODES[document["verdict"]]


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except UsageError as exc:
        print("work_map: %s" % clean(exc), file=sys.stderr)
    except KeyboardInterrupt:
        print("work_map: interrupted", file=sys.stderr)
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
