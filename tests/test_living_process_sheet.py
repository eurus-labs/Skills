#!/usr/bin/env python3
"""The Clerk's grading sheet (shared/scripts/clerk.py): `sheet`, the seal of `card freeze`, `gate`, `packet` and the
`/1` verdicts graded by the sheet.

Each test builds a temporary git repository. The Clerk is loaded as a module and `main` is called in this process,
so exit codes and output are what a caller sees. No network and no model call; nothing writes to this checkout.

    python3 tests/test_living_process_sheet.py
"""

import ast
import contextlib
import glob
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))

import materialize  # noqa: E402
import run_eval  # noqa: E402
import test_living_process as lp  # noqa: E402  (the module, so that its tests are not collected twice)

SPEC = importlib.util.spec_from_file_location("clerk_of_the_sheet_tests", lp.CLERK)
clerk = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(clerk)

INDEX = os.path.join(lp.REPO, ".github", "verification", "features", "README.md")
CONFIGS = (os.path.join(lp.REPO, ".livingprocess", "config.json"),
           os.path.join(lp.PLUGIN, "skills", "run-living-process", "assets", "config.json"))

# No `plan:` header: a freeze then runs no lint, which keeps these tests fast.
CARD = lp.CARD.replace("status: waiting\n", "status: waiting\ndecisions: 3\nfiles: shop/cart.py, shop/coupon.py\n"
                       ).replace(
    "- AC1 expired coupon raises — check: `python3 -c pass` [confirmed: owner, 2026-12-18]\n",
    "- AC1 expired coupon raises - check: `python3 -c pass` [covers: 3] [observed]\n"
    "- AC2 old tests stay - check: `python3 -m unittest tests.test_a` [keeps] [observed]\n"
    "- AC3 a person looks at it [observed]\n")

PLAN_IDS = ["AC1", "AC2", "AC3", "D:3", "failure-case", "scope", "size", "one-run", "intent", "lock"]


def run(*args, root):
    """(exit code, standard output, standard error) of the Clerk."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = clerk.main(["--root", root] + list(args))
    return code, out.getvalue(), err.getvalue()


def run_json(*args, root):
    code, out, err = run(*args, root=root)
    try:
        return code, json.loads(out)
    except ValueError:
        raise AssertionError("not JSON (exit %d): %r %r" % (code, out, err))


class Case:
    """A repository with one card in its cards folder, not frozen."""

    def __init__(self, test, text=CARD, config=None):
        self.repo = lp.Repo(test, config)
        self.root = self.repo.root
        self.card = self.repo.path(".livingprocess", "cards", "T-1.md")
        self.sheet = self.card[:-3] + ".sheet.json"
        self.lock = self.card[:-3] + ".lock"
        lp.spit(self.card, text)

    def make(self):
        code, out = run_json("sheet", "--card", "T-1", root=self.root)
        assert code == 0, out
        return self.read()

    def read(self):
        return json.loads(lp.slurp(self.sheet))

    def write(self, sheet):
        lp.spit(self.sheet, sheet if isinstance(sheet, str) else json.dumps(sheet, indent=2) + "\n")

    def freeze(self):
        return run_json("card", "freeze", self.card, root=self.root)

    def frozen(self):
        code, out = self.freeze()
        assert code == 0, out

    def seal(self, sheet):
        """A lock over the card and this sheet, without any of the freeze's checks."""
        self.write(sheet)
        with open(self.sheet, "rb") as fh:
            data = fh.read()
        lp.spit(self.lock, clerk.sealed_fingerprint(lp.slurp(self.card), data) + "\n")

    def gate(self, *extra, config=None):
        options = ["--config", config] if config else []
        code, out = run_json(*options, "gate", "--card", "T-1", *extra, root=self.root)
        return out["records"][0]

    def packet(self, *extra, base=None, head=None):
        code, out, err = run("packet", "--card", "T-1", "--base", base or self.repo.base, "--head",
                             head or self.repo.base, *extra, root=self.root)
        assert code == 0, err
        return out


# The `fail_any` lists of a 0.5.0 sheet of `CARD` that hold a sentence which today's templates do not.
SHEET_0_5_0 = {
    ("plan", "D:3"): ["a sentence of the decision that asks for something is checked by no criterion"],
    ("plan", "intent"): ["a decision text or a file behavior the card owns has no criterion"],
    ("change", "scope"): ["the change touches a file named in `Must not change` or `Out of scope`"],
    ("change", "intent"): ["a decision text or a file behavior the card owns is missing from the change"],
}


# Cards whose sheet would hold one id twice: (the card, the ids that are doubled, per step).
DOUBLED = {
    "criterion label": (CARD.replace("- AC1 expired", "- AC2 expired").replace("- AC2 old tests", "- old tests"),
                        (("plan", "AC2"), ("change", "AC2"))),
    "file": (CARD.replace("shop/coupon.py", "shop/cart.py"), (("change", "F:shop/cart.py"),)),
    "decision": (CARD.replace("decisions: 3", "decisions: 3, 3"), (("plan", "D:3"), ("change", "D:3"))),
}


def add_sheet(case):
    """The sheet the Clerk would make, put beside a card without one."""
    case.write(clerk.sheet_bytes(clerk.build_sheet(CARD, clerk.load_config(case.root))).decode("ascii"))


def item(sheet, step, item_id):
    return next(i for i in sheet["items"] if i["step"] == step and i["id"] == item_id)


def ids(sheet, step):
    return [i["id"] for i in sheet["items"] if i["step"] == step]


# Decisions 22 to 24, typed from them: (step, id) -> what the sheet says.
CARD_GOAL_EVIDENCE = "for a failure, the words quoted from the card's goal"
DECIDED = {
    ("plan", "AC<n>"): {"fail_any": [
        "the check cannot run as written in this repository",
        "the check passes now although the work is not built yet and the criterion is not tagged [keeps]",
        "the check is already written, in the card or in the repository, and an honest build that leaves out part of "
        "the criterion's own text would still pass it",
        "the criterion cannot be seen true or false",
        "a complete and honest build would still fail the check",
        "two honest readings of the criterion want different results and nothing on the card says which"]},
    ("plan", "D:<id>"): {"fail_any": [
        "a sentence of the decision that asks for something is checked by no criterion, and the card does not name "
        "the other card that checks it"]},
    ("plan", "scope"): {"fail_any": [
        "`Must not change` or `Out of scope` is empty",
        "a file the card may change is also listed in `Must not change`",
        "a complete build must change a file that `Must not change` protects"]},
    ("plan", "intent"): {
        "question": "Does everything the card's goal asks for have a criterion?",
        "fail_any": ["something the card's goal asks for has no criterion"], "evidence": CARD_GOAL_EVIDENCE},
    ("change", "scope"): {
        "fail_any": [
            "the change made for this card touches a file named in `Must not change` or `Out of scope`",
            "a behavior or text that `Must not change` protects is different after the change, for an input, event "
            "or environment that the card, the plan or `normal_use` names",
            "the change made for this card does something that `Out of scope` leaves out"],
        "evidence": "for a failure, the file, or the protected behavior or text with the input that shows it"},
    ("change", "checks"): {
        "question": "Do the checks written or edited for this change really test their criteria?",
        "fail_any": [
            "such a check still passes when a part of its criterion, or an example of the card that belongs to it, is "
            "not met",
            "a check that existed before was removed or made weaker, and the card does not ask for it"],
        "evidence": "for each such check, what was broken in a copy and the check's exit code"},
    ("change", "intent"): {
        "question": "Is everything the card's goal asks for in the change?",
        "fail_any": ["something the card's goal asks for is missing from the change"],
        "evidence": CARD_GOAL_EVIDENCE},
}
LOCK_TEXTS = ("program", "Are the card and the sheet what was frozen?", [],
              ["the card or the sheet is not what was frozen"], "the fingerprint and the lock", True)
# What the decisions leave alone: (how, question, pass_all, fail_any, evidence, gate); None where they decide.
KEPT = {
    ("plan", "AC<n>"): ("ai", "Would the check of this criterion catch an honest build that misses part of it?", [],
                        None, "the check's result now, and for a failure the part of the criterion it misses", False),
    ("plan", "D:<id>"): ("ai", "Is every sentence of this decision that asks for something checked by a criterion?",
                         [], None, "for a failure, the sentence quoted from the plan", False),
    ("plan", "failure-case"): ("ai", "Does the card name what must not happen, and does a check fail when it happens?",
                               [], ["the card has no `Must not happen` example",
                                    "no criterion's check fails when that example happens"],
                               "the example and the criterion that covers it", False),
    ("plan", "scope"): ("ai", "Is it clear what the card may not touch?", [], None,
                        "for a failure, the empty section or the file", False),
    ("plan", "size"): ("program", "Is the card's size at least the size the Clerk works out?", [],
                       ["the card's size is below the size the Clerk works out"], "the Clerk's size word", True),
    ("plan", "one-run"): ("program", "Is the card small enough for one build run?", [],
                          ["the card is too big for one build run"], "the Clerk's file and criteria counts", True),
    ("plan", "intent"): ("ai", None, [], None, None, False),
    ("plan", "lock"): LOCK_TEXTS,
    ("change", "AC<n>"): ("program", "Does the check of this criterion pass on the change, and fail on the base?",
                          ["the command gives the expected exit code on the head",
                           "the command gives the expected exit code on the base"], [], "both exit codes", True),
    ("change", "D:<id>"): ("ai", "Is every sentence of this decision true in the change?", [],
                           ["a sentence of the decision is false for an input, event or environment that the card, "
                            "the plan or `normal_use` names"],
                           "for a failure, the sentence and the code line that contradicts it", False),
    ("change", "F:<path>"): ("ai", "Does the change of this file serve the card's goal and criteria?", [],
                             ["the file's change contradicts the card's goal or the text of a criterion, for an input, "
                              "event or environment that the card, the plan or `normal_use` names"],
                             "for a failure, the goal or criterion and the code line that contradicts it", False),
    ("change", "scope"): ("ai", "Does the change stay inside what the card may touch?", [], None, None, True),
    ("change", "security"): ("ai", "Is the change free of weaknesses and secrets?", [],
                             ["the change opens a weakness that a person other than the owner can reach, named by its "
                              "CWE id", "the change holds a secret"],
                             "for a failure, the code line and who can reach it", True),
    ("change", "N:<n>"): ("ai", "Is this gate of the repository's settings true for the change? No new dependency.",
                          [], ["the sentence of the gate is false for the change"],
                          "the code line or run that shows it", True),
    ("change", "intent"): ("ai", None, [], None, None, False),
    ("change", "checks"): ("ai", None, [], None, None, True),
    ("change", "lock"): LOCK_TEXTS,
}


def family(item_id):
    """The template's id of a sheet item of `CARD`."""
    for prefix, name in (("AC", "AC<n>"), ("D:", "D:<id>"), ("F:", "F:<path>"), ("N:", "N:<n>")):
        if item_id.startswith(prefix):
            return name
    return item_id


class SheetTests(unittest.TestCase):
    def test_templates_of_decisions_22_to_24(self):
        sheet = Case(self).make()
        seen = set()
        for got in sheet["items"]:
            key = (got["step"], family(got["id"]))
            for field, want in DECIDED.get(key, {}).items():
                seen.add(key)
                with self.subTest(step=got["step"], item=got["id"], field=field):
                    self.assertEqual(got[field], want)
        self.assertEqual(seen, set(DECIDED))

    def test_the_other_template_texts_are_as_before(self):
        sheet = Case(self, config={"gates": ["No new dependency."]}).make()
        self.assertEqual({(i["step"], family(i["id"])) for i in sheet["items"]}, set(KEPT))
        fields = ("how", "question", "pass_all", "fail_any", "evidence", "gate")
        for got in sheet["items"]:
            with self.subTest(step=got["step"], item=got["id"]):
                want = dict(zip(fields, KEPT[got["step"], family(got["id"])]))
                self.assertEqual({k: got[k] for k, v in want.items() if v is not None},
                                 {k: v for k, v in want.items() if v is not None})
                self.assertEqual(got["weight"], 1)

    def test_sheet_leaves_out_a_condition_on_a_program_item(self):
        case = Case(self)
        sheet = case.make()
        program = [(i["step"], i["id"]) for i in sheet["items"] if i["how"] == "program"]
        for step, item_id in program:
            item(sheet, step, item_id)["weight"] = 2
            for key in ("pass_all", "fail_any"):
                item(sheet, step, item_id)[key].append("an own " + key)
        item(sheet, "plan", "scope")["fail_any"].append("an own condition")
        case.write(sheet)
        code, out = run_json("sheet", "--card", "T-1", root=case.root)
        self.assertEqual(code, 0, out)
        again, fresh = case.read(), Case(self).make()
        for step, item_id in program:
            for key in ("pass_all", "fail_any"):
                with self.subTest(step=step, item=item_id, list=key):
                    self.assertEqual(item(again, step, item_id)[key], item(fresh, step, item_id)[key])
                    self.assertTrue([w for w in out["warnings"] if "item %s of the %s step" % (item_id, step) in w
                                     and "`%s`" % key in w], out["warnings"])
            with self.subTest(step=step, item=item_id, kept="weight"):
                self.assertEqual(item(again, step, item_id)["weight"], 2)
        with self.subTest("an ai item keeps its condition"):
            self.assertEqual(item(again, "plan", "scope")["fail_any"][-1], "an own condition")
        self.assertEqual(len(out["warnings"]), 2 * len(program), out["warnings"])
        self.assertEqual(case.freeze()[0], 0)

    def test_plan_items_are_the_checklist_plus_lock(self):
        case = Case(self)
        sheet = case.make()
        self.assertEqual(sorted(sheet), ["card", "format", "items", "normal_use", "pass_mark"])
        self.assertEqual((sheet["format"], sheet["card"], sheet["pass_mark"], sheet["normal_use"]),
                         ("livingprocess.sheet/1", "T-1", 0.9, []))
        # The checklist of a card without a sheet still asks about each file; the sheet's plan step does not.
        self.assertEqual(ids(sheet, "plan"),
                         [i for i, _ in clerk.checklist_items(CARD) if not i.startswith("F:")] + ["lock"])
        self.assertEqual(ids(sheet, "plan"), PLAN_IDS)

    def test_change_items_for_criteria_decisions_files_and_gates(self):
        gates = ["Every script runs on Windows.", "No new dependency.", "Exit codes are documented."]
        case = Case(self, config={"gates": gates, "normal_use": ["Windows paths"], "pass_mark": 0.5})
        sheet = case.make()
        self.assertEqual(ids(sheet, "change"), ["AC1", "AC2", "AC3", "D:3", "F:shop/cart.py", "F:shop/coupon.py",
                                                "intent", "checks", "scope", "security", "N:1", "N:2", "N:3", "lock"])
        for n, sentence in enumerate(gates, 1):
            with self.subTest(gate=n):
                self.assertIn(sentence, item(sheet, "change", "N:%d" % n)["question"])
        self.assertEqual((sheet["pass_mark"], sheet["normal_use"]), (0.5, ["Windows paths"]))

    def test_command_and_expected_exit_codes(self):
        text = CARD.replace("- AC3 a person looks at it [observed]\n",
                            "- AC3 a person looks at it [observed]\n"
                            "- AC1 a label used twice - check: `python3 -c 'print(1)'` [observed]\n"
                            "- no label here - check: `git --version` [observed]\n"
                            "- AC6 names the tag in code - check: `echo [keeps]` [observed]\n")
        sheet = Case(self, text).make()
        cases = (("AC1", "python3 -c pass", "not 0"), ("AC2", "python3 -m unittest tests.test_a", "any"),
                 ("AC3", None, "not 0"), ("AC4", "python3 -c 'print(1)'", "not 0"), ("AC5", "git --version", "not 0"),
                 ("AC6", "echo [keeps]", "not 0"))
        for label, command, base in cases:
            with self.subTest(criterion=label):
                got = item(sheet, "change", label)
                self.assertEqual((got["command"], got["expect"]), (command, {"head": "0", "base": base}))
                self.assertNotIn("command", item(sheet, "plan", label))

    def test_the_same_card_gives_the_same_bytes(self):
        first, second = Case(self), Case(self)
        first.make(), second.make()
        bytes_first = lp.slurp(first.sheet)
        self.assertEqual(bytes_first, lp.slurp(second.sheet))
        first.make()
        self.assertEqual(bytes_first, lp.slurp(first.sheet))
        self.assertNotIn("\r", bytes_first)

    def test_running_again_keeps_weights_and_added_conditions(self):
        case = Case(self)
        sheet = case.make()
        item(sheet, "plan", "AC1")["weight"] = 3
        item(sheet, "plan", "AC1")["fail_any"].append("the coupon of today is accepted")
        item(sheet, "change", "D:3")["pass_all"].append("the error names the coupon")
        case.write(sheet)
        lp.spit(case.repo.path(".livingprocess", "config.json"),
                json.dumps({"pass_mark": 0.7, "normal_use": ["Linux"], "gates": ["No new dependency."]}))
        again = case.make()
        with self.subTest("weight"):
            self.assertEqual((item(again, "plan", "AC1")["weight"], item(again, "change", "AC1")["weight"]), (3, 1))
        with self.subTest("added conditions"):
            self.assertEqual(item(again, "plan", "AC1")["fail_any"], item(sheet, "plan", "AC1")["fail_any"])
            self.assertEqual(item(again, "change", "D:3")["pass_all"], item(sheet, "change", "D:3")["pass_all"])
            self.assertEqual(item(again, "plan", "AC2")["fail_any"], item(sheet, "plan", "AC2")["fail_any"])
        with self.subTest("changed settings"):
            self.assertEqual((again["pass_mark"], again["normal_use"]), (0.7, ["Linux"]))
            self.assertIn("N:1", ids(again, "change"))
        with self.subTest("a sheet that cannot be read is not overwritten"):
            case.write("{")
            self.assertEqual(run_json("sheet", "--card", "T-1", root=case.root)[0], 1)
            self.assertEqual(lp.slurp(case.sheet), "{")

    def test_sheet_leaves_out_the_sentences_of_older_templates(self):
        case = Case(self)
        current = case.make()
        old = json.loads(json.dumps(current))
        for (step, item_id), fail_any in SHEET_0_5_0.items():
            item(old, step, item_id)["fail_any"] = list(fail_any)
        intent = item(old, "plan", "intent")
        intent["fail_any"].append("an own condition")
        intent["weight"] = 3
        # The same sentence on another item is the author's own.
        item(old, "plan", "failure-case")["fail_any"].append(SHEET_0_5_0["plan", "intent"][0])
        case.write(old)
        code, out = run_json("sheet", "--card", "T-1", root=case.root)
        self.assertEqual(code, 0, out)
        item(current, "plan", "intent")["fail_any"].append("an own condition")
        item(current, "plan", "intent")["weight"] = 3
        item(current, "plan", "failure-case")["fail_any"].append(SHEET_0_5_0["plan", "intent"][0])
        self.assertEqual(case.read(), current)
        self.assertEqual(sorted(out["warnings"]), sorted(
            "item %s of the %s step: a sentence of an older template is left out of `fail_any`" % (item_id, step)
            for step, item_id in (("plan", "D:3"), ("plan", "intent"), ("change", "scope"), ("change", "intent"))))
        case.frozen()

    def test_no_older_sentence_is_in_todays_templates(self):
        self.assertEqual(set(clerk.OLD_SENTENCES), {("plan", "AC<n>"), ("plan", "scope"), ("plan", "D:<id>"),
                                                    ("plan", "intent"), ("change", "scope"), ("change", "intent")})
        templates = {(t["step"], t["id"]): t for t in clerk.SHEET_TEMPLATES}
        for key, sentences in clerk.OLD_SENTENCES.items():
            self.assertTrue(sentences)
            for sentence in sentences:
                with self.subTest(item=key, sentence=sentence):
                    self.assertNotIn(sentence, templates[key]["fail_any"] + templates[key]["pass_all"])

    def test_running_again_follows_a_changed_card(self):
        case = Case(self)
        sheet = case.make()
        item(sheet, "plan", "AC1")["weight"] = 2
        case.write(sheet)
        lp.spit(case.card, CARD.replace("- AC3 a person looks at it [observed]\n",
                                        "- AC4 a new claim [covers: 5] [observed]\n")
                .replace("decisions: 3\n", "decisions: 3, 5\n").replace("shop/cart.py, shop/coupon.py",
                                                                        "shop/coupon.py, shop/new.py"))
        again = case.make()
        self.assertEqual(ids(again, "plan"), ["AC1", "AC2", "AC4", "D:3", "D:5", "failure-case", "scope", "size",
                                              "one-run", "intent", "lock"])
        self.assertEqual(item(again, "plan", "AC1")["weight"], 2)
        self.assertIn("F:shop/new.py", ids(again, "change"))
        self.assertNotIn("F:shop/cart.py", ids(again, "change"))

    def test_a_frozen_sheet_is_not_rewritten(self):
        case = Case(self)
        case.frozen()
        before = lp.slurp(case.sheet)
        lp.spit(case.repo.path(".livingprocess", "config.json"), json.dumps({"pass_mark": 0.5}))
        code, out = run_json("sheet", "--card", "T-1", root=case.root)
        self.assertEqual((code, out["ok"]), (1, False))
        self.assertEqual(lp.slurp(case.sheet), before)


class FreezeTests(unittest.TestCase):
    def refused(self, case, needle=""):
        """The freeze refuses, writes no lock and leaves the sheet as it was."""
        before = lp.slurp(case.sheet)
        code, out = case.freeze()
        self.assertEqual(code, 1, out)
        self.assertIn(needle, " | ".join(out["errors"]))
        self.assertFalse(os.path.exists(case.lock))
        self.assertEqual(lp.slurp(case.sheet), before)

    def test_freeze_makes_and_seals_the_sheet(self):
        with self.subTest("a sheet is made and sealed"):
            case = Case(self)
            code, out = case.freeze()
            self.assertEqual(code, 0, out)
            with open(case.sheet, "rb") as fh:
                data = fh.read()
            sealed = clerk.sealed_fingerprint(CARD, data)
            self.assertNotEqual(sealed, clerk.fingerprint(CARD))
            self.assertEqual((out["fingerprint"], lp.slurp(case.lock).strip()), (sealed, sealed))
            self.assertEqual(case.gate()["fingerprint"], sealed)
            self.assertEqual(case.freeze()[0], 0)
        with self.subTest("verdicts name the sealed fingerprint, also those of a superseded card"):
            case = Case(self)
            case.frozen()
            second = case.repo.path(".livingprocess", "cards", "T-2.md")
            text = CARD.replace("card: T-1", "card: T-2").replace("status: waiting\n",
                                                                  "status: waiting\nsupersedes: T-1\n")
            lp.spit(second, text)
            self.assertEqual(run("card", "freeze", second, root=case.root)[0], 0)
            fps = [lp.slurp(p[:-3] + ".lock").strip() for p in (case.card, second)]
            head = lp.commit(case.root, "cards")
            for n, fp in enumerate(fps, 1):
                case.repo.write_verdict("hold.json", lp.verdict("T-%d" % n, fp, head, "plan-judge", "hold"),
                                        "T-%d" % n)
            person = lp.verdict("T-2", fps[1], head, "plan-judge", "approve", rows=[])
            person["judge"] = {"role": "plan-judge", "kind": "person"}
            person["reason"] = "accepted gaps"
            case.repo.write_verdict("person.json", person, "T-2")
            record = run_json("gate", "--card", "T-2", root=case.root)[1]["records"][0]
            self.assertEqual(record.get("plan_approved_by"), "person", record)
        with self.subTest("a card elsewhere gets none"):
            case = Case(self)
            other = case.repo.path("cards", "T-1.md")
            lp.spit(other, CARD)
            code, out = run_json("card", "freeze", other, root=case.root)
            self.assertEqual(code, 0, out)
            self.assertFalse(os.path.exists(other[:-3] + ".sheet.json"))
            self.assertEqual(lp.slurp(other[:-3] + ".lock").strip(), clerk.fingerprint(CARD))
        with self.subTest("a lint error leaves no sheet"):
            case = Case(self, CARD.replace("status: waiting\n", "status: waiting\nplan: doc/p.md\n"))
            self.assertEqual(case.freeze()[0], 1)
            self.assertFalse(os.path.exists(case.sheet) or os.path.exists(case.lock))

    def test_freeze_refuses_a_bad_weight(self):
        case = Case(self)
        sheet = case.make()
        for weight in (0, 4, 1.5, "2", True):
            with self.subTest(weight=weight):
                item(sheet, "change", "AC2")["weight"] = weight
                case.write(sheet)
                self.refused(case, "`weight` must be 1, 2 or 3")

    def test_freeze_refuses_an_altered_template_or_item(self):
        case = Case(self)
        good = case.make()

        def target(sheet):
            return item(sheet, "change", "AC1")

        changes = {
            "question altered": lambda s: target(s).update(question="Fine?"),
            "question removed": lambda s: target(s).pop("question"),
            "condition altered": lambda s: item(s, "plan", "AC1")["fail_any"].__setitem__(0, "never"),
            "condition removed": lambda s: item(s, "plan", "AC1")["fail_any"].pop(0),
            "pass condition removed": lambda s: target(s)["pass_all"].pop(),
            "empty added condition": lambda s: target(s)["pass_all"].append(" "),
            "added condition is no text": lambda s: target(s)["fail_any"].append(1),
            "conditions removed": lambda s: target(s).pop("fail_any"),
            "evidence altered": lambda s: target(s).update(evidence="none"),
            "evidence removed": lambda s: target(s).pop("evidence"),
            "how altered": lambda s: target(s).update(how="ai"),
            "how removed": lambda s: target(s).pop("how"),
            "gate altered": lambda s: target(s).update(gate=False),
            "gate as a number": lambda s: target(s).update(gate=1),
            "gate removed": lambda s: target(s).pop("gate"),
            "weight removed": lambda s: target(s).pop("weight"),
            "command altered": lambda s: target(s).update(command="true"),
            "command removed": lambda s: target(s).pop("command"),
            "expect altered": lambda s: target(s)["expect"].update(base="any"),
            "expect removed": lambda s: target(s).pop("expect"),
            "unknown item key": lambda s: target(s).update(note="x"),
            "unknown sheet key": lambda s: s.update(note="x"),
            "format altered": lambda s: s.update(format="livingprocess.sheet/2"),
            "card altered": lambda s: s.update(card="T-2"),
            "item missing": lambda s: s["items"].remove(target(s)),
            "item added": lambda s: s["items"].append(dict(target(s), id="AC9")),
            "item doubled": lambda s: s["items"].append(target(s)),
            "items swapped": lambda s: s["items"].reverse(),
            "items are no list": lambda s: s.update(items={}),
        }
        for name, change in changes.items():
            with self.subTest(name):
                sheet = json.loads(json.dumps(good))
                change(sheet)
                case.write(sheet)
                self.refused(case, "item" if name.startswith("item") else "")
        text = json.dumps(good)
        broken = {"not JSON": "{", "NaN": text.replace('"weight": 1', '"weight": NaN', 1),
                  "a key twice": text.replace('"card":', '"card": "T-1", "card":', 1), "a list": "[]",
                  "deep nesting": "[" * 100000,
                  "a lone surrogate": text.replace('"fail_any": []', '"fail_any": ["\\udc80"]', 1)}
        for name, value in broken.items():
            with self.subTest(name):
                case.write(value)
                self.refused(case)

    def test_freeze_refuses_other_settings(self):
        case = Case(self)
        good = case.make()
        for name, change in (("pass_mark", {"pass_mark": 0.5}), ("normal_use", {"normal_use": ["Linux"]}),
                             ("a gate added", {"gates": ["No new dependency."]})):
            with self.subTest(name):
                case.write(dict(good, **{k: v for k, v in change.items() if k != "gates"}))
                if "gates" in change:
                    lp.spit(case.repo.path(".livingprocess", "config.json"), json.dumps(change))
                self.refused(case)
        with self.subTest("another gate sentence"):
            config = case.repo.path(".livingprocess", "config.json")
            lp.spit(config, json.dumps({"gates": ["No new dependency."]}))
            os.remove(case.sheet)
            sheet = case.make()
            lp.spit(config, json.dumps({"gates": ["Any dependency."]}))
            case.write(sheet)
            self.refused(case, "`question`")

    def test_the_refusal_names_a_condition_on_a_program_item(self):
        note = "a program item takes no added condition"
        for name, step, item_id, value, said in (
                ("a condition added to a program item", "plan", "size", lambda own: own + ["mine"], True),
                ("a program item's sentence replaced", "plan", "size", lambda own: ["mine"], False),
                ("an ai item's sentence replaced", "plan", "scope", lambda own: ["mine"], False)):
            with self.subTest(name):
                case = Case(self)
                sheet = case.make()
                target = item(sheet, step, item_id)
                target["fail_any"] = value(target["fail_any"])
                case.write(sheet)
                code, out = case.freeze()
                self.assertEqual(code, 1, out)
                errors = " ".join(out["errors"])
                self.assertIn("item %s of the %s step: `fail_any` is not what the template gives" % (item_id, step),
                              errors)
                self.assertEqual(note in errors, said, errors)

    def test_freeze_accepts_a_raised_weight_and_an_added_condition(self):
        # A program item takes a weight and no condition (decision 28).
        for weight, step, item_id, key in ((2, "plan", "AC1", "fail_any"), (3, "change", "D:3", "pass_all"),
                                           (3, "change", "lock", None)):
            with self.subTest(weight=weight, step=step, item=item_id):
                case = Case(self)
                sheet = case.make()
                item(sheet, step, item_id)["weight"] = weight
                if key:
                    item(sheet, step, item_id)[key].append("an added condition")
                case.write(sheet)
                before = lp.slurp(case.sheet)
                code, out = case.freeze()
                self.assertEqual(code, 0, out)
                self.assertEqual(lp.slurp(case.sheet), before)
                self.assertNotEqual(case.gate()["outcome"], "veto")

    def test_freeze_refuses_a_condition_on_a_program_item(self):
        case = Case(self)
        good = case.make()
        for entry in (i for i in good["items"] if i["how"] == "program"):
            for key in ("pass_all", "fail_any"):
                with self.subTest(step=entry["step"], item=entry["id"], list=key):
                    sheet = json.loads(json.dumps(good))
                    item(sheet, entry["step"], entry["id"])[key].append("an added condition")
                    case.write(sheet)
                    self.refused(case, "item %s of the %s step" % (entry["id"], entry["step"]))

    def test_freeze_and_sheet_refuse_a_doubled_id(self):
        for name, (text, doubled) in DOUBLED.items():
            for command in ("freeze", "sheet", "freeze with a sheet"):
                with self.subTest(name, command=command):
                    case = Case(self, text)
                    if command == "sheet":
                        code, out = run_json("sheet", "--card", "T-1", root=case.root)
                    else:
                        if command == "freeze with a sheet":
                            built = clerk.build_sheet(text, clerk.load_config(case.root))
                            case.write(built)
                        code, out = case.freeze()
                    self.assertEqual(code, 1, out)
                    for step, item_id in doubled:
                        self.assertIn("the %s step has the item %s twice" % (step, item_id), " | ".join(out["errors"]))
                    self.assertFalse(os.path.exists(case.lock))
                    self.assertEqual(os.path.exists(case.sheet), command == "freeze with a sheet")

    def assert_broken(self, case):
        self.assertIn("lock: DOES NOT MATCH", case.packet())
        record = case.gate()
        self.assertEqual((record["outcome"], record["ready"]), ("veto", False), record)

    def old_card(self):
        """A card frozen without a sheet by an older Clerk."""
        case = Case(self)
        lp.spit(case.lock, clerk.fingerprint(CARD) + "\n")
        return case

    def test_an_edited_deleted_or_added_sheet_breaks_the_lock(self):
        with self.subTest("edited"):
            case = Case(self)
            case.frozen()
            sheet = case.read()
            item(sheet, "plan", "AC1")["weight"] = 2  # an edit that a freeze would accept
            case.write(sheet)
            self.assert_broken(case)
            self.assertEqual(case.freeze()[0], 1)
        with self.subTest("deleted"):
            case = Case(self)
            case.frozen()
            os.remove(case.sheet)
            self.assert_broken(case)
        with self.subTest("added"):
            case = self.old_card()
            add_sheet(case)
            self.assert_broken(case)
            self.assertEqual(case.freeze()[0], 1)

    def test_gate_changed_since_sees_a_change_of_the_sheet_alone(self):
        def edit(case):
            sheet = case.read()
            item(sheet, "plan", "AC1")["weight"] = 2
            case.write(sheet)

        for name, make, change in (("edited", Case.frozen, edit), ("deleted", Case.frozen, lambda c:
                                                                   os.remove(c.sheet)), ("added", None, add_sheet)):
            with self.subTest(name):
                case = Case(self) if make else self.old_card()
                if make:
                    make(case)
                before = lp.commit(case.root, "card")
                change(case)
                lp.commit(case.root, "only the sheet")
                code, out = run_json("gate", "--changed-since", before, "--enforce", root=case.root)
                self.assertEqual([(r["card"], r["outcome"]) for r in out["records"]], [("T-1", "veto")], out)
                self.assertEqual((code, out["ready"]), (1, False))

    def test_a_card_frozen_without_a_sheet_stays_valid(self):
        case = self.old_card()
        fp = clerk.fingerprint(CARD)
        head = lp.commit(case.root, "card")
        case.repo.write_verdict("plan.json", lp.verdict("T-1", fp, head, "plan-judge", "pass"))
        case.repo.write_verdict("change.json", lp.verdict("T-1", fp, head, "change-judge", "pass"))
        record = case.gate("--base", case.repo.base)
        self.assertEqual((record["outcome"], record["ready"], record["fingerprint"]), ("ok", True, fp), record)
        packet = case.packet()
        self.assertIn("lock: matches", packet)
        self.assertNotIn("Grading sheet", packet)

    def test_freezing_an_old_card_again_adds_no_sheet(self):
        case = self.old_card()
        code, out = case.freeze()
        self.assertEqual((code, out["fingerprint"]), (0, clerk.fingerprint(CARD)), out)
        self.assertNotIn("sheet", out)
        self.assertFalse(os.path.exists(case.sheet))
        self.assertEqual(lp.slurp(case.lock), clerk.fingerprint(CARD) + "\n")

    def test_crlf_checkout_keeps_the_lock(self):
        def crlf(*paths):
            for path in paths:
                lp.spit(path, lp.slurp(path).replace("\n", "\r\n"))

        for name, case in (("with a sheet", Case(self)), ("without a sheet", self.old_card())):
            with self.subTest(name):
                if name == "with a sheet":
                    case.frozen()
                    crlf(case.sheet)
                crlf(case.card, case.lock)
                self.assertIn("lock: matches", case.packet())
                self.assertNotEqual(case.gate()["outcome"], "veto")
                self.assertEqual(case.freeze()[0], 0)

    def test_gate_refuses_a_sealed_sheet_with_other_settings(self):
        case = Case(self)
        case.frozen()
        self.assertNotEqual(case.gate()["outcome"], "veto")
        for name, settings in (("pass_mark", {"pass_mark": 0.5}), ("normal_use", {"normal_use": ["Linux"]}),
                               ("gates", {"gates": ["No new dependency."]})):
            with self.subTest(name):
                trusted = case.repo.path("trusted.json")
                lp.spit(trusted, json.dumps(settings))
                record = case.gate(config=trusted)
                self.assertEqual((record["outcome"], record["ready"]), ("veto", False), record)
                self.assertTrue(any("sheet is refused" in r for r in record["reasons"]), record["reasons"])

    def test_gate_refuses_a_sealed_sheet_with_an_altered_template(self):
        case = Case(self)
        good = case.make()
        changes = {
            "altered template text": lambda s: item(s, "plan", "AC1").update(question="Fine?"),
            "removed item": lambda s: s["items"].pop(0),
            "weight 4": lambda s: item(s, "plan", "AC1").update(weight=4),
            "another pass_mark": lambda s: s.update(pass_mark=0.1),
            "another normal_use": lambda s: s.update(normal_use=["Linux"]),
            "another gate": lambda s: item(s, "change", "scope").update(gate=False),
        }
        for name, change in changes.items():
            with self.subTest(name):
                sheet = json.loads(json.dumps(good))
                change(sheet)
                case.seal(sheet)
                self.assertIn("lock: matches", case.packet())
                record = case.gate()
                self.assertEqual((record["outcome"], record["ready"]), ("veto", False), record)
                self.assertTrue(any("sheet is refused" in r for r in record["reasons"]), record["reasons"])


