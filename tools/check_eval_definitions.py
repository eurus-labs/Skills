#!/usr/bin/env python3
"""Check the JSON eval definitions of every migrated plugin.

A migrated plugin has, for each skill, `plugins/<plugin>/evals/<skill>/{cases,graders,expected}.json`, and
`evals/_plugin/` for cases no single skill owns (plan 32). This tool checks them, offline and with the standard
library only:

- each file against its schema in tools/eval_schemas/ (a JSON Schema subset, see SUPPORTED below);
- the places the schemas cannot reach: `skill_id` against the file's place, every case owned exactly once, the
  three files listing the same cases, `related_skill_ids`, situation paths, and regexes that compile;
- while the native files stay (until plan 33), that the JSON and the native `prompt.md`, the scaffold maps in
  tools/build_eval_scaffolds.py and `graders/*.md` say the same thing.

    python3 tools/check_eval_definitions.py          # exit 1 on the first problem found, naming file, case, field

It also holds `needs_human`, the rule for which graders a person must judge, and `check_verdict`, which checks
a grader verdict against its schema. Nothing here runs a case, calls a model or touches the network.
"""

import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_DIR = os.path.join(REPO, "tools", "eval_schemas")

sys.path.insert(0, os.path.join(REPO, "tools"))
import build_eval_scaffolds  # noqa: E402

# Folders under evals/ that tools already use. A skill with one of these names is rejected, and `_plugin` is the
# folder for cases no single skill owns.
RESERVED = ("trigger", "behavior", "results", "archive", "_plugin")
PLUGIN_FOLDER = "_plugin"
FILES = ("cases", "graders", "expected")
KINDS = ("trigger", "behavior")

# The JSON Schema keywords the schemas may use. Any other keyword is an error, so a schema never asks for a
# check this tool would silently skip. ANNOTATIONS are not checks. `additionalProperties` is `false`, or a
# schema the value of every key must meet (the `cases` maps are keyed by case name).
SUPPORTED = ("type", "required", "properties", "additionalProperties", "enum", "const", "items", "minLength",
             "pattern", "oneOf", "$ref")
ANNOTATIONS = ("$schema", "$id", "$comment", "$defs", "title", "description")


# ---------------------------------------------------------------------------------------------------------
# A JSON Schema subset


class SchemaError(Exception):
    """A schema uses a keyword outside the supported subset, or a $ref that does not resolve."""


def check_schema_keywords(schema, where="#"):
    """Every keyword of `schema` and of the schemas inside it, as error strings."""
    errors = []
    if not isinstance(schema, dict):
        return ["%s: a schema must be an object" % where]
    for key, value in schema.items():
        if key in ANNOTATIONS:
            if key == "$defs" and isinstance(value, dict):
                for name, sub in value.items():
                    errors += check_schema_keywords(sub, "%s/$defs/%s" % (where, name))
        elif key not in SUPPORTED:
            errors.append("%s: unsupported schema keyword %r (supported: %s)" % (where, key, ", ".join(SUPPORTED)))
        elif key == "properties" and isinstance(value, dict):
            for name, sub in value.items():
                errors += check_schema_keywords(sub, "%s/properties/%s" % (where, name))
        elif key == "items":
            errors += check_schema_keywords(value, where + "/items")
        elif key == "additionalProperties" and isinstance(value, dict):
            errors += check_schema_keywords(value, where + "/additionalProperties")
        elif key == "oneOf" and isinstance(value, list):
            for i, sub in enumerate(value):
                errors += check_schema_keywords(sub, "%s/oneOf/%d" % (where, i))
    return errors


def _json_type(value, name):
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "null":
        return value is None
    raise SchemaError("unknown type %r" % name)


def _resolve(ref, root):
    if not ref.startswith("#/"):
        raise SchemaError("only same-file references are supported: %r" % ref)
    node = root
    for part in ref[2:].split("/"):
        if not isinstance(node, dict) or part not in node:
            raise SchemaError("unresolved reference %r" % ref)
        node = node[part]
    return node


def _field(path, key):
    return "%s.%s" % (path, key) if path else key


