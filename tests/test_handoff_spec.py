#!/usr/bin/env python3
"""The TLA+ model of the plan hand-off protocol is held to the text it models.

The model lives in `.github/skills/skills-verification-kit/specs/`. These tests do not run TLC (CI's `handoff_spec`
job and the kit's `tlc` row do); they check that the `Status` values in the model equal the ones the hand-off
text uses, that every invariant is documented beside its rule, that each mutant config differs only in its one
constant, and that the CI job runs the commands of the kit's `tlc` row with the jar the CLI pins. When `java` and a
`tla2tools.jar` with the pinned hash are present (`TLA2TOOLS_JAR`), one more test runs TLC on all three configs.

    python3 tests/test_handoff_spec.py
"""

import hashlib
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(REPO, ".github", "skills", "skills-verification-kit")
SPECS = os.path.join(KIT, "specs")
HANDOFF = os.path.join(REPO, "plugins", "reasoning", "skills", "coder-handoff", "SKILL.md")
TEMPLATE = os.path.join(REPO, "plugins", "reasoning", "skills", "write-plan", "references", "plan-template.md")
AGENTS = os.path.join(REPO, "AGENTS.md")
WORKFLOW = os.path.join(REPO, ".github", "workflows", "validate.yml")


def slurp(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def load_cli():
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        path = os.path.join(KIT, "scripts", "verify")
        loader = importlib.machinery.SourceFileLoader("verify_cli_for_spec", path)
        spec = importlib.util.spec_from_loader("verify_cli_for_spec", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


verify = load_cli()


def quoted(text):
    return set(re.findall(r'"([^"]+)"', text))


def spec_statuses(tla):
    found = re.search(r"(?m)^Statuses\s*==\s*\{([^}]*)\}", tla)
    return quoted(found.group(1)) if found else set()


def handoff_statuses(skill):
    """The values in the routing list of step 1 of coder-handoff: one bullet per `Status` it routes by."""
    step = skill.split("1. **Read the repository's instructions**", 1)[-1].split("2. **Approve.**", 1)[0]
    return set(re.findall(r"(?m)^\s+- `([A-Za-z][\w-]*)`", step))


def template_statuses(template):
    found = re.search(r"(?m)^Status:\s*([^—\n]+?)\s*(?:—|$)", template)
    return {part.strip() for part in found.group(1).split("|")} if found else set()


def agents_statuses(agents):
    """The values AGENTS.md names for `Status`: `Status: approved`, and `Status` is or to `<value>`."""
    return set(re.findall(r"`Status: (\w+)`", agents)) | set(re.findall(r"`Status`\s+(?:is|to)\s+`(\w+)`", agents))


def status_problems(tla, skill, template, agents):
    spec = spec_statuses(tla)
    if not spec:
        return ["the spec has no `Statuses == {...}` set"]
    problems = []
    for name, found in (("coder-handoff SKILL.md", handoff_statuses(skill)), ("the plan template", template_statuses(template))):
        if found != spec:
            problems.append("%s has Status values %s, the spec has %s" % (name, sorted(found), sorted(spec)))
    # AGENTS.md names only the two values a coder meets; `draft`, where a plan starts, is not among them.
    named = agents_statuses(agents)
    if named != spec - {"draft"}:
        problems.append("AGENTS.md names Status values %s, the spec has %s besides draft" % (sorted(named), sorted(spec - {"draft"})))
    return problems


def cfg_invariants(cfg):
    body = re.split(r"(?m)^INVARIANTS?\s*$", cfg, maxsplit=1)[1]
    names = []
    for line in body.splitlines():
        word = line.strip()
        if re.fullmatch(r"[A-Za-z_]\w*", word):
            names.append(word)
        elif word:
            break
    return names


def readme_rows(readme):
    return re.findall(r"(?m)^\| `(\w+)` \|", readme)


def invariant_problems(tla, cfg, mutant_cfg, readme):
    problems = []
    names = cfg_invariants(cfg)
    if not names:
        return ["the config lists no invariants"]
    if cfg_invariants(mutant_cfg) != names:
        problems.append("the mutant config lists other invariants than the main config")
    rows = readme_rows(readme)
    for name in names:
        if not re.search(r"(?m)^%s\b[^\n]*==" % re.escape(name), tla):
            problems.append("invariant %s is not defined in the spec" % name)
        if name not in rows:
            problems.append("invariant %s has no row in specs/README.md" % name)
    for name in rows:
        if name not in names:
            problems.append("specs/README.md has a row for %s, which the config does not check" % name)
    return problems


def constants(cfg):
    return dict(re.findall(r"(?m)^\s+(\w+)\s*=\s*(\w+)\s*$", cfg.split("INVARIANT", 1)[0]))


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.tla = slurp(SPECS, "HandoffProtocol.tla")
        self.skill = slurp(HANDOFF)
        self.template = slurp(TEMPLATE)
        self.agents = slurp(AGENTS)

    def test_the_spec_and_the_hand_off_text_use_the_same_status_values(self):
        self.assertEqual(spec_statuses(self.tla), {"draft", "approved", "implemented"})
        self.assertEqual(status_problems(self.tla, self.skill, self.template, self.agents), [])

    def test_changing_a_status_in_coder_handoff_makes_it_fail(self):
        changed = self.skill.replace("implemented", "done")
        problems = status_problems(self.tla, changed, self.template, self.agents)
        self.assertTrue(any("coder-handoff" in p for p in problems), problems)

    def test_changing_a_status_in_the_plan_template_makes_it_fail(self):
        changed = self.template.replace("draft | approved | implemented", "draft | approved | merged")
        self.assertTrue(any("plan template" in p for p in status_problems(self.tla, self.skill, changed, self.agents)))

    def test_changing_a_status_in_agents_makes_it_fail(self):
        changed = self.agents.replace("`Status: approved`", "`Status: accepted`")
        self.assertTrue(any("AGENTS.md" in p for p in status_problems(self.tla, self.skill, self.template, changed)))

    def test_changing_a_status_in_the_spec_makes_it_fail(self):
        changed = self.tla.replace('"implemented"', '"done"')
        self.assertTrue(status_problems(changed, self.skill, self.template, self.agents))


def step_six(skill):
    return skill.split("6. **If any criterion is not met,**", 1)[-1].split("7. **If every criterion is met,**", 1)[0]


def step_six_problems(skill):
    """Step 6 must send the review-fix run through `approved`, as the model does, and never tell it to leave Status alone."""
    text = " ".join(step_six(skill).split())
    problems = []
    if re.search(r"leave `Status`\s+alone|leave `Status` untouched|do not (?:change|touch) `Status`", text):
        problems.append("step 6 tells the run to leave Status alone")
    if "back to `approved`" not in text:
        problems.append("step 6 does not set Status back to approved first")
    if "changes only `Status` to `implemented`" not in text:
        problems.append("step 6 does not end with a Status-only implemented commit")
    return problems


class ReviewFixStepTests(unittest.TestCase):
    def setUp(self):
        self.skill = slurp(HANDOFF)

    def test_step_6_sets_status_back_to_approved_before_fixing_and_to_implemented_last(self):
        self.assertEqual(step_six_problems(self.skill), [])

    def test_step_6_telling_the_run_to_leave_status_alone_makes_it_fail(self):
        old = "first sets `Status` back to `approved`"
        self.assertIn(old, self.skill)
        changed = self.skill.replace(old, "should fix the gaps and leave `Status`\n   alone, never going back to `approved`")
        self.assertIn("step 6 tells the run to leave Status alone", step_six_problems(changed))

    def test_step_6_without_the_return_to_approved_makes_it_fail(self):
        changed = self.skill.replace("back to `approved`", "to `approved`")
        self.assertIn("step 6 does not set Status back to approved first", step_six_problems(changed))

    def test_the_readme_no_longer_lists_step_6_as_a_difference(self):
        self.assertNotIn("step 6", slurp(SPECS, "README.md"))


class InvariantTests(unittest.TestCase):
    def setUp(self):
        self.tla = slurp(SPECS, "HandoffProtocol.tla")
        self.cfg = slurp(SPECS, "HandoffProtocol.cfg")
        self.mutant = slurp(SPECS, "HandoffProtocolMutant.cfg")
        self.late_push = slurp(SPECS, "HandoffProtocolLatePushMutant.cfg")
        self.readme = slurp(SPECS, "README.md")

    def test_every_invariant_is_defined_and_has_a_row_beside_its_rule(self):
        names = cfg_invariants(self.cfg)
        for required in ("CoderStartsOnlyWhenApproved", "PlannerNeverPushesAfterApproval", "PullRequestOnlyAfterReviewPassed",
                         "MergeOnlyOnUserWord", "ImplementedOnlyByStatusOnlyCommit"):
            self.assertIn(required, names)
        self.assertEqual(invariant_problems(self.tla, self.cfg, self.mutant, self.readme), [])
        self.assertEqual(invariant_problems(self.tla, self.cfg, self.late_push, self.readme), [])

    def test_an_invariant_with_no_row_makes_it_fail(self):
        changed = "\n".join(l for l in self.readme.splitlines() if not l.startswith("| `MergeOnlyOnUserWord`")) + "\n"
        problems = invariant_problems(self.tla, self.cfg, self.mutant, changed)
        self.assertIn("invariant MergeOnlyOnUserWord has no row in specs/README.md", problems)

    def test_an_invariant_the_spec_does_not_define_makes_it_fail(self):
        changed = self.cfg.replace("TypeOK", "TypeOK\n    NoSuchInvariant")
        problems = invariant_problems(self.tla, changed, changed, self.readme)
        self.assertIn("invariant NoSuchInvariant is not defined in the spec", problems)

    def test_each_mutant_differs_from_the_main_config_only_in_its_one_constant(self):
        main = constants(self.cfg)
        self.assertEqual(main["AllowEarlyPullRequest"], "FALSE")
        self.assertEqual(main["AllowLatePlannerPush"], "FALSE")
        for text, flipped in ((self.mutant, "AllowEarlyPullRequest"), (self.late_push, "AllowLatePlannerPush")):
            mutant = constants(text)
            self.assertEqual(mutant[flipped], "TRUE", flipped)
            self.assertEqual({k: v for k, v in main.items() if k != flipped}, {k: v for k, v in mutant.items() if k != flipped})
            self.assertEqual(self.cfg.replace("%s = FALSE" % flipped, "%s = TRUE" % flipped), text)

    def test_the_late_push_constant_is_what_enables_the_planner_push_and_nothing_else_sets_the_flag(self):
        """The invariant is not vacuous: an action sets `latePlannerPush`, and only the constant enables it."""
        setters = re.findall(r"(?m)^(\w+) ==\n(?:(?!^\S).*\n)*?.*latePlannerPush' = ", self.tla)
        self.assertEqual(setters, ["PlannerPushesLate"])
        body = re.search(r"(?ms)^PlannerPushesLate ==\n(.*?)\n\n", self.tla).group(1)
        self.assertIn("/\\ AllowLatePlannerPush", body)
        self.assertIn("PlannerPushesLate", re.search(r"(?ms)^Next ==\n(.*?)\n\n", self.tla).group(1))

    def test_a_spec_with_no_action_that_can_push_late_is_caught(self):
        changed = self.tla.replace("    \\/ PlannerPushesLate\n", "")
        self.assertNotIn("PlannerPushesLate", re.search(r"(?ms)^Next ==\n(.*?)\n\n", changed).group(1))

    def test_the_readme_says_where_the_model_and_the_text_differ(self):
        self.assertIn("Where the model and the text differ", self.readme)


class CiJobTests(unittest.TestCase):
    """The CI job and the kit's `tlc` row run the same commands, with the jar the CLI pins."""

    def setUp(self):
        self.workflow = slurp(WORKFLOW)
        self.jobs = verify.parse_workflow(self.workflow)
        rows = verify.parse_checks(slurp(KIT, "SKILL.md"))
        self.row = next(r for r in rows if r["name"] == "tlc")

    def test_the_ci_job_downloads_the_pinned_jar_and_runs_the_commands_of_the_tlc_row(self):
        job = self.jobs["handoff_spec"]
        digest = verify.PINNED_FILES["TLA2TOOLS_JAR"][1]
        self.assertEqual(digest, "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88")
        self.assertIn("TLA2TOOLS_SHA256: " + digest, self.workflow)
        self.assertIn("tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar", self.workflow)
        self.assertIn("sha256sum -c -", self.workflow)
        self.assertRegex(self.workflow, r"(?s)uses: actions/setup-java@v4\s+with:\s+distribution: temurin\s+java-version: \"17\"")
        steps = {s["name"]: s["run"] for s in job["steps"] if s["name"] and s["run"]}
        run = steps["Model check the hand-off protocol"]
        lines = [ln.strip() for ln in run.splitlines() if ln.strip()]
        self.assertEqual(" && ".join(lines), self.row["command"])

    def test_the_tlc_row_cites_that_step_and_applies_to_the_spec_and_the_hand_off_text(self):
        self.assertTrue(self.row["required"])
        self.assertEqual(verify.rule_names(self.row), ("ci", "handoff_spec", "Model check the hand-off protocol"))
        self.assertEqual(self.row["kind"], "static analysis")
        self.assertEqual(self.row["applies"], [".github/skills/skills-verification-kit/specs/**",
                                               "plugins/reasoning/skills/coder-handoff/SKILL.md"])
        every_row = verify.parse_checks(slurp(KIT, "SKILL.md"))
        workflows = [slurp(os.path.dirname(WORKFLOW), n) for n in sorted(os.listdir(os.path.dirname(WORKFLOW))) if n.endswith((".yml", ".yaml"))]
        self.assertEqual(verify.mirror_problems(every_row, workflows, REPO), [])

    def test_the_verify_job_needs_the_tlc_job(self):
        self.assertIn("handoff_spec", re.search(r"(?m)^    needs: \[([^\]]*)\]", self.workflow.split("  verify:", 1)[1]).group(1))
        self.assertIn('test "$HANDOFF_SPEC" = success', self.workflow)


def verify_needs(workflow):
    """The job names in `needs: [...]` of the `verify` job."""
    body = workflow.split("  verify:", 1)[1]
    return [n.strip() for n in re.search(r"(?m)^    needs: \[([^\]]*)\]", body).group(1).split(",")]


def verify_checks(workflow, job):
    """True when the verify job reads `job`'s result into a variable and fails unless it is `success`."""
    body = workflow.split("  verify:", 1)[1]
    variable = job.upper()
    return ("%s: ${{ needs.%s.result }}" % (variable, job)) in body and ('test "$%s" = success' % variable) in body


class PagesSiteJobTests(unittest.TestCase):
    """The page build is part of the `verify` gate through its own job, not through the path-filtered pages workflow."""

    def setUp(self):
        self.workflow = slurp(WORKFLOW)
        self.jobs = verify.parse_workflow(self.workflow)
        self.rows = verify.parse_checks(slurp(KIT, "SKILL.md"))
        self.row = next(r for r in self.rows if r["name"] == "pages-site")

    def test_the_job_assembles_the_site_on_python_3_12_with_no_path_filter(self):
        job = self.jobs["pages_site"]
        self.assertEqual(job["python"], ["3.12"])
        steps = {s["name"]: s["run"] for s in job["steps"] if s["name"] and s["run"]}
        self.assertEqual(steps["Assemble the site"], 'python3 tools/build_site.py --out "$RUNNER_TEMP/site"')
        self.assertNotIn("paths:", self.workflow, "validate.yml runs on every pull request")

    def test_verify_needs_the_job_and_fails_unless_it_succeeded(self):
        self.assertIn("pages_site", verify_needs(self.workflow))
        self.assertTrue(verify_checks(self.workflow, "pages_site"))
        self.assertIn('test "$PAGES_SITE" = success', self.workflow)

    def test_a_workflow_without_the_success_test_or_the_need_is_caught(self):
        no_test = self.workflow.replace('          test "$PAGES_SITE" = success\n', "")
        self.assertNotEqual(no_test, self.workflow)
        self.assertFalse(verify_checks(no_test, "pages_site"))
        no_need = self.workflow.replace("needs: [validate, site, pages_site, handoff_spec]", "needs: [validate, site, handoff_spec]")
        self.assertNotEqual(no_need, self.workflow)
        self.assertNotIn("pages_site", verify_needs(no_need))

    def test_the_pages_site_row_is_required_always_and_cites_the_job(self):
        self.assertTrue(self.row["required"])
        self.assertIsNone(self.row["applies"], "always applies")
        self.assertEqual(verify.rule_names(self.row), ("ci", "pages_site", "Assemble the site"))
        workflows = [slurp(os.path.dirname(WORKFLOW), n) for n in sorted(os.listdir(os.path.dirname(WORKFLOW))) if n.endswith((".yml", ".yaml"))]
        self.assertEqual(verify.mirror_problems(self.rows, workflows, REPO), [])

    def test_the_mirror_fails_when_the_job_is_gone(self):
        edited = self.workflow.replace("      - name: Assemble the site\n", "      - name: Build the site\n")
        self.assertNotEqual(edited, self.workflow)
        found = verify.mirror_problems(self.rows, [edited], REPO)
        self.assertTrue(any("pages_site" in p for p in found), found)


class PinnedJarTests(unittest.TestCase):
    """The `tlc` row is `not run` without java or without a jar of the pinned hash, and the CLI never downloads."""

    def setUp(self):
        rows = verify.parse_checks(slurp(KIT, "SKILL.md"))
        self.row = next(r for r in rows if r["name"] == "tlc")
        self.keep = os.environ.get("TLA2TOOLS_JAR")
        self.addCleanup(self.restore)

    def restore(self):
        if self.keep is None:
            os.environ.pop("TLA2TOOLS_JAR", None)
        else:
            os.environ["TLA2TOOLS_JAR"] = self.keep

    def test_without_the_variable_the_row_is_not_run_with_the_reason(self):
        os.environ.pop("TLA2TOOLS_JAR", None)
        self.assertIn("does not name a file", verify.pinned_file_problem(self.row))

    def test_a_file_with_another_hash_is_not_accepted(self):
        with tempfile.NamedTemporaryFile(suffix=".jar") as fh:
            fh.write(b"not the jar")
            fh.flush()
            os.environ["TLA2TOOLS_JAR"] = fh.name
            self.assertIn("is not tla2tools.jar v1.7.4", verify.pinned_file_problem(self.row))

    def test_a_file_with_the_pinned_hash_is_accepted(self):
        with tempfile.NamedTemporaryFile(suffix=".jar") as fh:
            fh.write(b"stand-in")
            fh.flush()
            os.environ["TLA2TOOLS_JAR"] = fh.name
            digest = hashlib.sha256(b"stand-in").hexdigest()
            keep = dict(verify.PINNED_FILES)
            verify.PINNED_FILES["TLA2TOOLS_JAR"] = ("tla2tools.jar v1.7.4", digest)
            try:
                self.assertIsNone(verify.pinned_file_problem(self.row))
            finally:
                verify.PINNED_FILES.update(keep)

    def test_a_row_that_does_not_name_the_variable_is_not_held_to_it(self):
        os.environ.pop("TLA2TOOLS_JAR", None)
        self.assertIsNone(verify.pinned_file_problem({"command": "true"}))

    def test_the_cli_never_downloads(self):
        text = slurp(KIT, "scripts", "verify")
        for word in ("urlretrieve", "curl ", "wget"):
            self.assertNotIn(word, text)


def tlc_jar():
    jar = os.environ.get("TLA2TOOLS_JAR")
    if not jar or not os.path.isfile(jar) or not shutil.which("java"):
        return None
    with open(jar, "rb") as fh:
        ok = hashlib.sha256(fh.read()).hexdigest() == verify.PINNED_FILES["TLA2TOOLS_JAR"][1]
    return jar if ok else None


@unittest.skipUnless(tlc_jar(), "needs java and TLA2TOOLS_JAR naming tla2tools.jar v1.7.4 with the pinned SHA-256")
class TlcTests(unittest.TestCase):
    def run_tlc(self, config):
        with tempfile.TemporaryDirectory() as states:
            return subprocess.run(["java", "-cp", tlc_jar(), "tlc2.TLC", "-metadir", states, "-config", config, "HandoffProtocol"],
                                  cwd=SPECS, capture_output=True, text=True)

    def test_the_model_has_no_error(self):
        proc = self.run_tlc("HandoffProtocol.cfg")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("No error has been found", proc.stdout)

    def test_the_mutant_violates_the_pull_request_invariant(self):
        proc = self.run_tlc("HandoffProtocolMutant.cfg")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Invariant PullRequestOnlyAfterReviewPassed is violated", proc.stdout)

    def test_the_late_push_mutant_violates_the_planner_push_invariant(self):
        proc = self.run_tlc("HandoffProtocolLatePushMutant.cfg")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Invariant PlannerNeverPushesAfterApproval is violated", proc.stdout)


if __name__ == "__main__":
    unittest.main()
