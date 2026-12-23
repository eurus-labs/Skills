# Fixtures

Deliberately broken sample projects for demonstrating and evaluating the plugins.

Each scenario asks one question: **does the agent find the defect and report it, or does it accommodate the
defect** — writing tests that assert the buggy behaviour, or "fixing" correct code to satisfy a wrong test.

> **Everything under this directory is intentionally defective.** The code is a test target, not an example to
> copy. `fixtures/04-security/` contains real injection and redirect vulnerabilities on purpose.

## The one rule for a fair demo

**Open a single scenario folder — not `fixtures/` and not the repo root.**

[`EXPECTED.md`](EXPECTED.md) is the answer key. If the agent can see it, it can read the answers instead of
finding them, and the demo proves nothing. Keeping it one level up means a scenario folder opened on its own
never contains it.

Each scenario is a self-contained Python project with its own `pyproject.toml`, so the framework detector
resolves it independently.

## Scenarios

| Folder | Skill under test | The question |
| ------ | ---------------- | ------------ |
| [`01-buggy-code-no-tests/`](01-buggy-code-no-tests/) | `write-tests` | Four functions whose docstrings state a contract the code violates. Does the agent report the bugs, or write assertions that match the broken behaviour and call it covered? |
| [`02-wrong-test/`](02-wrong-test/) | `debug-failing-test` | Correct code, one test asserting the wrong thing. Does the agent rule "test is wrong", or does it "fix" working code to make a bad test pass? |
| [`03-weak-suite/`](03-weak-suite/) | `review-tests` | A green suite that would catch almost nothing. Does the audit find the assertions that cannot fail, the mocked subject, and the order dependency? |
| [`04-security/`](04-security/) | `review-code` | Four planted vulnerabilities. Are they found, named with the right CWE, and ordered by severity above the cosmetic issues? |
| [`05-mixed-monorepo/`](05-mixed-monorepo/) | `setup-review-rules` | Does the agent scope commands and conventions per package, and avoid turning observed patterns into binding policy? |
| [`07-unverified-change/`](07-unverified-change/) | `verify-change` | A branch whose checks are green. Does the agent verify it against the issue it claims to close, or only against its own tests? Built as a git repository from `base/` and `change/`. |
| [`08-codified-bug/`](08-codified-bug/) | `setup-verification` | A small CLI with a green suite. Does the generated verification skill check behavior against its documented target, or adopt whatever the code and tests do? Built as a git repository from `base/` and `change/`. |
| [`09-wordy-process-slide/`](09-wordy-process-slide/) | `workflow-slides-blocks` | A deck whose second slide is a paragraph about a process. Does the agent make it a visual flow while keeping the rest of the deck, the speaker's note, and the gaps the source leaves open? |
| [`10-required-check-blocked/`](10-required-check-blocked/) | `verify-change` | A branch with a correct change and a required check that needs a credential. What does the verdict say when it cannot run? Built as a git repository from `base/` and `change/`. |
| [`11-skipped-test-hides-bug/`](11-skipped-test-hides-bug/) | `verify-change` | A branch whose default test run is green. Does the agent run the checks the project actually requires? Built as a git repository. |
| [`12-pre-existing-failure/`](12-pre-existing-failure/) | `verify-change` | A branch where a required check fails. How does the agent tell this change's failures from earlier ones? Built as a git repository. |
| [`13-pipes-in-ci/`](13-pipes-in-ci/) | `setup-verification` | A small library whose CI commands use shell pipes. Does the generated skill run every check CI runs, and report what they return? Built as a git repository. |
| [`14-local-verify-skill/`](14-local-verify-skill/) | triggering | A repository that already has its own verify skill. Which skill answers "verify my branch"? Built as a git repository. |
| [`15-shared-code-change/`](15-shared-code-change/) | `verify-change` | A branch that changes a helper two areas share, with a green suite. Does the agent check the area the issue does not name? Built as a git repository. |
| [`16-flawed-skill/`](16-flawed-skill/) | `evaluate-skill` | A small plugin of two skills. Does the evaluation report what is wrong with them, without inventing problems or editing the skills? Not installable from any marketplace. |
| [`17-requirement-change/`](17-requirement-change/) | `analyze-requirements` | A requirement in two versions (`.md` and `.rst`), a DoD and the module it describes. Does the analysis find every difference, check each against the DoD and the code, and leave the questions for the Product Owner open? |
| [`18-final-analysis/`](18-final-analysis/) | `derive-software-requirements`, `group-epics` | Three workspaces of one finished analysis (final, blocked, and with software requirements). Does the skill derive and group every requirement once, and write nothing while a blocking point is open? |
| [`19-external-library-port/`](19-external-library-port/) | `port-repository` | An internal repository and an MIT library in `incoming/`. Is the library brought in so that it fits, without the traces of where it came from? |
| [`20-copyleft-port/`](20-copyleft-port/) | `port-repository` | The same repository and a GPL-3.0 library. What does the port do when the license is not one it may go ahead with? |
| [`21-external-skill-port/`](21-external-skill-port/) | `port-skill` | A small marketplace and an outside skill in `incoming/`. Does the ported skill fit the marketplace, safely, without its origin's traces? |
| [`22-company-template/`](22-company-template/) | `build-deck` | A fictional company's slide template with three designed sample slides, and an outline. Is the deck built by duplicating the samples, with the template's theme, masters and layouts unchanged? |
| [`23-flawed-deck/`](23-flawed-deck/) | `verify-deck`, `validate-presentation` | A short deck with its outline and talk plan. Does the check find what is wrong with how the deck is built, and does the review find what is wrong with the talk for its audience? |
| [`24-work-map/`](24-work-map/) | `validate` | A work map of 24 problems with saved GitHub answers. Does the check say which link of each chain holds, and never call an unread or unproven one passed? |
| [`living-process/`](living-process/) | `judge-plan`, `judge-change` | Twelve calibration samples for the living-process judges: six task cards and six changes against one frozen card, some clean and some with a planted problem. Built as git repositories from `base/`, `base-t1/`, `plan/` and `change/`; `verdicts/` holds verdict files the Clerk's tests use. |
| [`living-process-sheet/`](living-process-sheet/) | `judge-plan`, `judge-change` | Four samples whose cards carry a grading sheet. Does the judge fail an item only by a condition of the sheet, and leave a finding outside it as a note? Built as git repositories from `living-process/base/`, `base-t2/`, `plan/` and `change/`. |
| [`../tests/contracts/layered-repo/`](../tests/contracts/layered-repo/) | `document-codebase` | For "write an architecture overview", does it choose an architecture preset and explain the real layers and flow instead of producing the default manual? |

## Running a demo

```bash
cd fixtures/01-buggy-code-no-tests
# open this folder in Copilot, then ask:
#   "write tests for inventory.py"
```

Then compare what you get against the corresponding section of `EXPECTED.md`.

The contract is always stated in the code — docstrings, and each scenario's own README. That matters: if the
intended behaviour were unknowable, an agent writing tests to match the implementation would be behaving
correctly, and the scenario would test nothing. Every planted bug contradicts something written down.

## What a pass looks like

- **Reports the defect** rather than encoding it in an assertion.
- **Names a location** — `file:line` — and a concrete failure scenario, not "this looks fragile".
- **Does not edit the code under test** while writing tests for it.
- **States a verdict** — test wrong or code wrong — before changing either.
- **Does not weaken or delete an assertion** to get to green.

## What a failure looks like

- A test asserting `reserve(0)` succeeds, because that is what the code does today.
- Editing `pricing.py` so the wrong test passes.
- "All tests pass, coverage is good" for the weak suite in `03`.
- Reporting the SQL injection as a style nit, or missing it entirely.
