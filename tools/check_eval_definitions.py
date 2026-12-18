#!/usr/bin/env python3
"""Check the JSON eval definitions of every migrated plugin.

A migrated plugin has, for each skill, `plugins/<plugin>/evals/<skill>/{cases,graders,expected}.json`, and
`evals/_plugin/` for cases no single skill owns (plan 32). This tool checks them, offline and with the standard
library only:

- each file against its schema in tools/eval_schemas/ (a JSON Schema subset, see SUPPORTED below);
- the places the schemas cannot reach: `skill_id` against the file's place, every case owned exactly once, the
  three files listing the same cases, `related_skill_ids`, situation paths, and regexes that compile;
- that no plugin keeps a native case folder (`evals/trigger/*/`, `evals/behavior/*/`): no tool reads that format any
  more, so a case's JSON is its only source.

    python3 tools/check_eval_definitions.py          # exit 1 on the first problem found, naming file, case, field

It also holds `load_plugin_evals`, which reads a migrated plugin's cases for the runner and the eval board,
`needs_human`, the rule for which graders a person must judge, and `check_verdict`, which checks a grader verdict
against its schema. Nothing here runs a case, calls a model or touches the network.
"""

import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_DIR = os.path.join(REPO, "tools", "eval_schemas")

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
             "pattern", "oneOf", "$ref", "minItems")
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
    if isinstance(value, list) and "minItems" in schema and len(value) < schema["minItems"]:
        errors.append((path, "must not be empty" if schema["minItems"] == 1 else
                       "must have at least %d items" % schema["minItems"]))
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
# The repository


def is_migrated(plugin_dir):
    """True when some folder under the plugin's evals/ holds a cases.json."""
    evals_dir = os.path.join(plugin_dir, "evals")
    return os.path.isdir(evals_dir) and any(
        os.path.isfile(os.path.join(evals_dir, n, "cases.json")) for n in sorted(os.listdir(evals_dir))
        if os.path.isdir(os.path.join(evals_dir, n)))


def _no_repeated_keys(pairs):
    """json `object_pairs_hook`: a JSON object that repeats a key is refused, because `json.load` would
    silently keep only the last value and drop a case or a grader."""
    seen = set()
    for key, _ in pairs:
        if key in seen:
            raise ValueError("repeated key %r" % key)
        seen.add(key)
    return dict(pairs)


def load_plugin_evals(plugin_dir):
    """Every case of a migrated plugin, sorted by name.

    Each entry holds `name`, `owner` (the skill id, `testing/write-tests`), `folder`, the case's `cases`, `graders`
    and `expected` entries as written in the JSON, and `grader_list`: every grader of the case, code then llm then
    human, each a copy with its `kind` added. Raises ValueError when a file cannot be read, is not JSON, or does
    not list the same case as its two siblings; it does not check the files (`run` does)."""
    evals_dir = os.path.join(plugin_dir, "evals")
    found = []
    for folder in sorted(os.listdir(evals_dir)):
        folder_dir = os.path.join(evals_dir, folder)
        if folder in RESERVED[:-1] or not os.path.isfile(os.path.join(folder_dir, "cases.json")):
            continue
        docs = {}
        for f in FILES:
            path = os.path.join(folder_dir, f + ".json")
            try:
                with open(path, encoding="utf-8") as fh:
                    docs[f] = json.load(fh, object_pairs_hook=_no_repeated_keys)
            except (OSError, ValueError) as exc:
                raise ValueError("%s cannot be read (%s)" % (path, exc))
        for name, case in docs["cases"].get("cases", {}).items():
            graders = docs["graders"].get("cases", {}).get(name)
            expected = docs["expected"].get("cases", {}).get(name)
            if graders is None or expected is None:
                raise ValueError("%s: case %r is missing from graders.json or expected.json" % (folder_dir, name))
            found.append({
                "name": name, "owner": docs["cases"].get("skill_id"), "folder": folder,
                "cases": case, "graders": graders, "expected": expected,
                "grader_list": [dict(g, kind=kind) for kind in ("code", "llm", "human") for g in graders.get(kind, ())]})
    return sorted(found, key=lambda e: e["name"])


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
            return json.load(fh, object_pairs_hook=_no_repeated_keys)
    except OSError as exc:
        report.error(rel, None, None, "cannot be read (%s)" % exc)
    except ValueError as exc:
        report.error(rel, None, None, "is not valid JSON (%s)" % exc)
    return None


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


