#!/usr/bin/env python3
"""The Clerk's grading sheet (shared/scripts/clerk.py): `sheet`, the seal of `card freeze`, `gate` and `packet`.

Each test builds a temporary git repository. The Clerk is loaded as a module and `main` is called in this process,
so exit codes and output are what a caller sees. No network and no model call; nothing writes to this checkout.

    python3 tests/test_living_process_sheet.py
"""

import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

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

PLAN_IDS = ["AC1", "AC2", "AC3", "D:3", "F:shop/cart.py", "F:shop/coupon.py", "failure-case", "scope", "size",
            "one-run", "intent", "lock"]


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


def add_sheet(case):
    """The sheet the Clerk would make, put beside a card without one."""
    case.write(clerk.sheet_bytes(clerk.build_sheet(CARD, clerk.load_config(case.root))).decode("ascii"))


def item(sheet, step, item_id):
    return next(i for i in sheet["items"] if i["step"] == step and i["id"] == item_id)


def ids(sheet, step):
    return [i["id"] for i in sheet["items"] if i["step"] == step]


class SheetTests(unittest.TestCase):
    def test_plan_items_are_the_checklist_plus_lock(self):
        case = Case(self)
        sheet = case.make()
        self.assertEqual(sorted(sheet), ["card", "format", "items", "normal_use", "pass_mark"])
        self.assertEqual((sheet["format"], sheet["card"], sheet["pass_mark"], sheet["normal_use"]),
                         ("livingprocess.sheet/1", "T-1", 0.9, []))
        self.assertEqual(ids(sheet, "plan"), [i for i, _ in clerk.checklist_items(CARD)] + ["lock"])
        self.assertEqual(ids(sheet, "plan"), PLAN_IDS)

    def test_change_items_for_criteria_decisions_files_and_gates(self):
        gates = ["Every script runs on Windows.", "No new dependency.", "Exit codes are documented."]
        case = Case(self, config={"gates": gates, "normal_use": ["Windows paths"], "pass_mark": 0.5})
        sheet = case.make()
        self.assertEqual(ids(sheet, "change"), ["AC1", "AC2", "AC3", "D:3", "F:shop/cart.py", "F:shop/coupon.py",
                                                "scope", "security", "N:1", "N:2", "N:3", "intent", "lock"])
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
        item(sheet, "change", "AC1")["pass_all"].append("the error names the coupon")
        case.write(sheet)
        lp.spit(case.repo.path(".livingprocess", "config.json"),
                json.dumps({"pass_mark": 0.7, "normal_use": ["Linux"], "gates": ["No new dependency."]}))
        again = case.make()
        with self.subTest("weight"):
            self.assertEqual((item(again, "plan", "AC1")["weight"], item(again, "change", "AC1")["weight"]), (3, 1))
        with self.subTest("added conditions"):
            self.assertEqual(item(again, "plan", "AC1")["fail_any"], item(sheet, "plan", "AC1")["fail_any"])
            self.assertEqual(item(again, "change", "AC1")["pass_all"], item(sheet, "change", "AC1")["pass_all"])
            self.assertEqual(item(again, "plan", "AC2")["fail_any"], item(sheet, "plan", "AC2")["fail_any"])
        with self.subTest("changed settings"):
            self.assertEqual((again["pass_mark"], again["normal_use"]), (0.7, ["Linux"]))
            self.assertIn("N:1", ids(again, "change"))
        with self.subTest("a sheet that cannot be read is not overwritten"):
            case.write("{")
            self.assertEqual(run_json("sheet", "--card", "T-1", root=case.root)[0], 1)
            self.assertEqual(lp.slurp(case.sheet), "{")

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
        self.assertEqual(ids(again, "plan"), ["AC1", "AC2", "AC4", "D:3", "D:5", "F:shop/coupon.py",
                                              "F:shop/new.py", "failure-case", "scope", "size", "one-run", "intent",
                                              "lock"])
        self.assertEqual(item(again, "plan", "AC1")["weight"], 2)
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

    def test_freeze_accepts_a_raised_weight_and_an_added_condition(self):
        for weight, step, item_id, key in ((2, "plan", "AC1", "fail_any"), (3, "change", "AC1", "pass_all"),
                                           (3, "change", "lock", "fail_any")):
            with self.subTest(weight=weight, step=step, item=item_id):
                case = Case(self)
                sheet = case.make()
                item(sheet, step, item_id)["weight"] = weight
                item(sheet, step, item_id)[key].append("an added condition")
                case.write(sheet)
                before = lp.slurp(case.sheet)
                code, out = case.freeze()
                self.assertEqual(code, 0, out)
                self.assertEqual(lp.slurp(case.sheet), before)
                self.assertNotEqual(case.gate()["outcome"], "veto")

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
        for path in CONFIGS:
            with self.subTest(path=path):
                data = json.loads(lp.slurp(path))
                self.assertEqual(data["pass_mark"], 0.9)
                self.assertEqual(data.get("gates", []), [])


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
            for needle in ("weight: 3, gate: no", "fail_any[0]: the check cannot run", "fail_any[4]: an added",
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


if __name__ == "__main__":
    unittest.main()