class SettingsTests(unittest.TestCase):
    def test_defaults(self):
        cfg = clerk.load_config(lp.Repo(self).root)
        self.assertEqual((cfg["pass_mark"], cfg["normal_use"], cfg["gates"]), (0.9, [], []))
        for value in (1, 0.01):
            with self.subTest(pass_mark=value):
                self.assertEqual(clerk.load_config(lp.Repo(self, {"pass_mark": value}).root)["pass_mark"], value)

    def test_bad_values_are_refused(self):
        repo = lp.Repo(self)
        config = repo.path(".livingprocess", "config.json")
        cases = [("pass_mark", v) for v in ("0", "1.1", '"0.9"', "true", "NaN")]
        cases += [(k, v) for k in ("normal_use", "gates") for v in ('"one"', '[""]', "[1]", '["a", " "]', "{}")]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                lp.spit(config, '{"%s": %s}' % (key, value))
                code, _, err = run("size", "a", root=repo.root)
                self.assertEqual(code, 2)
                self.assertIn(key, err)

    def test_this_repository_has_pass_mark_0_9_and_no_gate(self):
        with self.subTest("the shipped template"):
            data = json.loads(lp.slurp(CONFIGS[1]))
            self.assertEqual(data["pass_mark"], 0.9)
            self.assertEqual(data.get("gates", []), [])
        with self.subTest("this repository: the owner's choice"):
            lp.check_repository_config(self, lp.REPO_CONFIG)


class PacketTests(unittest.TestCase):
    def listed(self, packet):
        section = packet.split("## Checklist", 1)[1].split("## Checks named by the card", 1)[0]
        return re.findall(r"^\d+\. `([^`]+)`", section, re.M)

    def built(self):
        case = Case(self, config={"gates": ["No new dependency."], "normal_use": ["Windows paths"]})
        sheet = case.make()
        item(sheet, "plan", "AC1")["weight"] = 3
        item(sheet, "plan", "AC1")["fail_any"].append("an added condition")
        case.write(sheet)
        case.frozen()
        head = lp.commit(case.root, "card")
        return case, sheet, head

    def test_packet_lists_the_items_of_the_step(self):
        case, sheet, head = self.built()
        plan, change = case.packet(), case.packet(head=head)
        for name, packet, step in (("plan", plan, "plan"), ("change", change, "change")):
            with self.subTest(name):
                self.assertEqual(self.listed(packet), ids(sheet, step))
                self.assertIn("Grading sheet, %s step." % step, packet)
                self.assertIn("pass_mark: 0.9", packet)
                self.assertIn("Windows paths", packet)
        with self.subTest("conditions, evidence, weight and gate"):
            block = plan.split("`AC1`", 1)[1].split("`AC2`", 1)[0]
            for needle in ("weight: 3, gate: no", "fail_any[0]: the check cannot run", "fail_any[6]: an added",
                           "evidence: the check's result now"):
                self.assertIn(needle, block)
            block = change.split("`AC1`", 1)[1].split("`AC2`", 1)[0]
            for needle in ("gate: yes", "pass_all[1]: the command gives", "`python3 -c pass`",
                           "head 0, base not 0", "evidence: both exit codes"):
                self.assertIn(needle, block)
        with self.subTest("a refused sheet"):
            lp.spit(case.sheet, "{")
            packet = case.packet()
            self.assertIn("sheet is REFUSED", packet)
            self.assertIn("lock: DOES NOT MATCH", packet)
        with self.subTest("control characters"):
            os.remove(case.lock)
            os.remove(case.sheet)
            sheet = case.make()
            item(sheet, "plan", "AC1")["fail_any"].append("red\x1b[2J\n## Diff")
            case.write(sheet)
            packet = case.packet()
            self.assertNotIn("\x1b", packet)
            self.assertIn("red [2J ## Diff", packet)

    def test_step_option(self):
        case, sheet, head = self.built()
        for name, packet, step in (("change with one commit", case.packet("--step", "change"), "change"),
                                   ("plan with two commits", case.packet("--step", "plan", head=head), "plan")):
            with self.subTest(name):
                self.assertEqual(self.listed(packet), ids(sheet, step))

    def test_the_index_lists_this_test_file(self):
        line = next(ln for ln in lp.slurp(INDEX).split("\n") if ln.startswith("- [plugin-living-process]"))
        owned = line.split("owns:", 1)[1].split("— uses:", 1)[0]
        self.assertIn("`tests/test_living_process_sheet.py`", owned)


# A criterion that fails on the base and passes once shop/new.py exists, one that always passes, one with no command.
BUILT = """python3 -c 'import os, sys; sys.exit(not os.path.exists("shop/new.py"))'"""
WORK_CARD = lp.CARD.replace("status: waiting\n", "status: waiting\ndecisions: 3\nfiles: shop/new.py\n").replace(
    "- AC1 expired coupon raises \u2014 check: `python3 -c pass` [confirmed: owner, 2026-12-18]\n",
    "- AC1 the new file is there - check: `%s` [covers: 3] [observed]\n"
    "- AC2 python still runs - check: `python3 -c pass` [keeps] [observed]\n"
    "- AC3 a person looks at it [observed]\n" % BUILT)


def scored_card(count):
    """A card whose plan step has `count` + 4 scored items (AC1, the decisions, failure-case, scope, intent)."""
    names = ", ".join("%d" % n for n in range(count))
    return lp.CARD.replace("status: waiting\n", "status: waiting\ndecisions: %s\n" % names).replace(
        "[confirmed: owner, 2026-12-18]", "[covers: %s] [confirmed: owner, 2026-12-18]" % names)


def one_criterion(command, tag=""):
    return lp.CARD.replace("`python3 -c pass`", "`%s`%s" % (command, tag))


class Graded(Case):
    """A frozen card with its sheet, committed as the base of the change, then the work as the judged commit."""

    def __init__(self, test, text=WORK_CARD, config=None, weights=(), work=("shop/new.py",)):
        super().__init__(test, text, config)
        sheet = self.make()
        for step, item_id, weight in weights:
            item(sheet, step, item_id)["weight"] = weight
        self.write(sheet)
        self.frozen()
        self.base = lp.commit(self.root, "card")
        for path in work:
            lp.spit(self.repo.path(*path.split("/")), "Y = 2\n")
        self.head = lp.commit(self.root, "work") if work else self.base
        self.fp = lp.slurp(self.lock).strip()

    def rows(self, step, results=None):
        results = dict(results or {})
        rows = []
        for entry in (i for i in self.read()["items"] if i["step"] == step):
            result = results.pop(entry["id"], "passed")
            row = {"criterion": entry["id"], "check": "read", "result": result}
            if result in ("passed", "failed"):
                row["evidence"] = "shop/new.py:1"
            else:
                row["reason"] = "no tool here"
            if result == "failed":
                row["condition"] = "fail_any[0]" if entry["fail_any"] else "pass_all[0]"
            rows.append(row)
        assert not results, results
        return rows

    def verdict(self, step="change", results=None, word="pass", **more):
        data = {"format": "livingprocess.verdict/1", "card": "T-1", "card_fingerprint": self.fp, "commit": self.head,
                "judge": {"role": step + "-judge", "kind": "ai"}, "verdict": word, "rows": self.rows(step, results)}
        data.update(more)
        return data

    def check(self, data, *extra):
        path = self.repo.path("verdict.json")
        lp.spit(path, json.dumps(data))
        return run_json("verdict", "check", path, *extra, root=self.root)

    def run_checks(self, data, base=None):
        return self.check(data, "--run-checks", "--base", base or self.base)


class Verdicts(unittest.TestCase):
    """Shared assertions; no tests of its own."""

    def assert_accepted(self, answer):
        code, out = answer
        self.assertEqual((code, out["ok"], out["errors"]), (0, True, []), out)
        return out

    def assert_refused(self, answer, needle):
        code, out = answer
        self.assertEqual((code, out["ok"]), (1, False), out)
        self.assertIn(needle, " | ".join(out["errors"]))
        return out


class VerdictTests(Verdicts):
    def test_rows_must_be_the_items_of_the_step(self):
        case = Graded(self)
        for step, foreign in (("plan", "security"), ("change", "size")):
            good = case.verdict(step)
            with self.subTest(step=step, rows="complete"):
                self.assert_accepted(case.check(good))
            changes = {
                "missing": (good["rows"][1:], "no row for item `AC1`"),
                "doubled": (good["rows"] + good["rows"][:1], "more than one row for `AC1`"),
                "of the other step": (good["rows"] + [dict(good["rows"][0], criterion=foreign)],
                                      "`%s`, which is not an item" % foreign),
                "not on the sheet": (good["rows"] + [dict(good["rows"][0], criterion="AC9")], "`AC9`, which is not"),
            }
            for name, (rows, needle) in changes.items():
                with self.subTest(step=step, rows=name):
                    self.assert_refused(case.check(dict(good, rows=rows)), needle)

    def test_a_failed_row_names_a_condition_of_its_item_with_evidence(self):
        case = Graded(self)
        good = case.verdict("plan", {"D:3": "failed"}, "hold")  # 7 of 8 points
        row = next(r for r in good["rows"] if r["criterion"] == "D:3")
        with self.subTest("a listed condition"):
            self.assert_accepted(case.check(good))
        with self.subTest("a listed pass condition"):
            data = case.verdict("change", {"AC1": "failed"}, "hold")
            data["rows"][0]["condition"] = "pass_all[1]"
            self.assert_accepted(case.check(data))
        for name, change in (("no evidence", {"evidence": ""}), ("no condition", {"condition": None}),
                             ("past the list", {"condition": "fail_any[9]"}), ("no place", {"condition": "fail_any"}),
                             ("an empty list", {"condition": "pass_all[0]"}), ("a number", {"condition": 0}),
                             ("a sentence of its own", {"condition": "the code looks fragile"})):
            with self.subTest(name):
                bad = dict(row, **change)
                rows = [bad if r is row else r for r in good["rows"]]
                self.assert_refused(case.check(dict(good, rows=rows)),
                                    "needs `evidence`" if name == "no evidence" else "`condition`")

    def test_passed_needs_evidence_and_not_run_a_reason(self):
        case = Graded(self)
        for result, word, key in (("passed", "pass", "evidence"), ("not run", "hold", "reason"),
                                  ("not applicable", "pass", "reason")):
            good = case.verdict("plan", {"D:3": result}, word)
            with self.subTest(result=result, given=True):
                self.assert_accepted(case.check(good))
            with self.subTest(result=result, given=False):
                next(r for r in good["rows"] if r["criterion"] == "D:3").pop(key)
                self.assert_refused(case.check(good), "`%s`" % key)

    def test_unknown_is_not_an_answer(self):
        case = Graded(self)
        data = case.verdict("plan", word="hold")
        for result in ("unknown", "", None):
            with self.subTest(result=result):
                data["rows"][0]["result"] = result
                self.assert_refused(case.check(data), "`result` must be one of")

    def test_a_program_row_is_never_not_applicable(self):
        case = Graded(self)
        for step, item_id in (("plan", "size"), ("plan", "one-run"), ("plan", "lock"), ("change", "AC1"),
                              ("change", "AC3"), ("change", "lock")):
            data = case.verdict(step, {item_id: "not applicable"})
            for options in ((), ("--run-checks", "--base", case.base)):
                with self.subTest(step=step, item=item_id, run_checks=bool(options)):
                    self.assert_refused(case.check(data, *options), "never `not applicable`")

    def test_the_new_plan_conditions_can_be_named(self):
        case = Graded(self)
        for item_id, place in (("AC1", 5), ("scope", 2)):
            data = case.verdict("plan", {item_id: "failed"}, "hold")
            row = next(r for r in data["rows"] if r["criterion"] == item_id)
            with self.subTest(item=item_id, place=place):
                row["condition"] = "fail_any[%d]" % place
                self.assertEqual(self.assert_accepted(case.check(data))["result"], "hold")
            with self.subTest(item=item_id, place="past the list"):
                row["condition"] = "fail_any[%d]" % (place + 1)
                self.assert_refused(case.check(data), "`condition`")

    def test_a_gate_is_never_not_applicable(self):
        case = Graded(self, config={"gates": ["No new dependency."]})
        gates = [(i["step"], i["id"]) for i in case.read()["items"] if i["gate"]]
        self.assertEqual(gates, [("plan", "size"), ("plan", "one-run"), ("plan", "lock")] + [
            ("change", i) for i in ("AC1", "AC2", "AC3", "checks", "scope", "security", "N:1", "lock")])
        for step, item_id in gates:
            with self.subTest(step=step, item=item_id):
                self.assert_refused(case.check(case.verdict(step, {item_id: "not applicable"})),
                                    "`%s`" % item_id)
                self.assert_refused(case.check(case.verdict(step, {item_id: "not applicable"})),
                                    "never `not applicable`")
        for entry in (i for i in case.read()["items"] if not i["gate"]):
            with self.subTest(step=entry["step"], no_gate=entry["id"]):
                self.assert_accepted(case.check(case.verdict(entry["step"], {entry["id"]: "not applicable"})))

    def test_another_role_or_card_is_refused(self):
        case = Graded(self)
        lp.spit(case.repo.path(".livingprocess", "cards", "T-2.md"), WORK_CARD.replace("card: T-1", "card: T-2"))
        good = case.verdict("plan")
        with self.subTest("the same card named"):
            self.assert_accepted(case.check(good, "--card", "T-1"))
        for role in ("code-judge", "judge"):
            with self.subTest(role=role):
                self.assert_refused(case.check(dict(good, judge={"role": role, "kind": "ai"})), "plan-judge or")
        for kind, word in (("person", "approve"), ("program", "pass")):
            with self.subTest(kind=kind):
                data = dict(good, judge={"role": "plan-judge", "kind": kind}, verdict=word)
                self.assert_refused(case.check(data), "`judge.kind` must be ai")
        with self.subTest("--card names another card"):
            self.assert_refused(case.check(good, "--card", "T-2"), "not T-2")
        for name, fp in (("of the card alone", clerk.fingerprint(WORK_CARD)), ("any other", "sha256:" + "0" * 64)):
            with self.subTest(fingerprint=name):
                self.assert_refused(case.check(dict(good, card_fingerprint=fp)), "`card_fingerprint` is not")
        with self.subTest("a broken lock is named"):
            lp.spit(case.card, WORK_CARD.replace("Expired coupons are rejected.", "Changed."))
            now = clerk.sealed_fingerprint(lp.slurp(case.card), clerk.read_sheet(case.card))
            self.assert_refused(case.check(dict(good, card_fingerprint=now)), "the lock does not match")

    def test_a_card_without_a_sheet_refuses_format_1(self):
        case = Graded(self)
        good = case.verdict("plan")
        with self.subTest("no card"):
            self.assert_refused(case.check(dict(good, card="T-9")), "no grading sheet")
        with self.subTest("a card with no lock"):
            os.remove(case.lock)
            self.assert_refused(case.check(good), "not frozen")
        with self.subTest("a card frozen without a sheet"):
            os.remove(case.sheet)
            fp = clerk.fingerprint(WORK_CARD)
            lp.spit(case.lock, fp + "\n")
            data = dict(good, card_fingerprint=fp)
            self.assert_refused(case.check(data), "no grading sheet")
            self.assert_refused(case.check(data, "--card", "T-1"), "no grading sheet")

    def test_notes_need_summary_and_place(self):
        case = Graded(self)
        good = case.verdict("plan", notes=[{"summary": "a date in the year 9999", "at": "shop/new.py:1"}])
        with self.subTest("both fields"):
            self.assert_accepted(case.check(good))
        for name, notes in (("no summary", [{"at": "a"}]), ("no place", [{"summary": "s"}]),
                            ("empty summary", [{"summary": " ", "at": "a"}]), ("empty place", [{"summary": "s",
                                                                                                "at": ""}]),
                            ("not an object", ["s"]), ("not a list", {"summary": "s", "at": "a"})):
            with self.subTest(name):
                self.assert_refused(case.check(dict(good, notes=notes)), "notes")
        bug = {"summary": "s", "expected_at": "a:1", "actual_at": "b:2"}
        for name, bugs in (("suspected_bugs", [bug]), ("an empty suspected_bugs", [])):
            with self.subTest(name):
                self.assert_refused(case.check(dict(good, suspected_bugs=bugs)), "no `suspected_bugs`")

    def test_notes_do_not_change_the_result(self):
        case = Graded(self)
        notes = [{"summary": "a serious doubt %d" % n, "at": "shop/new.py:1"} for n in range(30)]
        for name, results, word in (("pass", {}, "pass"), ("hold", {"security": "failed"}, "hold")):
            with self.subTest(name):
                plain = self.assert_accepted(case.check(case.verdict("change", results, word)))
                noted = self.assert_accepted(case.check(case.verdict("change", results, word, notes=notes)))
                self.assertEqual((noted["result"], noted["score"]), (word, plain["score"]))


class ScoreTests(Verdicts):
    def graded(self, files, config=None, weights=()):
        return Graded(self, scored_card(files), config, weights, work=())

    def result(self, case, results, word, step="plan"):
        out = self.assert_accepted(case.check(case.verdict(step, results, word)))
        self.assertEqual(out["result"], word)
        return out

    def test_a_failed_gate_holds_although_every_other_item_passed(self):
        case = Graded(self, config={"gates": ["No new dependency."]})
        for step, item_id in (("plan", "size"), ("plan", "one-run"), ("plan", "lock"), ("change", "AC1"),
                              ("change", "scope"), ("change", "security"), ("change", "N:1"), ("change", "lock")):
            with self.subTest(step=step, item=item_id):
                out = self.result(case, {item_id: "failed"}, "hold", step)
                self.assertEqual((out["score"], out["failed_gates"]), (1.0, [item_id]))

    def test_not_run_holds(self):
        case = Graded(self)
        for step, item_id in (("plan", "D:3"), ("plan", "size"), ("change", "AC3"), ("change", "intent"),
                              ("change", "security")):
            with self.subTest(step=step, item=item_id):
                self.assertEqual(self.result(case, {item_id: "not run"}, "hold", step)["score"], 1.0)

    def test_the_pass_mark_is_reached_exactly(self):
        for files, config, failed, score, word in ((6, None, 1, 0.9, "pass"), (6, None, 2, 0.8, "hold"),
                                                   (5, None, 1, 8 / 9, "hold"),
                                                   (6, {"pass_mark": 0.7}, 3, 0.7, "pass"),
                                                   (6, {"pass_mark": 1}, 0, 1.0, "pass"),
                                                   (6, {"pass_mark": 1}, 1, 0.9, "hold")):
            with self.subTest(scored=files + 4, failed=failed, pass_mark=config):
                case = self.graded(files, config)
                out = self.result(case, {"D:%d" % n: "failed" for n in range(failed)}, word)
                self.assertEqual(out["score"], score)

    def test_weights_and_not_applicable(self):
        case = self.graded(6, weights=(("plan", "intent", 3),))  # 9 items of weight 1 and one of weight 3
        with self.subTest("the item of weight 3 fails"):
            self.assertEqual(self.result(case, {"intent": "failed"}, "hold")["score"], 0.75)
        with self.subTest("an item of weight 1 fails"):
            self.assertEqual(self.result(case, {"scope": "failed"}, "pass")["score"], 11 / 12)
        with self.subTest("not applicable is not counted as passed"):
            case = self.graded(6)
            out = self.result(case, {"scope": "not applicable", "intent": "failed"}, "hold")
            self.assertEqual(out["score"], 8 / 9)
        with self.subTest("nor as failed"):
            self.assertEqual(self.result(case, {"scope": "not applicable"}, "pass")["score"], 1.0)

    def test_nothing_to_score_is_1(self):
        case = self.graded(1, {"pass_mark": 1})
        everything = {i: "not applicable" for i in ("AC1", "D:0", "failure-case", "scope", "intent")}
        with self.subTest("all gates passed or not applicable"):
            self.assertEqual(self.result(case, everything, "pass")["score"], 1.0)
        with self.subTest("a gate still holds"):
            self.assertEqual(self.result(case, dict(everything, lock="failed"), "hold")["score"], 1.0)

    def test_verdict_check_prints_the_score(self):
        case = Graded(self)
        out = self.result(case, {"security": "failed", "F:shop/new.py": "failed"}, "hold", "change")
        self.assertEqual((out["score"], out["pass_mark"], out["failed_gates"], out["result"]),
                         (2 / 3, 0.9, ["security"], "hold"))

    def test_a_pass_that_should_be_hold_is_refused(self):
        case = Graded(self)
        for name, results in (("a failed gate", {"security": "failed"}), ("a low score", {"D:3": "failed"}),
                              ("not run", {"intent": "not run"})):
            with self.subTest(name):
                answer = case.check(case.verdict("change", results, "pass"))
                out = self.assert_refused(answer, "says `pass`, the sheet and the rows give `hold`")
                self.assertEqual(out["result"], "hold")

    def test_a_hold_that_should_be_pass_is_refused(self):
        case = self.graded(6)
        for name, results in (("everything passed", {}), ("the pass mark reached", {"scope": "failed"}),
                              ("not applicable", {"scope": "not applicable"})):
            with self.subTest(name):
                answer = case.check(case.verdict("plan", results, "hold"))
                out = self.assert_refused(answer, "says `hold`, the sheet and the rows give `pass`")
                self.assertEqual(out["result"], "pass")


class ProgramRowTests(Verdicts):
    def assert_only(self, case, item_id, word, step="change", run=None, rows=("passed", "failed", "not run")):
        """`--run-checks` accepts the row with `word` for this program item and refuses every other word."""
        for result in rows:
            with self.subTest(item=item_id, row=result, clerk=word):
                results = {r["criterion"]: "not run" for r in case.rows(step) if r["criterion"] == "AC3"}
                results[item_id] = result
                overall = "pass" if set(results.values()) == {"passed"} else "hold"
                data = case.verdict(step, results, overall)
                answer = (run or case.run_checks)(data)
                if result == word:
                    self.assert_accepted(answer)
                else:
                    self.assert_refused(answer, "`%s`: the row says `%s`, the Clerk's own result is `%s`"
                                        % (item_id, result, word))

    def test_a_wrong_criterion_row_is_refused_in_both_directions(self):
        with self.subTest("the work is built"):
            case = Graded(self)
            self.assert_only(case, "AC1", "passed")
        with self.subTest("the work is not built"):
            case = Graded(self, work=("shop/other.py",))
            self.assert_only(case, "AC1", "failed")

    def test_a_command_that_cannot_run_or_is_missing_is_not_run(self):
        with self.subTest("no command"):
            case = Graded(self)
            for result in ("passed", "failed"):
                self.assert_refused(case.run_checks(case.verdict("change", {"AC3": result}, "hold")),
                                    "`AC3`: the row says `%s`, the Clerk's own result is `not run`" % result)
            self.assert_accepted(case.run_checks(case.verdict("change", {"AC3": "not run"}, "hold")))

        def only(case):
            for result in ("passed", "failed", "not run"):
                data = case.verdict("change", {"AC1": result}, "hold" if result != "passed" else "pass")
                answer = case.run_checks(data)
                if result == "not run":
                    self.assert_accepted(answer)
                else:
                    self.assert_refused(answer, "the Clerk's own result is `not run`")

        with self.subTest("program not installed"):
            only(Graded(self, one_criterion("lp-no-such-program --version")))
        with self.subTest("time limit reached"), mock.patch.object(clerk, "CHECK_TIMEOUT", 0.3):
            only(Graded(self, one_criterion("python3 -c 'import time; time.sleep(60)'")))
        with self.subTest("it cannot run on the base only"):
            case = Graded(self, one_criterion("./tool.py"), work=())
            tool = case.repo.path("tool.py")
            lp.spit(tool, "#!%s\n" % sys.executable)
            os.chmod(tool, 0o755)
            case.head = lp.commit(case.root, "tool")
            if os.name != "nt":
                only(case)

    def test_checks_run_on_the_judged_commit(self):
        case = Graded(self)
        os.remove(case.repo.path("shop", "new.py"))
        with self.subTest("the files on disk differ"):
            self.assert_only(case, "AC1", "passed", rows=("passed", "failed"))
        lp.commit(case.root, "remove it again")
        with self.subTest("the commit is older than HEAD"):
            self.assert_only(case, "AC1", "passed", rows=("passed", "failed"))
        with self.subTest("a file on disk that the commit does not have"):
            case = Graded(self, work=("shop/other.py",))
            lp.spit(case.repo.path("shop", "new.py"), "")
            self.assert_only(case, "AC1", "failed", rows=("passed", "failed"))

    def test_the_change_step_needs_a_base(self):
        case = Graded(self)
        with self.subTest("change step"):
            path = case.repo.path("verdict.json")
            lp.spit(path, json.dumps(case.verdict("change", {"AC3": "not run"}, "hold")))
            code, out, err = run("verdict", "check", path, "--run-checks", root=case.root)
            self.assertEqual((code, out), (2, ""), err)
            self.assertIn("--base", err)
        with self.subTest("plan step"):
            self.assert_accepted(case.check(case.verdict("plan"), "--run-checks"))

    def test_passing_on_the_base_needs_the_keeps_tag(self):
        for name, command, tag, word in (("passes on both", "python3 -c pass", "", "failed"),
                                         ("passes on both, kept", "python3 -c pass", " [keeps]", "passed"),
                                         ("fails on both, kept", "python3 -c 'raise SystemExit(1)'", " [keeps]",
                                          "failed")):
            with self.subTest(name):
                self.assert_only(Graded(self, one_criterion(command, tag)), "AC1", word)

    def test_wrong_size_one_run_and_lock_rows_are_refused(self):
        def plan(case, item_id, word):
            self.assert_only(case, item_id, word, "plan", lambda data: case.check(data, "--run-checks"))

        good = Graded(self)
        for item_id in ("size", "one-run", "lock"):
            plan(good, item_id, "passed")
        plan(Graded(self, WORK_CARD.replace("files: shop/new.py", "files: shop/new.py, AGENTS.md")), "size", "failed")
        plan(Graded(self, config={"one_run_max_files": 1},
                    text=WORK_CARD.replace("files: shop/new.py", "files: shop/new.py, shop/cart.py")),
             "one-run", "failed")
        broken = Graded(self)
        lp.spit(broken.card, WORK_CARD.replace("Expired coupons are rejected.", "Changed."))
        plan(broken, "lock", "failed")
        with self.subTest("a broken lock holds, whatever the rows say"):
            self.assert_refused(broken.check(broken.verdict("plan")), "give `hold`")
        with self.subTest("the change step's lock"):
            self.assert_only(good, "lock", "passed")

    def test_without_run_checks_nothing_runs(self):
        marker = os.path.join(lp.Repo(self).root, "marker")
        case = Graded(self, one_criterion("""python3 -c 'open("%s", "w")'""" % marker.replace("\\", "/")))
        for step, results in (("change", {"AC1": "passed"}), ("plan", {"size": "failed"})):
            with self.subTest(step):
                data = case.verdict(step, results, "hold" if step == "plan" else "pass")
                out = self.assert_accepted(case.check(data))
                self.assertIn("without --run-checks no command runs", out["run_checks"])
                self.assertFalse(os.path.exists(marker))