def validate(value, schema, root, path=""):
    """Errors of `value` against `schema`, each as (field path, message). An empty list means valid."""
    errors = []
    if "$ref" in schema:
        errors += validate(value, _resolve(schema["$ref"], root), root, path)
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_json_type(value, n) for n in names):
            return errors + [(path, "must be of type %s" % " or ".join(names))]
    if "const" in schema and (value != schema["const"] or isinstance(value, bool) != isinstance(schema["const"], bool)):
        errors.append((path, "must be %s" % json.dumps(schema["const"])))
    if "enum" in schema and value not in schema["enum"]:
        errors.append((path, "must be one of %s" % ", ".join(json.dumps(v) for v in schema["enum"])))
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append((path, "must not be empty" if schema["minLength"] == 1 else
                           "must be at least %d characters" % schema["minLength"]))
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append((path, "%r does not match %s" % (value, schema["pattern"])))
    if isinstance(value, dict):
        for name in schema.get("required", ()):
            if name not in value:
                errors.append((_field(path, name), "is required but missing"))
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for name, sub in value.items():
            if name in props:
                errors += validate(sub, props[name], root, _field(path, name))
            elif extra is False:
                errors.append((_field(path, name), "is not a known field"))
            elif isinstance(extra, dict):
                errors += validate(sub, extra, root, _field(path, name))
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += validate(item, schema["items"], root, "%s[%d]" % (path, i))
    if "oneOf" in schema:
        errors += _one_of(value, schema["oneOf"], root, path)
    return errors


def _branch(sub, root):
    return _resolve(sub["$ref"], root) if "$ref" in sub else sub


def _one_of(value, branches, root, path):
    results = [(b, validate(value, b, root, path)) for b in branches]
    passing = [b for b, errs in results if not errs]
    if len(passing) == 1:
        return []
    if len(passing) > 1:
        return [(path, "matches more than one alternative")]
    if isinstance(value, dict):
        # Name the discriminator: the `type` of a code grader, of a situation.
        consts = {}
        for b in branches:
            for key, sub in _branch(b, root).get("properties", {}).items():
                if "const" in sub:
                    consts.setdefault(key, []).append(sub["const"])
        for key, allowed in consts.items():
            if key in value:
                chosen = [(b, errs) for b, errs in results
                          if _branch(b, root).get("properties", {}).get(key, {}).get("const") == value[key]]
                if chosen:
                    return chosen[0][1]
                return [(_field(path, key), "%s is not one of %s" % (json.dumps(value[key]),
                                                                      ", ".join(json.dumps(a) for a in allowed)))]
    return [(path, "matches none of the allowed shapes")]


# ---------------------------------------------------------------------------------------------------------
# Verdicts and the human rule


def load_schema(name, schema_dir=SCHEMA_DIR):
    with open(os.path.join(schema_dir, name + ".schema.json"), encoding="utf-8") as fh:
        return json.load(fh)


def check_verdict(kind, verdict, schema_dir=SCHEMA_DIR):
    """Errors of a grader verdict against the schema of its kind (`code`, `llm` or `human`); [] when valid."""
    if kind not in ("code", "llm", "human"):
        raise ValueError("unknown grader kind %r" % kind)
    schema = load_schema(kind + "-verdict", schema_dir)
    return ["%s: %s" % (path or "verdict", msg) for path, msg in validate(verdict, schema, schema)]


def needs_human(expected_case, graders_case, llm_verdicts):
    """The graders a person must judge for one case.

    - A `top` risk case: every `llm` and `human` grader.
    - Otherwise: each `llm` grader whose verdict is `unknown`, and every `human` grader when any LLM verdict is
      `unknown`.

    `llm_verdicts` maps an `llm` grader's id to its verdict, either the string or the verdict object. A grader
    with no entry did not return a verdict (it errored or was not run, which is recorded separately and is never
    `incorrect`), so this rule neither sends it to a person nor counts it as unknown.
    """
    llm = list(graders_case.get("llm", []))
    human = list(graders_case.get("human", []))
    if expected_case.get("risk") == "top":
        return llm + human
    unknown = []
    for grader in llm:
        verdict = llm_verdicts.get(grader["id"])
        if isinstance(verdict, dict):
            verdict = verdict.get("verdict")
        if verdict is not None and verdict not in ("correct", "incorrect", "unknown"):
            raise ValueError("%s: %r is not a verdict" % (grader["id"], verdict))
        if verdict == "unknown":
            unknown.append(grader)
    return unknown + human if unknown else []


# ---------------------------------------------------------------------------------------------------------
# The native files, read just far enough to compare


