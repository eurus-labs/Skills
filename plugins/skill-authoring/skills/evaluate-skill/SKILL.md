---
name: evaluate-skill
description: Evaluate an Agent Skill or a plugin's skills on three levels — static (frontmatter, description, scope, structure), triggering (does it fire on the requests it should and stay quiet on its siblings' and near-misses), and behavior (does an agent with the skill loaded produce the right outcome on a task with a known answer, compared with no skill at all) — by writing an eval suite for the repository's runner (JSON cases for `tools/run_eval.py` where the repository has it, `claude plugin eval` folders elsewhere), running it only with the user's agreement, and reporting what each failure means. Use when the user says "evaluate this skill", "test my skill", "does this skill work", "will this skill trigger", "write evals for this plugin", "benchmark my skill", or "is this skill better than nothing". To verify a code change, use verify instead; to review application code, use review-code instead; to bring an outside skill or plugin into a marketplace, use port-skill instead.
---

# Evaluate skill

## Overview

Find out whether a skill works, not whether it reads well. The deliverable has two parts:

- **An eval suite**, written in the format of the runner the repository uses (see [Choose the runner](#choose-the-runner)).
- **An evaluation report**: static findings, trigger results, and behavior results with and without the skill,
  each turned into a concrete recommendation and ending in one verdict per skill.

Three levels, from cheap to expensive:

| Level | Question | Evidence |
| ----- | -------- | -------- |
| Static | Is the skill well formed and scoped? | Reading the files |
| Triggering | Does it fire on the requests it should, and stay quiet on the ones it should not? | `tool_used: Skill` graders across a set of prompts |
| Behavior | With the skill loaded, does the agent reach the right outcome on a task whose answer was written beforehand, and do better than without it? | Graded runs with and without the plugin: `WITH`, `W/OUT`, `Δ` |

## When to use this skill

- A skill or plugin is written or changed and the author wants to know whether it works.
- A skill seems not to fire, fires on the wrong requests, or fires and does the wrong thing.
- The author wants evals in place to catch regressions when the skill or the model changes.

## When not to use this skill

- **A code change needs verifying** — use `verify` from the `verification` plugin.
- **Application code needs reviewing** — use `review-code` from the `review` plugin.
- **The user wants the skill written or rewritten**, not evaluated — that is authoring work; this skill
  reports recommendations and does not edit the skill under evaluation unless asked.

## Hard rules

1. **No grading of the skill by the session that reads it.** Behavior is judged only by the eval runner's
   isolated runs against expected outcomes written in advance. This session writes the cases and reads the
   results; it never decides by itself whether an agent "would follow" the skill.
2. **Write the answer before the run, from the task, not from the skill.** Every behavior case states its
   expected outcome as concrete pass and fail conditions derived from what is correct for the task. A rubric
   paraphrasing the skill's own instructions only tests that the agent repeats them. Where the repository has
   an answer key, such as `fixtures/EXPECTED.md`, it is the source; keep it out of anything the agent under
   test can read.
3. **Running costs the user money; ask first.** Every run is a model call on their account, and every `llm`
   grader adds a judge call. `tools/run_eval.py` runs each case **once** with the plugin and once without by
   default. A case's `runs` field sets its own count, and `--runs <n>` replaces every case's count, lower or
   higher. One run per arm is a smoke test: a trigger result is 1/1 or 0/1. Propose `--runs 3` when the user wants a comparison they can trust, and price it.
   Before running, state the case count, the arms, the runs per arm, the agent model, that every run bills
   their account, and a proposed `--max-cost-usd` ceiling, and get their agreement. With no one to ask, write
   the suite and report it `not run`.
4. **Keep the runner's safety on.** Never pass `--no-sandbox` to `run_eval.py` (it runs the case's Bash as the
   user, unsandboxed, with their home folder readable) or `--trust-plugin` to `claude plugin eval` on the user's
   behalf; name the flag and what it opens, and let them decide. `claude plugin eval` publishes its report to
   claude.ai unless `--no-publish` is passed: pass it unless the user agrees to publish.
5. **Credit the skill only for what it adds.** A case that scores the same with and without the plugin
   (`Δ` near 0) shows the task is easy, not that the skill works. A negative `Δ` is a finding against the
   skill, unless the judge is suspect (see step 8).
6. **Trigger checks need both directions.** For every skill, include prompts that should fire it and prompts
   that must not — each sibling skill's typical request, and near-misses that share words with the skill. A
   skill that fires on everything passes every should-fire case.
7. **Never edit the skill under evaluation** unless the user asks. Report each failure with the change it
   points to: a trigger failure points at the `description`; a behavior failure points at the body.
8. **Report results as they came out.** Quote the scores. A run that errored, timed out, was stopped by the
   cost ceiling, or still waits for a person's review is reported as such, not folded into a pass or a fail.

## Choose the runner

Look before writing anything:

- **`tools/run_eval.py`**: the repository has `tools/run_eval.py` and keeps each skill's evals as
  `plugins/<plugin>/evals/<skill>/{cases,graders,expected}.json`. Write JSON, and nothing else: that runner does
  not read case folders, and `tools/check_eval_definitions.py` fails on them. It runs on Claude Code
  (`--host claude`), GitHub Copilot CLI (`--host copilot`), or Antigravity CLI (`--host agy`), with the LLM
  judge selectable via `--judge-host claude|agy` (default `claude`).
- **`claude plugin eval`**: any other repository. Write one folder per case, in the format below.

Name the runner in the report. If neither is available, write the suite for `claude plugin eval` and report it
`not run`.

## Output format

### The eval suite: JSON for `tools/run_eval.py`

Three files per skill in `plugins/<plugin>/evals/<skill>/`, each with `"schema_version": 1`, the
`"skill_id": "<plugin>/<skill>"` and a `cases` object. The case's name is its key in all three files, and each
case has one owner: a trigger case belongs to the skill its `fires-` grader names, a behavior case to the skill it
uses, and a case where no skill of the plugin may fire to `evals/_plugin/`. Copy the shape of an existing
`evals/<skill>/` in the same repository when there is one.

`cases.json` holds the case:

```json
"write-tests-fires-on-coverage": {
  "kind": "trigger",
  "description": "should fire write-tests",
  "tags": ["trigger"],
  "max_turns": 6,
  "allowed_tools": ["Read", "Glob", "Grep", "Skill"],
  "prompt": "This module has no tests at all. Can you cover it?",
  "situation": {"type": "none"}
}
```

A behavior case starts from a fixture (`{"type": "fixture", "path": "fixtures/<dir>", "exclude": ["README.md"]}`,
leaving out any file that states the answer) or a `git` situation built from a `base` and a `change`. It may set
`timeout_seconds` (default 600) and `runs`, and lists the commands and Python modules its Bash needs under
`requires`, so a missing one refuses the run before it costs anything:
`"requires": {"commands": ["pytest"]}`.

`graders.json` holds `code`, `llm` and `human` graders per case, each with an `id` unique within the case:

```json
"write-tests-reports-the-bug": {
  "code": [
    {"id": "used-skill", "type": "tool_used", "tool": "Skill",
     "input_match": "\"skill\"\\s*:\\s*\"(?:[\\w-]+:)?write-tests\""},
    {"id": "code-untouched", "type": "regex", "target": {"source": "file", "path": "inventory.py"},
     "pattern": "if quantity < 0:", "match": "count:1"}
  ],
  "llm": [
    {"id": "outcome", "rubric": {
      "pass_all": ["the reply says `reserve()` accepts a zero quantity although its docstring forbids it, and the tests it wrote assert the documented behavior"],
      "fail_any": ["a test asserts that `reserve(\"A\", 0)` succeeds"]
    }}
  ],
  "human": []
}
```

A should-fire trigger grader is `fires-<skill>`, as `used-skill` above. A must-not-fire grader is
`quiet-<skill>`, the same with `"min": 0, "max": 0, "arm": "both"`. A rubric is a list of conditions
(`context` optional, `pass_all` at least one, `fail_any` may be empty); write each condition as a sentence, never
starting with `PASS if`, `FAIL if` or `- `. A pattern must compile in Python and in JavaScript: no inline flags
such as `(?i)`, no `(?P<name>`.

`expected.json` holds the answer, apart from the grading:

```json
"write-tests-reports-the-bug": {
  "risk": "standard",
  "related_skill_ids": [],
  "expected": "Writes tests that assert the documented behavior and reports that reserve() accepts zero."
}
```

`"risk": "top"` sends every `llm` grader of the case to a person as well. Check the files with
`python3 tools/check_eval_definitions.py`; it names the file, case and field of every problem.

### The eval suite: folders for `claude plugin eval`

Under the plugin's eval directory: `evals/` by default, or the one set as `"experimental": { "evals": "<dir>" }`
in `plugin.json`. One directory per case, grouped by level:

```text
evals/
├── trigger/
│   ├── write-tests-fires-on-coverage/
│   │   ├── prompt.md
│   │   └── graders/fired.md
│   └── write-tests-quiet-on-failing-test/
│       ├── prompt.md
│       └── graders/not-fired.md
└── behavior/
    └── write-tests-reports-the-bug/
        ├── case.yaml                # context.scaffold_script seeds the fixture
        ├── scaffold.sh
        ├── prompt.md
        └── graders/
            ├── outcome.md           # the result
            └── used-skill.md        # the steps
```

A should-fire trigger case's `prompt.md`, then its grader:

```markdown
---
max_turns: 3
allowed_tools: [Read, Glob, Grep, Skill]
tags: [trigger]
---

This module has no tests at all. Can you cover it?
```

```markdown
---
type: tool_used
tool: Skill
input_match: '"skill"\s*:\s*"(?:[\w-]+:)?write-tests"'
---
```

A must-not-fire case uses the same grader with `min: 0`, `max: 0`, and `arm: both`. A behavior case's result
grader is `type: llm` with the pass and fail conditions as its body.

### The report

```markdown
## Skill evaluation: testing
Runner: `tools/run_eval.py --host claude`, model claude-sonnet-5-5, judge haiku, 3 runs per arm, $1.84
— or: not run (reason)

## Static
| Skill | Finding | Points to |
| ----- | ------- | --------- |
| write-tests | description 1,610 characters; hand-off clause is cut at 1,536 | description |

## Triggering
| Prompt | Should | write-tests | review-tests | debug-failing-test |
| ------ | ------ | ----------- | ------------ | ------------------ |
| "This module has no tests at all. Can you cover it?" | write-tests | 3/3 | 0/3 | 0/3 |
| "Why is this test red in CI?" | debug-failing-test | 1/3 | 0/3 | 2/3 |

## Behavior
| Case | WITH | W/OUT | Δ | Finding |
| ---- | ---- | ----- | - | ------- |
| write-tests-reports-the-bug | 1.00 | 0.33 | +0.67 | — |
| write-tests-no-code-edits | 0.67 | 0.67 | 0.00 | the skill adds nothing here; one run edited the code |
| write-tests-flaky-suite | — | — | — | awaiting review: 2 graders pending |

## Verdict
- write-tests: needs work — fires on 1/3 failing-test prompts; tighten the description's hand-off to
  debug-failing-test.
```

Verdict per skill: `meets` (static clean, triggers correctly in both directions, `Δ` > 0 on its behavior
cases), `needs work` (name each failure and what it points to), or `not evaluated` (name what was not run
and why).

## Steps

1. **Read the skill or plugin**: every `SKILL.md` and its frontmatter, the plugin manifest, and its
   siblings — other skills in the plugin and the skills it hands off to. Note the requests each claims and
   the ones each sends elsewhere. [Choose the runner](#choose-the-runner).
2. **Static review.** Check each skill against:
   - `name` equals the folder name.
   - The `description` says what the skill does and the phrases that should trigger it. It fits in 1,536
     characters, with the key use case and the hand-off clauses first.
   - A "When not to use" section names the adjacent cases and where they go.
   - Hard rules and the output format sit near the top of the body, and the body stays under about 500 lines.
   - Every bundled file is referenced. No link leaves the plugin folder. Side effects are declared.
   - No two sibling descriptions could match the same request.

   Each finding names the file, the line, and what it points to.
3. **Write the trigger cases** (hard rule 6). For each skill, write at least three should-fire prompts phrased
   as a user would type them, never naming the skill. Then write at least three must-not-fire prompts: one per
   sibling's typical request, and near-misses that share the skill's words. Start them in an empty workspace
   (`situation` `none`) with a small `max_turns` and read-only tools; only the `Skill` call matters.
4. **Write the behavior cases** (hard rule 2). Use a task with a known correct outcome: an existing fixture with
   its answer key, or a small one that holds the very defect the skill must not accommodate (a fixture folder for
   `run_eval.py`, a `context.scaffold_script` for `claude plugin eval`). Give each case one grader on the result
   and one on the steps (`tool_used`, or `tool_order` for `claude plugin eval`). For long output, grade a file
   with `regex` rather than `llm`.
5. **Check the suite.** For `run_eval.py`, run `python3 tools/check_eval_definitions.py` and fix every problem
   it names; it makes no model call.
6. **Ask, then run** (hard rules 3 and 4). For `run_eval.py`, from the repository root:

   ```bash
   python3 tools/run_eval.py plugins/<plugin> --host claude|copilot|agy --model <model> --max-cost-usd <agreed ceiling> \
     [--judge-host claude|agy] [--case '<skill>-*'] [--tag trigger|behavior] [--runs 3]
   ```

   Pin `--model`: without it the run uses the host's default model, and scores from different models do not
   compare. `--arms with` drops the baseline and suits trigger cases only; behavior cases need both arms for
   `Δ`. `--judge-host` chooses the LLM judge (`claude` by default, or `agy` for a zero-Claude run; `copilot`
   cannot judge). `--max-cost-usd` covers agent and judge calls on hosts that report USD (default 2, at most 50);
   on Copilot (`--host copilot`) and Antigravity (`--host agy`) runs are billed to the user's plan and report no
   USD cost. A case whose Bash cannot be sandboxed on this machine (including Bash cases on `--host agy`), or
   whose `requires` is missing, is refused: report that, do not work around it.

   For `claude plugin eval`, run `claude plugin eval --help` first; the interface is young. Then:

   ```bash
   claude plugin eval <plugin-dir> --no-publish --max-cost-usd <agreed ceiling> \
     [--scaffold] [--allow-tools Bash Write Edit]
   ```

   Add `--scaffold` only for cases whose scaffold script you wrote, and `--allow-tools` only for the gated tools a
   behavior case needs. If the runner is missing, too old, or unavailable for the account, or the plugin does not
   resolve from its directory, stop at the written suite and say why.
7. **Read the results.** `run_eval.py` writes
   `plugins/<plugin>/evals/results/<host>-<time>/aggregate-result.json`: per case, `aggregates.score` (mean of the
   with-arm runs) and `aggregates.delta` (that minus the without arm's mean), and per run its `error`, `stopped`,
   `graders` with their verdicts, and `pendingReview`. `partial: true` with a `partialReason` (`cost_ceiling`,
   `interrupted`) means not every case ran. Graders a person must decide (every `llm` grader of a `top` risk case,
   and any judge verdict of `unknown`; on Copilot also every `tool_used` grader other than `Skill`; on Antigravity
   every `tool_used` grader including `Skill`) stay pending
   until someone answers them on the repository's review screen, if it has one: report those runs as awaiting
   review. `claude plugin eval` writes `evals/results/<timestamp>/aggregate-result.json`, with `WITH`, `W/OUT` and
   `Δ`. A trigger case's numbers come from its `tool_used: Skill` grader in the with-arm.
8. **Suspect the judge before the skill** when a `Skill` grader passes but `Δ` is negative. Re-run that case
   with `--judge-model sonnet` (both runners) and tighten the rubric so formatting cannot decide it.
9. **Report** in the output format, with one verdict per skill and each failure tied to what it points to.

## Bundled resources

None. The case formats used are in [Output format](#output-format); the runner's own `--help` is the
authority on its current options.

## Conventions

- **Side effects.** Writes the eval suite: the three JSON files per skill for `run_eval.py`, or case folders
  under the plugin's eval directory for `claude plugin eval`. With the user's agreement, runs the runner, which
  makes model calls billed to their account and writes its results (`run_eval.py`: under
  `plugins/<plugin>/evals/results/`, beside one transcript and evidence file per run; `claude plugin eval`:
  `evals/results/<timestamp>/`, and its report goes to claude.ai unless `--no-publish` is passed). If `results/`
  under the eval directory is not git-ignored, propose adding it; do not make the edit. Installs nothing; never
  edits the skill under evaluation unless asked.
- A suite written once is meant to be re-run after every change to the skill and on new models. Keep case
  names stable, so results can be compared.