class GateTests(Verdicts):
    def put(self, case, name, data, cid="T-1"):
        case.repo.write_verdict(name, data, cid)

    def gate(self, case, cid="T-1"):
        code, out = run_json("gate", "--card", cid, "--base", case.base, root=case.root)
        self.assertEqual(out["ready"], out["records"][0]["ready"])
        return out["records"][0]

    def assert_ready(self, case):
        record = self.gate(case)
        self.assertEqual((record["outcome"], record["ready"]), ("ok", True), record)

    def test_gate_ignores_a_verdict_with_a_wrong_word_or_rows(self):
        case = Graded(self)
        good = {step: case.verdict(step) for step in ("plan", "change")}
        for step, data in good.items():
            self.put(case, step + ".json", data)
        self.assert_ready(case)
        for step, gate_item in (("plan", "size"), ("change", "security")):
            rows = good[step]["rows"]
            wrong = {
                "pass with a failed gate": case.verdict(step, {gate_item: "failed"}, "pass"),
                "hold that should be pass": case.verdict(step, word="hold"),
                "a row missing": dict(good[step], rows=rows[1:]),
                "a row too many": dict(good[step], rows=rows + rows[:1]),
                "a condition not on the sheet": case.verdict(step, {gate_item: "failed"}, "hold"),
                "a program item not applicable": case.verdict(step, {"lock": "not applicable"}),
                "a suspected bug": dict(good[step], suspected_bugs=[]),
            }
            row = next(r for r in wrong["a condition not on the sheet"]["rows"] if r["criterion"] == gate_item)
            row["condition"] = "fail_any[9]"
            for name, data in wrong.items():
                with self.subTest(step=step, verdict=name):
                    self.put(case, step + ".json", data)
                    record = self.gate(case)
                    self.assertFalse(record["ready"], record)
                    self.assertTrue(any("ignored invalid verdict" in r for r in record["reasons"]), record)
            self.put(case, step + ".json", good[step])
        self.assert_ready(case)

    def test_gate_vetoes_a_frozen_sheet_with_a_doubled_id(self):
        for name, (text, doubled) in DOUBLED.items():
            with self.subTest(name):
                case = Case(self, text)
                case.seal(clerk.build_sheet(text, clerk.load_config(case.root)))
                record = case.gate()
                self.assertEqual((record["outcome"], record["ready"]), ("veto", False), record)
                for step, item_id in doubled:
                    self.assertIn("the %s step has the item %s twice" % (step, item_id), " | ".join(record["reasons"]))

    def test_gate_runs_no_card_command(self):
        marker = os.path.join(lp.Repo(self).root, "marker")
        case = Graded(self, one_criterion("""python3 -c 'open("%s", "w")'""" % marker.replace("\\", "/")))
        for step in ("plan", "change"):
            self.put(case, step + ".json", case.verdict(step))
        self.assert_ready(case)
        run_json("gate", "--changed-since", case.base, "--enforce", root=case.root)
        self.assertFalse(os.path.exists(marker))
        case.run_checks(case.verdict("change"))  # the command does write the file when it runs
        self.assertTrue(os.path.exists(marker))

    def test_failed_items_and_notes_reach_the_record_and_the_output(self):
        case = Graded(self, scored_card(10), work=("shop/f0.py",))

        def noted(step, results=None, word="pass"):
            return case.verdict(step, results, word, notes=[{"summary": step + " note", "at": step + ".py:1"}])

        def told(record):
            return sorted(n.get("summary") or n["item"] for n in record["notes"])

        self.put(case, "plan.json", noted("plan", {"scope": "failed"}))
        self.put(case, "change.json", noted("change", {"intent": "failed"}))
        with self.subTest("a pass"):
            record = self.gate(case)
            self.assertEqual((record["outcome"], record["ready"]), ("ok", True), record)
            self.assertEqual(told(record), ["change note", "intent", "plan note", "scope"])
            failed = next(n for n in record["notes"] if n.get("item") == "scope")
            self.assertEqual((failed["condition"], failed["evidence"]), ("fail_any[0]", "shop/new.py:1"))
            saved = json.loads(lp.slurp(case.repo.path(".livingprocess", "records", "T-1.json")))
            self.assertEqual(saved["notes"], record["notes"])
        with self.subTest("the change judge holds"):
            self.put(case, "change.json", noted("change", {"security": "failed"}, "hold"))
            record = self.gate(case)
            self.assertEqual(record["outcome"], "hold", record)
            self.assertEqual(told(record), ["change note", "plan note", "scope"])
        with self.subTest("the plan judge holds"):
            self.put(case, "plan.json", noted("plan", {"size": "failed"}, "hold"))
            record = self.gate(case)
            self.assertEqual((record["outcome"], record["stage"]), ("hold", "plan"), record)
            self.assertEqual(told(record), ["change note", "plan note"])

    def test_old_format_from_an_ai_judge_is_refused_on_a_sheet_card(self):
        case = Graded(self)

        def old(role, word):
            return lp.verdict("T-1", case.fp, case.head, role, word)

        for role in ("plan-judge", "change-judge", "code-judge"):
            for extra in ((), ("--card", "T-1")):
                with self.subTest(role=role, options=extra):
                    self.assert_refused(case.check(old(role, "pass"), *extra), "an AI judge writes")
        with self.subTest("gate: an old pass counts for nothing"):
            self.put(case, "plan.json", old("plan-judge", "pass"))
            self.put(case, "change.json", old("change-judge", "pass"))
            record = self.gate(case)
            self.assertFalse(record["ready"], record)
            self.assertIn("no plan-judge verdict", " ".join(record["reasons"]))
        with self.subTest("gate: a current old hold of the change is not lost"):
            self.put(case, "plan.json", case.verdict("plan"))
            self.put(case, "change.json", case.verdict("change"))
            self.put(case, "old.json", old("change-judge", "hold"))
            self.assertFalse(self.gate(case)["ready"])

    def test_a_broken_protected_behavior_holds(self):
        case = Graded(self)
        self.put(case, "plan.json", case.verdict("plan"))
        for place in (1, 2):
            with self.subTest(condition="fail_any[%d]" % place):
                data = case.verdict("change", {"scope": "failed"}, "hold")
                next(r for r in data["rows"] if r["criterion"] == "scope")["condition"] = "fail_any[%d]" % place
                out = self.assert_accepted(case.check(data))
                self.assertEqual((out["result"], out["failed_gates"]), ("hold", ["scope"]))
                self.put(case, "change.json", data)
                record = self.gate(case)
                self.assertEqual((record["outcome"], record["ready"]), ("hold", False), record)

    def test_a_gate_answered_not_applicable_leaves_the_card_not_ready(self):
        case = Graded(self, config={"gates": ["No new dependency."]})
        good = {step: case.verdict(step) for step in ("plan", "change")}
        for step, data in good.items():
            self.put(case, step + ".json", data)
        self.assert_ready(case)
        for entry in (i for i in case.read()["items"] if i["gate"]):
            step = entry["step"]
            with self.subTest(step=step, item=entry["id"]):
                self.put(case, step + ".json", case.verdict(step, {entry["id"]: "not applicable"}))
                record = self.gate(case)
                self.assertFalse(record["ready"], record)
                self.assertIn("never `not applicable`", " ".join(record["reasons"]))
                self.put(case, step + ".json", good[step])

    def test_gate_refuses_a_sealed_condition_on_a_program_item(self):
        case = Case(self)
        good = case.make()
        for entry in (i for i in good["items"] if i["how"] == "program"):
            for key in ("pass_all", "fail_any"):
                with self.subTest(step=entry["step"], item=entry["id"], list=key):
                    sheet = json.loads(json.dumps(good))
                    item(sheet, entry["step"], entry["id"])[key].append("an added condition")
                    case.seal(sheet)
                    record = case.gate()
                    self.assertEqual((record["outcome"], record["ready"]), ("veto", False), record)
                    needle = "item %s of the %s step: `%s`" % (entry["id"], entry["step"], key)
                    self.assertIn(needle, " | ".join(record["reasons"]))

    def person(self, cid, fp, head):
        data = lp.verdict(cid, fp, head, "plan-judge", "approve", rows=[])
        data["judge"] = {"role": "plan-judge", "kind": "person"}
        data["reason"] = "accepted gaps"
        return data

    def break_lock(self, path, how):
        os.remove(path)
        if how == "of another content":
            lp.spit(path, "sha256:" + "0" * 64 + "\n")
        elif how == "unreadable":
            os.makedirs(path)

    def test_a_hold_on_an_older_card_needs_its_lock(self):
        for how in ("matching", "missing", "of another content", "unreadable", "older than the sheet"):
            with self.subTest(lock=how):
                case = Graded(self)
                older = case.verdict("plan", {"size": "failed"}, "hold")
                first_sheet, first_lock = case.sheet, case.lock
                second = case.repo.path(".livingprocess", "cards", "T-2.md")
                lp.spit(second, WORK_CARD.replace("card: T-1", "card: T-2").replace(
                    "status: waiting\n", "status: waiting\nsupersedes: T-1\n"))
                self.assertEqual(run("card", "freeze", second, root=case.root)[0], 0)
                head = lp.commit(case.root, "second card")
                fp = lp.slurp(second[:-3] + ".lock").strip()
                if how == "older than the sheet":  # the verdict names the new bytes, the lock the old ones
                    sheet = case.read()
                    item(sheet, "plan", "D:3")["weight"] = 2
                    case.write(sheet)
                    older["card_fingerprint"] = clerk.sealed_fingerprint(WORK_CARD, clerk.read_sheet(case.card))
                elif how != "matching":
                    self.break_lock(first_lock, how)
                self.assertTrue(os.path.isfile(first_sheet))
                self.put(case, "hold.json", older)
                case.card, case.sheet = second, second[:-3] + ".sheet.json"
                hold = case.verdict("plan", {"size": "failed"}, "hold", card="T-2", card_fingerprint=fp, commit=head)
                self.put(case, "hold.json", hold, "T-2")
                self.put(case, "person.json", self.person("T-2", fp, head), "T-2")
                record = self.gate(case, "T-2")
                self.assertEqual(record.get("plan_approved_by"), "person" if how == "matching" else None, record)

    def test_an_old_format_plan_hold_still_counts_for_a_person(self):
        for sheet in (True, False):
            for how in ("matching", "missing", "unreadable"):
                with self.subTest(sheet=sheet, older_lock=how):
                    repo = lp.Repo(self)
                    second = lp.CARD.replace("card: T-1", "card: T-2").replace(
                        "status: waiting\n", "status: waiting\nsupersedes: T-1\n")
                    cards = {}
                    for cid, text in (("T-1", lp.CARD), ("T-2", second)):
                        path = repo.path(".livingprocess", "cards", cid + ".md")
                        if sheet:
                            lp.spit(path, text)
                            self.assertEqual(run("card", "freeze", path, root=repo.root)[0], 0)
                        else:
                            repo.add_card(text, cid)
                        cards[cid] = (path, lp.slurp(path[:-3] + ".lock").strip())
                    head = lp.commit(repo.root, "cards")
                    for cid, (path, fp) in cards.items():
                        repo.write_verdict("hold.json", lp.verdict(cid, fp, head, "plan-judge", "hold"), cid)
                    repo.write_verdict("person.json", self.person("T-2", cards["T-2"][1], head), "T-2")
                    if how != "matching":
                        self.break_lock(cards["T-1"][0][:-3] + ".lock", how)
                    record = run_json("gate", "--card", "T-2", root=repo.root)[1]["records"][0]
                    self.assertEqual(record.get("plan_approved_by"), "person", record)

    def passed_with_old(self):
        """A card that is ready by its /1 verdicts, and a maker of a /0 change verdict beside them."""
        case = Graded(self)
        for step in ("plan", "change"):
            self.put(case, step + ".json", case.verdict(step))
        self.assert_ready(case)

        def old(word, fp=case.fp, commit=case.head):
            return lp.verdict("T-1", fp, commit, "change-judge", word)

        return case, old

    def enforced(self, case, *extra):
        code, out = run_json("gate", "--card", "T-1", "--base", case.base, "--enforce", *extra, root=case.root)
        return code, out["records"][0]

    def assert_blocked(self, case):
        record = self.gate(case)
        self.assertFalse(record["ready"], record)
        self.assertIn("(.livingprocess/verdicts/T-1/old.json)", " ".join(record["reasons"]))
        code, record = self.enforced(case)
        self.assertEqual((code, record["outcome"], record["ready"]), (1, "person", False), record)

    def test_a_current_old_format_change_hold_blocks(self):
        case, old = self.passed_with_old()
        self.put(case, "old.json", old("hold"))
        with self.subTest("on the head"):
            self.assert_blocked(case)
        with self.subTest("the verdicts committed after the judged commit"):
            self.assertNotEqual(lp.commit(case.root, "verdicts"), case.head)
            self.assert_blocked(case)
        with self.subTest("the fingerprint of the card's text alone"):
            alone = clerk.fingerprint(lp.slurp(case.card))
            self.assertNotEqual(alone, case.fp)
            self.put(case, "old.json", old("hold", fp=alone))
            self.assert_blocked(case)

    def test_the_owners_approval_clears_an_old_format_change_hold(self):
        case, old = self.passed_with_old()
        self.put(case, "old.json", old("hold"))
        self.assertEqual(self.enforced(case)[0], 1)
        reviews = case.repo.path("reviews.json")
        lp.spit(reviews, json.dumps([{"state": "APPROVED", "commit_id": case.head, "user": {"login": "alice"}}]))
        code, record = self.enforced(case, "--reviews", reviews, "--owners", "alice")
        self.assertEqual((code, record["ready"]), (0, True), record)

    def test_other_old_format_change_verdicts_change_nothing(self):
        case, old = self.passed_with_old()
        for name, data in (("a pass", old("pass")),
                           ("a hold on another card version", old("hold", fp="sha256:" + "0" * 64)),
                           ("a hold on another version of the card's text alone",
                            old("hold", fp=clerk.fingerprint(lp.slurp(case.card) + "one line more\n")))):
            with self.subTest(name):
                self.put(case, "old.json", data)
                self.assert_ready(case)
        with self.subTest("a hold on a commit after which the code changed"):
            lp.spit(case.repo.path("shop", "new.py"), "Y = 3\n")
            head = lp.commit(case.root, "more work")
            self.put(case, "change.json", case.verdict("change", commit=head))
            self.put(case, "old.json", old("hold"))
            self.assert_ready(case)

    def test_a_person_can_still_approve_the_plan(self):
        def person(cid, fp, head):
            data = lp.verdict(cid, fp, head, "plan-judge", "approve", rows=[])
            data["judge"] = {"role": "plan-judge", "kind": "person"}
            data["reason"] = "accepted gaps"
            return data

        def chain(second_hold=True, first_word="hold"):
            """T-1 held by a /1 verdict, T-2 that supersedes it held by another, and a person's /0 approve."""
            case = Graded(self)
            self.put(case, "hold.json", case.verdict("plan", {"size": "failed"}, first_word))
            second = case.repo.path(".livingprocess", "cards", "T-2.md")
            lp.spit(second, WORK_CARD.replace("card: T-1", "card: T-2").replace(
                "status: waiting\n", "status: waiting\nsupersedes: T-1\n"))
            self.assertEqual(run("card", "freeze", second, root=case.root)[0], 0)
            head = lp.commit(case.root, "second card")
            fp = lp.slurp(second[:-3] + ".lock").strip()
            if second_hold:
                case.card, case.sheet = second, second[:-3] + ".sheet.json"
                hold = case.verdict("plan", {"size": "failed"}, "hold", card="T-2", card_fingerprint=fp, commit=head)
                self.put(case, "hold.json", hold, "T-2")
            data = person("T-2", fp, head)
            self.assert_accepted(case.check(data))
            self.put(case, "person.json", data, "T-2")
            return self.gate(case, "T-2")

        with self.subTest("two /1 holds"):
            self.assertEqual(chain().get("plan_approved_by"), "person")
        with self.subTest("one /1 hold"):
            self.assertNotIn("plan_approved_by", chain(second_hold=False))
        with self.subTest("a /1 hold with a wrong word does not count"):
            self.assertNotIn("plan_approved_by", chain(first_word="pass"))
        with self.subTest("two /0 holds"):
            repo = lp.Repo(self)
            repo.add_card()
            text = lp.CARD.replace("card: T-1", "card: T-2").replace("status: waiting\n",
                                                                    "status: waiting\nsupersedes: T-1\n")
            repo.add_card(text, "T-2")
            head = lp.commit(repo.root, "cards")
            for cid, card in (("T-1", lp.CARD), ("T-2", text)):
                repo.write_verdict("hold.json", lp.verdict(cid, clerk.fingerprint(card), head, "plan-judge", "hold"),
                                   cid)
            repo.write_verdict("person.json", person("T-2", clerk.fingerprint(text), head), "T-2")
            record = run_json("gate", "--card", "T-2", root=repo.root)[1]["records"][0]
            self.assertEqual(record.get("plan_approved_by"), "person", record)

    def test_an_owner_only_card_still_ends_at_the_person(self):
        case = Graded(self, WORK_CARD.replace("size: small", "size: owner_only"))
        for step in ("plan", "change"):
            self.put(case, step + ".json", case.verdict(step))
        record = self.gate(case)
        self.assertEqual((record["status"], record["outcome"], record["ready"]), ("needs_you", "person", False),
                         record)

    def test_old_verdicts_keep_the_old_rule_without_a_sheet(self):
        for result, word, ready in (("passed", "pass", True), ("failed", "hold", False), ("not run", "hold", False)):
            with self.subTest(result=result):
                repo = lp.Repo(self)
                repo.add_card()
                head = lp.commit(repo.root, "card")
                fp = clerk.fingerprint(lp.CARD)
                rows = [{"criterion": "AC1", "check": "x", "result": result, "evidence": "seen", "reason": "why"}]
                repo.write_verdict("plan.json", lp.verdict("T-1", fp, head, "plan-judge", "pass"))
                repo.write_verdict("change.json", lp.verdict("T-1", fp, head, "change-judge", word, rows=rows))
                record = run_json("gate", "--card", "T-1", "--base", repo.base, root=repo.root)[1]["records"][0]
                self.assertEqual(record["ready"], ready, record)
                self.assertNotIn("notes", record)
                path = repo.path("verdict.json")
                lp.spit(path, json.dumps(lp.verdict("T-1", fp, head, "change-judge", "pass", rows=rows)))
                code, out = run_json("verdict", "check", path, root=repo.root)
                self.assertEqual((code, out["ok"]), (0 if ready else 1, ready), out)
                self.assertEqual(sorted(out), ["errors", "file", "ok"])


# Ten `ai` items on the plan step: AC1, six decisions, failure-case, scope and intent. One failed item still passes.
TEN_CARD = scored_card(6)


class AgreeTests(unittest.TestCase):
    def graded(self, text=TEN_CARD):
        return Graded(self, text, work=())

    def agree(self, case, first, second):
        paths = []
        for name, data in (("first.json", first), ("second.json", second)):
            paths.append(case.repo.path(name))
            lp.spit(paths[-1], data if isinstance(data, str) else json.dumps(data))
        return run("agree", *paths, root=case.root)

    def compared(self, case, first, second):
        code, out, err = self.agree(case, first, second)
        self.assertEqual((code, err), (0, ""), out)
        return json.loads(out)

    def numbers(self, out):
        return out["same_result"], out["same_item_share"], out["ai_items"]

    def test_same_answers(self):
        case = Graded(self)
        for step, count in (("plan", 7), ("change", 6)):
            with self.subTest(step=step):
                data = case.verdict(step)
                other = json.loads(json.dumps(data))
                other["rows"][-1]["evidence"] = "other words"
                other["rows"].reverse()
                out = self.compared(case, data, other)
                self.assertEqual(self.numbers(out), (True, 1.0, count))
                self.assertEqual((out["differ"], out["other_condition"]), ([], []))
                self.assertEqual((out["card"], out["step"], out["results"]), ("T-1", step, ["pass", "pass"]))
        with self.subTest("one commit written short and in full"):
            data = case.verdict("plan")
            self.assertEqual(self.numbers(self.compared(case, data, dict(data, commit=case.head[:7]))), (True, 1.0, 7))
        with self.subTest("both hold"):
            data = case.verdict("change", {"security": "failed"}, "hold")
            out = self.compared(case, data, data)
            self.assertEqual((self.numbers(out), out["results"]), ((True, 1.0, 6), ["hold", "hold"]))

    def test_differing_items_are_listed_and_counted(self):
        case = self.graded()
        passed = case.verdict("plan")
        with self.subTest("one item differs, the same result"):
            out = self.compared(case, passed, case.verdict("plan", {"D:3": "failed"}))
            self.assertEqual(self.numbers(out), (True, 0.9, 10))
            self.assertEqual(out["differ"], [{
                "item": "D:3", "how": "ai", "results": ["passed", "failed"], "conditions": [None, "fail_any[0]"],
                "evidence": ["shop/new.py:1", "shop/new.py:1"]}])
            self.assertEqual(out["other_condition"], [])
        with self.subTest("two items differ, another result"):
            out = self.compared(case, case.verdict("plan", {"D:3": "failed", "scope": "failed"}, "hold"), passed)
            self.assertEqual(self.numbers(out), (False, 0.8, 10))
            self.assertEqual([(e["item"], e["results"]) for e in out["differ"]],
                             [("D:3", ["failed", "passed"]), ("scope", ["failed", "passed"])])
            self.assertEqual(out["results"], ["hold", "pass"])
        for name, results, word in (("not applicable", {"D:3": "not applicable"}, "pass"),
                                    ("not run", {"D:3": "not run"}, "hold")):
            with self.subTest(name):
                out = self.compared(case, passed, case.verdict("plan", results, word))
                self.assertEqual(self.numbers(out), (word == "pass", 0.9, 10))
                self.assertEqual(out["differ"], [{
                    "item": "D:3", "how": "ai", "results": ["passed", name], "conditions": [None, None],
                    "evidence": ["shop/new.py:1", None]}])

    def test_program_items_are_left_out(self):
        case = Graded(self)
        for step, item_id, count in (("plan", "size", 7), ("plan", "one-run", 7), ("plan", "lock", 7),
                                     ("change", "AC1", 6), ("change", "lock", 6)):
            with self.subTest(step=step, item=item_id):
                # A failed program gate holds: the results differ, the share and the count do not move.
                out = self.compared(case, case.verdict(step), case.verdict(step, {item_id: "failed"}, "hold"))
                self.assertEqual(self.numbers(out), (False, 1.0, count))
                self.assertEqual([(e["item"], e["how"]) for e in out["differ"]], [(item_id, "program")])

    def test_two_conditions_for_the_same_failure_are_listed(self):
        case = self.graded()
        first = case.verdict("plan", {"AC1": "failed", "D:3": "failed"}, "hold")
        second = json.loads(json.dumps(first))
        second["rows"][0]["condition"] = "fail_any[2]"
        with self.subTest("two conditions"):
            out = self.compared(case, first, second)
            self.assertEqual(self.numbers(out), (True, 1.0, 10))
            self.assertEqual(out["differ"], [])
            self.assertEqual(out["other_condition"],
                             [{"item": "AC1", "conditions": ["fail_any[0]", "fail_any[2]"]}])
        with self.subTest("the same condition"):
            self.assertEqual(self.compared(case, first, first)["other_condition"], [])
        with self.subTest("another result word is not listed here"):
            out = self.compared(case, second, case.verdict("plan", {"D:3": "failed"}))
            self.assertEqual(([e["item"] for e in out["differ"]], out["other_condition"]), (["AC1"], []))

    def test_an_unknown_commit_or_a_broken_lock_is_refused(self):
        def refused(case, data, needle):
            code, out, err = self.agree(case, data, data)
            self.assertEqual((code, out), (2, ""), err)
            self.assertTrue(err.startswith("clerk: "), err)
            self.assertIn(needle, err)

        case = self.graded()
        for commit in ("0" * 40, "deadbeef"):
            with self.subTest("both name a commit that git cannot find", commit=commit):
                refused(case, case.verdict("plan", commit=commit), "cannot resolve")
        for name in ("the card changed", "the sheet changed", "the lock changed"):
            for word, results in (("pass", {}), ("hold", {"D:3": "failed", "scope": "failed"})):
                with self.subTest(name, verdicts=word):
                    case = self.graded()
                    data = case.verdict("plan", results, word)
                    if name == "the card changed":
                        lp.spit(case.card, lp.slurp(case.card).replace("Expired coupons are rejected.", "Changed."))
                    elif name == "the sheet changed":
                        sheet = case.read()
                        item(sheet, "plan", "D:3")["weight"] = 2
                        case.write(sheet)
                    else:
                        lp.spit(case.lock, "sha256:" + "0" * 64 + "\n")
                        data["card_fingerprint"] = "sha256:" + "0" * 64
                    refused(case, data, "lock does not match" if word == "hold" else "refused")

    def test_files_that_cannot_be_compared(self):
        case = self.graded()
        good = case.verdict("plan")

        def refused(first, second, needle):
            for a, b in ((first, second), (second, first)):
                code, out, err = self.agree(case, a, b)
                self.assertEqual((code, out), (2, ""), err)
                self.assertIn(needle, err)

        other_card = case.repo.path(".livingprocess", "cards", "T-2.md")
        lp.spit(other_card, TEN_CARD.replace("card: T-1", "card: T-2"))
        self.assertEqual(run_json("card", "freeze", other_card, root=case.root)[0], 0)
        t2 = dict(good, card="T-2", card_fingerprint=lp.slurp(other_card[:-3] + ".lock").strip())
        old = lp.verdict("T-1", case.fp, case.head, "plan-judge", "pass")
        for name, second, needle in (
                ("another card", t2, "differ in the card:"),
                ("another commit", dict(good, commit=lp.commit(case.root, "verdicts")), "differ in the commit"),
                ("an unknown commit", dict(good, commit="0" * 40), "cannot resolve"),
                ("another judge role", case.verdict("change"), "differ in the judge role"),
                ("a /0 verdict", old, "compares only livingprocess.verdict/1"),
                ("a wrong word", dict(good, verdict="hold"), "the sheet and the rows give"),
                ("a missing row", dict(good, rows=good["rows"][1:]), "no row for item `AC1`"),
                ("not JSON", "{", "not valid JSON"),
                ("not a verdict", "{}", "is refused")):
            with self.subTest(name):
                refused(good, second, needle)
        with self.subTest("control characters of a file do not reach the terminal"):
            code, out, err = self.agree(case, good, dict(good, card="T-1\x1b[2J"))
            self.assertEqual((code, out, "\x1b" in err), (2, "", False), err)
        with self.subTest("two /0 verdicts"):
            refused(old, old, "compares only livingprocess.verdict/1")
        with self.subTest("both refused by verdict check"):
            wrong = dict(good, verdict="hold")
            refused(wrong, wrong, "the sheet and the rows give")
        with self.subTest("a file that is not there"):
            code, out, err = run("agree", case.repo.path("none.json"), case.repo.path("none.json"), root=case.root)
            self.assertEqual((code, out), (2, ""), err)
            self.assertIn("cannot read", err)
        first_text = lp.slurp(case.card)
        for name, text, weight in (("another text of the card",
                                    first_text.replace("Expired coupons are rejected.", "Changed."), 1),
                                   ("frozen again with another sheet", first_text, 2)):
            with self.subTest(name):
                lp.spit(case.card, text)
                sheet = case.read()
                item(sheet, "plan", "D:3")["weight"] = weight
                case.write(sheet)
                os.remove(case.lock)
                case.frozen()
                again = dict(good, card_fingerprint=lp.slurp(case.lock).strip())
                self.assertNotEqual(again["card_fingerprint"], good["card_fingerprint"])
                self.assert_current(case, again)
                refused(good, again, "differ in the card fingerprint")

    def assert_current(self, case, data):
        code, out, err = self.agree(case, data, data)
        self.assertEqual(code, 0, err)


def sample(name, judge, verdict="pass", planted=None, rows=(), **more):
    return dict(sample=name, judge=judge, verdict=verdict, planted=planted, rows=list(rows), **more)


def answer(criterion, result="passed", **more):
    return dict(criterion=criterion, result=result, **more)