def _scalar(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return json.loads(text)
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if text in ("true", "false"):
        return text == "true"
    if text in ("null", "~"):
        return None
    if text and text[0] in "[{&*!|>%@`":
        raise ValueError("unsupported YAML value %r" % text)
    return text


def _split_flow(text):
    """Split a flow collection's body on top-level commas."""
    parts, depth, quote, current = [], 0, None, ""
    for ch in text:
        if quote:
            current += ch
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            current += ch
        elif ch in "[{":
            depth += 1
            current += ch
        elif ch in "]}":
            depth -= 1
            current += ch
        elif ch == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    if current.strip():
        parts.append(current)
    return parts


def _value(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        return [_value(p) for p in _split_flow(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        out = {}
        for part in _split_flow(text[1:-1]):
            key, sep, rest = part.partition(":")
            if not sep:
                raise ValueError("unsupported YAML mapping entry %r" % part)
            out[key.strip()] = _value(rest)
        return out
    return _scalar(text)


def parse_native(text):
    """A native prompt.md or grader file as (front matter dict, body text after the closing `---` line)."""
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not match:
        raise ValueError("has no front matter between two --- lines")
    fields = {}
    for line in match.group(1).splitlines():
        if not line.strip():
            continue
        m = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", line)
        if not m:
            raise ValueError("front matter line %r is not a `key: value` pair" % line)
        fields[m.group(1)] = _value(m.group(2))
    return fields, match.group(2)


def parse_rubric(body):
    """The PASS if and FAIL if lines of an llm grader's body, each whole, as (correct, incorrect)."""
    lines = [ln for ln in body.splitlines() if ln.strip()]
    passes = [ln for ln in lines if ln.startswith("PASS if")]
    fails = [ln for ln in lines if ln.startswith("FAIL if")]
    if len(passes) != 1 or len(fails) != 1 or len(lines) != 2:
        raise ValueError("an llm grader needs exactly one `PASS if` line and one `FAIL if` line and nothing else")
    return passes[0], fails[0]


# ---------------------------------------------------------------------------------------------------------
# The repository


class Report:
    def __init__(self):
        self.errors = []
        self.lines = []

    def error(self, file, case, field, message):
        where = file
        if case:
            where += ": case %r" % case
        if field:
            where += ": field %r" % field
        self.errors.append("%s: %s" % (where, message))


def _load_json(path, rel, report):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except OSError as exc:
        report.error(rel, None, None, "cannot be read (%s)" % exc)
    except ValueError as exc:
        report.error(rel, None, None, "is not valid JSON (%s)" % exc)
    return None


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _split_error(path):
    """('cases.<name>.rest' field path) as (case name or None, the field inside the case)."""
    m = re.match(r"^cases\.([^.\[]+)(?:\.(.*))?$", path)
    if m:
        return m.group(1), m.group(2) or ""
    return None, path


def _skills(plugin_dir):
    root = os.path.join(plugin_dir, "skills")
    if not os.path.isdir(root):
        return []
    return sorted(n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n, "SKILL.md")))


def _native_cases(plugin_dir):
    """{case name: (kind, case dir)} of the native cases, and the names found in more than one kind."""
    found, twice = {}, set()
    for kind in KINDS:
        root = os.path.join(plugin_dir, "evals", kind)
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            if os.path.isfile(os.path.join(root, name, "prompt.md")):
                if name in found:
                    twice.add(name)
                found[name] = (kind, os.path.join(root, name))
    return found, twice


def _all_skill_ids(repo):
    ids = set()
    root = os.path.join(repo, "plugins")
    if os.path.isdir(root):
        for plugin in sorted(os.listdir(root)):
            if plugin.startswith(("_", ".")):
                continue
            ids.update("%s/%s" % (plugin, s) for s in _skills(os.path.join(root, plugin)))
    return ids


def expected_situation(case_rel, scaffolds, git_scaffolds):
    """The situation a native case's scaffold map entry describes, in the cases file's shape."""
    if case_rel in scaffolds:
        path, exclude = scaffolds[case_rel]
        return {"type": "fixture", "path": path, "exclude": list(exclude)}
    if case_rel in git_scaffolds:
        spec = git_scaffolds[case_rel]
        return {"type": "git", "base": spec["base"], "change": spec["change"], "branch": spec["branch"],
                "messages": list(spec["messages"])}
    return {"type": "none"}


def _check_numbers(case, rel, name, report):
    for key in ("max_turns", "timeout_seconds", "runs"):
        if isinstance(case.get(key), int) and not isinstance(case.get(key), bool) and case[key] < 1:
            report.error(rel, name, key, "must be at least 1")


_INLINE_FLAGS = re.compile(r"\?(?:[aiLmsux]+(?:-[imsx]*)?|-[imsx]+)[:)]")
_ESCAPES = {"A": "\\A", "Z": "\\Z", "z": "\\z"}


def js_incompatible(pattern):
    """Constructs in a Python-valid `pattern` that JavaScript RegExp does not accept, in order of appearance.

    The pattern is scanned token by token, so an escaped backslash followed by Z (a literal backslash, then Z)
    is not taken for `\\Z`, and nothing inside a character class counts as syntax.
    """
    found, i, in_class = [], 0, False
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\":
            if not in_class and pattern[i + 1:i + 2] in _ESCAPES:
                found.append(_ESCAPES[pattern[i + 1]])
            i += 2
            continue
        if in_class:
            in_class = ch != "]"
        elif ch == "[":
            in_class = True
        elif ch == "(" and pattern[i + 1:i + 2] == "?":
            rest = pattern[i + 1:]
            if rest.startswith("?P<") or rest.startswith("?P="):
                found.append("a Python-form group (?P%s" % rest[2])
            elif rest.startswith("?#"):
                found.append("a comment (?#...)")
            elif rest.startswith("?>"):
                found.append("an atomic group (?>")
            elif _INLINE_FLAGS.match(rest):
                found.append("an inline flag group (%s)" % rest[:_INLINE_FLAGS.match(rest).end()])
        elif ch in "*+?}" and pattern[i + 1:i + 2] == "+":
            found.append("a possessive quantifier %s+" % ch)
        i += 1
    return found


def _check_grader_extras(grader, rel, name, where, report):
    weight = grader.get("weight")
    if isinstance(weight, (int, float)) and not isinstance(weight, bool) and weight <= 0:
        report.error(rel, name, "%s.weight" % where, "must be positive")
    for key in ("min", "max"):
        if isinstance(grader.get(key), int) and not isinstance(grader.get(key), bool) and grader[key] < 0:
            report.error(rel, name, "%s.%s" % (where, key), "must not be negative")
    if isinstance(grader.get("min"), int) and isinstance(grader.get("max"), int) and grader["min"] > grader["max"]:
        report.error(rel, name, "%s.max" % where, "is below min")
    for key in ("pattern", "input_match"):
        if isinstance(grader.get(key), str):
            try:
                re.compile(grader[key])
            except re.error as exc:
                report.error(rel, name, "%s.%s" % (where, key), "is not a valid regular expression (%s)" % exc)
                continue
            # `claude plugin eval` runs these as JavaScript RegExp, which Python accepts more than.
            for construct in js_incompatible(grader[key]):
                report.error(rel, name, "%s.%s" % (where, key),
                             "uses %s, which JavaScript RegExp does not accept" % construct)


def _check_unique_ids(case, rel, name, report):
    seen = set()
    for kind in ("code", "llm", "human"):
        for i, grader in enumerate(case.get(kind, ())):
            if not isinstance(grader, dict) or not isinstance(grader.get("id"), str):
                continue
            if grader["id"] in seen:
                report.error(rel, name, "%s[%d].id" % (kind, i), "duplicates the id %r in this case" % grader["id"])
            seen.add(grader["id"])


def _check_native_prompt(case, native_dir, rel, name, report):
    native_rel = os.path.relpath(os.path.join(native_dir, "prompt.md"), report.repo)
    try:
        fields, body = parse_native(_read(os.path.join(native_dir, "prompt.md")))
    except ValueError as exc:
        report.error(native_rel, name, None, str(exc))
        return
    json_fields = {k: v for k, v in case.items() if k not in ("kind", "prompt", "situation")}
    for key in sorted(set(fields) | set(json_fields)):
        if key not in json_fields:
            report.error(rel, name, key, "is missing; %s has it" % native_rel)
        elif key not in fields:
            report.error(rel, name, key, "is not in %s" % native_rel)
        elif fields[key] != json_fields[key]:
            report.error(rel, name, key, "differs from %s (%r there, %r here)" % (native_rel, fields[key], json_fields[key]))
    if body.startswith("\n"):
        body = body[1:]
    if body != case.get("prompt", "") + "\n":
        report.error(rel, name, "prompt", "differs from the body of %s" % native_rel)


def _check_native_graders(graders_case, native_dir, rel, name, report):
    native_root = os.path.join(native_dir, "graders")
    native_rel = os.path.relpath(native_root, report.repo)
    twins = {}
    if os.path.isdir(native_root):
        for fname in sorted(os.listdir(native_root)):
            if fname.endswith(".md"):
                twins[fname[:-3]] = os.path.join(native_root, fname)
    # human graders have no native twin: the native format has no human grader.
    json_graders = {}
    for kind in ("code", "llm"):
        for grader in graders_case.get(kind, ()):
            if isinstance(grader, dict) and isinstance(grader.get("id"), str):
                json_graders[grader["id"]] = (kind, grader)
    for gid in sorted(set(twins) | set(json_graders)):
        if gid not in json_graders:
            report.error(rel, name, None, "%s/%s.md has no grader with that id here" % (native_rel, gid))
            continue
        kind, grader = json_graders[gid]
        if gid not in twins:
            report.error(rel, name, "%s.%s" % (kind, gid), "has no %s/%s.md" % (native_rel, gid))
            continue
        twin_rel = os.path.relpath(twins[gid], report.repo)
        try:
            fields, body = parse_native(_read(twins[gid]))
        except ValueError as exc:
            report.error(twin_rel, name, None, str(exc))
            continue
        if kind == "code":
            mine = {k: v for k, v in grader.items() if k != "id"}
            for key in sorted(set(fields) | set(mine)):
                if key not in mine:
                    report.error(rel, name, "%s.%s.%s" % (kind, gid, key), "is missing; %s has it" % twin_rel)
                elif key not in fields:
                    report.error(rel, name, "%s.%s.%s" % (kind, gid, key), "is not in %s" % twin_rel)
                elif fields[key] != mine[key]:
                    report.error(rel, name, "%s.%s.%s" % (kind, gid, key),
                                 "differs from %s (%r there, %r here)" % (twin_rel, fields[key], mine[key]))
            if body.strip():
                report.error(twin_rel, name, None, "a code grader has text after its front matter")
            continue
        if fields.get("type") != "llm":
            report.error(rel, name, "llm.%s" % gid, "is an llm grader but %s has type %r" % (twin_rel, fields.get("type")))
            continue
        for key in sorted((set(fields) - {"type"}) | (set(grader) - {"id", "rubric"})):
            if key not in grader:
                report.error(rel, name, "llm.%s.%s" % (gid, key), "is missing; %s has it" % twin_rel)
            elif key not in fields:
                report.error(rel, name, "llm.%s.%s" % (gid, key), "is not in %s" % twin_rel)
            elif fields[key] != grader[key]:
                report.error(rel, name, "llm.%s.%s" % (gid, key), "differs from %s" % twin_rel)
        try:
            correct, incorrect = parse_rubric(body)
        except ValueError as exc:
            report.error(twin_rel, name, None, str(exc))
            continue
        rubric = grader.get("rubric", {})
        if rubric.get("correct") != correct:
            report.error(rel, name, "llm.%s.rubric.correct" % gid, "differs from the PASS if line of %s" % twin_rel)
        if rubric.get("incorrect") != incorrect:
            report.error(rel, name, "llm.%s.rubric.incorrect" % gid, "differs from the FAIL if line of %s" % twin_rel)


def _check_plugin(plugin, repo, schemas, skill_ids, scaffolds, git_scaffolds, report):
    """Check one migrated plugin; returns (cases, files, graders) counted."""
    plugin_dir = os.path.join(repo, "plugins", plugin)
    evals_dir = os.path.join(plugin_dir, "evals")
    skills = _skills(plugin_dir)
    for skill in skills:
        if skill in RESERVED:
            report.error("plugins/%s/skills/%s" % (plugin, skill), None, None,
                         "is a reserved folder name under evals/ (%s)" % ", ".join(RESERVED))
    for reserved in RESERVED[:-1]:
        if os.path.isfile(os.path.join(evals_dir, reserved, "cases.json")):
            report.error("plugins/%s/evals/%s/cases.json" % (plugin, reserved), None, None,
                         "%r is a reserved folder name under evals/, not a skill" % reserved)
    native, twice = _native_cases(plugin_dir)
    for name in sorted(twice):
        report.error("plugins/%s/evals" % plugin, name, None, "exists as both a trigger and a behavior case")

    folders = sorted(n for n in os.listdir(evals_dir)
                     if os.path.isdir(os.path.join(evals_dir, n)) and n not in KINDS + ("results", "archive"))
    owners = {}  # case name -> folders that list it
    counted = {"cases": 0, "files": 0, "graders": 0}
    for folder in folders:
        folder_dir = os.path.join(evals_dir, folder)
        present = [f for f in FILES if os.path.isfile(os.path.join(folder_dir, f + ".json"))]
        if not present:
            continue
        skill_id = "%s/%s" % (plugin, folder)
        if folder != PLUGIN_FOLDER and folder not in skills:
            report.error("plugins/%s/evals/%s" % (plugin, folder), None, None,
                         "is neither a skill of %s nor %s" % (plugin, PLUGIN_FOLDER))
        data = {}
        for f in FILES:
            rel = "plugins/%s/evals/%s/%s.json" % (plugin, folder, f)
            if f not in present:
                report.error(rel, None, None, "is missing; a skill's folder holds cases.json, graders.json and expected.json")
                continue
            doc = _load_json(os.path.join(folder_dir, f + ".json"), rel, report)
            if doc is None:
                continue
            counted["files"] += 1
            schema = schemas[f]
            before = len(report.errors)
            for path, message in validate(doc, schema, schema):
                case, field = _split_error(path)
                report.error(rel, case, field, message)
            if len(report.errors) > before:
                continue
            if doc["skill_id"] != skill_id:
                report.error(rel, None, "skill_id", "is %r but this file's place says %r" % (doc["skill_id"], skill_id))
            data[f] = doc
        if len(data) < 3:
            continue
        names = {f: set(data[f]["cases"]) for f in FILES}
        for f in ("graders", "expected"):
            rel = "plugins/%s/evals/%s/%s.json" % (plugin, folder, f)
            for name in sorted(names["cases"] - names[f]):
                report.error(rel, name, None, "is in cases.json but not here")
            for name in sorted(names[f] - names["cases"]):
                report.error(rel, name, None, "is not in cases.json")
        for name in sorted(names["cases"]):
            owners.setdefault(name, []).append(folder)
        for name in sorted(names["cases"]):
            counted["cases"] += 1
            _check_case(plugin, folder, name, data, native, skill_ids, scaffolds, git_scaffolds, repo, report)
            counted["graders"] += sum(len(data["graders"]["cases"].get(name, {}).get(k, ())) for k in ("code", "llm"))
    for name, kinds in sorted(owners.items()):
        if len(kinds) > 1:
            report.error("plugins/%s/evals" % plugin, name, None, "is owned by more than one folder (%s)" % ", ".join(kinds))
    for name in sorted(set(native) - set(owners)):
        report.error("plugins/%s/evals/%s/%s" % ((plugin,) + native[name][:1] + (name,)), name, None,
                     "is owned by no folder; list it in evals/<skill>/ or evals/%s/" % PLUGIN_FOLDER)
    return counted["cases"], counted["files"], counted["graders"]


def _check_case(plugin, folder, name, data, native, skill_ids, scaffolds, git_scaffolds, repo, report):
    cases_rel = "plugins/%s/evals/%s/cases.json" % (plugin, folder)
    graders_rel = "plugins/%s/evals/%s/graders.json" % (plugin, folder)
    expected_rel = "plugins/%s/evals/%s/expected.json" % (plugin, folder)
    case = data["cases"]["cases"][name]
    graders = data["graders"]["cases"].get(name)
    expected = data["expected"]["cases"].get(name)
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        report.error(cases_rel, name, None, "the case name must be kebab-case")
    _check_numbers(case, cases_rel, name, report)
    situation = case["situation"]
    if situation["type"] == "fixture":
        if not os.path.isdir(os.path.join(repo, situation["path"])):
            report.error(cases_rel, name, "situation.path", "%r is not a folder in the repository" % situation["path"])
    elif situation["type"] == "git":
        for key in ("base", "change"):
            if not os.path.isdir(os.path.join(repo, situation[key])):
                report.error(cases_rel, name, "situation.%s" % key, "%r is not a folder in the repository" % situation[key])
        if len(situation["messages"]) != 2:
            report.error(cases_rel, name, "situation.messages", "must hold exactly two commit messages")
    if graders is not None:
        _check_unique_ids(graders, graders_rel, name, report)
        for kind in ("code", "llm", "human"):
            for i, grader in enumerate(graders[kind]):
                _check_grader_extras(grader, graders_rel, name, "%s[%d]" % (kind, i), report)
    if expected is not None:
        for i, sid in enumerate(expected["related_skill_ids"]):
            if sid == "%s/%s" % (plugin, folder):
                report.error(expected_rel, name, "related_skill_ids[%d]" % i, "names the owner %r" % sid)
            elif sid not in skill_ids:
                report.error(expected_rel, name, "related_skill_ids[%d]" % i, "%r is not a skill in this repository" % sid)
    # The native files, until plan 33 replaces them.
    if name not in native:
        report.error(cases_rel, name, None, "has no native case folder under plugins/%s/evals/trigger or behavior" % plugin)
        return
    kind, native_dir = native[name]
    if case["kind"] != kind:
        report.error(cases_rel, name, "kind", "is %r but the native case is under evals/%s" % (case["kind"], kind))
    _check_native_prompt(case, native_dir, cases_rel, name, report)
    case_rel = os.path.relpath(native_dir, repo).replace(os.sep, "/")
    wanted = expected_situation(case_rel, scaffolds, git_scaffolds)
    if situation != wanted:
        report.error(cases_rel, name, "situation", "differs from the scaffold map entry for %s (%s there, %s here)"
                     % (case_rel, json.dumps(wanted), json.dumps(situation)))
    if graders is not None:
        _check_native_graders(graders, native_dir, graders_rel, name, report)


def run(repo=REPO, schema_dir=SCHEMA_DIR, scaffolds=None, git_scaffolds=None):
    """Check every plugin under `repo`. Returns a Report with `errors` and summary `lines`."""
    report = Report()
    report.repo = repo
    scaffolds = build_eval_scaffolds.SCAFFOLDS if scaffolds is None else scaffolds
    git_scaffolds = build_eval_scaffolds.GIT_SCAFFOLDS if git_scaffolds is None else git_scaffolds
    schemas = {}
    for f in FILES:
        rel = os.path.relpath(os.path.join(schema_dir, f + ".schema.json"), repo)
        try:
            schemas[f] = load_schema(f, schema_dir)
        except (OSError, ValueError) as exc:
            report.error(rel, None, None, "cannot be loaded (%s)" % exc)
    for f in FILES + ("code-verdict", "llm-verdict", "human-verdict"):
        try:
            schema = schemas.get(f) or load_schema(f, schema_dir)
        except (OSError, ValueError) as exc:
            report.error("tools/eval_schemas/%s.schema.json" % f, None, None, "cannot be loaded (%s)" % exc)
            continue
        for message in check_schema_keywords(schema):
            report.error("tools/eval_schemas/%s.schema.json" % f, None, None, message)
    if report.errors:
        return report

    skill_ids = _all_skill_ids(repo)
    plugins_dir = os.path.join(repo, "plugins")
    plugins = sorted(n for n in os.listdir(plugins_dir)
                     if os.path.isdir(os.path.join(plugins_dir, n)) and not n.startswith(("_", ".")))
    for plugin in plugins:
        evals_dir = os.path.join(plugins_dir, plugin, "evals")
        migrated = os.path.isdir(evals_dir) and any(
            os.path.isfile(os.path.join(evals_dir, n, "cases.json"))
            for n in sorted(os.listdir(evals_dir)) if os.path.isdir(os.path.join(evals_dir, n)))
        if not migrated:
            report.lines.append("%s: not migrated" % plugin)
            continue
        try:
            cases, files, graders = _check_plugin(plugin, repo, schemas, skill_ids, scaffolds, git_scaffolds, report)
        except SchemaError as exc:
            report.error("tools/eval_schemas", None, None, str(exc))
            continue
        report.lines.append("%s: migrated, %d cases each owned once across %d files, %d graders"
                            % (plugin, cases, files, graders))
    return report


def main(argv):
    repo, schema_dir = REPO, SCHEMA_DIR
    args = list(argv)
    while args:
        flag = args.pop(0)
        if flag in ("--repo", "--schemas") and args:
            value = os.path.abspath(args.pop(0))
            if flag == "--repo":
                repo = value
            else:
                schema_dir = value
        else:
            print("usage: check_eval_definitions.py [--repo DIR] [--schemas DIR]", file=sys.stderr)
            return 2
    report = run(repo, schema_dir)
    for line in report.lines:
        print(line)
    if report.errors:
        for message in report.errors:
            print("error: %s" % message, file=sys.stderr)
        print("%d problem(s) found" % len(report.errors), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