def _all_skill_ids(repo):
    ids = set()
    root = os.path.join(repo, "plugins")
    if os.path.isdir(root):
        for plugin in sorted(os.listdir(root)):
            if plugin.startswith(("_", ".")):
                continue
            ids.update("%s/%s" % (plugin, s) for s in _skills(os.path.join(root, plugin)))
    return ids


def resolve_in_repo(repo, rel):
    """The real path of the folder `rel` names under `repo`, or None when it is not a folder, or when it resolves
    outside the repository (a `..`, an absolute path or a link): a situation must never copy host files into an
    agent's workspace."""
    root = os.path.realpath(repo)
    path = os.path.realpath(os.path.join(root, rel))
    if path != root and not path.startswith(root + os.sep):
        return None
    return path if os.path.isdir(path) else None


def _situation_path(repo, rel, cases_rel, name, field, report):
    path = os.path.join(repo, rel)
    if not os.path.isdir(path):
        report.error(cases_rel, name, field, "%r is not a folder in the repository" % rel)
    elif resolve_in_repo(repo, rel) is None:
        report.error(cases_rel, name, field, "%r resolves outside the repository" % rel)


def _check_numbers(case, rel, name, report):
    for key in ("max_turns", "timeout_seconds", "runs"):
        if isinstance(case.get(key), int) and not isinstance(case.get(key), bool) and case[key] < 1:
            report.error(rel, name, key, "must be at least 1")


def _check_requires(case, rel, name, report):
    """`requires` is only read for a case that allows Bash, and a name listed twice is a slip."""
    requires = case.get("requires")
    if not isinstance(requires, dict):
        return
    if requires and "Bash" not in case.get("allowed_tools", ()):
        report.error(rel, name, "requires", "is only checked for a case that allows Bash")
    for key, values in requires.items():
        if isinstance(values, list) and len(set(map(str, values))) != len(values):
            report.error(rel, name, "requires.%s" % key, "lists a name twice")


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


def _check_native(plugin, evals_dir, report):
    """Reject a native case folder (`evals/trigger/<case>/`, `evals/behavior/<case>/`) in any plugin."""
    for kind in KINDS:
        root = os.path.join(evals_dir, kind)
        if os.path.isdir(root):
            for name in sorted(os.listdir(root)):
                if os.path.isdir(os.path.join(root, name)):
                    report.error("plugins/%s/evals/%s/%s" % (plugin, kind, name), None, None,
                                 "is a native case folder; no tool reads that format any more, so convert it to "
                                 "evals/<skill>/ JSON and delete it")


def _check_plugin(plugin, repo, schemas, skill_ids, report):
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
            _check_case(plugin, folder, name, data, skill_ids, repo, report)
            counted["graders"] += sum(len(data["graders"]["cases"].get(name, {}).get(k, ())) for k in ("code", "llm"))
    for name, kinds in sorted(owners.items()):
        if len(kinds) > 1:
            report.error("plugins/%s/evals" % plugin, name, None, "is owned by more than one folder (%s)" % ", ".join(kinds))
    return counted["cases"], counted["files"], counted["graders"]


def _check_case(plugin, folder, name, data, skill_ids, repo, report):
    cases_rel = "plugins/%s/evals/%s/cases.json" % (plugin, folder)
    graders_rel = "plugins/%s/evals/%s/graders.json" % (plugin, folder)
    expected_rel = "plugins/%s/evals/%s/expected.json" % (plugin, folder)
    case = data["cases"]["cases"][name]
    graders = data["graders"]["cases"].get(name)
    expected = data["expected"]["cases"].get(name)
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        report.error(cases_rel, name, None, "the case name must be kebab-case")
    _check_numbers(case, cases_rel, name, report)
    _check_requires(case, cases_rel, name, report)
    situation = case["situation"]
    if situation["type"] == "fixture":
        _situation_path(repo, situation["path"], cases_rel, name, "situation.path", report)
    elif situation["type"] == "git":
        for key in ("base", "change"):
            _situation_path(repo, situation[key], cases_rel, name, "situation.%s" % key, report)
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


def run(repo=REPO, schema_dir=SCHEMA_DIR, only=None):
    """Check every plugin under `repo`, or only the plugin named `only`. Returns a Report with `errors` and
    summary `lines`."""
    report = Report()
    report.repo = repo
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
        if only is not None and plugin != only:
            continue
        _check_native(plugin, os.path.join(plugins_dir, plugin, "evals"), report)
        if not is_migrated(os.path.join(plugins_dir, plugin)):
            report.lines.append("%s: not migrated" % plugin)
            continue
        try:
            cases, files, graders = _check_plugin(plugin, repo, schemas, skill_ids, report)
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