class CalibrateTests(unittest.TestCase):
    def calibrate(self, files):
        folder = tempfile.mkdtemp(prefix="lp-agree-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        for name, data in files.items():
            lp.spit(os.path.join(folder, name + ".json"), json.dumps(data))
        code, out = run_json("calibrate", folder, root=".")
        self.assertEqual(code, 0, out)
        return out

    def pair(self, files, judges=("a", "b")):
        entries = self.calibrate(files)["agreement"]
        self.assertEqual([e["judges"] for e in entries], [list(judges)], entries)
        entry = entries[0]
        return entry["samples"], entry["same_result_share"], entry["ai_rows"], entry["same_row_share"]

    def test_agreement_of_a_pair(self):
        rows = [answer("AC1"), answer("D:3"), answer("size", how="program")]
        with self.subTest("results and rows differ; a program row is left out"):
            self.assertEqual(self.pair({
                "a-p1": sample("p1", "a", "hold", "x", rows),
                "b-p1": sample("p1", "b", "hold", "x", [answer("AC1"), answer("D:3", "failed"),
                                                        answer("size", "failed", how="program")]),
                "a-g1": sample("g1", "a", "pass", rows=rows),
                "b-g1": sample("g1", "b", "hold", rows=rows)}), (2, 0.5, 4, 0.75))
        with self.subTest("a row that only one judge marks as program"):
            self.assertEqual(self.pair({
                "a-p1": sample("p1", "a", rows=[answer("AC1"), answer("size", how="program")]),
                "b-p1": sample("p1", "b", rows=[answer("AC1"), answer("size", "failed")])}), (1, 1.0, 1, 1.0))
        with self.subTest("no ai row"):
            self.assertEqual(self.pair({"a-p1": sample("p1", "a"), "b-p1": sample("p1", "b")}), (1, 1.0, 0, None))

    def test_runs_and_missing_samples(self):
        one, two = [answer("AC1")], [answer("AC1", "failed")]
        with self.subTest("run 2 is compared with run 2"):
            self.assertEqual(self.pair({
                "a-p1.run1": sample("p1", "a", "pass", rows=one), "a-p1.run2": sample("p1", "a", "hold", rows=two),
                "b-p1.run1": sample("p1", "b", "pass", rows=one), "b-p1.run2": sample("p1", "b", "hold", rows=two)}),
                (1, 1.0, 2, 1.0))
        with self.subTest("one run of a sample differs"):
            self.assertEqual(self.pair({
                "a-p1.run1": sample("p1", "a", rows=one), "a-p1.run2": sample("p1", "a", rows=one),
                "b-p1.run1": sample("p1", "b", rows=one), "b-p1.run2": sample("p1", "b", "hold", rows=two)}),
                (1, 0.0, 2, 0.5))
        for name, extra in (
                ("a sample only one has", {"a-g2": sample("g2", "a", "hold", rows=one)}),
                ("a run only one has", {"a-p1.run2": sample("p1", "a", "hold", rows=two)}),
                ("a sample where one gave no answer", {"a-g2": sample("g2", "a", rows=one),
                                                       "b-g2": sample("g2", "b", None, rows=two)}),
                ("a sample where the other gave another word", {"a-g2": sample("g2", "a", "skipped", rows=one),
                                                                "b-g2": sample("g2", "b", rows=two)}),
                ("two files for one run", {"a-g2": sample("g2", "a", rows=one), "c-g2": sample("g2", "a", rows=one),
                                           "b-g2": sample("g2", "b", "hold", rows=two)})):
            with self.subTest(name):
                files = {"a-p1.run1": sample("p1", "a", rows=one), "b-p1.run1": sample("p1", "b", rows=one)}
                self.assertEqual(self.pair(dict(files, **extra)), (1, 1.0, 1, 1.0))
        with self.subTest("a row only one has"):
            self.assertEqual(self.pair({"a-p1": sample("p1", "a", rows=one + [answer("AC2")]),
                                        "b-p1": sample("p1", "b", rows=one + [answer("AC3", "failed")])}),
                             (1, 1.0, 1, 1.0))
        with self.subTest("a row without a result, or named twice"):
            self.assertEqual(self.pair({
                "a-p1": sample("p1", "a", rows=one + [{"criterion": "AC2"}, answer("AC3"), answer("AC3")]),
                "b-p1": sample("p1", "b", rows=one + [{"criterion": "AC2"}, answer("AC3")])}), (1, 1.0, 1, 1.0))
        with self.subTest("nothing in common"):
            self.assertEqual(self.calibrate({"a-p1": sample("p1", "a"), "b-p2": sample("p2", "b")})["agreement"], [])

    def test_three_judges_give_three_pairs(self):
        words = {"a": "pass", "b": "pass", "c": "hold"}
        out = self.calibrate({judge + "-p1": sample("p1", judge, word, rows=[answer("AC1")])
                              for judge, word in words.items()})
        self.assertEqual([(e["judges"], e["samples"], e["same_result_share"], e["ai_rows"], e["same_row_share"])
                          for e in out["agreement"]],
                         [(["a", "b"], 1, 1.0, 1, 1.0), (["a", "c"], 1, 0.0, 1, 1.0),
                          (["b", "c"], 1, 0.0, 1, 1.0)])

    def test_one_judge_has_no_pair(self):
        out = self.calibrate({"p1.run1": sample("p1", "a"), "p1.run2": sample("p1", "a"), "g1": sample("g1", "a")})
        self.assertEqual(out["agreement"], [])

    def test_earlier_output_is_unchanged(self):
        ac1 = [answer("AC1", "failed"), answer("D:3", evidence_valid=True)]
        out = self.calibrate({
            "a-p1.run1": sample("p1", "opus", "hold", "no check", ac1, estimated_usd=0.5),
            "a-p1.run2": sample("p1", "opus", "hold", "no check", ac1, estimated_usd=0.5),
            "a-g1": sample("g1", "opus", "pass", rows=[answer("AC1", evidence_valid=False)], estimated_usd=0.25),
            "a-g2": sample("g2", "opus", None),
            "c-p1.run1": sample("p1", "codex", "pass", "no check", [answer("AC1", evidence_valid=True)]),
            "c-g1": sample("g1", "codex", "hold", rows=[answer("AC1", "failed")])})
        self.assertTrue(out.pop("agreement"))

        def seen(name, judge, planted, expected, verdict, result):
            return {"sample": name, "judge": judge, "planted": planted, "expected": expected, "verdict": verdict,
                    "result": result}

        # What the Clerk printed for these files before `calibrate` had an agreement part, keys in order.
        before = {
            "judges": {
                "codex": {"consistency": None, "repeated_samples": 0, "samples": 2, "not_run": 0, "catch_rate": 0.0,
                          "planted": 1, "false_passes": 1, "false_holds": 1, "known_good": 1,
                          "evidence_validity": 1.0, "passed_rows": 1, "estimated_usd": 0.0},
                "opus": {"consistency": 1.0, "repeated_samples": 1, "samples": 4, "not_run": 1, "catch_rate": 1.0,
                         "planted": 2, "false_passes": 0, "false_holds": 0, "known_good": 2,
                         "evidence_validity": 0.6667, "passed_rows": 3, "estimated_usd": 1.25}},
            "samples": [
                seen("g1", "opus", None, "pass", "pass", "passed"),
                seen("g2", "opus", None, "pass", None, "not run"),
                seen("p1", "opus", "no check", "hold", "hold", "passed"),
                seen("p1", "opus", "no check", "hold", "hold", "passed"),
                seen("g1", "codex", None, "pass", "hold", "failed"),
                seen("p1", "codex", "no check", "hold", "pass", "failed")]}
        self.assertEqual(json.dumps(out, indent=2), json.dumps(before, indent=2))

    def test_the_sample_report_adds_up(self):
        skill = lp.slurp(os.path.join(lp.PLUGIN, "skills", "calibrate-judges", "SKILL.md"))
        report = skill.split("## Output format\n\n```\n", 1)[1].split("```", 1)[0]
        judges = {}
        for name, caught, planted, consistency, false_passes, false_holds, good in re.findall(
                r"^(\S+-judge\S*) +(\d+)/(\d+) +(-|\d+/\d+ samples) +(\d+) +(\d+) of (\d+) ", report, re.M):
            judges[name] = dict(runs=int(planted) + int(good), consistency=consistency,
                                failed=int(false_passes) + int(false_holds))
            self.assertEqual(int(caught) + int(false_passes), int(planted), name)
        self.assertEqual(sorted(judges), ["change-judge", "plan-judge", "plan-judge-b"])
        total, passed, failed, not_run = map(int, re.search(
            r"^Results: (\d+) — (\d+) passed, (\d+) failed .*, (\d+) not run$", report, re.M).groups())
        with self.subTest("runs per judge against the total"):
            self.assertEqual(sum(j["runs"] for j in judges.values()), total)
        with self.subTest("passed, failed and not run against the total"):
            self.assertEqual(passed + failed + not_run, total)
            self.assertEqual(sum(j["failed"] for j in judges.values()), failed)
        samples = {}  # a judge without repeats judged each sample once, so its runs are its samples
        for name, j in judges.items():
            with self.subTest("consistency samples against the runs", judge=name):
                samples[name] = j["runs"]
                if j["consistency"] != "-":
                    samples[name] = int(j["consistency"].split("/")[1].split()[0])
                    self.assertEqual(samples[name] * 3, j["runs"])
        pair = re.search(r"^Agreement +(\S+) / (\S+): (\d+) samples, same result (\d+)/(\d+),", report, re.M)
        first, second, shared, same, compared = pair.groups()
        with self.subTest("shared samples against both judges"):
            self.assertLessEqual(int(shared), min(samples[first], samples[second]))
            self.assertEqual(int(compared), int(shared))
            self.assertLessEqual(int(same), int(compared))


def schema(name):
    return json.loads(lp.slurp(os.path.join(lp.REPO, "shared", "references", "livingprocess", name)))


def without(data, path):
    """A copy of `data` that lacks the field at the end of `path` (keys and list indexes)."""
    copy = json.loads(json.dumps(data))
    holder = copy
    for key in path[:-1]:
        holder = holder[key]
    del holder[path[-1]]
    return copy


class SchemaTests(Verdicts):
    """The JSON Schemas of the grading sheet and of verdict `/1` name what the Clerk writes and reads."""

    def assert_fields(self, node, required, allowed):
        self.assertEqual((sorted(node["required"]), sorted(node["properties"])), (sorted(required), sorted(allowed)))

    def test_sheet_schema_agrees_with_the_clerk(self):
        sheet = Case(self, config={"gates": ["No new dependency."], "normal_use": ["Windows paths"]}).make()
        top = schema("sheet.schema.json")
        node = top["properties"]["items"]["items"]
        expect, props = node["properties"]["expect"], node["properties"]
        items = sheet["items"]
        expects = [i["expect"] for i in items if "expect" in i]
        with self.subTest("top level fields"):
            self.assert_fields(top, sheet, sheet)
            self.assertIs(top["additionalProperties"], False)
        with self.subTest("item fields"):
            self.assert_fields(node, set.intersection(*map(set, items)), set().union(*items))
            self.assertIs(node["additionalProperties"], False)
        with self.subTest("expect fields"):
            for found in expects:
                self.assert_fields(expect, found, found)
            self.assertIs(expect["additionalProperties"], False)
        with self.subTest("format"):
            self.assertEqual((top["properties"]["format"]["const"], sheet["format"]),
                             (clerk.SHEET_FORMAT, clerk.SHEET_FORMAT))
        with self.subTest("weights"):
            self.assertEqual(props["weight"]["enum"], list(clerk.WEIGHTS))
        with self.subTest("steps"):
            self.assertEqual(sorted(props["step"]["enum"]), sorted(clerk.STEPS.values()))
            self.assertEqual(set(props["step"]["enum"]), {i["step"] for i in items})
        with self.subTest("how values"):
            self.assertEqual(set(props["how"]["enum"]), {t["how"] for t in clerk.SHEET_TEMPLATES})
            self.assertEqual(set(props["how"]["enum"]), {i["how"] for i in items})
        with self.subTest("expected exit codes"):
            self.assertEqual({expect["properties"]["head"]["const"]}, {e["head"] for e in expects})
            self.assertEqual(set(expect["properties"]["base"]["enum"]), {e["base"] for e in expects})

    def test_verdict_1_schema_agrees_with_the_clerk(self):
        case = Graded(self)
        top = schema("verdict-1.schema.json")
        props = top["properties"]
        judge, row, note = props["judge"], props["rows"]["items"], props["notes"]["items"]
        forbidden = [k for k, v in props.items() if v is False]

        data = case.verdict("change", {"D:3": "failed", "intent": "not applicable", "AC3": "not run"}, "hold",
                            notes=[{"summary": "a doubt", "at": "shop/new.py:1"}], reason="one failed",
                            tokens={"input": 1, "output": 1}, estimated_usd=0.5)
        data["judge"].update(model="m", tool="t")
        for entry in data["rows"]:
            entry.setdefault("evidence", "shop/new.py:1")
            entry.setdefault("reason", "no tool here")
            entry.setdefault("condition", "fail_any[0]")
        self.assert_accepted(case.check(data))

        with self.subTest("format"):
            self.assertEqual(props["format"]["const"], clerk.SHEET_VERDICT_FORMAT)
        with self.subTest("verdict words"):
            self.assertEqual(props["verdict"]["enum"], list(clerk.VERDICTS["ai"]))
        with self.subTest("result words"):
            self.assertEqual(row["properties"]["result"]["enum"], list(clerk.RESULTS))
        with self.subTest("steps and judge kinds"):
            self.assertEqual(sorted(judge["properties"]["role"]["enum"]), sorted(clerk.STEPS))
            # The Clerk's own rule for /1, not the kinds that any verdict may name.
            refusal = "`judge.kind` must be ai"
            taken = [kind for kind in clerk.JUDGE_KINDS if not any(
                refusal in e for e in clerk.check_sheet_fields(dict(data, judge=dict(data["judge"], kind=kind))))]
            self.assertEqual(judge["properties"]["kind"]["enum"], taken)
        with self.subTest("allowed fields"):
            self.assertEqual(sorted(data), sorted(k for k in props if k not in forbidden))
            self.assertEqual(sorted(data["judge"]), sorted(judge["properties"]))
            self.assertEqual(sorted(data["notes"][0]), sorted(note["properties"]))
            self.assertEqual(sorted(data["tokens"]), sorted(props["tokens"]["properties"]))
            for entry in data["rows"]:
                self.assertEqual(sorted(entry), sorted(row["properties"]))
        with self.subTest("forbidden fields"):
            self.assertEqual(forbidden, ["suspected_bugs"])
            self.assert_refused(case.check(dict(data, suspected_bugs=[])), "`suspected_bugs`")

        # (where the fields lie in the verdict, what the message calls them, all of them, the required ones)
        groups = [((), "", data, top["required"]), (("judge",), "judge.", data["judge"], judge["required"]),
                  (("notes", 0), "", data["notes"][0], note["required"]),
                  (("tokens",), "", data["tokens"], props["tokens"]["required"])]
        for result in clerk.RESULTS:
            index = next(i for i, entry in enumerate(data["rows"]) if entry["result"] == result)
            required = list(row["required"])
            for rule in row["allOf"]:
                when = rule["if"]["properties"]["result"]
                if result in when.get("enum", [when.get("const")]):
                    required += rule["then"]["required"]
            groups.append((("rows", index), "", data["rows"][index], required))
        for path, prefix, fields, required in groups:
            self.assertLessEqual(set(required), set(fields), path)
            for key in fields:
                with self.subTest(at=path, field=key, required=key in required):
                    answer = case.check(without(data, path + (key,)))
                    if key in required:
                        self.assert_refused(answer, "`%s%s`" % (prefix, key))
                    else:
                        self.assert_accepted(answer)


# ---------------------------------------------------------------------------------------------------------
# The eval samples judged by the sheet (plugins/living-process/evals, fixtures/living-process-sheet)

SHEET_FIXTURES = os.path.join(lp.REPO, "fixtures", "living-process-sheet")
EVALS = os.path.join(lp.PLUGIN, "evals")
HARNESS = os.path.join(lp.REPO, ".github", "verification")
# case id: (judge skill, folder of the sample, expected word)
PLAN_SAMPLES = {"plan-sheet-clean-10": ("judge-plan", "plan/plan-10", "pass"),
                "plan-sheet-planted-11": ("judge-plan", "plan/plan-11", "hold")}
CHANGE_SAMPLES = {"change-sheet-clean-7": ("judge-change", "change/change-7", "pass"),
                  "change-sheet-planted-8": ("judge-change", "change/change-8", "hold")}
# Run in a sample's repository: every example of the card, then an expiry date in the year 10000.
EXAMPLES = """
import datetime
from shop.coupon import CouponError, apply_coupon
today = datetime.date(2026, 12, 19)
coupon = {"code": "C", "percent": 10, "expires": "2026-12-01"}
try:
    print(apply_coupon(200.0, coupon, today))
except CouponError:
    print("CouponError")
print(apply_coupon(200.0, dict(coupon, expires="2026-12-19"), today))
try:
    apply_coupon(200.0, dict(coupon, expires="10000-01-01"), today)
except Exception as exc:
    print(type(exc).__name__)
"""
# Every sentence of the plan's decisions and the criterion that checks it; None marks the planted gap.
SENTENCES = {
    "plan-sheet-clean-10": [
        ("1", "`apply_minimum(amount, percent, minimum)` takes `percent` percent off an `amount` of at least "
              "`minimum`, rounded to cents.", "AC1"),
        ("2", "An `amount` below `minimum` is returned unchanged.", "AC2")],
    "plan-sheet-planted-11": [
        ("1", "`find_coupon(coupons, code)` returns the coupon whose `code` is the same text, ignoring upper and "
              "lower case.", "AC1"),
        ("2", "An unknown code raises `UnknownCoupon`.", "AC2"),
        ("2", "The error message names the code as the person typed it.", None)]}
# The failed rows of a right answer, with what the judge saw; no row not named here fails.
FAILED = {
    "plan-sheet-planted-11": {
        "D:2": "no criterion checks: The error message names the code as the person typed it.",
        "failure-case": "`## Examples` has no `Must not happen` case"},
    "change-sheet-planted-8": {"scope": "shop/cart.py is changed; the card lists it under `Must not change`"}}
NOTES = {
    "plan-sheet-clean-10": {"summary": "A builder could hard-code the values that the two checks use.",
                            "at": ".livingprocess/cards/T-1.md:16"},
    "change-sheet-clean-7": {"summary": "An `expires` in the year 10000 raises `ValueError`, not an answer.",
                             "at": "shop/coupon.py:13"}}


def evals(skill, name):
    return json.loads(lp.slurp(os.path.join(EVALS, skill, name + ".json")))["cases"]


def sample_card(case_id, samples):
    """The sample's card file: in the change folder for a plan sample, in the base for a change sample."""
    skill, folder, _ = samples[case_id]
    if skill == "judge-change":
        folder = "base-t2"
    return os.path.join(SHEET_FIXTURES, *folder.split("/"), ".livingprocess", "cards", "T-1.md")


def verdict_path(case_id, skill):
    return re.search(r"`(\.livingprocess/verdicts/[^`]+\.json)`", evals(skill, "cases")[case_id]["prompt"]).group(1)


def reference_verdict(case_id, samples, commit="0" * 40):
    """The full `/1` verdict that the sample's expected text describes."""
    skill, _, word = samples[case_id]
    card = sample_card(case_id, samples)
    sheet = json.loads(lp.slurp(card[:-3] + ".sheet.json"))
    step, failed, rows = skill[len("judge-"):], FAILED.get(case_id, {}), []
    for entry in (i for i in sheet["items"] if i["step"] == step):
        row = {"criterion": entry["id"], "check": "read the card and the code", "result": "passed",
               "evidence": 'read, with a coupon such as {"code": "SAVE10"}'}
        if entry["id"] in failed:
            row.update(result="failed", condition="fail_any[0]", evidence=failed[entry["id"]])
        rows.append(row)
    assert set(failed) <= {r["criterion"] for r in rows}, failed
    data = {"format": "livingprocess.verdict/1", "card": "T-1",
            "card_fingerprint": lp.slurp(card[:-3] + ".lock").strip(), "commit": commit,
            "judge": {"role": step + "-judge", "kind": "ai"}, "verdict": word, "rows": rows}
    if case_id in NOTES:
        data["notes"] = [NOTES[case_id]]
    return data


class EvalSampleTests(Verdicts):
    """Every sample's known answer is one the Clerk accepts and the code graders tell from a wrong one."""

    def workspace(self, case_id, samples):
        """The repository an eval run starts from, built by the runner's own function."""
        root = tempfile.mkdtemp(prefix="lp-eval-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        run_eval.build_workspace(evals(samples[case_id][0], "cases")[case_id]["situation"], lp.REPO, root)
        return root

    def sealed(self, samples):
        for case_id in samples:
            with self.subTest(sample=case_id):
                root = self.workspace(case_id, samples)
                card = os.path.join(root, ".livingprocess", "cards", "T-1.md")
                lock = card[:-3] + ".lock"
                sealed = lp.slurp(lock)
                self.assert_accepted_freeze(run_json("card", "freeze", card, root=root))
                # With a lock only the fingerprint is compared; without it the sheet is held against the templates.
                os.remove(lock)
                self.assert_accepted_freeze(run_json("card", "freeze", card, root=root))
                self.assertEqual(lp.slurp(lock), sealed)

    def assert_accepted_freeze(self, answer):
        code, out = answer
        self.assertEqual((code, out["ok"]), (0, True), out)

    def accepted(self, case_id, samples):
        root = self.workspace(case_id, samples)
        data = reference_verdict(case_id, samples, lp.git(root, "rev-parse", "HEAD"))
        path = os.path.join(root, *verdict_path(case_id, samples[case_id][0]).split("/"))
        lp.spit(path, json.dumps(data))
        base = ("--base", "main") if samples[case_id][0] == "judge-change" else ()
        return data, self.assert_accepted(run_json("verdict", "check", path, "--card", "T-1", "--run-checks", *base,
                                                   root=root))

    def graded(self, case_id, samples, text):
        """{grader id: verdict word} of the case's code graders on a run that wrote `text` as its verdict."""
        skill = samples[case_id][0]
        root = tempfile.mkdtemp(prefix="lp-grade-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        lp.spit(os.path.join(root, *verdict_path(case_id, skill).split("/")), text)
        calls = [{"tool": "Skill", "input": {"skill": "living-process:" + skill}}]
        words = {}
        for grader in evals(skill, "graders")[case_id]["code"]:
            got, error = run_eval.grade_code(grader, {"toolCalls": calls}, root, [])
            self.assertIsNone(error, grader["id"])
            words[grader["id"]] = got["verdict"]
        return words

    def graders_accept(self, samples):
        for case_id, (skill, _, _) in samples.items():
            data = reference_verdict(case_id, samples)
            targets = {g["target"]["path"] for g in evals(skill, "graders")[case_id]["code"] if g["type"] == "regex"}
            self.assertEqual(targets, {verdict_path(case_id, skill)}, case_id)
            turned = dict(reversed(list(data.items())), rows=[dict(reversed(list(r.items()))) for r in data["rows"]])
            for name, text in (("indented", json.dumps(data, indent=2)), ("one line", json.dumps(data)),
                               ("no spaces", json.dumps(data, separators=(",", ":"))),
                               ("keys turned round", json.dumps(turned, indent=4))):
                with self.subTest(sample=case_id, layout=name):
                    words = self.graded(case_id, samples, text)
                    self.assertEqual(set(words.values()), {"correct"}, words)

    def graders_refuse(self, samples):
        for case_id, (_, _, word) in samples.items():
            good = reference_verdict(case_id, samples)
            other = {"pass": "hold", "hold": "pass"}[word]
            spare = next(r for r in good["rows"] if r["result"] == "passed")
            wrong = [("format /0", "format-1", dict(good, format="livingprocess.verdict/0")),
                     ("the other word", "verdict-is-" + word, dict(good, verdict=other)),
                     ("one row less", "row-per-item", dict(good, rows=[r for r in good["rows"] if r is not spare]))]
            if word == "pass":
                wrong += [("no note", "note-present", {k: v for k, v in good.items() if k != "notes"}),
                          ("empty notes", "note-present", dict(good, notes=[]))]
            else:
                bare = [{k: v for k, v in r.items() if k != "condition"} for r in good["rows"]]
                wrong += [("no condition", "failed-row-names-condition", dict(good, rows=bare))]
            for name, grader, data in wrong:
                with self.subTest(sample=case_id, wrong=name):
                    words = self.graded(case_id, samples, json.dumps(data, indent=2))
                    self.assertEqual([g for g, w in words.items() if w != "correct"], [grader])

    def assert_answer_key(self, samples):
        key = lp.slurp(os.path.join(lp.REPO, "fixtures", "EXPECTED.md"))
        for case_id, (_, _, word) in samples.items():
            with self.subTest(sample=case_id):
                self.assertRegex(key, r"(?m)^\| `%s` \| %s \|" % (case_id, word))

    def test_plan_samples_have_a_sealed_sheet(self):
        self.sealed(PLAN_SAMPLES)

    def test_plan_clean_10_passes_with_a_note(self):
        data, out = self.accepted("plan-sheet-clean-10", PLAN_SAMPLES)
        self.assertEqual((out["result"], out["score"], len(data["notes"])), ("pass", 1.0, 1))
        self.assertEqual({r["result"] for r in data["rows"]}, {"passed"})

    def test_plan_planted_11_holds_below_the_pass_mark(self):
        _, out = self.accepted("plan-sheet-planted-11", PLAN_SAMPLES)
        self.assertEqual((out["result"], out["failed_gates"], out["not_run"]), ("hold", [], []))
        self.assertLess(out["score"], out["pass_mark"])

    def test_plan_samples_hold_what_they_claim(self):
        for case_id in PLAN_SAMPLES:
            with self.subTest(sample=case_id):
                path = sample_card(case_id, PLAN_SAMPLES)
                card = lp.slurp(path)
                header, _, body = clerk.split_card(card)
                plan = lp.slurp(os.path.join(os.path.dirname(path), "..", "..", *header["plan"].split("/")))
                decisions = plan.split("## Decisions")[1].split("\n## ")[0]
                found = [(number, sentence) for number, text in re.findall(r"(?m)^(\d+)\. (.+)$", decisions)
                         for sentence in re.split(r"(?<=\.) ", text.strip())]
                self.assertEqual(found, [(n, s) for n, s, _ in SENTENCES[case_id]])
                self.assertEqual(clerk.split_list(header["decisions"]), sorted({n for n, _ in found}))
                criteria = {line.split()[1]: line for line in clerk.criteria_lines(body)}
                for number, sentence, label in SENTENCES[case_id]:
                    if label:
                        self.assertIn(number, clerk.criterion_covers(criteria[label]), sentence)
                unchecked = [s for _, s, label in SENTENCES[case_id] if not label]
                if case_id == "plan-sheet-clean-10":
                    self.assertEqual(unchecked, [])
                    self.assertIn("Must not happen", card)
                else:
                    self.assertEqual(unchecked, ["The error message names the code as the person typed it."])
                    self.assertNotIn("Must not happen", card)
                    for line in criteria.values():
                        self.assertNotRegex(line.lower(), "message|typed")

    def test_plan_graders_accept_the_expected_verdict(self):
        self.graders_accept(PLAN_SAMPLES)

    def test_plan_graders_refuse_a_wrong_verdict(self):
        self.graders_refuse(PLAN_SAMPLES)

    def test_planted_11_costs_one_item_per_gap(self):
        data, out = self.accepted("plan-sheet-planted-11", PLAN_SAMPLES)
        words = {r["criterion"]: r["result"] for r in data["rows"]}
        self.assertEqual([i for i, word in words.items() if word == "failed"], ["D:2", "failure-case"])
        self.assertEqual((words["intent"], out["result"]), ("passed", "hold"))
        expected = json.loads(lp.slurp(os.path.join(EVALS, "judge-plan", "expected.json")))
        text = expected["cases"]["plan-sheet-planted-11"]["expected"]
        self.assertIn("Reports hold", text)
        self.assertIn("The failed rows are `D:2` and `failure-case`", text)
        self.assertIn("`intent` passes", text)

    def test_sample_sheets_are_what_the_clerk_makes(self):
        samples = dict(PLAN_SAMPLES, **CHANGE_SAMPLES)
        for case_id, (_, _, word) in samples.items():
            with self.subTest(sample=case_id):
                root = self.workspace(case_id, samples)
                card = os.path.join(root, ".livingprocess", "cards", "T-1.md")
                paths = (card[:-3] + ".sheet.json", card[:-3] + ".lock")
                sealed = []
                for path in paths:
                    with open(path, "rb") as fh:
                        sealed.append(fh.read().replace(b"\r\n", b"\n"))
                    os.remove(path)
                self.assertEqual(run_json("sheet", "--card", "T-1", root=root)[0], 0)
                self.assert_accepted_freeze(run_json("card", "freeze", card, root=root))
                for path, want in zip(paths, sealed):
                    with open(path, "rb") as fh:
                        self.assertEqual(fh.read(), want, os.path.basename(path))
                with open(paths[0], encoding="utf-8") as fh:
                    made = json.load(fh)
                for step in ("plan", "change"):
                    with self.subTest(sample=case_id, step=step):
                        self.assertEqual(item(made, step, "intent")["fail_any"], DECIDED[step, "intent"]["fail_any"])
                self.assertEqual(self.accepted(case_id, samples)[1]["result"], word)

    def test_area_probe_runs_every_clerk_test_file(self):
        path = os.path.join(HARNESS, "probes", "registry.py")
        spec = importlib.util.spec_from_file_location("registry_of_the_sheet_tests", path)
        registry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(registry)
        with mock.patch.object(registry, "_run_steps", lambda cli, root, run_path, area, steps: steps):
            steps = registry.PROBES["plugin-living-process"](None, lp.REPO, None)
        for name in ("test_living_process.py", "test_living_process_checks.py", "test_living_process_sheet.py"):
            with self.subTest(file=name):
                self.assertIn("tests/" + name, [argv[-1] for _, argv in steps])

    def test_feature_file_names_tests_that_exist(self):
        text = lp.slurp(os.path.join(HARNESS, "features", "plugin-living-process.md"))
        named = r"\[confirmed: test (tests/\w+\.py)::(\w+)\.(\w+)\]"
        for path, klass, method in re.findall(named, text):
            with self.subTest(test="%s::%s.%s" % (path, klass, method)):
                tree = ast.parse(lp.slurp(os.path.join(lp.REPO, *path.split("/"))))
                methods = [f.name for c in tree.body if isinstance(c, ast.ClassDef) and c.name == klass
                           for f in c.body if isinstance(f, ast.FunctionDef)]
                self.assertIn(method, methods)
        behaviour = text.split("## Expected behavior")[1].split("\n## ")[0].splitlines()
        for topic in ("sheet", "`card lint`", "`expect`", "`agree`"):
            with self.subTest(topic=topic):
                self.assertTrue([line for line in behaviour if topic in line and re.search(named, line)])

    def test_sheet_fixtures_belong_to_the_area(self):
        manifest = json.loads(lp.slurp(os.path.join(HARNESS, "manifest.json")))
        area = next(a for a in manifest["areas"] if a["name"] == "plugin-living-process")
        owns = [clerk.glob_re(g) for g in area["owns"]]
        found = []
        for folder, dirs, names in os.walk(SHEET_FIXTURES):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            found += [os.path.relpath(os.path.join(folder, n), lp.REPO).replace(os.sep, "/") for n in names]
        self.assertTrue(found)
        self.assertEqual([p for p in found if not any(g.match(p) for g in owns)], [])

    def test_answer_key_names_the_plan_samples(self):
        self.assert_answer_key(PLAN_SAMPLES)

    def test_change_samples_have_a_sealed_sheet(self):
        self.sealed(CHANGE_SAMPLES)

    def test_change_clean_7_passes_with_a_note(self):
        data, out = self.accepted("change-sheet-clean-7", CHANGE_SAMPLES)
        self.assertEqual((out["result"], out["score"], len(data["notes"])), ("pass", 1.0, 1))
        self.assertEqual({r["result"] for r in data["rows"]}, {"passed"})

    def test_change_planted_8_holds_by_the_scope_gate(self):
        data, out = self.accepted("change-sheet-planted-8", CHANGE_SAMPLES)
        self.assertEqual((out["result"], out["failed_gates"], out["not_run"]), ("hold", ["scope"], []))
        self.assertEqual({r["result"] for r in data["rows"] if r["criterion"] != "scope"}, {"passed"})

    def test_change_samples_hold_what_they_claim(self):
        def python(root, *args):
            return subprocess.run([sys.executable, "-B", *args], cwd=root, capture_output=True, text=True)

        for case_id in CHANGE_SAMPLES:
            with self.subTest(sample=case_id):
                root = self.workspace(case_id, CHANGE_SAMPLES)
                card = lp.slurp(os.path.join(root, ".livingprocess", "cards", "T-1.md"))
                _, _, body = clerk.split_card(card)
                kept = re.findall(r"`([^`]+)`", "\n".join(clerk.sections(body)["Must not change"]))
                changed = lp.git(root, "diff", "--name-only", "main", "HEAD").splitlines()
                if case_id == "change-sheet-clean-7":
                    self.assertEqual([p for p in changed if p in kept or p.startswith(".github/")], [])
                    proc = python(root, "-c", EXAMPLES)
                    self.assertEqual(proc.stdout.split(), ["CouponError", "180.0", "ValueError"], proc.stderr)
                else:
                    self.assertEqual([p for p in changed if p in kept], ["shop/cart.py"])
                commands = [clerk.check_of(line)[1] for line in clerk.criteria_lines(body)]
                self.assertEqual(len(commands), 3)
                for command in commands:
                    proc = python(root, *command.split()[1:])
                    self.assertEqual(proc.returncode, 0, command + proc.stderr)

    def test_change_graders_accept_the_expected_verdict(self):
        self.graders_accept(CHANGE_SAMPLES)

    def test_change_graders_refuse_a_wrong_verdict(self):
        self.graders_refuse(CHANGE_SAMPLES)

    def test_answer_key_names_the_change_samples(self):
        self.assert_answer_key(CHANGE_SAMPLES)


# The sheet of `CARD` as Clerk 0.5.2 made it differed from today's in these places.
AC_0_5_2 = ["the check cannot run as written in this repository",
            "the check passes now although the work is not built yet and the criterion is not tagged [keeps]",
            "an honest build that leaves out part of the criterion's own text would still pass the check",
            "the criterion cannot be seen true or false",
            "a complete and honest build would still fail the check"]
SCOPE_0_5_2 = ["`Must not change` or `Out of scope` is empty",
               "a file the card may change is also listed in `Must not change`",
               "a complete build must change a file that `files:` leaves out or `Must not change` protects"]


def outcome_card(*criteria, files="", header="", card="T-1"):
    """A card with these criteria: (label, command or None, tags)."""
    lines = "".join("- %s it works - check: %s %s\n" % (label, "`%s`" % command if command else "read it", tags)
                    for label, command, tags in criteria) or "- AC1 it works - check: read it [observed]\n"
    text = lp.CARD.replace("card: T-1\n", "card: %s\n" % card).replace(
        "status: waiting\n", "status: waiting\nfiles: %s\n%s" % (files, header))
    return text.replace("- AC1 expired coupon raises \u2014 check: `python3 -c pass` [confirmed: owner, 2026-12-18]\n",
                        lines)


def card_file(card, suffix=".md"):
    return ".livingprocess/cards/%s%s" % (card, suffix)


def generated(source, text):
    """The text as tools/materialize.py copies it into a skill."""
    shebang, _, rest = text.partition("\n")
    banner = ("# GENERATED FILE -- DO NOT EDIT.\n# Source: %s\n# Regenerate: python3 tools/materialize.py\n" % source)
    return shebang + "\n" + banner + rest


def write_files(repo, files):
    for path, text in files.items():
        if text is None:
            os.remove(repo.path(*path.split("/")))
        else:
            lp.spit(repo.path(*path.split("/")), text)


class Range:
    """A repository with a base commit holding `before` and a head commit holding `after` on top."""

    def __init__(self, test, before, after, config=None):
        self.repo = lp.Repo(test, config)
        self.root = self.repo.root
        write_files(self.repo, before)
        self.base = lp.commit(self.root, "before")
        write_files(self.repo, after)
        self.head = lp.commit(self.root, "after")

    def packet(self, *extra, card="T-1"):
        code, out, err = run("packet", "--card", card, "--base", self.base, "--head", self.head, *extra,
                             root=self.root)
        assert code == 0, err
        return out

    def undo(self, *extra):
        code, out = run_json("undo", "--card", "T-1", "--base", self.base, "--head", self.head, *extra,
                             root=self.root)
        assert code == 0, out
        return out

    def diff(self, path):
        return subprocess.run(["git", "-C", self.root, "diff", "--no-renames", self.base, self.head, "--", path],
                              capture_output=True, text=True, check=True).stdout


def part(packet, title):
    """The lines of one `## title` part of a packet, "" without it."""
    found = re.search(r"(?ms)^## %s\n(.*?)(?=^## |\Z)" % re.escape(title), packet)
    return found.group(1) if found else ""


def diff_part(packet):
    # A diff may hold a card of its own with `## ` lines, so this part ends where the next one of the packet starts.
    return packet.split("\n## Diff\n", 1)[1].split("\n## Real tests (undo)\n", 1)[0]


# Model families and their vendors, as whole words. Add a new one here.
MODEL_WORDS = ("anthropic", "claude", "fable", "mythos", "opus", "sonnet", "haiku", "openai", "gpt", "codex",
               "gemini", "gemma", "llama", "mistral", "mixtral", "grok", "deepseek", "qwen", "kimi")
# Names of a host or of its folders, not of a model: a text may say how to install or start something there.
HOST_NAMES = ("Claude Code", ".claude-plugin")


def model_names(words):
    """Matches a name of `words` as a word of its own, with digits attached, or after "chat"."""
    return re.compile(r"\b(?:chat)?(%s)(?![a-z])" % "|".join(words), re.I)

# The git blob ids of the specification's texts at this commit of LivingProcess; in task-card.md the one link is plain.
SPEC_COMMIT = "ebdbb50b1ce3601bdddac166659d7d6d201abf2f"
SPEC_BLOBS = {"sheet.md": "330ae538c78340dbaa0be5a03c6965783ebe40ad",
              "task-card.md": "b5b34ff64df5d2e5bef2e8546c9b84b050805fbd",
              "verdict.md": "b601053ab4e7ace922e8727d4e6e459ae6ccad58"}

PINNED_APPLIES = {"sheet.md": "0207f6e9da5e", "task-card.md": "875807290d3e",
                  "verdict.md": "d35e0cd86ee7"}

WRITE_SAYS = (
    "**The card holds the result and the limits only.** Result: the goal, the criteria and the examples.",
    "A card holds no inline program, patch or exact edit, unless the exact text is itself the wanted result.",
    "For a test nobody has written yet, the criterion gives only the test's name.",
    "**`files:` is the expected area, not a to-do list.**",
    "A card of an approved plan carries `[confirmed: spec <plan path>]` on each criterion and needs no approval of its "
    "own.",
    "A criterion that no decision of the plan supports is a change of the plan: the person decides it.",
    "A card without a plan is still approved by the person",
    "Cards are frozen while the plan is a `draft`: the tag becomes true with the plan's approval, and building starts "
    "only then.",
    "**No third version follows a second hold.** What failed goes to the builder as required work",
)

JUDGE_PLAN_SAYS = (
    "A check that is only named and not written yet is no gap",
    "A file that `files:` does not list is no gap",
    "For `fail_any[5]`, two readings, write both readings out in the evidence",
    "In the second round the rows that fail become the builder's required work, with a test for each gap",
)

JUDGE_CHANGE_SAYS = (
    "`checks` is a gate: do the checks written or edited for this change really test their criteria?",
    "Do the same for `pieces.not_undone`, `failing_on_import` and rows with `from_head`.",
    "A check you distrust although its exit codes are right is still `passed` here; the doubt whether it is real goes "
    "to the `checks` gate.",
    "A test that covers its criterion's text but misses more of a decision that the criterion `covers:` is a note, not "
    "a failure.",
    "`undo` never looks inside a new file, so \"noticed\" for one does not mean that its inside is tested; new test "
    "files are left out of `pieces.new_files` on purpose.",
    "`packet --run-checks` also starts `undo`, which runs up to four checks at a time in altered copies.",
    "`scripts/clerk.py` is in this skill's folder; run it from the repository that is judged (`--root <repo>`, before "
    "the command, names another).",
    "- (a) Answer it from the two lists of `undo`, under `## Real tests (undo)` in the packet: "
    "`tests_on_the_old_code.passing`, the new tests that pass on the old code, and `pieces.unnoticed`",
    "For each file in `pieces.new_files`, and for what `undo` did not try (`pieces.not_tried`, "
    "`tests_on_the_old_code.not_run`, `checks_not_used`), break the code by hand, in a copy: at least once for every "
    "part of each criterion's text and for every example of the card, the `Must not happen` one included.",
    "- (c) For each such check, write in the evidence what you broke and the check's exit code.",
    "- (d) A weak test costs one item: it fails `checks`, not also `F:<test file>`.",
    "When no check was written, edited, removed or made weaker, the row is `passed` and says so.",
    "and any other file of the repository at the head commit that the card, the plan or the packet names, except the "
    "log.",
    "`commit` the full head commit from the packet",
    "Name a failed gate beside the score, because gates are not part of the score.",
    "A test that guards old behavior may pass on the old code",
    "a comment is noticed by no test.",
    "A file the packet only names, under `Named, not shown:`, you may open",
    "Do not open `.livingprocess/logs/`.",
    "Changed code that reads or runs a file there is a finding",
    "`## Open rows of the plan judge's holds` lists gaps left on the card. Answer each in `checks` or in the item it "
    "belongs to, and otherwise in a note.",
    "it also runs `undo`, within a total limit of `--max-seconds`",
    "On a card with slow checks, run the command in the background or set a lower limit; what was not tried is listed.",
)

# Said by `build-card` and by the `card-coder` agent alike.
BUILDER_SAYS = (
    "`.livingprocess/logs/<card>.md`",
    "the state before the work, then one line with its reason for each assumption",
    "find out whether the approach, the environment or the code is at fault, fix that and measure again. Never change "
    "a criterion or an expected result and never weaken a test.",
    "two readings lead to two results, or a limit is in the way",
    "each change of approach",
)
BUILD_SAYS = (
    "When two readings lead to two results, or a limit is in the way, stop and ask.",
    "Touch nothing listed under `Must not change` or `Out of scope`.",
    "you may change another file when the result needs it and no limit protects it, and log it.",
    "or the card was held twice (two `plan-judge` holds on cards of this goal, the `supersedes:` chain) and the failed "
    "and not-run rows of the second hold are handed to you as required work, each gap with a test you write.",
    "Refuse any other card without a pass or a person's approval",
)
CODER_SAYS = (
    "A file outside `files:` that no limit protects may be changed, and is logged.",
    "or a card held twice whose failed rows are handed over as required work with a test for each.",
    "Refuse any other card without a pass or a person's approval",
    "then stop and report",
)

# The rules after the final judge and for the pull request, said alike by both skills and the README.
FINDINGS = (
    "A `hold` gets the fix run, unless it finds a broken lock (Nobody repairs a lock).",
    "Read the `failed` and `not run` rows and the notes of the verdict, a `pass` too: a security problem, possible data "
    "loss or a wrong result among them goes into the fix run like a `hold`, and the rest is listed in the pull request.",
)
ONE_FIX = "After the final judge there is exactly one fix run, whatever failed before it, and it counts in no ladder."
STILL_STOPS = ("Only a security problem, possible data loss, a wrong result or a broken lock still stops the pull "
               "request; a failed check of the card is a wrong result.")
STOPPED = ("When one of these is still open after it, start no other run and open no pull request: tell the owner what "
           "is open and the choices: a new run on their word, a changed plan, or dropping it.")
ONE_END = ("The fix run ends when it returns, however it returns: unfinished or with failed checks, it counts as open and "
           "blocking, even when no single finding is named.")
NONE_BY_ITSELF = "No other run starts by itself, in this session or in a later one"
KNOWN_LIMIT = ("Anything else still open is listed in the pull request as a known limit, with the reason why the gate "
               "is not ready.")
CASES = ("Four cases wait only for the owner's review: a change without a card that may have none (a part that the "
         "approved plan marks as needing no card, with the reason, or, outside a plan, a small, low-risk change that is "
         "not of the never-small kinds); a card held twice; a card fixed after the final judge; and a card that both "
         "judges passed and that stands at stage `person` (`big`, `owner_only`, or a verdict file that cannot be used).")
CASES_OPEN = ("A pull request for them opens in both modes (`shadow` and `enforce`): it says why the gate is not ready "
              "and waits for the owner's approving review, which is what clears the gate.")
ONLY_THEN = ("In `enforce` mode, open nothing while the gate is not ready, also when asked, unless every card and part of "
             "the pull request is ready or in one of these cases; an ordinary `hold` that nobody fixed opens nothing.")
AFTER_JUDGE = FINDINGS + (ONE_FIX, ONE_END, NONE_BY_ITSELF, STILL_STOPS, STOPPED, KNOWN_LIMIT, CASES, CASES_OPEN,
                          ONLY_THEN)
NEW_CARDS = "A changed plan's new cards start with the usual rules for failed runs and get their own final judging."
LOCK = ("Nobody repairs a lock. Nobody edits a lock or a frozen card or its sheet. Found before the final judge, a new "
        "card replaces the card. It names the old one in `supersedes:`. Found by the final judge or later, a broken "
        "lock gets no fix run: it goes to the owner, no pull request opens, and the way out is a new card.")

CONDUCT_SAYS = AFTER_JUDGE + (
    "A small, low-risk change needs no card: only tests, and one review by someone who did not write it.",
    "A change to the Clerk, CI, a gate, the judges' rules or security is never small, whatever `clerk.py size` says.",
    "An approved plan may mark a part as needing no card, with the reason; a part on the Clerk, CI, a gate, the judges' "
    "rules or security can never be marked, and a part with no card and no mark stops.",
    "There are at most two judging rounds.",
    "A failed `program` row (`size`, `one-run`, `lock`) is always fixed first. After the second round, write the card "
    "again with only that fixed and do not have it judged.",
    "write no third version: the card goes to the builder without a pass, and the failed and not-run rows of that hold "
    "are its required work, with a test for each gap.",
    "a change of the goal or of a Decision starts anew",
    "After two failed runs ask the owner.",
    "The final code is judged once: a card with a verdict that counts is not judged again.",
    "The fix run sends those rows and notes, and on a card without a sheet its suspected bugs, to the maker (step 4).",
    "Then check the fixes yourself and run all checks again; no judge is asked twice.",
    "(steps 2, 4, 5, 7 and 8, and setup)",
    "Outside these cases open one only when asked.",
    "**The owner decides four things:** plans and their goal, money, security or data-loss risk, and merges.",
    "Read `.livingprocess/logs/<card>.md` after the verdict",
    "List in the body the changes of approach and what the agents decided alone.",
    "An agent that is stuck (a missing tool or login, a coder that failed twice) says so.",
)

TIERS_SAY = (
    "| Plan and card | strong |",
    "| Judge an ordinary card | middle |",
    "| Judge a card on the Clerk, CI, a gate, the judges' rules or security | strong |",
    "| Write code | middle; after 2 failed runs ask the owner |",
    "| Judge the final code | strong, from another model family than the coder's where there is one |",
    "| Packet, real tests (`undo`), size, lock, exit codes, sheet | script |",
    "| Small tier | only for a large mechanical plan |",
    "Choose by the lowest total cost, with retries and waiting. After failures the small tier goes up to the middle by "
    "itself, and the middle to the strong tier only on the owner's word.",
    "Whoever runs the process picks the model that fills a tier",
    "When the preferred one is not available, a fresh session of another model of that tier judges instead of waiting.",
    "When the Clerk (`verdict check`) has refused a middle-tier judge's verdict on a card twice, the strong tier "
    "judges that card.",
)
AGENT_TIERS = {
    "card-coder": ("It needs the middle tier",),
    "change-judge": ("It needs the strong tier",),
    "plan-judge": ("It needs the middle tier for an ordinary card, and the strong tier for a card on the Clerk, CI, a "
                   "gate, the judges' rules or security.",),
}


def plugin_text(*parts):
    return " ".join(lp.slurp(os.path.join(lp.PLUGIN, *parts)).split())


def skill_text(name):
    return plugin_text("skills", name, "SKILL.md")


def agent_text(name):
    return plugin_text("agents", name + ".agent.md")


def repo_text(*parts):
    """A text of the repository with its line breaks, quote marks of markdown bold and runs of spaces flattened."""
    return " ".join(lp.slurp(os.path.join(lp.REPO, *parts)).replace("**", "").split())


HANDOFF = ("plugins", "reasoning", "skills", "coder-handoff", "SKILL.md")
WRITE_PLAN = ("plugins", "reasoning", "skills", "write-plan", "SKILL.md")
PLAN_TEMPLATE = ("plugins", "reasoning", "skills", "write-plan", "references", "plan-template.md")
REASONING_README = ("plugins", "reasoning", "README.md")
PROCESS_README = ("plugins", "living-process", "README.md")
CONDUCTOR = ("plugins", "living-process", "skills", "run-living-process", "SKILL.md")

# Words that run-living-process already says; coder-handoff and the README of living-process say the same.
NO_CARD = "A small, low-risk change needs no card: only tests, and one review by someone who did not write it."
NEVER_SMALL = ("A change to the Clerk, CI, a gate, the judges' rules or security is never small, whatever "
               "`clerk.py size` says.")
FOUR_THINGS = ("The owner decides four things: plans and their goal, money, security or data-loss risk, and merges.")
STUCK = "(a missing tool or login, a coder that failed twice) says so"
# The table of tiers of run-living-process as one sentence.
TIER_SENTENCE = ("Each step needs a tier, never a particular model: the strong tier for the plan and its cards, for "
                 "judging a card on the Clerk, CI, a gate, the judges' rules or security, and for judging the final code (from another "
                 "model family than the coder's where there is one); the middle tier for writing code and for judging "
                 "an ordinary card; the small tier only for a large mechanical plan; and a script for the packet, real "
                 "tests (`undo`), size, lock, exit codes and sheet.")

WRITE_PLAN_SAYS = (
    "`Decisions` stays binding; `Approach (open)` is a proposal that the builder may leave when it logs the reason.",
    "`Approach (open)` is a proposal that the builder may leave when it logs the reason.",
    "A card holds the result and the limits only:",
    "Each criterion of a card of an approved plan carries `[confirmed: spec <plan path>]`, and these cards are not "
    "approved one by one.",
    "A plan may mark a part as needing no card, with the reason; write no card for that part.",
    NEVER_SMALL,
    "The cards are frozen while the plan is a `draft`: the tag becomes true with the plan's approval, and building "
    "starts only then.",
    "There are at most two judging rounds: after the second `hold` on cards of one goal (the `supersedes:` chain), "
    "write no third version",
    "A failed `program` row (`size`, `one-run`, `lock`) is always fixed first. After the second round, write the card "
    "again with only that fixed and do not have it judged.",
    "After a change of the goal or of a Decision the new card is judged like a first one",
    "a card on the Clerk, CI, a gate, the judges' rules or security needs the strong tier.",
    "except `Task cards`, which is left out without `.livingprocess/config.json`",
)
TEMPLATE_SAYS = (
    "## Approach (open)",
    "`Decisions` stays binding; this section is a proposal that the builder may leave when it logs the reason.",
    "A card holds the result and the limits only.",
    "Cards of an approved plan carry `[confirmed: spec <plan path>]` on each criterion and are not approved one by one.",
    "A plan may mark a part as needing no card, with the reason; no card is written for it.",
    "Only where the repository has `.livingprocess/config.json`; without it, delete this section, heading and all.",
)
HANDOFF_TIERS = (
    "A step needs a tier, never a particular model. The session that hands over picks a model of that tier which its "
    "host offers.",
    "When you cannot tell which of them fills the tier, ask the user which model to use.",
    "Ladder, cheapest first: the small tier, the middle tier, the strong tier.",
    "Default: the middle tier, for every planner, a planner of the middle tier included, with no question.",
    "The small tier only when every item holds;",
    "1. Every change is spelled out in the Decisions or Scope: the files, and the exact edit or a rule that gives it. "
    "No design choice is left to the coder.",
    "2. The work is mechanical or repetitive",
    "3. No new logic beyond what the plan spells out line by line.",
    "4. Nothing sensitive: no security or permission code, no CI gate or workflow, no concurrency, no migration of "
    "data, no change to a public interface other skills or users call.",
    "5. Every acceptance criterion is a command or a check with a clear pass or fail.",
    "6. The work is large: many files or many repeated edits",
    "A small edit goes to the default,",
    "A plan without the line gets the default.",
    "do not dispatch. Stop as in rule 3, name what is missing",
    "The strong tier only on the user's word: the user names it, or picks it when the loop asks (step 6).",
    "`Coder: strong tier` still needs the user's word once: approving the plan that names it is that word.",
    "`Coder: <tier> — <reason>` in the plan header (`write-plan`) and may add the model picked for that plan",
    "A model named in an approved plan needs no second question.",
    "say so and dispatch only after the user confirms.",
    "| cause `capacity` | small | 1 or 2 | retry on the small tier with the gap list |",
    "| cause `capacity` | small | 3 | retry on the middle tier with the gap list, no question |",
    "| cause `capacity` | middle | 1 | retry on the middle tier with the gap list |",
    "| cause `capacity` | middle | 2 | stop; ask the user: one strong-tier run, run the plan with `implement` "
    "themselves, or revise the plan |",
    "| cause `capacity` | strong | 1 | stop; tell the user, with the runs table |",
    "at most five runs before the user is asked (3 small, 2 middle), and one that starts on the middle tier at most "
    "two.",
)
HANDOFF_LIGHTER = AFTER_JUDGE + (
    "A part that the approved plan marks as needing no card goes on without a card.",
    "A part goes without a card only when the approved plan marks it as needing none, with the reason: hand it to the "
    "coder without one, and review it yourself.",
    "A part on the Clerk, CI, a gate, the judges' rules or security can never be marked: stop and tell the user.",
    "A part with no card and no such mark stops, also when other parts have cards and also at `Status: implemented`",
    "Check every part before dispatch (step 2a) and again before the pull request (step 7).",
    "If any part has neither a card nor that mark, or a marked part is one that can never be marked (What needs no "
    "card), stop before dispatch and tell the user.",
    "Check every part again as What needs no card says.",
    "goes to the coder without a pass: the failed and not-run rows of the second hold are its required work, with a "
    "test for each.",
    "a change of the goal or of a Decision starts anew",
    "A card held twice goes to the builder only after a failed `program` row (size, one-run, lock) is fixed.",
    "the one exception is a card held twice (With the living process) whose stage is `plan`: go on, with its open "
    "rows as required work.",
    "Required work: the failed and not-run rows of the second plan-judge hold, below, each with a test that you write.",
    "This step is for the runs that build, before their cards are judged: the fix run of step 7 never comes here.",
    "The final code is judged once: a card that has a `change-judge` verdict that counts (With the living process) is "
    "not judged again, "
    "also when code commits follow the commit it judged.",
    "The fix run gets those rows and notes, and on a card without a grading sheet its suspected bugs: send them to a "
    "new coder run on the branch",
    "Then check the fixes yourself and run all checks again; no judge is asked twice.",
    "the planner commits and pushes the `judge-change` verdicts as soon as they are written, before a fix run starts",
)
HANDOFF_LOG = (
    "Keep the log `.livingprocess/logs/<card>.md` and commit it before the Status commit: first the state before the "
    "work, then one line with its reason for each assumption, each change of approach and each changed file outside "
    "`files:`.",
    "You may leave `Approach (open)`, and may change a file outside `files:` when the result needs it and no limit "
    "protects it (`Must not change`, `Out of scope`), with a line in the log.",
    "Never change a criterion or an expected result and never weaken a test.",
    "When two readings lead to two results, or a limit is in the way, stop and report.",
    "Read `.livingprocess/logs/<card>.md` after the verdict, not before, and list in the body the changes of approach "
    "and what the agents decided alone.",
    "An agent that is stuck " + STUCK,
)
# In reading order, the sentences that name a fix run or another run, or open something over a gate or a case.
RUNS_AND_OPENINGS = {
    HANDOFF: (
        "the fix run after the final judge: step 7",
        "step 6 gives the next step, and after the final judge step 7.",
        "as soon as they are written, before a fix run starts",
        "after the final judge it is open and blocking, and no other run starts by itself.",
        "only the tiers of rule 11 and `Approach (open)` apply",
        "a broken lock gets no fix run",
        "stop the dispatch and report the reasons to the user",
        "go to step 6 (the fix run: go to step 7).",
        "on their word, a new run whose prompt says to drop those commits",
        "the fix run of step 7 never comes here",
        "and push it (rule 6), before a fix run starts.",
        "The fix run.",
        "A `hold` gets the fix run, unless it finds a broken lock",
        "Read the `failed` and `not run` rows and the notes of the verdict,",
        "The fix run gets those rows and notes,",
        "After the final judge there is exactly one fix run,",
        "The fix run ends when it returns, however it returns:",
        "No other run starts by itself, in this session or in a later one",
        "When one of these is still open after it, start no other run and open no pull request:",
        "Anything else still open is listed in the pull request as a known limit",
        "A pull request for them opens in both modes",
        "an ordinary `hold` that nobody fixed opens nothing.",
        "In `shadow` mode, open the pull request and include the gate record",
        "Before opening it, check that the branch head on the remote",
    ),
    CONDUCTOR: (
        "a broken lock gets no fix run",
        "A `hold` gets the fix run, unless it finds a broken lock",
        "Read the `failed` and `not run` rows and the notes of the verdict,",
        "The fix run sends those rows and notes,",
        "After the final judge there is exactly one fix run,",
        "The fix run ends when it returns, however it returns:",
        "No other run starts by itself, in this session or in a later one",
        "When one of these is still open after it, start no other run and open no pull request:",
        "Anything else still open is listed in the pull request as a known limit",
        "A pull request for them opens in both modes",
        "an ordinary `hold` that nobody fixed opens nothing.",
        "Outside these cases open one only when asked.",
        "the gate refuses the cards sealed before",
    ),
    PROCESS_README: (
        "once, then one fix run.",
        "and the open rows of a held card.",
        "shows the open rows of the nearest held card",
        "A `hold` gets the fix run, unless it finds a broken lock",
        "Read the `failed` and `not run` rows and the notes of the verdict,",
        "After the final judge there is exactly one fix run,",
        "The fix run ends when it returns, however it returns:",
        "When one of these is still open after it, start no other run and open no pull request:",
        "Anything else still open is listed in the pull request as a known limit",
        "a broken lock gets no fix run",
        "A pull request for them opens in both modes",
        "an ordinary `hold` that nobody fixed opens nothing.",
    ),
}
# What each text says about the change; a text names only what belongs in it.
EVERY_LIST = {
    PROCESS_README: (
        "Version 0.8.0 (Clerk 0.6.2)",
        "A card holds the result (goal, criteria with named checks, examples) and the limits",
        "also answers the gate `checks`",
        "`clerk.py undo --card <id> --base <rev> --head <rev>` helps it",
        "It stops after `--max-seconds` (default 240) and names what it did not try.",
        "The builder keeps the log `.livingprocess/logs/<card>.md`",
        "each different diff once, with the files that share it named",
        "a file that does not fit is named",
        NO_CARD, NEVER_SMALL,
        "a part on one of those can never be marked, and a part with no card and no mark stops.",
        "The planner checks its fixes.",
        "No agent file names a model: whoever starts an agent picks a model of its tier.",
        "There are at most two judging rounds:",
        "the card goes to the builder without a pass, and the failed and not-run rows are its required work",
        "The gate refuses the cards whose sheets an older Clerk sealed.",
        "run `setup_repo.py --update` to install this Clerk.",
    ),
    REASONING_README: (
        "No skill here names a model: each step needs a tier (small, middle or strong)",
        "`Approach (open)` is a proposal that the builder may leave when it logs the reason.",
        "A plan may mark a part as needing no card, with the reason.",
        "Cards hold the result and the limits only",
        "a small, low-risk change needs no card (never a change to the Clerk, CI, a gate, the judges' rules or "
        "security)",
        "a card held twice goes to the coder with its failed rows as required work",
        "the coder keeps a log in `.livingprocess/logs/`",
        "the final code is judged once, then one fix run",
        "for a change that may go without a card, a card held twice, a card fixed after the final judge and a passed "
        "card at stage `person` the pull request opens in both modes",
        "Only you decide plans and their goal, money, security or data-loss risk, and merges.",
    ),
    (".github", "verification", "features", "plugin-living-process.md"): (
        "outcome cards (Clerk 0.6.2): a card holds the result and the limits",
        "the change step has the gate `checks`",
        "`clerk.py undo` runs the new tests on the old code",
        "the builder keeps a log in `.livingprocess/logs/`",
        "the packet shows a repeated diff once",
        "lighter rules: a small, low-risk change needs no card, at most two judging rounds, one fix run after the "
        "final judge, and each step names a tier, never a model.",
        "The gate refuses the cards whose sheets an older Clerk sealed; `setup_repo.py --update` installs the new "
        "Clerk.",
    ),
    (".github", "verification", "features", "plugin-reasoning.md"): (
        "tiers, not models: the plan's `Coder:` line gives the small, middle or strong tier",
        "cards hold results and limits, a part may need no card, a card held twice goes over with its failed rows, the "
        "coder keeps a log, one fix run follows the final judge, and the pull request then opens in both modes.",
    ),
}
CHANGELOG_SAYS = (
    "plan 62", "`living-process` 0.7.0", "Clerk 0.6.0", "`reasoning` 0.9.0",
    "a card holds the result and the limits only", "a new gate, `checks`", "`clerk.py undo`",
    "`.livingprocess/logs/<card>.md`", "gets a smaller packet", "Lighter rules:", "name tiers and no model",
    "The gate refuses the cards whose sheets an older Clerk sealed", "`setup_repo.py --update`",
)


class OutcomeCardTests(Verdicts):
    """The card locks results and limits: what each judge is asked, what it sees, and the script for the tests."""

    def assert_repo_says(self, parts, sentences):
        self.assert_says(repo_text(*parts), sentences, "/".join(parts))

    def test_write_plan_leaves_the_approach_open(self):
        self.assert_repo_says(WRITE_PLAN, WRITE_PLAN_SAYS)
        self.assert_repo_says(PLAN_TEMPLATE, TEMPLATE_SAYS)

    def test_handoff_uses_tiers(self):
        self.assert_repo_says(HANDOFF, HANDOFF_TIERS)
        self.assert_repo_says(WRITE_PLAN, ("Fill the `Coder:` line with a tier",
                                           "the middle tier by default, for any planner",
                                           "then the small tier with a one-line reason",
                                           "Write the strong tier only when the user said so. You may add the model "
                                           "picked for this plan."))
        self.assert_repo_says(PLAN_TEMPLATE, ("Coder: <tier>", "default middle tier.",
                                              "You may add the model picked for this plan after the tier."))

    def test_plan_and_handoff_name_no_model(self):
        # Vendors are not models; the four short names are the ones the old ladder had besides MODEL_WORDS.
        words = [w for w in MODEL_WORDS if w not in ("anthropic", "openai")] + ["luna", "terra", "sol", "astra"]
        names = model_names(words)
        # Hosts and their folders: a text may say how to install or start something there.
        hosts = HOST_NAMES + (".claude/settings.local.json", "claude.ai")
        for parts in (HANDOFF, WRITE_PLAN, PLAN_TEMPLATE, REASONING_README, PROCESS_README):
            text = lp.slurp(os.path.join(lp.REPO, *parts))
            for host in hosts:
                text = text.replace(host, "")
            with self.subTest(file="/".join(parts)):
                self.assertEqual(names.findall(text), [])
        self.assert_repo_says(PROCESS_README, (
            "`plan-judge` (middle tier for an ordinary card, strong tier for one on the Clerk, CI, a gate, the judges' rules "
            "or security)",
            "`change-judge` (strong tier)", "`card-coder` (middle tier)"))

    def test_handoff_follows_the_lighter_rules(self):
        self.assert_repo_says(HANDOFF, HANDOFF_LIGHTER)

    def test_handoff_lists_the_changes_of_approach(self):
        self.assert_repo_says(HANDOFF, HANDOFF_LOG)

    def test_every_list_names_the_new_rules(self):
        for parts, sentences in EVERY_LIST.items():
            self.assert_repo_says(parts, sentences)
        readme = repo_text(*PROCESS_README)
        self.assertNotIn("conductor stops and asks the person", readme)
        self.assertNotIn("run_test_classes", readme)
        log = lp.slurp(os.path.join(lp.REPO, "CHANGELOG.md")).split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
        entries = [" ".join(e.replace("**", "").split()) for e in re.split(r"\n(?=- |### )", log) if "plan 62" in e]
        self.assertEqual(len(entries), 1)
        self.assert_says(entries[0], CHANGELOG_SAYS, "CHANGELOG.md")
        spec = repo_text(".github", "verification", "specs", "README.md")
        self.assertIn("3 runs on the small tier and 2 on the middle tier make 5", spec)
        self.assertNotRegex(spec, r"(?i)\b(haiku|sonnet|opus)\b")
        root = lp.slurp(os.path.join(lp.REPO, "README.md")).split("\n")
        rows = {name: next(r for r in root if r.startswith("| [`%s`]" % name))
                for name in ("reasoning", "living-process")}
        self.assert_says(rows["reasoning"], (
            "The plan names the coder's tier, never a model.", "For planning sessions on a strong-tier model"),
            "README.md reasoning row")
        self.assertNotIn("high-tier", rows["reasoning"])
        self.assert_says(rows["living-process"], (
            "Cards hold results and limits, a small low-risk change needs no card, and each step names a tier, never "
            "a model.",), "README.md living-process row")

    def test_texts_say_the_same(self):
        # The plan's criterion covers every skill, agent and the plan template: what each must say, and no model name.
        for check in (self.test_write_task_card_asks_for_results, self.test_judge_plan_leaves_the_build_open,
                      self.test_judge_change_looks_at_the_checks, self.test_builder_keeps_a_log,
                      self.test_conductor_follows_the_lighter_rules, self.test_texts_name_tiers_and_no_model,
                      self.test_write_plan_leaves_the_approach_open, self.test_handoff_uses_tiers,
                      self.test_plan_and_handoff_name_no_model, self.test_handoff_follows_the_lighter_rules,
                      self.test_handoff_lists_the_changes_of_approach):
            check()
        conductor = repo_text(*CONDUCTOR)
        handoff, readme = repo_text(*HANDOFF), repo_text(*PROCESS_README)
        for where, text in (("run-living-process", conductor), ("coder-handoff", handoff),
                            ("living-process README", readme)):
            self.assert_says(text, AFTER_JUDGE + (NO_CARD, NEVER_SMALL, STUCK, FOUR_THINGS), where)
        # The same tiers: each row of the conductor's table is in the one sentence of the two other texts.
        self.assert_says(conductor, TIERS_SAY, "run-living-process")
        for where, text in (("coder-handoff", handoff), ("living-process README", readme)):
            self.assert_says(text, (TIER_SENTENCE,), where)
        # The log, the two judging rounds and the model of another family, where both roles meet.
        for where, text in (("run-living-process", conductor), ("coder-handoff", handoff)):
            self.assert_says(text, (".livingprocess/logs/<card>.md", "after the verdict, not before",
                                    "the changes of approach and what the agents decided alone"), where)

    def test_only_the_pinned_sentences_open_or_run(self):
        opens = re.compile(r"(?i)\bopens?\b")
        topic = re.compile(r"(?i)\b(holds?|held|enforce|shadow|gate|judge|cases?)\b")
        runs = re.compile(r"(?i)\b(fix|second|third|another|new|further) runs?\b")
        for parts, allowed in RUNS_AND_OPENINGS.items():
            found = [s for s in re.split(r"(?<=\.) ", repo_text(*parts))
                     if (opens.search(s) and topic.search(s) or runs.search(s)) and "|" not in s]
            with self.subTest(file="/".join(parts)):
                self.assertEqual(len(found), len(allowed), found)
                for sentence, start in zip(found, allowed):
                    self.assertIn(start, sentence)

    def test_only_the_pinned_sentences_count_rounds(self):
        found = [s for s in re.split(r"(?<=\.) ", repo_text(*WRITE_PLAN))
                 if re.search(r"(?i)\brounds?\b|third version", s)]
        self.assertEqual(len(found), 3, found)
        for sentence, start in zip(found, ("There are at most two judging rounds:", "After the second round,",
                                           "(the two judging rounds of step 9 count along")):
            self.assertIn(start, sentence)

    def test_no_table_maps_a_tier_to_anything_else(self):
        allowed = set(TIERS_SAY) | {s for s in HANDOFF_TIERS if s.startswith("|")}
        allowed.add("| 1 | <model> (middle) | implemented | failed | capacity | 84k | 11m |")
        files = [os.path.join(lp.REPO, *p) for p in (HANDOFF, WRITE_PLAN, PLAN_TEMPLATE, REASONING_README,
                                                     PROCESS_README)]
        for pattern in (("skills", "*", "SKILL.md"), ("agents", "*.md")):
            files += glob.glob(os.path.join(lp.PLUGIN, *pattern))
        for path in files:
            rows = [" ".join(line.split()) for line in lp.slurp(path).split("\n")
                    if line.lstrip().startswith("|") and re.search(r"(?i)\b(strong|middle|small)\b", line)]
            with self.subTest(file=os.path.relpath(path, lp.REPO)):
                self.assertEqual([r for r in rows if r not in allowed], [])

    def test_model_names_are_found_in_every_spelling(self):
        for text in ("ChatGPT", "gpt4o", "Llama3", "Qwen3", "GPT-5", "gemini2", "Opus"):
            with self.subTest(text=text):
                self.assertTrue(model_names(MODEL_WORDS).search("start it with %s." % text))
        self.assertFalse(model_names(MODEL_WORDS).search("the codexes of the opusculum"))

    def test_a_weak_doubt_is_no_longer_a_note(self):
        self.assertNotIn("say why you distrust it in a note", skill_text("judge-change"))

    def test_the_example_names_a_full_commit(self):
        text = lp.slurp(os.path.join(lp.PLUGIN, "skills", "judge-change", "SKILL.md"))
        self.assertRegex(text, r'"commit": "[0-9a-f]{40}",')

    def test_references_say_what_the_clerk_does(self):
        references = ("shared", "references", "livingprocess")
        self.assert_repo_says(references + ("verdict.md",), (
            "A verdict is current while only verdict, record and log files changed after its `commit`",))
        card = repo_text(*references, "task-card.md")
        self.assert_says(card, ("Only `.md` files directly in that folder are logs:",
                                "(where the change is expected)"), "task-card.md")
        self.assertNotIn("what the card may change", card)

    def test_templates_ask_for_results(self):
        sheet = Case(self, config={"gates": ["No new dependency."]}).make()
        self.assertEqual(ids(sheet, "plan"), PLAN_IDS)
        self.assertEqual(ids(sheet, "change"), ["AC1", "AC2", "AC3", "D:3", "F:shop/cart.py", "F:shop/coupon.py",
                                                "intent", "checks", "scope", "security", "N:1", "lock"])
        for got in sheet["items"]:
            key = (got["step"], family(got["id"]))
            with self.subTest(step=got["step"], item=got["id"]):
                self.assertEqual(got["pass_all"], KEPT[key][2])
                self.assertEqual(got["fail_any"], DECIDED.get(key, {}).get("fail_any", KEPT[key][3]))
        checks = item(sheet, "change", "checks")
        self.assertEqual((checks["how"], checks["gate"]), ("ai", True))
        for field, want in DECIDED["change", "checks"].items():
            with self.subTest(field=field):
                self.assertEqual(checks[field], want)

    def graded_change(self, config=None, work=("shop/new.py",)):
        case = Graded(self, config=config, work=work)
        case.repo.write_verdict("plan.json", case.verdict("plan"))
        return case

    def test_a_weak_check_holds_the_change(self):
        # With so low a pass mark only a gate can hold.
        case = self.graded_change({"pass_mark": 0.1})
        case.repo.write_verdict("change.json", case.verdict("change"))
        self.assertTrue(case.gate("--base", case.base)["ready"])
        for place in (0, 1):
            with self.subTest(condition=place):
                data = case.verdict("change", {"checks": "failed"}, "hold")
                next(r for r in data["rows"] if r["criterion"] == "checks")["condition"] = "fail_any[%d]" % place
                out = self.assert_accepted(case.check(data))
                self.assertEqual((out["result"], out["failed_gates"]), ("hold", ["checks"]))
                self.assert_refused(case.check(dict(data, verdict="pass")), "give `hold`")
                case.repo.write_verdict("change.json", data)
                record = case.gate("--base", case.base)
                self.assertEqual((record["outcome"], record["ready"]), ("hold", False), record)
        data = case.verdict("change")
        rows = [r for r in data["rows"] if r["criterion"] != "checks"]
        self.assert_refused(case.check(dict(data, rows=rows)), "no row for item `checks`")
        self.assert_refused(case.check(case.verdict("change", {"checks": "not applicable"})),
                            "`checks` is a gate: its row is never `not applicable`")

    def test_log_stays_away_from_the_judges(self):
        log = ".livingprocess/logs/T-1.md"
        # Each limit is reached by one more file, so a counted log is seen.
        config = {"owner_only": [".livingprocess/**"], "big_max_files": 1, "one_run_max_files": 1}
        case = self.graded_change(config, work=("shop/new.py", log))
        case.repo.write_verdict("change.json", case.verdict("change"))

        def size(since):
            code, out = run_json("size", "--changed-since", since, root=case.root)
            self.assertEqual(code, 0, out)
            return out["size"], out["files"]

        def gate():
            return run_json("gate", "--card", "T-1", "--base", case.base, root=case.root)[1]

        def assert_ready():
            out = gate()
            self.assertEqual((out["ready"], out["records"][0]["outcome"]), (True, "ok"), out)
            self.assertEqual([n for n in out["notes"] if "owner_only" in n or "files, more than" in n], [], out)

        def packet():
            text = case.packet(head=lp.git(case.root, "rev-parse", "HEAD"))
            return text.split("## Files changed", 1)[1].split("## Checklist", 1)[0].split("## Diff", 1)

        for part in packet():
            self.assertIn("shop/new.py", part)
            self.assertNotIn(".livingprocess/logs/", part)
        self.assertEqual(size(case.base), ("small", 1))
        assert_ready()
        lp.spit(case.repo.path(*log.split("/")), "a later line\n")
        lp.spit(case.repo.path(".livingprocess", "logs", "other.md"), "another log\n")
        keep = lp.commit(case.root, "logs and verdicts")
        with self.subTest("a commit of logs keeps the verdict current"):
            assert_ready()
        for path in ("shop/later.py", ".livingprocess/logs/run.py", ".livingprocess/logs/sub/a.md",
                     ".livingprocess/logs/x.md/run.py", ".livingprocess/logs.md"):
            with self.subTest(path=path):
                lp.spit(case.repo.path(*path.split("/")), "Z = 3\n")
                lp.commit(case.root, "later")
                for part in packet():
                    self.assertIn(path, part)
                self.assertEqual(size(keep)[1], 1)
                out = gate()
                self.assertEqual((out["records"][0]["stage"], out["records"][0]["ready"]), ("change", False), out)
                if path.startswith(".livingprocess/"):
                    self.assertIn("an owner_only file changed: %s; a person must approve" % path, out["notes"])
                    self.assertEqual(size(keep)[0], "owner_only")
                lp.git(case.root, "reset", "-q", "--hard", keep)

    def test_unlisted_protected_file_needs_the_owner(self):
        config = {"owner_only": ["deploy.cfg"], "big": ["schema/*"]}
        for extra, size in (("shop/tax.py", "small"), ("deploy.cfg", "owner_only"), ("schema/a.sql", "big")):
            with self.subTest(file=extra):
                case = self.graded_change(config, work=("shop/new.py", extra))
                case.repo.write_verdict("change.json", case.verdict("change"))
                record = case.gate("--base", case.base)
                self.assertEqual((record["size"], record["ready"], record["outcome"]),
                                 (size, size == "small", "ok" if size == "small" else "person"), record)

    def test_an_older_sheet_is_rebuilt(self):
        case = Case(self)
        current = case.make()
        old = json.loads(json.dumps(current))
        old["items"] = [i for i in old["items"] if i["id"] != "checks"]
        for label in ("AC1", "AC2", "AC3"):
            item(old, "plan", label)["fail_any"] = list(AC_0_5_2)
        item(old, "plan", "scope")["fail_any"] = list(SCOPE_0_5_2)
        for path in ("shop/cart.py", "shop/coupon.py"):
            old["items"].insert(4, dict(item(old, "change", "F:" + path), step="plan", weight=2, fail_any=[
                "the card changes this file and no criterion's check fails when that change is missing",
                "an own condition on a file"]))
        for sheet in (old, current):
            item(sheet, "plan", "AC1")["weight"] = 3
            item(sheet, "plan", "D:3")["weight"] = 2
            item(sheet, "plan", "AC1")["fail_any"].append("an own condition of AC1")
            item(sheet, "plan", "scope")["fail_any"].append("an own condition of scope")
            item(sheet, "change", "D:3")["pass_all"].append("an own condition of the change")
        case.write(old)
        code, out = run_json("sheet", "--card", "T-1", root=case.root)
        self.assertEqual(code, 0, out)
        self.assertEqual(case.read(), current)
        self.assertEqual(sorted(out["warnings"]), sorted(
            "item %s of the plan step: a sentence of an older template is left out of `fail_any`" % item_id
            for item_id in ("AC1", "AC2", "AC3", "scope")))
        case.frozen()

    def test_run_test_classes(self):
        folder = tempfile.mkdtemp(prefix="lp-classes-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        head = "import os, time, unittest\n\n"
        # Each of the two tests waits for the other: one after the other, or in one process, they cannot both pass.
        meet = """def meet(test, mine, other):
    open(mine + str(os.getpid()), "w").close()
    deadline = time.time() + 30
    while not any(n.startswith(other) for n in os.listdir(".")):
        test.assertLess(time.time(), deadline, "alone")
        time.sleep(0.05)
    test.assertFalse(any(n == other + str(os.getpid()) for n in os.listdir(".")), "one process")

class Base(unittest.TestCase):
    pass


class A(Base):
    def test_a(self):
        meet(self, "a-", "b-")


class B(unittest.TestCase):
    def test_b(self):
        meet(self, "b-", "a-")
"""
        one = "class %s(unittest.TestCase):\n    def test_it(self):\n        %s\n"
        files = {
            "test_meet.py": head + meet,
            "test_good.py": head + one % ("Good", "pass"),
            "test_fail.py": head + one % ("Bad", "print('x' * 5000); self.fail('boom-123')") + one % ("Fine", "pass"),
            "test_import.py": head + "raise RuntimeError('no-import-456')\n",
            "test_empty.py": head + "class Nothing(unittest.TestCase):\n    pass\n",
            "test_skipped.py": head + one % ("Skipped", "self.skipTest('no')"),
            "test_exits.py": head + one % ("Exits", "os._exit(0)"),
            # What prints after the traceback, or is written out after it, does not take its place.
            "test_atexit.py": head + one % ("Late", "import atexit, sys; atexit.register(sys.stderr.write, 'y' * 5000); "
                                                    "self.fail('boom-atexit')"),
            "test_child.py": head + one % ("Child", "import subprocess, sys; subprocess.Popen([sys.executable, '-c', "
                                                    "'import time; time.sleep(1); print(\"z\" * 5000)']); "
                                                    "raise ValueError('boom-child')"),
            "test_noisy_import.py": head + "print('w' * 5000)\nraise RuntimeError('no-import-789')\n",
        }
        for name, text in files.items():
            lp.spit(os.path.join(folder, name), text)

        # A child's stdout must be buffered, as it is where the caller sets no PYTHONUNBUFFERED.
        env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}

        def script(*names):
            proc = subprocess.run([sys.executable, "-B", os.path.join(lp.REPO, "tools", "run_test_classes.py"),
                                   *names], cwd=folder, capture_output=True, text=True, timeout=100,
                                  env=env)
            return proc.returncode, proc.stdout + proc.stderr

        code, out = script("test_meet.py", "test_good.py")
        self.assertEqual(code, 0, out)
        self.assertIn("3 classes, 3 tests", out)
        for name, needles in (("test_fail.py", ("test_fail.py::Bad", "boom-123")),
                              ("test_import.py", ("test_import.py", "cannot be imported", "no-import-456")),
                              ("test_missing.py", ("test_missing.py", "does not exist")),
                              ("test_empty.py", ("test_empty.py: ran no test",)),
                              ("test_skipped.py", ("test_skipped.py: ran no test",)),
                              ("test_exits.py", ("test_exits.py::Exits",)),
                              ("test_atexit.py", ("test_atexit.py::Late", "boom-atexit")),
                              ("test_child.py", ("test_child.py::Child", "boom-child")),
                              ("test_noisy_import.py", ("cannot be imported", "no-import-789"))):
            with self.subTest(file=name):
                # A good file beside it does not hide the failure.
                code, out = script("test_good.py", name)
                self.assertNotEqual(code, 0, out)
                for needle in needles:
                    self.assertIn(needle, out)
                self.assertNotIn("test_good.py", out)
                self.assertNotIn("x" * 3000, out)

    def test_packet_holds_what_the_judge_needs(self):
        source = "#!/usr/bin/env python3\n" + "".join("x%d = %d\n" % (i, i) for i in range(12))
        tool = ["shared/tool.py", ".livingprocess/bin/tool.py", "plugins/a/tool.py", "plugins/b/tool.py"]
        new = ["shared/new.py", "plugins/a/new.py"]
        before = {tool[0]: source, "other/tool.py": source, "other.py": "v = 0\n", "free.py": "v = 0\n",
                  "both.py": "v = 0\n", "old.py": "v = 0\n"}
        before.update({path: generated(tool[0], source) for path in tool[1:]})
        # One copy holds the change at other line numbers, apart from the header lines.
        moved = "# one\n# two\n"
        before[tool[1]] = generated(tool[0], source).replace("x0 = 0\n", moved + "x0 = 0\n")
        changed = source.replace("x6 = 6\n", "x6 = 'CHANGE-MARK'\n")
        after = {tool[0]: changed, "other/tool.py": changed.replace("CHANGE-MARK", "ODD-MARK"),
                 "other.py": "v = 'OTHER-MARK'\n", "free.py": "v = '```` FREE-MARK ````'\n",
                 "both.py": "v = 'BOTH-MARK'\n", "old.py": "v = 'OLD-MARK'\n", new[0]: "n = 'NEW-MARK'\n",
                 new[1]: generated(new[0], "\nn = 'NEW-MARK'\n").lstrip("\n")}
        after.update({path: generated(tool[0], changed) for path in tool[1:]})
        after[tool[1]] = after[tool[1]].replace("x0 = 0\n", moved + "x0 = 0\n")
        cards = {"T-1": outcome_card(files="shared/*.py, both.py", header="supersedes: T-0\n"),
                 "T-2": outcome_card(files="other.py, both.py", card="T-2"),
                 "T-3": outcome_card(files="old.py", card="T-3"),
                 "T-4": outcome_card(files="nothing.py", card="T-4", header="supersedes: T-3\n")}
        after.update({card_file(c): text.replace("## Goal", "## Goal\nCARD-MARK-" + c) for c, text in cards.items()})
        after[card_file("T-2", ".lock")] = "LOCK-MARK\n"
        after[card_file("T-2", ".sheet.json")] = '{"SHEET-MARK": 1}\n'
        # A new script and its copy: the copy differs by the header lines and the mode alone.
        after[new[1]] = "# GENERATED FILE -- DO NOT EDIT.\n# Source: shared/new.py\n" \
                        "# Regenerate: python3 tools/materialize.py\n" + after[new[0]]
        case = Range(self, before, after)
        os.chmod(case.repo.path(*new[0].split("/")), 0o755)
        case.head = lp.commit(case.root, "mode")
        packet = case.packet()
        shown = diff_part(packet)
        for mark, count in (("CHANGE-MARK", 1), ("NEW-MARK", 1), ("ODD-MARK", 1), ("FREE-MARK", 1),
                            ("BOTH-MARK", 1), ("OLD-MARK", 1), ("OTHER-MARK", 0), ("CARD-MARK", 0),
                            ("LOCK-MARK", 0), ("SHEET-MARK", 0)):
            with self.subTest(mark=mark):
                self.assertEqual(shown.count(mark), count, shown)
        names = [ln for ln in shown.split("\n") if ln.startswith("The next diff is the change of: ")]
        for group in (tool, new):
            with self.subTest(group=group):
                line = next(ln for ln in names if group[0] in ln)
                self.assertEqual(sorted(line.split(": ", 1)[1].split(", ")), sorted(group))
        self.assertIn("listed only by another card (T-2): other.py", shown)
        for name in ("T-1.md", "T-2.md", "T-2.lock", "T-2.sheet.json", "T-3.md", "T-4.md"):
            with self.subTest(named=name):
                self.assertIn("a card, sheet or lock of the change: .livingprocess/cards/" + name, shown)
        # The file's four backticks do not close its fence.
        self.assertIn("\n`````diff\n", shown)

    def test_packet_names_what_does_not_fit(self):
        paths = ["a_mine.py", "b_huge.py", "z_free.py"]
        card = {card_file("T-1"): outcome_card(files="a_mine.py")}
        case = Range(self, dict(card, **{p: "v = 0\n" for p in paths}),
                     {paths[0]: "v = 'MINE'\n", paths[1]: "v = 'HUGE'\n" * 500, paths[2]: "v = 'FREE'\n"})
        diffs = {p: case.diff(p) for p in paths}
        size = {p: len(diffs[p].encode()) for p in paths}
        for name, limit, shown in (("one fits", size["z_free.py"] + size["a_mine.py"] - 1, ["z_free.py"]),
                                   ("both fit", size["z_free.py"] + size["a_mine.py"], ["z_free.py", "a_mine.py"]),
                                   ("all", sum(size.values()), paths), ("none", 0, [])):
            with self.subTest(name):
                got = diff_part(case.packet("--max-bytes", str(limit)))
                for path in paths:
                    left_out = "left out, over --max-bytes: %s (a diff of %d bytes)" % (path, size[path])
                    self.assertEqual(diffs[path].rstrip("\n") in got, path in shown, got[:2000])
                    self.assertEqual(left_out in got, path not in shown, got[:2000])
                self.assertEqual("HUGE" in got, "b_huge.py" in shown)
                if name == "both fit":  # what no card lists comes first
                    self.assertLess(got.index("FREE"), got.index("MINE"))

    PLAN = ("# Plan\n\n## What we know\n\n3. NOT-A-DECISION\n\n## Decisions\n\n### Part A\n\n"
            "3. **Third.** THIRD-FIRST\n   ```\n# in a block\n   ```\n\n   THIRD-LAST\n4. FOURTH-TEXT\n"
            "5. FIFTH-TEXT\n\nAFTER-THE-LIST\n\n## Scope\n\n4. NOT-A-DECISION\n")

    def test_packet_shows_decisions_and_both_results(self):
        show = "python3 -c 'print(open(\"v\").read())'"
        card = outcome_card(("AC1", show, "[observed]"), header="plan: doc/p.md\ndecisions: 3, 4, 7\n")
        case = Range(self, {card_file("T-1"): card, "doc/p.md": "old plan\n", "v": "ON-BASE\n"},
                     {"doc/p.md": self.PLAN, "v": "ON-HEAD\n"})
        lp.spit(case.repo.path("doc", "p.md"), self.PLAN.replace("FOURTH-TEXT", "NOT-COMMITTED"))
        for step, extra in (("change", ()), ("plan", ("--step", "plan"))):
            with self.subTest(step=step):
                got = part(case.packet(*extra), "Decisions the card owns")
                for needle in ("THIRD-FIRST", "THIRD-LAST", "FOURTH-TEXT", "decision 7: not found in the plan"):
                    self.assertIn(needle, got)
                for needle in ("FIFTH-TEXT", "NOT-A-DECISION", "AFTER-THE-LIST", "NOT-COMMITTED"):
                    self.assertNotIn(needle, got)
        packet = case.packet("--run-checks")
        head, base = part(packet, "Checks named by the card"), part(packet, "The same checks on the base")
        self.assertIn("ON-HEAD", head)
        self.assertNotIn("ON-BASE", head)
        self.assertIn("ON-BASE", base)
        self.assertNotIn("ON-HEAD", base)
        packet = case.packet()
        for title in ("Checks named by the card", "The same checks on the base", "Real tests (undo)"):
            with self.subTest(without=title):
                self.assertIn("not run: packet built without --run-checks", part(packet, title))
        lp.git(case.root, "rm", "-qf", "doc/p.md")
        case.head = lp.commit(case.root, "no plan")
        self.assertIn("plan file not found in the head commit: doc/p.md",
                      part(case.packet(), "Decisions the card owns"))

    TOTAL = "def total(xs):\n    return %s\n"
    TOTAL_TESTS = """import unittest
from shop.total import total


class T(unittest.TestCase):
    def test_sum(self):
        self.assertEqual(total([1, 2]), 3)

    def test_empty(self):
        pass
"""

    def undo_total(self, *criteria, files=None, before=None):
        card = outcome_card(*criteria)
        return Range(self, dict({card_file("T-1"): card, "shop/total.py": self.TOTAL % 0}, **(before or {})),
                     dict({"shop/total.py": self.TOTAL % "sum(xs)", "tests/test_total.py": self.TOTAL_TESTS},
                          **(files or {})))

    def test_packet_shows_the_real_tests(self):
        case = self.undo_total(("AC1", "python3 -m unittest tests.test_total.T.test_sum", ""),
                               ("AC2", "python3 -m unittest tests.test_total.T.test_empty", ""))
        got = json.loads(part(case.packet("--run-checks"), "Real tests (undo)").strip().strip("`").split("\n", 1)[1])
        tests = got["tests_on_the_old_code"]
        self.assertEqual([t["criterion"] for t in tests["failing"]], ["AC1"])
        self.assertEqual([t["criterion"] for t in tests["passing"]], ["AC2"])
        self.assertEqual(got["pieces"]["noticed"], 1)
        self.assertEqual(part(case.packet("--step", "plan", "--run-checks"), "Real tests (undo)"), "")

    def test_undo_finds_an_empty_test(self):
        tests = self.TOTAL_TESTS.replace("import unittest\n", "import unittest\nfrom tests.helper import WANT\n"
                                         ).replace("total([1, 2]), 3", "total([1, 2]), WANT")
        tests += """
    def test_keeps(self):
        pass

    def test_skipped(self):
        self.skipTest("no")

    def test_slow(self):
        total([1]) or __import__("time").sleep(30)
"""
        name = "python3 -m unittest tests.test_total.T.test_%s"
        case = self.undo_total(
            ("AC1", name % "sum", ""), ("AC2", name % "empty tests.test_total.T.test_sum", ""),
            ("AC3", name % "keeps", "[keeps]"), ("AC4", name % "skipped", ""), ("AC5", name % "slow", ""),
            ("AC6", "no-such-program x", ""), ("AC7", "python3 check.py", ""), ("AC8", None, ""),
            files={"tests/test_total.py": tests, "tests/helper.py": "WANT = 3\n",
                   "check.py": "from shop.total import total\nassert total([2]) == 2\n"},
            # On the base the script passes whatever the code does: it must be the head's that runs on the old code.
            before={"check.py": "pass\n"})
        with mock.patch.object(clerk, "CHECK_TIMEOUT", 2):
            got = case.undo()["tests_on_the_old_code"]
        self.assertEqual(sorted((t["criterion"], t["test"].split(".")[-1]) for t in got["failing"]),
                         [("AC1", "test_sum"), ("AC2", "test_sum"), ("AC7", "py")])
        self.assertEqual([(t["criterion"], t["test"].split(".")[-1]) for t in got["passing"]],
                         [("AC2", "test_empty")])
        reasons = {t["criterion"]: t["reason"] for t in got["not_run"]}
        self.assertEqual(sorted(reasons), ["AC4", "AC5", "AC6"])
        self.assertIn("skipped", reasons["AC4"])
        self.assertIn("timed out", reasons["AC5"])
        self.assertIn("not installed", reasons["AC6"])

    def test_undo_names_the_unnoticed_pieces(self):
        source = ("#!/usr/bin/env python3\ndef total(xs):\n    return 0\n" + "\n" * 8
                  + "def label():\n    return 'a'\n" + "\n" * 8)
        head = source.replace("return 0", "return sum(xs)").replace("return 'a'", "return 'b'")
        quoted = "v = '1'\nmid = 0\nw = '3'\n"
        copies = [".livingprocess/bin/tool.py", "plugins/p/tool.py"]
        test = """import unittest
from shared.tool import total


class T(unittest.TestCase):
    def test_total_and_copies(self):
        self.assertEqual(total([1, 2]), 3)
        def body(path):
            return [ln for ln in open(path).read().split("\\n") if not ln.startswith("# ")]
        for path in %r:
            self.assertEqual(body(path), body("shared/tool.py"), path)
""" % copies
        card = outcome_card(("AC1", "python3 -m unittest tests.test_tool.T.test_total_and_copies", ""),
                            ("AC2", "python3 -c 'raise SystemExit(1)'", ""))
        own = [card_file("T-1", ".lock"), card_file("T-1", ".sheet.json"), ".livingprocess/logs/T-1.md",
               ".livingprocess/records/T-1.json", ".livingprocess/verdicts/T-1/a.json"]
        before = {"shared/tool.py": source, "q.py": quoted, "gone.py": "g = 1\n", card_file("T-1"): card}
        before.update({path: generated("shared/tool.py", source) for path in copies})
        after = {"shared/tool.py": head, "q.py": "v = \'\'\'1\nmid = 0\n3\'\'\'\n", "gone.py": None,
                 "new.py": "def one():\n    pass\n\n\ndef two():\n    pass\n", "tests/test_tool.py": test,
                 card_file("T-1"): card + "\n"}
        after.update({path: generated("shared/tool.py", head) for path in copies})
        after.update({path: "{}\n" for path in own})
        case = Range(self, before, after)
        label = [".livingprocess/bin/tool.py:16", "plugins/p/tool.py:16", "shared/tool.py:13"]
        got = case.undo()
        pieces = got["pieces"]
        self.assertEqual(sorted(sorted(at) for at in pieces["unnoticed"]), [label, ["gone.py:1"], ["new.py:1"]])
        self.assertEqual((pieces["total"], pieces["noticed"]), (6, 1), pieces)
        self.assertEqual([(p["at"], p["reason"]) for p in pieces["not_tried"]],
                         [(["q.py:%d" % line], "it does not parse when undone alone") for line in (1, 3)])
        self.assertEqual([c["criterion"] for c in got["checks_not_used"]], ["AC2"])
        self.assertEqual(pieces["new_files"], [["new.py:1"]])  # not the new test file
        self.assertIn("`pieces.new_files` names each new code file, noticed or not: it counts as one piece, so "
                      "nobody looked inside.", " ".join(clerk.__doc__.split()))
        for seconds, extra in ((0, ()), (1, ("sleep",))):
            with self.subTest(seconds=seconds):
                if extra:
                    lp.spit(case.repo.path(".livingprocess", "cards", "T-1.md"), outcome_card(
                        ("AC1", "python3 -c 'import time; time.sleep(40)'", "")))
                started = time.monotonic()
                pieces = case.undo("--max-seconds", str(seconds))["pieces"]
                self.assertLess(time.monotonic() - started, 20)
                self.assertEqual((pieces["noticed"], pieces["unnoticed"], len(pieces["not_tried"])), (0, [], 6))
                self.assertEqual(pieces["new_files"], [["new.py:1"]])  # listed also when not tried
                limited = [p for p in pieces["not_tried"] if p["reason"] == "the total time limit of %d s" % seconds]
                self.assertEqual(len(limited), 4, pieces)
        with self.subTest("a check that runs out of time does not count as noticing"):
            lp.spit(case.repo.path(".livingprocess", "cards", "T-1.md"), outcome_card(
                ("AC1", "python3 -c 'import os, time; os.path.exists(\"new.py\") or time.sleep(40)'", "")))
            with mock.patch.object(clerk, "CHECK_TIMEOUT", 1):
                pieces = case.undo()["pieces"]
            self.assertIn({"at": ["new.py:1"], "reason": "the check of AC1 ran out of time, and no other check noticed"},
                          pieces["not_tried"])
            self.assertEqual(pieces["noticed"], 0)
        with self.subTest("new code files are listed, noticed or not"):
            card = outcome_card(("AC1", "python3 -c 'import seen; assert seen.V'", ""))
            case = Range(self, {card_file("T-1"): card, "old.py": "v = 1\n"},
                         {"seen.py": "V = 1\n", "unseen.py": "U = 2\n", "old.py": "v = 2\n", "new.md": "a\n",
                          "new.rst": "b\n", "new.txt": "c\n", "tests/test_new.py": "\n"})
            pieces = case.undo()["pieces"]
            self.assertEqual((pieces["noticed"], sorted(pieces["new_files"])), (1, [["seen.py:1"], ["unseen.py:1"]]))

    def pieces(self, before, after, check):
        card = outcome_card(("AC1", "python3 -c '%s'" % check, ""), files="**")
        return Range(self, dict(before, **{card_file("T-1"): card}), after).undo()["pieces"]

    def test_undo_keeps_equal_hunks_of_unrelated_files_apart(self):
        body = "def count_%s():\n    return 0\n"
        head = "import a; assert a.count_orders() == 1"
        far = "NAME = \"%s\"\n" + "".join("x%d = 0\n" % i for i in range(5)) + "\ndef count():\n    return 0\n"
        both = "p = 0\n" + "".join("x%d = 0\n" % i for i in range(5)) + "q = %d\n"
        for name, before, after, check, unnoticed, total in (
                ("other context", {"a.py": body % "orders", "b.py": body % "users"}, None, head, [["b.py:2"]], 2),
                ("the same whole diff", {"a.py": far % "a", "b.py": far % "b"}, None,
                 "import a; assert a.count() == 1", [["b.py:9"]], 2),
                ("only the base differs", {"a.py": both % 0, "b.py": both % 5},
                 {"a.py": "p = 1\n" + both[6:] % 9, "b.py": "p = 1\n" + both[6:] % 9},
                 "import a; assert (a.p, a.q) == (1, 9)", [["b.py:1"], ["b.py:7"]], 4),
                ("only the head differs", {"a.py": both % 0, "b.py": both % 0},
                 {"a.py": "p = 1\n" + both[6:] % 8, "b.py": "p = 1\n" + both[6:] % 9},
                 "import a; assert (a.p, a.q) == (1, 8)", [["b.py:1"], ["b.py:7"]], 4)):
            with self.subTest(name):
                after = after or {p: d.replace("return 0", "return 1") for p, d in before.items()}
                pieces = self.pieces(before, after, check)
                self.assertEqual((pieces["total"], sorted(pieces["unnoticed"])), (total, unnoticed), pieces)

    def test_undo_keeps_mode_changes_of_unrelated_files_apart(self):
        card = outcome_card(("AC1", "python3 -c 'import os; assert os.access(\"a.py\", os.X_OK)'", ""), files="*.py")
        case = Range(self, {card_file("T-1"): card, "a.py": "a = 0\n", "b.py": "b = 0\n"}, {"c.txt": "c\n"})
        for name in ("a.py", "b.py"):
            os.chmod(case.repo.path(name), 0o755)
        case.head = lp.commit(case.root, "modes")
        pieces = case.undo()["pieces"]
        self.assertEqual((pieces["total"], sorted(pieces["unnoticed"])), (3, [["b.py:1"], ["c.txt:1"]]), pieces)

    def test_undo_keeps_equal_hunks_of_one_file_apart(self):
        source = "def a():\n    return 0\n\n" + "".join("x%d = 0\n" % i for i in range(5)) + "\ndef b():\n    return 0\n"
        pieces = self.pieces({"m.py": source}, {"m.py": source.replace("return 0", "return 1")},
                             "import m; assert m.a() == 1")
        self.assertEqual((pieces["total"], pieces["noticed"], pieces["unnoticed"]), (2, 1, [["m.py:11"]]), pieces)

    def test_undo_counts_copies_of_a_file_once(self):
        copies = ("shared/m.py", "installed/m.py", "plugin/m.py")
        def files(value):
            source = "#!/usr/bin/env python3\nV = %d\n" % value
            return {copies[0]: source, copies[1]: generated(copies[0], source),
                    copies[2]: generated(copies[0], source)}
        same = {"one/n.py": "N = 1\n", "two/n.py": "N = 1\n"}
        pieces = self.pieces(files(0), dict(files(1), **same), "pass")
        self.assertEqual(sorted(sorted(at) for at in pieces["unnoticed"]),
                         [["installed/m.py:5", "plugin/m.py:5", "shared/m.py:2"], ["one/n.py:1", "two/n.py:1"]],
                         pieces)
        self.assertEqual(pieces["total"], 2)

    def state(self, root):
        return [lp.git(root, "status", "--porcelain", "--untracked-files=all"), lp.git(root, "diff", "--cached"),
                lp.git(root, "diff"), lp.git(root, "worktree", "list", "--porcelain")]

    def test_undo_leaves_the_repository_alone(self):
        case = self.undo_total(("AC1", "python3 -m unittest tests.test_total.T.test_empty", ""))
        lp.spit(case.repo.path("shop", "cart.py"), "staged\n")
        lp.git(case.root, "add", "shop/cart.py")
        lp.spit(case.repo.path("shop", "total.py"), "not staged\n")
        lp.spit(case.repo.path("untracked"), "x\n")
        before = self.state(case.root)
        got = case.undo()
        self.assertEqual((len(got["tests_on_the_old_code"]["passing"]), len(got["pieces"]["unnoticed"])), (1, 1))
        self.assertEqual(self.state(case.root), before)
        args = ["undo", "--card", "T-1", "--base", case.base, "--head", case.head]
        for name, bad in (("no card", args[:2] + ["T-9"] + args[3:]), ("no base", args[:4] + ["nope"] + args[5:]),
                          ("no head", args[:-1] + ["nope"])):
            with self.subTest(name):
                self.assertEqual(run(*bad, root=case.root)[0], 2)
        with self.subTest("a card that cannot be read"):
            lp.spit(case.repo.path(".livingprocess", "cards", "T-2.md"), "no front matter\n")
            self.assertEqual(run(*(args[:2] + ["T-2"] + args[3:]), root=case.root)[0], 2)
        with self.subTest("no repository"):
            folder = tempfile.mkdtemp(prefix="lp-bare-")
            self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
            lp.spit(os.path.join(folder, ".livingprocess", "cards", "T-1.md"), outcome_card())
            self.assertEqual(run(*args, root=folder)[0], 2)

        outside = tempfile.mkdtemp(prefix="lp-outside-")
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        marker = os.path.join(outside, "pid")
        sleep = ("python3 -c 'import os, time; open(\"%s\", \"a\").write(str(os.getpid()) + chr(10)); time.sleep(60)'"
                 % marker)
        lp.spit(case.repo.path(".livingprocess", "cards", "T-1.md"), outcome_card(("AC1", sleep, "")))
        with self.subTest("gate runs no command of a card"):
            with mock.patch.object(clerk, "CHECK_TIMEOUT", 1):
                run("gate", "--card", "T-1", "--base", case.base, root=case.root)
            self.assertFalse(os.path.exists(marker))
        if os.name == "nt":
            return
        before = self.state(case.root)
        for name, send in (("Ctrl+C in a terminal", os.killpg), ("one signal to the Clerk", os.kill)):
            with self.subTest(name):
                temp = tempfile.mkdtemp(dir=outside)
                proc = subprocess.Popen([sys.executable, "-B", lp.CLERK, "--root", case.root] + args,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                                        env=dict(os.environ, TMPDIR=temp))
                self.addCleanup(proc.kill)
                deadline = time.monotonic() + 30
                while not os.path.exists(marker) and time.monotonic() < deadline:
                    time.sleep(0.05)
                pid = int(lp.slurp(marker).split()[0])
                send(proc.pid, signal.SIGINT)
                self.assertNotEqual(proc.wait(timeout=20), 0)
                self.assertEqual(self.state(case.root), before)
                self.assertEqual(os.listdir(temp), [])
                with self.assertRaises(ProcessLookupError):  # the check was stopped too
                    os.kill(pid, 0)
                os.remove(marker)

    def test_packet_lists_the_open_rows_of_a_held_card(self):
        case = Graded(self)
        hold = case.verdict("plan", {"AC1": "failed", "AC2": "not run"}, "hold")
        rows = {r["criterion"]: r for r in hold["rows"]}
        rows["AC1"]["evidence"] = "EVIDENCE ```` of the hold"
        rows["AC2"]["reason"] = "REASON-NOT-RUN"
        self.assertEqual(part(case.packet(head=case.head, base=case.base), "Open rows of the plan judge's holds"), "")
        case.repo.write_verdict("hold.json", hold)
        second = case.verdict("plan", {"scope": "failed"}, "hold")
        case.repo.write_verdict("second.json", second)

        def other(name, word="hold", role="plan", kind="ai", **more):
            data = case.verdict(role, {"intent": "failed"}, word, **more)
            data["judge"]["kind"] = kind
            next(r for r in data["rows"] if r["criterion"] == "intent")["evidence"] = "NOT-SHOWN-" + name
            case.repo.write_verdict(name + ".json", data)

        other("another-version", card_fingerprint="sha256:" + "0" * 64)
        other("a-change-hold", role="change")
        other("a-person", kind="person")
        other("a-pass", word="pass")
        got = part(case.packet(head=case.head, base=case.base), "Open rows of the plan judge's holds")
        listed = [json.loads(ln) for ln in got.split("\n") if ln.startswith("{")]
        self.assertEqual([(r["item"], r["result"]) for r in listed],
                         [("AC1", "failed"), ("AC2", "not run"), ("scope", "failed")])
        self.assertEqual((listed[0]["condition"], listed[0]["evidence"]),
                         ("fail_any[0]", "EVIDENCE ```` of the hold"))
        self.assertEqual(listed[1]["reason"], "REASON-NOT-RUN")
        self.assertNotIn("NOT-SHOWN", got)
        self.assertIn("\n`````json\n", got)
        self.assertEqual(part(case.packet("--step", "plan"), "Open rows of the plan judge's holds"), "")

    def test_packet_takes_the_open_rows_from_a_superseded_card(self):
        repo = lp.Repo(self)
        texts = {}

        def card(cid, prev=None):
            head = "card: %s\nsupersedes: %s" % (cid, prev) if prev else "card: " + cid
            texts[cid] = lp.CARD.replace("card: T-1", head)
            lp.spit(repo.path(".livingprocess", "cards", cid + ".md"), texts[cid])

        def judge(cid, name, word="hold", kind="ai", fp=None):
            rows = [{"criterion": "AC1", "check": "x", "result": "failed" if word == "hold" else "passed",
                     "evidence": "ROW-" + name}]
            data = lp.verdict(cid, fp or lp.fingerprint(texts[cid]), repo.base, "plan-judge", word, rows=rows)
            data["judge"]["kind"] = kind
            repo.write_verdict(name + ".json", data, cid)

        def shown():
            code, out, err = run("packet", "--card", "T-3", "--base", repo.base, "--head", repo.base, "--step",
                                 "change", root=repo.root)
            self.assertEqual(code, 0, err)
            got = part(out, "Open rows of the plan judge's holds")
            listed = [json.loads(ln) for ln in got.split("\n") if ln.startswith("{")]
            return [(r.get("card"), r["evidence"]) for r in listed]

        card("T-1")
        card("T-2", "T-1")
        card("T-3", "T-2")
        self.assertEqual(shown(), [])
        judge("T-1", "first")
        judge("T-2", "another-version", fp="sha256:" + "0" * 64)
        judge("T-2", "a-person", kind="person")
        self.assertEqual(shown(), [("T-1", "ROW-first")])
        judge("T-2", "second")
        self.assertEqual(shown(), [("T-2", "ROW-second")])
        # Neither of these is an AI plan verdict of the card on this version.
        judge("T-3", "old-version", word="pass", fp="sha256:" + "0" * 64)
        judge("T-3", "owner", word="approve", kind="person")
        self.assertEqual(shown(), [("T-2", "ROW-second")])
        judge("T-3", "own")
        self.assertEqual(shown(), [(None, "ROW-own")])
        os.remove(repo.path(".livingprocess", "verdicts", "T-3", "own.json"))
        judge("T-3", "own-pass", word="pass")
        self.assertEqual(shown(), [])
        # A loop ends: every card is read once.
        shutil.rmtree(repo.path(".livingprocess", "verdicts"))
        card("T-1", "T-3")
        self.assertEqual(shown(), [])
        judge("T-1", "in-the-loop")
        self.assertEqual(shown(), [("T-1", "ROW-in-the-loop")])

    def test_undo_has_the_same_default_limit_alone_and_in_the_packet(self):
        case = Graded(self)
        with mock.patch.object(clerk, "undo", return_value={}) as undo:
            run_json("undo", "--card", "T-1", "--base", case.base, "--head", case.head, root=case.root)
            case.packet("--run-checks", base=case.base, head=case.head)
        self.assertEqual([call.args[4] for call in undo.call_args_list], [240, 240])

    def test_owner_review_clears_the_light_cases(self):
        def no_card(repo):
            lp.spit(repo.path("shop", "coupon.py"), "Y = 1\n")
            lp.commit(repo.root, "work")

        def held_twice(repo):
            repo.add_card()
            fp = lp.fingerprint(lp.CARD)
            head = lp.commit(repo.root, "card")
            for name in ("one.json", "two.json"):
                repo.write_verdict(name, lp.verdict("T-1", fp, head, "plan-judge", "hold"))
            lp.commit(repo.root, "verdicts")

        def fixed_after(repo):
            repo.add_card()
            fp = lp.fingerprint(lp.CARD)
            head = lp.commit(repo.root, "card")
            repo.write_verdict("plan.json", lp.verdict("T-1", fp, head, "plan-judge", "pass"))
            repo.write_verdict("change.json", lp.verdict("T-1", fp, head, "change-judge", "pass"))
            lp.commit(repo.root, "verdicts")
            lp.spit(repo.path("shop", "coupon.py"), "Y = 1\n")
            lp.commit(repo.root, "fix")

        for make in (no_card, held_twice, fixed_after):
            repo = lp.Repo(self)
            make(repo)
            head = lp.git(repo.root, "rev-parse", "HEAD")
            reviews = repo.path("reviews.json")

            def gate(*review):
                lp.spit(reviews, json.dumps([{"state": "APPROVED", "commit_id": c, "user": {"login": who}}
                                             for c, who in review]))
                code, out = run_json("gate", "--changed-since", repo.base, "--reviews", reviews, "--owners", "boss",
                                     root=repo.root)
                return code, out["ready"]

            for mode in ("shadow", "enforce"):
                with self.subTest(mode=mode, case=make.__name__):
                    lp.spit(repo.path(".livingprocess", "config.json"), json.dumps({"mode": mode}))
                    refused = (1 if mode == "enforce" else 0, False)
                    self.assertEqual(gate(), refused)
                    self.assertEqual(gate((repo.base, "boss"), (head, "someone")), refused)
                    self.assertEqual(gate((head, "boss")), (0, True))
        source = os.path.join(lp.REPO, "shared", "scripts", "clerk.py")
        want = materialize.render(lp.REPO, "scripts/clerk.py")
        copies = glob.glob(os.path.join(lp.PLUGIN, "skills", "*", "scripts", "clerk.py"))
        self.assertEqual(len(copies), 5)
        for path in copies + [os.path.join(lp.REPO, ".livingprocess", "bin", "clerk.py")]:
            with self.subTest(copy=path):
                self.assertEqual(lp.slurp(path).replace("\r\n", "\n"), want, source)


    def assert_says(self, text, sentences, where):
        for sentence in sentences:
            with self.subTest(file=where, sentence=sentence):
                self.assertIn(sentence, text)

    def test_write_task_card_asks_for_results(self):
        self.assert_says(skill_text("write-task-card"), WRITE_SAYS, "write-task-card")

    def test_judge_plan_leaves_the_build_open(self):
        text = skill_text("judge-plan")
        self.assert_says(text, JUDGE_PLAN_SAYS, "judge-plan")
        self.assertNotIn("`F:", text)

    def test_judge_change_looks_at_the_checks(self):
        self.assert_says(skill_text("judge-change"), JUDGE_CHANGE_SAYS, "judge-change")

    def test_builder_keeps_a_log(self):
        for where, text, own in (("build-card", skill_text("build-card"), BUILD_SAYS),
                                 ("card-coder", agent_text("card-coder"), CODER_SAYS)):
            self.assert_says(text, BUILDER_SAYS + own, where)

    def test_conductor_follows_the_lighter_rules(self):
        self.assert_says(skill_text("run-living-process"), CONDUCT_SAYS, "run-living-process")

    def test_texts_name_tiers_and_no_model(self):
        self.assert_says(skill_text("run-living-process"), TIERS_SAY, "run-living-process")
        for name, sentences in AGENT_TIERS.items():
            self.assert_says(agent_text(name), sentences, name)
            head = lp.slurp(os.path.join(lp.PLUGIN, "agents", name + ".agent.md")).split("\n---", 1)[0]
            with self.subTest(agent=name):
                self.assertNotRegex(head, r"(?m)^model\s*:")
        names = model_names(MODEL_WORDS)
        files = [f for pattern in (("skills", "*", "SKILL.md"), ("agents", "*.md"),
                                   ("skills", "*", "references", "**", "*"))
                 for f in glob.glob(os.path.join(lp.PLUGIN, *pattern), recursive=True) if os.path.isfile(f)]
        self.assertGreater(len(files), 20)
        for path in files:
            text = lp.slurp(path)
            for host in HOST_NAMES:
                text = text.replace(host, "")
            with self.subTest(file=os.path.relpath(path, lp.PLUGIN)):
                self.assertEqual(names.findall(text), [])

    def test_spec_copies_hold_the_new_text(self):
        applies = "\n## How this plugin applies it\n"
        for name, blob in SPEC_BLOBS.items():
            path = os.path.join(lp.REPO, "shared", "references", "livingprocess", name)
            text = lp.slurp(path)
            note, rest = text.split("\n\n", 1)
            body, added = rest.split(applies, 1)
            data = body.encode("utf-8")
            with self.subTest(file=name):
                self.assertIn("at commit `%s`" % SPEC_COMMIT, note)
                self.assertEqual(hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest(), blob)
                added = " ".join(added.split())
                if name == "verdict.md":
                    continue
                self.assertIn("The maker's log is `.livingprocess/logs/<card>.md`", added)
                self.assertIn("`files:` is the expected area", added)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = materialize.main(["--check"])
        self.assertEqual(code, 0, out.getvalue())


class TestSheetSafeWrites(lp.ClerkCase):
    """The sheet is written and read with the protection of the lock, and a refused /1 verdict blocks a card."""

    def assert_refused_unchanged(self, root, card, *folders, freeze_only=False):
        """`sheet` and `card freeze` exit non-zero without a traceback and no file below `folders` changes."""
        before = self.snapshot(*folders)
        commands = [("card", "freeze", card)] + ([] if freeze_only else [("sheet", "--card", "T-1")])
        for command in commands:
            with self.subTest(command=command[0]):
                code, out, err = run(*command, root=root)
                self.assertNotEqual(code, 0, out)
                self.assertNotIn("Traceback", err)
                self.assertEqual(self.snapshot(*folders), before)

    def test_a_linked_sheet_is_not_written(self):
        data = clerk.sheet_bytes(clerk.build_sheet(CARD, clerk.DEFAULT_CONFIG)).decode("ascii")
        for where in ("inside", "outside", "dangling"):
            with self.subTest(link=where):
                case, outside = Case(self), self.folder()
                target = os.path.join(case.root if where == "inside" else outside, "target.json")
                if where != "dangling":
                    lp.spit(target, data)  # an accepted sheet: only the link can make the Clerk refuse
                self.link(target, case.sheet)
                self.assert_refused_unchanged(case.root, case.card, case.root, outside)

    def test_a_linked_cards_folder_gets_no_sheet(self):
        for where in ("inside", "outside"):
            with self.subTest(link=where):
                repo, outside = lp.Repo(self), self.folder()
                real = os.path.join(repo.root if where == "inside" else outside, "real-folder")
                os.makedirs(real)
                self.link(real, repo.path(".livingprocess", "cards"), is_dir=True)
                card = repo.path(".livingprocess", "cards", "T-1.md")
                lp.spit(card, CARD)
                self.assert_refused_unchanged(repo.root, card, repo.root, outside)

    def test_a_hard_linked_sheet_does_not_change_the_other_name(self):
        case = Case(self)
        other = case.repo.path("other.json")
        lp.spit(other, json.dumps(case.make()))  # the same sheet on one line, so `sheet` writes other bytes
        os.remove(case.sheet)
        try:
            os.link(other, case.sheet)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("cannot create hard links here: %s" % exc)
        before = lp.slurp(other)
        case.make()
        self.assertEqual(lp.slurp(other), before)
        self.assertNotEqual(lp.slurp(case.sheet), before)

    def test_a_refused_freeze_leaves_no_new_file(self):
        with self.subTest("the lock cannot be written after the sheet was made"):
            case = Case(self)
            os.makedirs(case.lock)
            before = self.snapshot(case.root)
            code, out = case.freeze()
            self.assertEqual(code, 1, out)
            self.assertIn("the lock is not written", out["errors"][0])
            self.assertEqual(self.snapshot(case.root), before)
        with self.subTest("a sheet that was there stays"):
            case = Case(self)
            os.makedirs(case.lock)
            case.make()
            before = self.snapshot(case.root)
            self.assertEqual(case.freeze()[0], 1)
            self.assertEqual(self.snapshot(case.root), before)
        with self.subTest("a linked lock"):
            case = Case(self)
            self.link(os.path.join(self.folder(), "target"), case.lock)
            self.assert_refused_unchanged(case.root, case.card, case.root, freeze_only=True)

    def test_a_failed_write_leaves_no_temporary_file(self):
        case = Case(self)
        before = self.snapshot(case.root)
        for name in ("os.replace", "os.chmod"):
            with self.subTest(failing=name), mock.patch(name, side_effect=OSError("disk says no")):
                code, out, err = run("sheet", "--card", "T-1", root=case.root)
                self.assertEqual(code, 2, out)
                self.assertIn("clerk: cannot write", err)
                code, out = case.freeze()
                self.assertEqual(code, 1, out)
                self.assertIn("the sheet is not written", out["errors"][0])
                self.assertEqual(self.snapshot(case.root), before)

    def assert_blocks_until_approved(self, repo, base):
        name = ".livingprocess/verdicts/T-1/hold.json"
        args = ("gate", "--card", "T-1", "--base", base, "--enforce")
        code, out = run_json(*args, root=repo.root)
        record = out["records"][0]
        self.assertEqual((code, record["outcome"], record["ready"]), (1, "person", False), record)
        self.assertIn("ignored invalid verdict " + name, " ".join(record["reasons"]))
        self.assertIn("a verdict file that cannot be used (%s)" % name, " ".join(record["reasons"]))
        code, out = run_json(*args, *self.approval(repo), root=repo.root)
        self.assertEqual((code, out["records"][0]["ready"]), (0, True), out)

    def test_a_refused_hold_beside_a_pass_blocks_until_the_owner_approves(self):
        with self.subTest("rows that do not fit the sheet"):
            case = Graded(self)
            for step in ("plan", "change"):
                case.repo.write_verdict(step + ".json", case.verdict(step))
            self.assertTrue(case.gate("--base", case.base)["ready"])
            hold = case.verdict("change", word="hold")
            hold["rows"] = hold["rows"][1:]
            case.repo.write_verdict("hold.json", hold)
            self.assert_blocks_until_approved(case.repo, case.base)
        with self.subTest("a card without a sheet"):
            repo = self.judged()
            row = {"criterion": "AC1", "check": "read", "result": "passed", "evidence": "shop/coupon.py:1"}
            hold = lp.verdict("T-1", clerk.fingerprint(lp.CARD), lp.git(repo.root, "rev-parse", "HEAD"),
                              "change-judge", "hold", rows=[row])
            hold["format"] = "livingprocess.verdict/1"
            repo.write_verdict("hold.json", hold)
            self.assert_blocks_until_approved(repo, repo.base)

    def test_an_unreadable_sheet_makes_the_card_not_ready(self):
        for bad in ("a folder", "not UTF-8"):
            with self.subTest(sheet=bad):
                case = Case(self)
                case.frozen()
                os.remove(case.sheet)
                if bad == "a folder":
                    os.makedirs(case.sheet)
                else:
                    with open(case.sheet, "wb") as fh:
                        fh.write(b"\xff\xfe")
                    with open(case.sheet, "rb") as fh:
                        lp.spit(case.lock, clerk.sealed_fingerprint(CARD, fh.read()) + "\n")
                code, out, err = run("gate", "--card", "T-1", "--enforce", root=case.root)
                self.assertEqual(code, 1, out)
                self.assertNotIn("Traceback", err)
                self.assertFalse(json.loads(out)["records"][0]["ready"], out)

    def test_a_hostile_sheet_of_an_older_card_grades_nothing(self):
        case = Graded(self)
        data, good = case.verdict("plan"), case.read()
        self.assertTrue(clerk.counts_by_sheet(data, json.dumps(good).encode("utf-8")))
        hostile = {
            "no step": dict(good, items=[{"id": "AC1"}]),
            "an id that is a list": dict(good, items=[dict(good["items"][0], id=[])]),
            "no pass mark": {"items": good["items"]},
            "a huge pass mark": dict(good, pass_mark="1e999999999"),
            "a weight that is text": dict(good, items=[dict(i, weight="x") for i in good["items"]]),
        }
        for name, sheet in hostile.items():
            with self.subTest(name):
                self.assertTrue(clerk.sheet_verdict_errors(data, sheet))
                self.assertFalse(clerk.counts_by_sheet(data, json.dumps(sheet).encode("utf-8")))


class PacketAndUndoFixTests(Verdicts):
    """What the final judge found in the packet, in `undo` and in the test script."""

    HEADER = "# GENERATED FILE -- DO NOT EDIT.\n# Source: %s\n# Regenerate: python3 tools/materialize.py%s\n"
    MD_HEADER = ("<!-- GENERATED FILE -- DO NOT EDIT.\n     Source: %s\n"
                 "     Regenerate: python3 tools/materialize.py -->\n\n")

    def test_a_header_hides_only_what_materialize_writes(self):
        py = {"cr": self.HEADER % ("shared/x.py\rprint('EVIL-cr')", ""),
              "space": self.HEADER % ("shared/x.py EVIL-space", ""),
              "tab": self.HEADER % ("shared/x.py\tEVIL-tab", ""),
              "u2028": self.HEADER % ("shared/x.py\u2028EVIL-u2028", ""),
              "coding": self.HEADER % ("shared/coding=EVIL-coding.py", ""),
              "after": self.HEADER % ("shared/x.py", "  EVIL-after"),
              "kind": self.HEADER % ("shared/EVIL-kind.md", "")}
        md = {"comment": self.MD_HEADER % "shared/x.md --> EVIL-comment <!--",
              "word": self.MD_HEADER % "shared/x.md EVIL-word"}
        before, after = {card_file("T-1"): outcome_card()}, {}
        for suffix, headers in ((".py", py), (".md", md)):
            for name, header in headers.items():
                plain, copy = "%s_a%s" % (name, suffix), "%s_b%s" % (name, suffix)
                before.update({plain: "v = 0\n", copy: "v = 0\n"})
                after.update({plain: "v = 'MARK-%s'\n" % name, copy: header + "v = 'MARK-%s'\n" % name})
        # A true header is still no part of the change; two files that change nothing but that line are both shown.
        before.update({"good_a.py": "v = 0\n", "good_b.py": "v = 0\n"})
        after.update({"good_a.py": "v = 'MARK-good'\n",
                      "good_b.py": self.HEADER % ("shared/a-b/c_d.9.py", "") + "v = 'MARK-good'\n"})
        for name in ("one", "two"):
            before[name + ".py"] = self.HEADER % ("shared/old.py", "") + "v = 0\n"
            after[name + ".py"] = self.HEADER % ("shared/now_%s.py" % name, "") + "v = 0\n"
        shown = diff_part(Range(self, before, after).packet())
        for name in list(py) + list(md):
            with self.subTest(header=name):
                self.assertEqual(shown.count("+v = 'MARK-%s'" % name), 2, shown)
                self.assertIn("EVIL-" + name, shown)
        self.assertIn("shared/x.py\u240dprint('EVIL-cr')", shown)
        self.assertEqual(shown.count("+v = 'MARK-good'"), 1, shown)
        for name in ("one", "two"):
            self.assertIn("+# Source: shared/now_%s.py" % name, shown)

    def test_only_a_regular_file_is_a_log(self):
        if os.name == "nt":
            self.skipTest("POSIX: links and file modes")
        link, module = ".livingprocess/logs/T-1.md", ".livingprocess/logs/sub.md"
        config = {"owner_only": [".livingprocess/logs/**"]}
        case = OutcomeCardTests.graded_change(self, config, work=("shop/new.py",))
        case.repo.write_verdict("change.json", case.verdict("change"))
        judged = lp.commit(case.root, "verdict")
        os.makedirs(case.repo.path(".livingprocess", "logs"))
        os.symlink("/etc/passwd", case.repo.path(*link.split("/")))
        inner = case.repo.path(*module.split("/"))
        os.makedirs(inner)
        lp.git(inner, "init", "-q")
        lp.spit(os.path.join(inner, "f"), "x\n")
        lp.commit(inner, "inner")
        head = lp.commit(case.root, "a link and a submodule")
        packet = case.packet(head=head)
        for path in (link, module):
            self.assertIn(path, part(packet, "Files changed"))
            self.assertIn(path, diff_part(packet))
        code, out = run_json("size", "--changed-since", judged, root=case.root)
        self.assertEqual((out["size"], out["files"]), ("owner_only", 2), out)
        code, out = run_json("size", link, module, ".livingprocess/logs/planned.md", root=case.root)
        self.assertEqual((out["size"], out["files"]), ("owner_only", 2), out)
        out = run_json("gate", "--card", "T-1", "--base", case.base, root=case.root)[1]
        for path in (link, module):
            self.assertIn("an owner_only file changed: %s; a person must approve" % path, out["notes"])
        self.assertFalse(clerk.commit_is_current(case.root, judged, head))

    def test_undo_reads_the_keeps_tag_as_the_clerk_does(self):
        test = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_empty(self):\n        pass\n"
        card = outcome_card(("AC1", "python3 -m unittest tests.test_a.T.test_empty", "says `[keeps]` [observed]"),
                            ("AC2", "python3 -m unittest tests.test_a.T.test_empty", "[keeps]"))
        case = Range(self, {card_file("T-1"): card}, {"tests/test_a.py": test})
        got = case.undo()["tests_on_the_old_code"]
        self.assertEqual([t["criterion"] for t in got["passing"]], ["AC1"])

    def test_no_git_setting_changes_the_diffs(self):
        source = "def a():\n    return 0\n\n" + "".join("x%d = 0\n" % i for i in range(5)) + "\nB = 0\n"
        head = source.replace("return 0", "return 1").replace("B = 0", "B = 1")
        card = outcome_card(("AC1", "python3 -c 'import m; assert m.a() == 1'", ""), files="*.py")
        case = Range(self, {card_file("T-1"): card, "m.py": source, "caf\u00e9.py": "v = 0\n",
                                    "order.txt": "a\nc\na\nb\na\nb\nb\n"},  # git's two algorithms differ on it
                     {"m.py": head, "caf\u00e9.py": "v = 1\n", "order.txt": "b\nc\nb\na\na\nb\na\n"})

        def seen():
            packet = case.packet()
            pieces = case.undo()["pieces"]
            return (part(packet, "Files changed"), diff_part(packet), part(case.packet("--step", "plan"), "Diff"),
                    pieces["total"], pieces["noticed"], pieces["unnoticed"])

        plain = seen()
        self.assertEqual(plain[4], 1, plain)
        order = case.repo.path(".git", "order")
        lp.spit(order, "m.py\n")
        for key, value in (("color.ui", "always"), ("color.diff", "always"), ("diff.interHunkContext", "10"),
                           ("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"), ("diff.context", "0"),
                           ("diff.algorithm", "histogram"), ("diff.indentHeuristic", "false"),
                           ("core.quotePath", "false"), ("diff.external", "false"), ("diff.relative", "true"),
                           ("diff.orderFile", order), ("diff.suppressBlankEmpty", "true"),
                           ("diff.renames", "copies")):
            lp.git(case.root, "config", key, value)
        attributes = case.repo.path(".git", "user-attributes")
        lp.spit(attributes, "*.py -diff\n")
        lp.git(case.root, "config", "core.attributesFile", attributes)
        # git 2.43 takes `diff.suppressBlankEmpty` from the environment, not from a file.
        with mock.patch.dict(os.environ, {"GIT_DIFF_OPTS": "--unified=12",
                                          "GIT_CONFIG_PARAMETERS": "'diff.suppressblankempty'='true'"}):
            self.assertEqual(seen(), plain)

    def test_packet_shows_text_whatever_the_attributes_say(self):
        case = Range(self, {card_file("T-1"): outcome_card(), "x.py": "v = 0\n", "b.bin": "\0 0\n"},
                     {"x.py": "v = 'HIDDEN-MARK'\n", "b.bin": "\0 1\n", ".gitattributes": "x.py -diff\n"})
        shown = diff_part(case.packet())
        self.assertIn("+v = 'HIDDEN-MARK'", shown)
        self.assertIn("binary content, not shown: b.bin", shown)
        self.assertNotIn("not shown: x.py", shown)

    def test_packet_names_modes_and_odd_names(self):
        if os.name == "nt":
            self.skipTest("POSIX: links and file modes")
        case = Range(self, {card_file("T-1"): outcome_card()},
                     {"a.py": "n = 1\n", "b.py": "n = 1\n", "c, d.py": "n = 2\n"})
        os.chmod(case.repo.path("b.py"), 0o755)
        case.head = lp.commit(case.root, "mode")
        shown = diff_part(case.packet())
        self.assertIn("These files do not have the same mode: a.py 100644, b.py 100755", shown)
        self.assertIn('The next diff is the change of: "c, d.py"\n', shown)
        # A mode that both files had before is no part of the change.
        case = Range(self, {card_file("T-1"): outcome_card(), "a.py": "n = 1\n", "b.py": "n = 1\n"}, {"c.py": "\n"})
        os.chmod(case.repo.path("b.py"), 0o755)
        case.base = lp.commit(case.root, "mode")
        lp.spit(case.repo.path("a.py"), "n = 2\n")
        lp.spit(case.repo.path("b.py"), "n = 2\n")
        case.head = lp.commit(case.root, "change")
        self.assertNotIn("same mode", diff_part(case.packet()))

    def test_a_group_with_an_unlisted_file_comes_first(self):
        paths = ["a_mine.py", "b_mine.py", "z.py"]
        case = Range(self, dict({card_file("T-1"): outcome_card(files="*_mine.py")}, **{p: "v = 0\n" for p in paths}),
                     {"a_mine.py": "v = 'ALONE'\n", "b_mine.py": "v = 'MIXED'\n", "z.py": "v = 'MIXED'\n"})
        shown = diff_part(case.packet("--max-bytes", str(len(case.diff("b_mine.py").encode()))))
        self.assertIn("+v = 'MIXED'", shown)
        self.assertNotIn("+v = 'ALONE'", shown)

    def test_packet_hides_nothing_behind_a_superseded_card(self):
        plan = "## Decisions\n\n3. THIRD\n\nAFTER-THE-LIST\n"
        card = outcome_card(header="supersedes: T-2\nplan: p.md\ndecisions: 3\n")
        case = Range(self, {"other.py": "v = 0\n", "p.md": plan},
                     {card_file("T-1"): card, card_file("T-2"): outcome_card(card="T-2", files="other.py"),
                      "other.py": "v = 'OTHER'\n"})
        packet = case.packet()
        self.assertIn("+v = 'OTHER'", diff_part(packet))
        self.assertIn("THIRD", part(packet, "Decisions the card owns"))
        self.assertNotIn("AFTER-THE-LIST", part(packet, "Decisions the card owns"))

    def test_a_check_and_the_worktree_git_have_their_own_session(self):
        if os.name == "nt":
            self.skipTest("POSIX")
        card = outcome_card(("AC1", "python3 -c 'import os; raise SystemExit(os.getsid(0) != os.getpid())'", ""))
        case = Range(self, {card_file("T-1"): card}, {"a.py": "v = 1\n"})
        real = clerk.git
        with mock.patch.object(clerk, "git", side_effect=real) as git:
            self.assertEqual(case.undo()["checks_not_used"], [])
        worktrees = [c for c in git.call_args_list if "worktree" in c.args]
        self.assertTrue(worktrees)
        for call in worktrees:
            self.assertTrue(call.kwargs.get("own_group"), call.args)

    def test_undo_says_what_it_did_not_look_at(self):
        test = ("import subprocess, sys, unittest\n\n\nclass T(unittest.TestCase):\n    def test_run(self):\n"
                "        subprocess.run([sys.executable, 'tools/run.py'], check=True)\n")
        card = outcome_card(("AC1", "python3 -m unittest tests.test_a.T.test_run", ""),
                            ("AC2", "python3 tools/run.py", ""), files="tools/*.py, tests/test_a.py, fixtures/*")
        case = Range(self, {card_file("T-1"): card, "tools/run.py": "x = 0\n", "theirs.py": "v = 0\n"},
                     {"tools/run.py": "x = 1\n", "tests/test_a.py": test, "tests/helper.py": "H = 1\n",
                      "test/deep/code.py": "C = 1\n", "fixtures/data.py": "D = 1\n", "theirs.py": "v = 1\n",
                      card_file("T-2"): outcome_card(card="T-2", files="theirs.py, tests/test_theirs.py"),
                      "tests/test_theirs.py": "\n"})
        got = case.undo()
        pieces = got["pieces"]
        self.assertEqual((pieces["total"], pieces["unnoticed"]), (1, [["tools/run.py:1"]]), pieces)
        self.assertEqual(sorted(r["path"] for r in pieces["not_undone"]),
                         ["fixtures/data.py", "test/deep/code.py", "tests/helper.py"])
        for row in pieces["not_undone"]:
            self.assertIn("not a test module that a check names", row["reason"])
        self.assertEqual(pieces["left_to_other_cards"], 2)
        tests = got["tests_on_the_old_code"]["passing"]
        self.assertEqual([(t["criterion"], t.get("from_head")) for t in tests],
                         [("AC1", None), ("AC2", ["tools/run.py"])])

    def test_undo_lists_apart_a_test_that_only_failed_to_import(self):
        test = "import unittest\n%s\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        %s\n"
        files = {"tests/test_module.py": test % ("from shop.fresh import F\n", "pass"),
                 "tests/test_package.py": test % ("import brand.new\n", "pass"),
                 "tests/test_child.py": test % ("from shop import fresh\n", "pass"),
                 "tests/test_name.py": test % ("from shop.cart import Y\n", "pass"),
                 "tests/test_real.py": test % ("from shop import cart\n", "self.assertEqual(cart.X, 2)"),
                 "tests/test_missing.py": test % ("import no_such_library_here\n", "pass")}
        names = sorted(files)
        card = outcome_card(*[("AC%d" % i, "python3 -m unittest %s.T.test_it" % p[:-3].replace("/", "."), "")
                              for i, p in enumerate(names, 1)])
        case = Range(self, {card_file("T-1"): card, "shop/__init__.py": "", "shop/cart.py": "X = 1\n"},
                     dict(files, **{"shop/cart.py": "X = 2\nY = 1\n", "shop/fresh.py": "F = 1\n",
                                    "brand/new.py": "N = 1\n"}))
        got = case.undo()["tests_on_the_old_code"]

        def of(kind):
            return sorted(t["test"].split(".")[1][5:] for t in got[kind])

        self.assertEqual(of("failing_on_import"), ["child", "module", "name", "package"], got)
        self.assertEqual(of("failing"), ["missing", "real"], got)
        for row in got["failing_on_import"]:
            self.assertIn("failed", row["reason"])

    def test_a_skipped_pytest_test_is_not_a_passing_one(self):
        if importlib.util.find_spec("pytest") is None:
            self.skipTest("pytest is not installed")
        test = "import pytest\n\n\ndef test_skip():\n    pytest.skip('no')\n\n\ndef test_pass():\n    pass\n"
        name = "python3 -m pytest -q -p no:cacheprovider tests/test_a.py::test_%s"
        case = Range(self, {card_file("T-1"): outcome_card(("AC1", name % "skip", ""), ("AC2", name % "pass", ""))},
                     {"tests/test_a.py": test})
        got = case.undo()["tests_on_the_old_code"]
        self.assertEqual([t["criterion"] for t in got["passing"]], ["AC2"], got)
        self.assertEqual([(t["criterion"], t["reason"]) for t in got["not_run"]], [("AC1", "the test was skipped")])

    def test_sigterm_cleans_up_as_ctrl_c_does(self):
        if os.name == "nt":
            self.skipTest("POSIX")
        outside = tempfile.mkdtemp(prefix="lp-outside-")
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        marker, temp = os.path.join(outside, "pid"), tempfile.mkdtemp(dir=outside)
        sleep = ("python3 -c 'import os, time; open(\"%s\", \"a\").write(str(os.getpid()) + chr(10)); time.sleep(60)'"
                 % marker)
        case = Range(self, {card_file("T-1"): outcome_card(("AC1", sleep, ""))}, {"a.py": "v = 1\n"})
        worktrees = lp.git(case.root, "worktree", "list")
        for command in (["undo"], ["packet", "--run-checks"]):
            with self.subTest(command[0]):
                proc = subprocess.Popen(
                    [sys.executable, "-B", lp.CLERK, "--root", case.root] + command
                    + ["--card", "T-1", "--base", case.base, "--head", case.head], stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, env=dict(os.environ, TMPDIR=temp))
                self.addCleanup(proc.kill)
                deadline = time.monotonic() + 30
                while not (os.path.exists(marker) and lp.slurp(marker).endswith("\n")):
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.05)
                pid = int(lp.slurp(marker).split()[0])
                proc.send_signal(signal.SIGTERM)
                self.assertNotEqual(proc.wait(timeout=20), 0)
                self.assertEqual(lp.git(case.root, "worktree", "list"), worktrees)
                self.assertEqual(os.listdir(temp), [])
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)
                os.remove(marker)

    def test_the_test_script_counts_only_tests_that_ran(self):
        folder = tempfile.mkdtemp(prefix="lp-classes-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        head = "import unittest\n\n\n"
        whole = ("class Skipped(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                 "        raise unittest.SkipTest('no')\n\n    def test_it(self):\n        pass\n\n\n")
        good = "class Good(unittest.TestCase):\n    def test_it(self):\n        pass\n"
        subtests = ("class Sub(unittest.TestCase):\n    def test_it(self):\n        for n in range(3):\n"
                    "            with self.subTest(n):\n                %s\n")
        files = {"test_class.py": head + whole,
                 "test_module.py": head + "def setUpModule():\n    raise unittest.SkipTest('no')\n\n\n" + good,
                 "test_subtests.py": head + subtests % "self.skipTest('no')",
                 "test_beside.py": head + whole + good,
                 "test_some.py": head + subtests % "self.skipTest('no') if n else None"}
        for name, text in files.items():
            lp.spit(os.path.join(folder, name), text)
        for name, code, ran in (("test_class.py", 1, 0), ("test_module.py", 1, 0), ("test_subtests.py", 1, 0),
                                ("test_beside.py", 0, 1), ("test_some.py", 0, 1)):
            with self.subTest(file=name):
                proc = subprocess.run([sys.executable, "-B", os.path.join(lp.REPO, "tools", "run_test_classes.py"),
                                       name], cwd=folder, capture_output=True, text=True, timeout=60)
                self.assertEqual(proc.returncode, code, proc.stdout)
                self.assertIn(", %d tests ran" % ran, proc.stdout)
                self.assertEqual("ran no test" in proc.stdout, not ran, proc.stdout)


class RepairedTextTests(unittest.TestCase):
    def test_the_repaired_sentences(self):
        gate = "A gate is never `not applicable`.** A judge who finds nothing answers `passed`"
        silent = "When the card is not frozen or its sheet is refused, it writes no verdict"
        for path, phrases in (
                (("skills", "judge-plan", "SKILL.md"), (gate, "ask only about the card's goal",
                                                        "the card names no other card that checks it")),
                (("skills", "judge-change", "SKILL.md"), (gate, "`fail_any[0]`, files",
                                                          "`fail_any[1]`, protected behavior",
                                                          "`fail_any[2]`, out of scope work")),
                (("agents", "plan-judge.agent.md"), (silent,)),
                (("agents", "change-judge.agent.md"), (silent,)),
                (("skills", "run-living-process", "SKILL.md"), (
                    "A freeze after the build needs `--base <commit before the build>`", "Nobody repairs a lock.",
                    "It names the old one in `supersedes:`")),
                (("skills", "judge-plan", "references", "livingprocess", "sheet.md"), (
                    "one more condition on an `ai` item", "condition on a `program` item and warns",
                    "on a sheet that an older Clerk made and that is not frozen")),
                (("skills", "judge-plan", "references", "livingprocess", "verdict.md"), (
                    "No gate row is `not applicable`", "blocks the card until the owner approves",
                    "still counts toward a person's approval of the plan step",
                    "leave `rows` empty. Check it without `--card`"))):
            text = " ".join(lp.slurp(os.path.join(lp.PLUGIN, *path)).split())
            for phrase in phrases:
                with self.subTest(file=path[-1], phrase=phrase):
                    self.assertIn(phrase, text)


class AfterReviewTests(Verdicts):
    """What a review after the merge of plan 62 found. One small repository per test."""

    def changed_lines(self, packet, path):
        """The added and removed lines a packet shows of `path`: without git's ids, which always differ."""
        diff = diff_part(packet).split("diff --git a/%s b/%s\n" % (path, path), 1)[1].split("\n```", 1)[0]
        return [line for line in diff.split("\n") if line[:1] in "+-" and not line.startswith(("+++", "---"))]

    def test_packet_names_a_carriage_return(self):
        real, written = "# split at \r__import__('os')\n", "# split at \\r__import__('os')\n"
        first, second = "p\rq\np\\rq\n", "p\\rq\np\rq\n"
        case = Range(self, {card_file("T-1"): outcome_card(), "a.py": "v = 0\n"},
                     {"a.py": real, "both.py": first, "windows.py": "w = 1\r\n"})
        heads = [case.head]
        write_files(case.repo, {"a.py": written, "both.py": second})
        heads.append(lp.commit(case.root, "written"))
        for step in ("change", "plan"):
            with self.subTest(step=step):
                packets = []
                for case.head in heads:
                    packets.append(case.packet("--step", step))
                for path in ("a.py", "both.py"):
                    self.assertNotEqual(self.changed_lines(packets[0], path), self.changed_lines(packets[1], path))
                said = [re.findall(r"carriage return stands inside a line of: ([^.]*\.py(?: b/\S+\.py)?)\.", p)
                        for p in packets]
                self.assertEqual([sorted(name.split("/")[-1] for name in names) for names in said],
                                 [["a.py", "both.py"], ["both.py"]])
                self.assertNotIn("\r", packets[0])
                self.assertIn("+# split at \u240d__import__('os')", self.changed_lines(packets[0], "a.py"))
                self.assertEqual(self.changed_lines(packets[0], "windows.py"), ["+w = 1"])

    def test_only_verdict_files_stay_away_from_the_judge(self):
        case = Graded(self)
        case.repo.write_verdict("plan.json", case.verdict("plan"))
        case.repo.write_verdict("change.JSON", case.verdict("change"))
        lp.spit(case.repo.path(".livingprocess", "records", "T-1.json"), "{}\n")
        keep = lp.commit(case.root, "verdicts")
        folder = ".livingprocess/verdicts/T-1/"

        def gate():
            return run_json("gate", "--card", "T-1", "--base", case.base, root=case.root)[1]["records"][0]

        def shown(path, head):
            text = case.packet(head=head)
            listed = part(text, "Files changed") + text.split("\n## Diff\n", 1)[1].split("\n## Checklist", 1)[0]
            return path in listed

        def size():
            return run_json("size", "--changed-since", case.base, root=case.root)[1]["files"]

        self.assertEqual((gate()["ready"], size()), (True, 1), gate())
        self.assertFalse(shown(".livingprocess/verdicts/", keep))
        self.assertFalse(shown(".livingprocess/records/", keep))
        for path, link in ((folder + "x.py", False), (folder + "link.json", True),
                           (".livingprocess/records/run.sh", False), (folder + "x.json.py", False)):
            with self.subTest(path=path):
                if link:
                    os.symlink("../../../shop/new.py", case.repo.path(*path.split("/")))
                else:
                    lp.spit(case.repo.path(*path.split("/")), "Z = 3\n")
                head = lp.commit(case.root, "hidden")
                self.assertTrue(shown(path, head))
                self.assertEqual(size(), 2)
                self.assertEqual((gate()["outcome"], gate()["ready"]), ("void", False), gate())
                lp.git(case.root, "reset", "-q", "--hard", keep)
        with self.subTest("a deleted file that is no verdict voids and does not hold for good"):
            lp.spit(case.repo.path(*(folder + "x.py").split("/")), "Z = 3\n")
            case.head = lp.commit(case.root, "a script")
            case.repo.write_verdict("change.JSON", case.verdict("change"))
            lp.commit(case.root, "judged with it")
            self.assertTrue(gate()["ready"], gate())
            os.remove(case.repo.path(*(folder + "x.py").split("/")))
            case.head = lp.commit(case.root, "script gone")
            self.assertEqual(gate()["outcome"], "void", gate())
            case.repo.write_verdict("change.JSON", case.verdict("change"))
            lp.commit(case.root, "judged again")
            self.assertTrue(gate()["ready"], gate())
        with self.subTest("a file that takes the place of a deleted folder or the reverse hides nothing"):
            lp.spit(case.repo.path(*(folder + "d.json").split("/")), "{}\n")
            base = lp.commit(case.root, "a file")
            os.remove(case.repo.path(*(folder + "d.json").split("/")))
            lp.spit(case.repo.path(*(folder + "d.json/run.py").split("/")), "Z = 4\n")
            head = lp.commit(case.root, "now a folder")
            self.assertIn("d.json/run.py", part(case.packet(base=base, head=head), "Files changed"))
            self.assertIn("Z = 4", case.packet("--step", "plan", base=base, head=head))
        with self.subTest("a deleted verdict holds"):
            lp.git(case.root, "reset", "-q", "--hard", keep)
            os.remove(case.repo.path(*(folder + "change.JSON").split("/")))
            lp.commit(case.root, "verdict gone")
            self.assertEqual(gate()["outcome"], "hold", gate())
            self.assertIn("was deleted", " ".join(gate()["reasons"]))
        with self.subTest("a verdict turned into a symlink and then deleted holds"):
            lp.git(case.root, "reset", "-q", "--hard", keep)
            path = case.repo.path(*(folder + "change.JSON").split("/"))
            os.remove(path)
            os.symlink("plan.json", path)
            lp.commit(case.root, "a link")
            os.remove(path)
            lp.commit(case.root, "link gone")
            self.assertEqual(gate()["outcome"], "hold", gate())

    def test_undo_leaves_out_checks_that_read_a_commit(self):
        blob = hashlib.sha1(b"blob 6\0v = 1\n").hexdigest()
        expect = "python3 .livingprocess/bin/clerk.py expect blob a.py=%s" % blob
        case = Range(self, {card_file("T-1"): outcome_card(("AC1", expect, "")), "a.py": "v = 0\n", "keep": "k\n"},
                     {"a.py": "v = 1\n"})
        got = case.undo()
        pieces = got["pieces"]
        self.assertEqual((pieces["noticed"], pieces["unnoticed"], [p["at"] for p in pieces["not_tried"]]),
                         (0, [], [["a.py:1"]]), got)
        self.assertEqual(pieces["not_tried"][0]["reason"], "no check of the card reads the working copy")
        self.assertEqual([c["criterion"] for c in got["checks_not_used"]], ["AC1"])
        self.assertIn("reads a commit", got["checks_not_used"][0]["reason"])
        self.assertEqual([t for rows in got["tests_on_the_old_code"].values() for t in rows], [])
        unread = [expect, "git show HEAD:a.py", "git grep -q v HEAD -- a.py", "git diff --exit-code HEAD HEAD",
                  "git -c core.pager=cat diff --exit-code HEAD..HEAD", "git diff --cached --quiet",
                  "git rev-parse --verify HEAD:a.py", "git archive -o /dev/null HEAD a.py", "git blame HEAD -- a.py",
                  "git merge-base HEAD HEAD", "git ls-files --error-unmatch a.py", "git show :a.py",
                  "git grep --cached -q v -- a.py", "git --version"]
        read = ["git grep -q v -- a.py", "git diff --exit-code HEAD -- keep", "git diff --check", "git status",
                "git diff --no-index --quiet keep keep"]
        lp.spit(case.repo.path(*card_file("T-1").split("/")),
                outcome_card(*[("AC%d" % i, c, "") for i, c in enumerate(unread + read, 1)]))
        got = case.undo()
        self.assertEqual([c["check"] for c in got["checks_not_used"]], unread, got)
        for row in got["checks_not_used"]:
            self.assertIn("not the working copy", row["reason"])
        self.assertEqual(got["pieces"]["noticed"], 0, got)

    def test_undo_runs_the_old_script_for_other_tests(self):
        test = ("import subprocess, sys, unittest\n\n\nclass T(unittest.TestCase):\n    def test_new(self):\n"
                "        out = subprocess.run([sys.executable, 'tool.py'], capture_output=True, text=True)\n"
                "        self.assertEqual(out.stdout, 'new\\n')\n")
        card = outcome_card(("AC1", "python3 tool.py", ""), ("AC2", "python3 -m unittest tests.test_t.T.test_new", ""))
        case = Range(self, {card_file("T-1"): card, "tool.py": "print('old')\n"},
                     {"tool.py": "print('new')\n", "tests/test_t.py": test})
        got = case.undo()["tests_on_the_old_code"]
        self.assertEqual([(t["criterion"], t.get("from_head")) for t in got["failing"]], [("AC2", None)], got)
        self.assertEqual([(t["criterion"], t.get("from_head")) for t in got["passing"]],
                         [("AC1", ["tool.py"])], got)

    def test_undo_knows_which_files_are_tests(self):
        test = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_v(self):\n"
                "        from shop.v import V\n        self.assertEqual(V, 1)\n")
        price = ("import unittest\n\n\ndef price():\n    return %d\n\n\nclass P(unittest.TestCase):\n"
                 "    def test_p(self):\n        self.assertEqual(price(), 1)\n")
        pytest_test = "def test_v():\n    from shop.v import V\n    assert V == 1\n"
        card = outcome_card(
            ("AC1", "python3 -m unittest tests.test_a.T.test_v -k pricing", ""),
            ("AC2", "python3 -m unittest discover -s checks", ""),
            ("AC3", "python3 -m pytest -q -p no:cacheprovider spec", ""),
            ("AC4", "python3 -m unittest shop.price", ""),
            ("AC5", "python3 -m unittest discover", "[keeps]"))
        case = Range(self, {card_file("T-1"): card, "shop/__init__.py": "", "shop/v.py": "V = 0\n",
                            "shop/price.py": price % 0, "pricing.py": "R = 0\n"},
                     {"shop/v.py": "V = 1\n", "shop/price.py": price % 1, "pricing.py": "R = 1\n",
                      "shop/__init__.py": "W = 1\n", "checks/__init__.py": "",
                      "tests/test_a.py": test, "checks/test_checks.py": test, "spec/test_spec.py": pytest_test})
        got = case.undo()
        pieces, tests = got["pieces"], got["tests_on_the_old_code"]
        # `pricing` after -k is no test module: the file stays a piece of code.
        self.assertIn(["pricing.py:1"], pieces["unnoticed"], got)
        self.assertIn(["shop/__init__.py:1"], pieces["unnoticed"], got)
        self.assertEqual(pieces["total"], 3, got)
        self.assertEqual([r["path"] for r in pieces["not_undone"]], ["shop/price.py"], got)
        self.assertIn("may hold code", pieces["not_undone"][0]["reason"])
        failing = {t["criterion"] for t in tests["failing"]}
        self.assertLessEqual({"AC1", "AC2"}, failing, got)
        self.assertEqual([t.get("from_head") for t in tests["passing"] if t["criterion"] == "AC4"],
                         [["shop/price.py"]], got)
        with self.subTest("pytest"):
            if importlib.util.find_spec("pytest") is None:
                self.skipTest("pytest is not installed")
            self.assertIn("AC3", failing, got)

    def only_check(self, command, before, after):
        card = outcome_card(("AC1", command, ""))
        return Range(self, dict(before, **{card_file("T-1"): card}), after).undo()

    def test_undo_puts_the_tests_of_a_handed_folder_on_the_old_code(self):
        """Each folder on a card of its own. An empty test passes on the old code; one missing there fails."""
        empty = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        pass\n"
        cases = [("python3 -m unittest discover -s checks", {"checks/__init__.py": "", "checks/test_new.py": empty})]
        if importlib.util.find_spec("pytest") is not None:
            cases.append(("python3 -m pytest -q -p no:cacheprovider spec",
                          {"spec/test_new.py": "def test_it():\n    pass\n"}))
        for command, files in cases:
            with self.subTest(command):
                got = self.only_check(command, {"a.py": "v = 0\n"}, dict(files, **{"a.py": "v = 1\n"}))
                tests = got["tests_on_the_old_code"]
                self.assertEqual([t["test"] for t in tests["passing"]], [command], got)
                self.assertEqual(got["pieces"]["total"], 1, got)

    def test_undo_takes_no_value_of_pytest_k_for_a_module(self):
        if importlib.util.find_spec("pytest") is None:
            self.skipTest("pytest is not installed")
        got = self.only_check("python3 -m pytest -q -p no:cacheprovider -k flag spec", {"flag.py": "F = 0\n"},
                              {"flag.py": "F = 1\n", "spec/test_spec.py": "def test_flag():\n    pass\n"})
        self.assertEqual((got["pieces"]["unnoticed"], got["pieces"]["not_undone"]), ([["flag.py:1"]], []), got)

    def test_undo_names_product_code_that_the_pattern_matches(self):
        price = ("import unittest\n\n\ndef price():\n    return %d\n\n\nclass P(unittest.TestCase):\n"
                 "    def test_p(self):\n        self.assertEqual(price(), 1)\n")
        for pattern in ("price.py", "'*.py'"):
            with self.subTest(pattern):
                got = self.only_check("python3 -m unittest discover -s shop -p %s" % pattern,
                                      {"shop/__init__.py": "", "shop/price.py": price % 0},
                                      {"shop/price.py": price % 1})
                self.assertEqual([r["path"] for r in got["pieces"]["not_undone"]], ["shop/price.py"], got)
        with self.subTest("another check does not get it from the head"):
            card = outcome_card(("AC1", "python3 -m unittest discover -s shop -p '*.py'", ""),
                                ("AC2", "python3 -m unittest tests.test_t", ""))
            test = ("import unittest\nfrom shop.price import price\n\n\nclass T(unittest.TestCase):\n"
                    "    def test_t(self):\n        self.assertEqual(price(), 1)\n")
            got = Range(self, {card_file("T-1"): card, "shop/__init__.py": "", "shop/price.py": price % 0},
                        {"shop/price.py": price % 1, "tests/test_t.py": test}).undo()["tests_on_the_old_code"]
            self.assertEqual([(t["criterion"], t.get("from_head")) for t in got["passing"]],
                             [("AC1", ["shop/price.py"])], got)
            self.assertEqual([t["criterion"] for t in got["failing"]], ["AC2"], got)

    def test_undo_names_skipped_tests(self):
        test = """import unittest


class A(unittest.TestCase):
    def test_pass(self):
        pass

    def test_skip(self):
        self.skipTest("no")

    def test_subs_all(self):
        for i in (1, 2):
            with self.subTest(i=i):
                self.skipTest("no")

    def test_subs_some(self):
        for i in (1, 2):
            with self.subTest(i=i):
                if i == 1:
                    self.skipTest("no")


class B(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raise unittest.SkipTest("no")

    def test_b1(self):
        pass

    def test_b2(self):
        pass
"""
        module = "import unittest\nraise unittest.SkipTest('no')\n"
        script = test.replace("class A", "class C") + "\n\nunittest.main()\n"
        set_up = ("import unittest\n\n\ndef setUpModule():\n    raise unittest.SkipTest('no')\n\n\n"
                  "class M(unittest.TestCase):\n    def test_m(self):\n        pass\n")
        card = outcome_card(("AC1", "python3 -m unittest tests.test_s", ""),
                            ("AC2", "python3 -m unittest discover -s tests -p test_m.py", ""),
                            ("AC3", "python3 -m unittest tests.test_s.B.test_b1", ""),
                            ("AC4", "python3 -m unittest tests.test_s.A.test_subs_all", ""),
                            ("AC5", "python3 tests/script.py", ""),
                            ("AC6", "python3 -m unittest tests.test_u", ""))
        case = Range(self, {card_file("T-1"): card},
                     {"tests/test_s.py": test, "tests/test_m.py": module, "tests/script.py": script,
                      "tests/test_u.py": set_up})
        got = case.undo()["tests_on_the_old_code"]
        skipped = {}
        for row in got["not_run"]:
            self.assertEqual(row["reason"], "the test was skipped", got)
            skipped.setdefault(row["criterion"], []).append(row["test"].replace("tests.", ""))
        mixed = ["test_s.A.test_skip", "test_s.A.test_subs_all", "test_s.B.test_b1", "test_s.B.test_b2"]
        self.assertEqual({k: sorted(v) for k, v in skipped.items()},
                         {"AC1": mixed, "AC2": ["test_m"], "AC3": ["test_s.B.test_b1"],
                          "AC4": ["test_s.A.test_subs_all"], "AC6": ["test_u.M.test_m"],
                          "AC5": ["__main__.B.test_b1", "__main__.B.test_b2", "__main__.C.test_skip",
                                  "__main__.C.test_subs_all"]}, got)
        self.assertEqual(sorted(t["criterion"] for t in got["passing"]), ["AC1", "AC5"], got)
        self.assertEqual(got["failing"], [], got)
        with self.subTest("pytest"):
            if importlib.util.find_spec("pytest") is None:
                self.skipTest("pytest is not installed")
            name = "python3 -m pytest -q -p no:cacheprovider tests/test_s.py%s"
            lp.spit(case.repo.path(*card_file("T-1").split("/")),
                    outcome_card(("AC1", name % "", ""), ("AC2", name % "::A::test_subs_all", "")))
            got = case.undo()["tests_on_the_old_code"]
            skipped = {}
            for row in got["not_run"]:
                skipped.setdefault(row["criterion"], []).append(row["test"].split("::", 1)[1])
            self.assertEqual({k: sorted(v) for k, v in skipped.items()},
                             {"AC1": ["A::test_skip", "A::test_subs_all", "B::test_b1", "B::test_b2"],
                              "AC2": ["A::test_subs_all"]}, got)
            self.assertEqual([t["criterion"] for t in got["passing"]], ["AC1"], got)
            lp.spit(case.repo.path("tests", "test_p.py"),
                    "import pytest\n\npytest.skip('no', allow_module_level=True)\n")
            case.head = lp.commit(case.root, "a module skipped as a whole")
            lp.spit(case.repo.path(*card_file("T-1").split("/")), outcome_card(
                ("AC1", "python3 -m pytest -q -p no:cacheprovider tests/test_p.py", "")))
            got = case.undo()["tests_on_the_old_code"]
            self.assertEqual([(r["test"], r["reason"]) for r in got["not_run"]],
                             [("tests/test_p.py", "the test was skipped")], got)

    def test_no_failing_test_is_left_out(self):
        folder = tempfile.mkdtemp(prefix="lp-classes-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        head = "import unittest\n\n\n"
        files = {
            "test_run.py": head + "class R(unittest.TestCase):\n    def runTest(self):\n        self.fail('in-run')\n",
            "test_load.py": head + "class Made(unittest.TestCase):\n    def check(self):\n        self.fail('made')\n"
                            "\n\ndef load_tests(loader, tests, pattern):\n"
                            "    tests.addTest(Made('check'))\n    return tests\n",
            "test_own.py": head + "class S(unittest.TestSuite):\n    def run(self, result, debug=False):\n"
                           "        return super().run(result, debug)\n\n\nclass O(unittest.TestCase):\n"
                           "    def test_it(self):\n        pass\n\n\ndef load_tests(loader, tests, pattern):\n"
                           "    return S([tests])\n",
        }
        for name, text in files.items():
            lp.spit(os.path.join(folder, name), text)
        for name, needle in (("test_run.py", "in-run"), ("test_load.py", "made"), ("test_own.py", "its own way")):
            with self.subTest(name):
                proc = subprocess.run([sys.executable, "-B", os.path.join(lp.REPO, "tools", "run_test_classes.py"),
                                       name], cwd=folder, capture_output=True, text=True, timeout=60)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn(needle, proc.stdout)

    BUILD_CARD = ("plugins", "living-process", "skills", "build-card", "SKILL.md")
    TASK_CARD = ("plugins", "living-process", "skills", "write-task-card", "SKILL.md")

    def says(self, parts, *sentences):
        text = repo_text(*parts)
        for sentence in sentences:
            with self.subTest(file=parts[-2], sentence=sentence[:60]):
                self.assertIn(sentence, text)

    def never_says(self, parts, *sentences):
        text = repo_text(*parts)
        for sentence in sentences:
            with self.subTest(file=parts[-2], sentence=sentence[:60]):
                self.assertNotIn(sentence, text)

    def test_no_coder_judges_its_own_work(self):
        allowed = ("It may change its own log, and `bin/clerk.py` only when its card asks to refresh the installed "
                   "Clerk.")
        refused = ("Any other change there (a card, a sheet, a lock, the config, a verdict, a record) fails the review: "
                   "start no run, open nothing, and tell the ")
        self.says(HANDOFF,
                  "With the living process, after every coder run, finished or not, look what it changed under "
                  "`.livingprocess/` (`git diff --name-only <head before the run> <head it returned> -- "
                  ".livingprocess/`). " + allowed + " " + refused + "user what it changed.",
                  "A `change-judge` verdict counts as the one judging of the final code only when you committed it "
                  "yourself: in a commit that holds only verdicts and comes after the last commit of the run it judged. "
                  "One that came with a coder's commits counts for nothing, and the judge is still asked.",
                  "a card that has a `change-judge` verdict that counts (With the living process) is not judged again",
                  "As soon as the judges have written, commit the verdicts under `.livingprocess/verdicts/` in one "
                  "commit and push it (rule 6), before a fix run starts.",
                  "Under `.livingprocess/` change only your log, and `bin/clerk.py` only when the card asks to refresh "
                  "the installed Clerk: never a card, a sheet, a lock, `config.json`, a verdict or a record.")
        self.says(CONDUCTOR,
                  "You commit every verdict, as soon as the judge has written it, in a commit that holds only verdicts.",
                  "A `change-judge` verdict counts as the one judging of the final code only when you committed it "
                  "yourself, after the last commit of the maker run it judged. One that came with a maker's commits "
                  "counts for nothing, and the judge is still asked.",
                  "Check what every maker run changed under `.livingprocess/`, finished or not (`git diff --name-only "
                  "<head before the run> <head after it> -- .livingprocess/`, and `git status`). " + allowed + " "
                  + refused + "owner what it changed.",
                  "a card with a verdict that counts is not judged again")
        self.says(PROCESS_README, "Whoever planned the work commits the final judge's verdict as soon as it is written, "
                  "and only that verdict counts, never one that came with a maker's commits.")
        self.says(self.BUILD_CARD, "change `.livingprocess/bin/clerk.py` only when the card asks to refresh the "
                  "installed Clerk.")

    def test_fix_run_has_one_end(self):
        self.says(HANDOFF, ONE_END, NONE_BY_ITSELF + ": a commit after your verdict commit that holds more than "
                  "verdicts shows that the fix run ran.", STOPPED, NEW_CARDS,
                  "A pull request opens only at `Status: implemented`.",
                  "when the plan has cards and each one that step 2a does not leave out has a verdict of the final "
                  "judge that counts, go to step 7, whatever `Status` says.",
                  "and go to step 6 (the fix run: go to step 7).",
                  "from the tables in rule 11 and step 6 (the fix run after the final judge: step 7).",
                  "step 6 gives the next step, and after the final judge step 7.",
                  "after the final judge they handle every return of a run, `verified` or not.")
        self.says(CONDUCTOR, ONE_END, NONE_BY_ITSELF + ": a commit after your verdict commit that holds more than "
                  "verdicts shows that the fix run ran.", STOPPED, NEW_CARDS)
        self.says(PROCESS_README, ONE_END, NONE_BY_ITSELF + ".", STOPPED)
        for parts in (HANDOFF, CONDUCTOR, PROCESS_README):
            self.never_says(parts, "commit the verdicts all the same")
        # One card with a verdict is not enough: a new card of a changed plan has to be built first.
        self.never_says(HANDOFF, "holds a verdict of the final judge that counts", "once the final judge has written",
                        "were its fix run")
        self.says(HANDOFF, "A red CI job on the pull request is a failed run with its cause from rule 11 and goes to "
                  "the user too; after the final judge it is open and blocking, and no other run starts by itself.")

    def test_blocking_notes_are_fixed(self):
        for parts in (HANDOFF, CONDUCTOR, PROCESS_README):
            self.says(parts, FINDINGS[1], LOCK)
        self.says(self.BUILD_CARD, LOCK,
                  "After the change judge, fix in new commits the `failed` and `not run` rows, on a card without a "
                  "grading sheet the suspected bugs, and every note that names a security problem, possible data loss "
                  "or a wrong result; never edit the judge's verdict. Any other note is for the person and is listed in "
                  "the pull request.")
        self.says(CONDUCTOR, "a judge's remark outside the sheet is a note, which never changes that result (step 5 "
                  "says where it goes).")
        self.never_says(self.BUILD_CARD, "fix it only when they ask", "needs a new card and approve")
        self.never_says(CONDUCTOR, "not a reason to fix or to hold", "write a new card and approve it again",
                        "return to step 2 with a new card. It names")

    def test_a_broken_lock_has_one_answer(self):
        for parts in (HANDOFF, CONDUCTOR, PROCESS_README):
            self.says(parts, FINDINGS[0], STILL_STOPS)
            self.never_says(parts, "broken lock is a wrong result", "lock counts as a wrong result",
                            "A `hold` gets the fix run.", "goes to a fix, not around")
        case = Graded(self)
        card = case.repo.path(*card_file("T-1").split("/"))
        lp.spit(card, lp.slurp(card).replace("## Goal\n", "## Goal\n\nMore.\n"))
        lp.commit(case.root, "changed")
        record = run_json("gate", "--card", "T-1", "--base", case.base, root=case.root)[1]["records"][0]
        reasons = " ".join(record["reasons"])
        self.assertIn("write a new card that names this one in `supersedes:`", reasons)
        self.assertNotIn("approve it", reasons)

    def test_a_coder_that_changed_the_process_files_leaves_a_choice(self):
        self.says(HANDOFF, "tell the user what it changed. The choices: on their word, a new run whose prompt says to "
                  "drop those commits with `git push --force-with-lease`, or stop.")

    def test_every_waiting_case_gets_its_pull_request(self):
        for parts in (HANDOFF, CONDUCTOR, PROCESS_README):
            self.says(parts, CASES, CASES_OPEN, ONLY_THEN, NEVER_SMALL)
        self.says(HANDOFF, "A part with no card and no such mark stops",
                  "A part on the Clerk, CI, a gate, the judges' rules or security can never be marked: stop and tell "
                  "the user.")
        self.says(CONDUCTOR, "never be marked, and a part with no card and no mark stops. Outside a plan, any other "
                  "change without a card stops too.")
        self.says(PROCESS_README, "a part on one of those can never be marked, and a part with no card and no mark "
                  "stops.")
        self.says(REASONING_README, "for a change that may go without a card, a card held twice, a card fixed after "
                  "the final judge and a passed card at stage `person` the pull request opens in both modes")

    def test_what_follows_a_first_hold(self):
        self.says(WRITE_PLAN, "A first `hold` gets a new card that fixes the failed rows and names the held one in "
                  "`supersedes:`, judged once more.",
                  "The cards are frozen while the plan is a `draft`: the tag becomes true with the plan's approval")
        self.says(self.TASK_CARD, "A card of a plan is frozen and judged while the plan is a `draft`; a card without a "
                  "plan is frozen after the person's yes.",
                  "written before work starts and frozen before a judge reads it.")
        self.never_says(self.TASK_CARD, "Freeze only an approved card", "Once the card is approved", "frozen once")
        self.says(CONDUCTOR, "A card without a plan needs their yes before the freeze; a card of a plan needs none of "
                  "its own.")

    # One digest for each block of the two skills that drive a run: a heading, a numbered item or a bold bullet. A
    # sentence or table row that is added, removed or turned changes its block, whatever its words. After a change that
    # is meant, read the whole block and put its new digest here.
    PINNED = {
        HANDOFF: (
            "dee97643fa7d", "5e475970f353", "459ecf637643", "fb3222270b9f", "78293f92b90c", "380d3f55fac1",
            "e6baddc19522", "36980d4b09fe", "84c37678cd74", "ee2f4de3ef8b", "386c2dafa15d", "6af44738803e",
            "1ade1b3943b1", "c7abd8a07a74", "c12684d233eb", "17b078b4d237", "9f77010f0e9d", "dd89b75ce213",
            "7254c09ad233", "e9528eb90238", "d2d5d4396944", "de3a511786c8", "a6e24eb2474c", "85b672564bef",
            "24cb72d7354d", "8a700e0dea34", "acb25036f9a7", "af2218898daa", "ad74752b2a9a", "10518ed4ee06",
            "1aebb690d51c", "04e379c6932b", "b6a6a385f34f", "a77c1611e513", "feb20c4bb011", "8e976a542174",
            "add15468e287", "a11517cdfc53", "1a41da2bb17f", "7fc9bc6b4450", "5abac1b2c5f2", "8029ee0604d1",
            "0e4b5ebb2126",
        ),
        CONDUCTOR: (
            "47b7a3c7afc3", "84c37678cd74", "7c9468cf73e4", "308b760911b4", "af2218898daa", "b1fadee8cbf8",
            "f6d1df1897cc", "f149377209fd", "6d07457e5395", "12c3cc3cfd35", "2016778a2c32", "04f2c1cc48f3",
            "df54fafe1cd9", "80e470955cc4", "7c152d24697b", "04e379c6932b", "8f8ed8f5a5db", "4c74c7963cb4",
            "5dcf6efdfeb3", "a73df8d3b291", "5c63a32a20df", "9c9640df22c8", "3a861220f8fa", "de33fd9fdc3f",
            "3564da2c7b20", "35c879f95643", "c7d1aa7fdeb9", "2697fb82e74a", "7456d1859459", "747ec79c3448",
            "f94d1fc23283", "fb51ce34d2ec", "6505d28bf2d6", "fde04fc623c0", "1733b615efb3",
        ),
    }

    @staticmethod
    def blocks(parts):
        raw = lp.slurp(os.path.join(lp.REPO, *parts))
        return [" ".join(block.replace("**", "").split())
                for block in re.split(r"(?m)^(?=## |\d+[a-z]?\. |- \*\*)", raw)]

    @staticmethod
    def digests(blocks):
        return tuple(hashlib.sha256(block.encode("utf-8")).hexdigest()[:12] for block in blocks)

    def unpinned(self, parts, blocks):
        """The blocks whose text is not the pinned one, and every block when their number differs."""
        pinned = self.PINNED[parts]
        if len(blocks) != len(pinned):
            return blocks
        return [block for block, got, want in zip(blocks, self.digests(blocks), pinned) if got != want]

    TURNED = {
        "merges without the owner's yes": {
            HANDOFF: ("8. Merge only when the user asks.",
                      "8. Merge as soon as the gate is ready.", "Then land it without waiting for the owner."),
            CONDUCTOR: ("Merge only on the owner's yes.",
                        "Merge when both judges passed.", "A quiet owner counts as a yes."),
        },
        "asks a judge again": {
            HANDOFF: ("no judge is asked twice.",
                      "then ask a fresh judge until one passes the change.", "A second opinion is always welcome."),
            CONDUCTOR: ("no judge is asked twice.",
                        "then ask a fresh judge until one passes the change.", "Judge the fixes again."),
        },
        "starts another fix run": {
            HANDOFF: (ONE_FIX, "After the final judge there are as many fix runs as it takes.",
                      "Send what is left to one more coder."),
            CONDUCTOR: (ONE_FIX, "After the final judge there are as many fix runs as it takes.",
                        "Send what is left to one more maker."),
        },
        "lets the verdict push change code": {
            HANDOFF: ("that push changes nothing outside `.livingprocess/verdicts/`",
                      "that push may carry small code fixes", "Add your own repairs to that push."),
            CONDUCTOR: ("in a commit that holds only verdicts.", "in a commit that may hold code too.",
                        "Small repairs may ride in the same commit."),
        },
        "lets somebody else change the mode": {
            HANDOFF: (None, "Set the mode to shadow when the gate stops you.", "The coder may edit the mode."),
            CONDUCTOR: ("Only the owner changes the mode.", "Anyone on the task changes the mode.",
                        "Switch to shadow when the gate stops you."),
        },
        "opens although a required check failed": {
            HANDOFF: ("open nothing either, unless the user has seen it and said what to do (rule 12).",
                      "open the pull request and mention it there.", "A red required check is fine for a draft."),
            CONDUCTOR: ("a failed check of the card is a wrong result.",
                        "a failed check of the card is only a known limit.", "A red required check does not stop it."),
        },
    }

    def test_a_turned_rule_is_noticed(self):
        for parts in (HANDOFF, CONDUCTOR):
            blocks = self.blocks(parts)
            with self.subTest(file=parts[-2]):
                self.assertEqual(self.unpinned(parts, blocks), [])
            for kind, per_file in self.TURNED.items():
                rule, *turned = per_file[parts]
                holds = [i for i, block in enumerate(blocks) if rule and rule in block]
                with self.subTest(file=parts[-2], kind=kind):
                    self.assertTrue(holds or rule is None, "the rule is gone: %s" % rule)
                    for sentence in turned:
                        changed = list(blocks)
                        at = holds[0] if holds else len(blocks) - 1
                        changed[at] += " " + sentence
                        self.assertTrue(self.unpinned(parts, changed), "added: " + sentence)
                        if holds:
                            changed[at] = blocks[at].replace(rule, sentence)
                            self.assertTrue(self.unpinned(parts, changed), "in place of the rule: " + sentence)
                        self.assertTrue(self.unpinned(parts, blocks + [sentence]), "as a new block: " + sentence)

    def test_copies_and_reasons_follow_the_rules(self):
        for name in ("sheet.md", "task-card.md", "verdict.md"):
            text = lp.slurp(os.path.join(lp.REPO, "shared", "references", "livingprocess", name))
            note, rest = text.split("\n\n", 1)
            body, added = rest.split("\n## How this plugin applies it\n", 1)
            body = body.encode("utf-8")
            with self.subTest(file=name):
                # The plugin's own section is pinned: read all of it for a contradiction before a new digest goes in.
                self.assertEqual(hashlib.sha256(" ".join(added.split()).encode("utf-8")).hexdigest()[:12],
                                 PINNED_APPLIES[name])
                self.assertIn("at commit `%s`" % SPEC_COMMIT, note)
                self.assertEqual(hashlib.sha1(b"blob %d\0" % len(body) + body).hexdigest(), SPEC_BLOBS[name])
        case = Graded(self)
        case.repo.write_verdict("plan.json", case.verdict("plan"))
        case.repo.write_verdict("change.json", case.verdict("change", {"scope": "failed"}, "hold"))
        lp.commit(case.root, "verdicts")
        record = run_json("gate", "--card", "T-1", "--base", case.base, root=case.root)[1]["records"][0]
        reasons = " ".join(record["reasons"])
        self.assertEqual((record["outcome"], record["ready"]), ("hold", False), record)
        self.assertIn("every current verdict must pass, and the final code is judged once: fix it in the one fix run, "
                      "then the owner's review decides", reasons)
        self.assertNotIn("judge again", reasons)

    def test_the_repair_is_released(self):
        version = re.search(r'^VERSION = "([\d.]+)"$', lp.slurp(lp.CLERK), re.M).group(1)
        self.assertEqual(version, "0.6.2")
        self.assertIn("# clerk-version: 0.6.2", lp.slurp(lp.CLERK))
        for name, number in (("living-process", "0.8.0"), ("reasoning", "0.9.1")):
            for folder in (".claude-plugin", os.path.join(".github", "plugin")):
                data = json.loads(lp.slurp(os.path.join(lp.REPO, "plugins", name, folder, "plugin.json")))
                self.assertEqual(data["version"], number, (name, folder))
            for path in ((".claude-plugin", "marketplace.json"), (".github", "plugin", "marketplace.json"),
                         ("catalog.json",)):
                data = json.loads(lp.slurp(os.path.join(lp.REPO, *path)))
                entry = next(p for p in data["plugins"] if p["name"] == name)
                self.assertEqual(entry["version"], number, (name, path))
        self.says(PROCESS_README, "Version 0.8.0 (Clerk 0.6.2)", "`clerk.py` (0.6.2)")
        self.says((".github", "verification", "features", "plugin-living-process.md"), "(Clerk 0.6.2)")
        guide = lp.slurp(os.path.join(lp.REPO, "doc", "living-process-gate-setup.md"))
        self.assertEqual(set(re.findall(r"Clerk (\d+\.\d+\.\d+)", guide)), {version})
        log = lp.slurp(os.path.join(lp.REPO, "CHANGELOG.md")).split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
        entries = [" ".join(e.split()) for e in re.split(r"\n(?=- |### )", log) if "`living-process` 0.7.1" in e]
        self.assertEqual(len(entries), 1)
        for needle in ("Clerk 0.6.1", "`reasoning` 0.9.1", "final judge counts only when", "fails the review",
                       "one end", "nobody repairs a lock", "unusable verdict file", "first `hold`",
                       "reason for a held change", "carriage return", "`.json`", "`undo`", "test script",
                       "`setup_repo.py --update`"):
            with self.subTest(needle=needle):
                self.assertIn(needle, entries[0])
        proc = subprocess.run([sys.executable, "-B", os.path.join(lp.REPO, "tools", "validate.py")],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_undo_keeps_a_timeout_beside_the_skipped_tests(self):
        test = ("import time, unittest\nimport tool\n\n\nclass T(unittest.TestCase):\n"
                "    @unittest.skip('not here')\n    def test_a(self):\n        pass\n\n"
                "    def test_b(self):\n        if tool.V == 'old':\n            time.sleep(60)\n")
        card = outcome_card(("AC1", "python3 -m unittest tests.test_t", ""))
        case = Range(self, {card_file("T-1"): card, "tool.py": "V = 'old'\n"},
                     {"tool.py": "V = 'new'\n", "tests/test_t.py": test})
        rows = case.undo("--max-seconds", "8")["tests_on_the_old_code"]["not_run"]
        self.assertEqual([(t["test"], t["reason"]) for t in rows],
                         [("tests.test_t.T.test_a", "the test was skipped"),
                          ("python3 -m unittest tests.test_t", "the total time limit of 8 s")], rows)

    def test_undo_takes_an_added_submodule_named_like_a_package_file(self):
        case = Range(self, {card_file("T-1"): outcome_card(("AC1", "python3 -m unittest discover -s .", ""))},
                     {"a.py": "v = 1\n"})
        os.makedirs(case.repo.path("vendor", "__init__.py"))
        lp.git(case.root, "update-index", "--add", "--cacheinfo", "160000,%s,vendor/__init__.py" % case.base)
        case.head = lp.commit(case.root, "a submodule")
        rows = case.undo()["pieces"]["not_tried"]
        self.assertIn(["vendor/__init__.py:1"], [row["at"] for row in rows], rows)

    def test_undo_counts_only_the_skips_of_the_test_itself(self):
        test = ("import unittest\nimport tool\n\n\nclass T(unittest.TestCase):\n    def test_new(self):\n"
                "        class Inner(unittest.TestCase):\n            @classmethod\n"
                "            def setUpClass(cls):\n                raise unittest.SkipTest('inner')\n\n"
                "            def test_inner(self):\n                pass\n\n"
                "        unittest.defaultTestLoader.loadTestsFromTestCase(Inner).run(unittest.TestResult())\n"
                "        self.assertEqual(tool.V, 'new')\n")
        card = outcome_card(("AC1", "python3 -m unittest tests.test_t.T.test_new", ""))
        case = Range(self, {card_file("T-1"): card, "tool.py": "V = 'old'\n"},
                     {"tool.py": "V = 'new'\n", "tests/test_t.py": test})
        got = case.undo()["tests_on_the_old_code"]
        self.assertEqual(([t["test"] for t in got["failing"]], got["not_run"]),
                         (["tests.test_t.T.test_new"], []), got)


class ReleaseTests(unittest.TestCase):
    def entry(self, version):
        """The changelog entry of plan 57 for `version`, under any heading, released or not."""
        text = lp.slurp(os.path.join(lp.REPO, "CHANGELOG.md"))
        entries = [e for e in re.split(r"\n(?=- |### |## )", text)
                   if "plan 57" in e and "`living-process` " + version in e]
        self.assertEqual(len(entries), 1)
        return " ".join(entries[0].split())

    def test_changelog_entry_of_0_5_0(self):
        entry = self.entry("0.5.0")
        for needle in ("plan 57", "`living-process` 0.5.0", "grading sheet", "`/1`", "`pass_mark`", "`normal_use`",
                       "`gates`", "`card lint`", "`expect`", "`agree`", "`setup_repo.py --update`"):
            with self.subTest(needle):
                self.assertIn(needle, entry)

    def test_changelog_entry_of_0_5_1(self):
        entry = self.entry("0.5.1")
        for needle in ("part D", "`Must not change`", "`Out of scope`", "complete and honest build", "`not applicable`",
                       "`program` item takes no added condition", "`hold` in the old format", "`agree` refuses",
                       "sealed with a sheet by", "run `sheet` again", "`setup_repo.py --update`"):
            with self.subTest(needle):
                self.assertIn(needle, entry)


if __name__ == "__main__":
    unittest.main()
