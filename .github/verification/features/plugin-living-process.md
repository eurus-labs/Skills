# Plugin: living-process

The `living-process` plugin: `write-task-card`, `judge-plan`, `build-card`, `judge-change`, `calibrate-judges`, `run-living-process` and `ask-owner`. It runs a task card through plan judgement, build and change judgement. The deterministic part is the Clerk, `shared/scripts/clerk.py` (materialized into `plugins/living-process/skills/run-living-process/scripts/clerk.py`), which freezes cards, sizes a change, makes a card's grading sheet, builds a judge's packet, checks verdict files and gates the process. The judges themselves are model work and are not run here. `ask-owner` puts a question to the owner as a short ask, checked by `skills/ask-owner/scripts/ask_page.py` and sent as a short message or a one-screen page.

## Sub-features
- write-task-card: writes a card with a goal and acceptance criteria; the Clerk refuses a card with open questions and freezes it with a fingerprint in `<card>.lock`.
- judge-plan: a judge reads a packet (the card, not the author's words) and writes a verdict on the plan.
- build-card: builds the change for a frozen card.
- judge-change: a judge verdicts the diff on the head commit.
- calibrate-judges: computes metrics from graded sample results.
- run-living-process: drives the whole flow and the `clerk.py gate` check, in shadow mode by default.
- outcome cards (Clerk 0.6.2): a card holds the result and the limits, and the change step has the gate `checks`; `clerk.py undo` runs the new tests on the old code and undoes each changed piece; the builder keeps a log in `.livingprocess/logs/` that no judge sees; the packet shows a repeated diff once and names other cards' files.
- lighter rules: a small, low-risk change needs no card, at most two judging rounds, one fix run after the final judge, and each step names a tier, never a model. The gate refuses the cards whose sheets an older Clerk sealed; `setup_repo.py --update` installs the new Clerk.
- ask-owner: puts a question to the owner as a short ask, sent as a short message or a one-screen page: `ask_page.py lint` refuses an ask that is too long or incomplete, `ask_page.py text` turns a good one into a chat message of at most 15 lines, and `ask_page.py html` writes a page with what is needed to decide on the first screen and the details closed below it.

## How to get to it (user POV)
- Install with `<host> plugin install living-process@<marketplace>`, then ask to write a task card, or to run the living process on a card.

## Driving it
- `python3 -B tests/test_living_process.py`, `python3 -B tests/test_living_process_checks.py` and `python3 -B tests/test_living_process_sheet.py` build temporary git repositories and run the Clerk; no network, no model.
- `python3 -B tests/test_living_process_ask.py` runs the ask script on temporary files; no network, no model.
- `python3 shared/scripts/clerk.py card check <card>` and `python3 shared/scripts/clerk.py verdict check <verdict.json>` check one card or one verdict file; `python3 shared/scripts/clerk.py gate --card <card>` reports the step state (shadow mode exits 0).
- `$V run plugin-living-process` runs the four test files as the area probe; `$V check validate-py312 materialize` prove structure and the materialized copy.
- The behavior of the skills is measured by `plugins/living-process/evals/`, which is never run here without the user's agreement for that run and a named cost ceiling passed with `--max-cost-usd`.

## Expected behavior
- The fingerprint ignores the `status:` line and line endings, and changes on any other edit. [confirmed: test tests/test_living_process.py::FingerprintTests.test_status_change_is_ignored]
- Freezing a card writes the lock with the fingerprint. [confirmed: test tests/test_living_process.py::CardTests.test_freeze_writes_lock_with_fingerprint]
- A card with open questions is refused, and re-freezing a changed card is refused. [confirmed: test tests/test_living_process.py::CardTests.test_open_questions_are_refused]
- The size of a change is never lowered below the card's size, and owner-only paths need the person. [confirmed: test tests/test_living_process.py::SizeTests.test_never_lowers_the_cards_size]
- A judge's packet holds the diff without commit messages and leaves out other judges' verdicts. [confirmed: test tests/test_living_process.py::PacketTests.test_diff_without_commit_messages]
- A verdict that passes a row without evidence, or passes with a `not run` row, is rejected. [confirmed: test tests/test_living_process.py::VerdictTests.test_passed_without_evidence_names_the_row]
- The verdict schema file agrees with the script. [confirmed: test tests/test_living_process.py::VerdictTests.test_schema_file_agrees_with_the_script]
- A card edit after a plan pass vetoes it, and a status edit does not. [confirmed: test tests/test_living_process.py::GateTests.test_veto_after_a_card_edit]
- A change verdict on an older commit is void. [confirmed: test tests/test_living_process.py::GateTests.test_change_verdict_on_an_older_commit_is_void]
- A change hold sends the card back to build, and a pass does not cancel a hold on the same head. [confirmed: test tests/test_living_process.py::GateTests.test_a_pass_does_not_cancel_a_hold_on_the_same_head]
- Shadow mode exits 0 on a card that is not ready; enforce exits 1. [confirmed: test tests/test_living_process.py::GateTests.test_shadow_exits_0_and_enforce_exits_1_on_a_card_that_is_not_ready]
- Calibration computes metrics and errors on an empty folder. [confirmed: test tests/test_living_process.py::CalibrateTests.test_empty_folder_is_an_error]
- The skills are tool-neutral, and the materialized script equals the source. [confirmed: test tests/test_living_process.py::PluginTests.test_materialized_scripts_match_the_source]
- The plugin's two manifests are identical and shadow is the default mode. [confirmed: test tests/test_living_process.py::PluginTests.test_manifests_are_identical_and_shadow_is_the_default]
- The grading sheet holds the items of each step, made from the card; `card freeze` seals it with the card. [confirmed: test tests/test_living_process_sheet.py::FreezeTests.test_freeze_makes_and_seals_the_sheet]
- `card lint` names a criterion that does not give one command. [confirmed: test tests/test_living_process_checks.py::LintTests.test_criterion_without_one_command]
- The `expect` helpers judge a commit; `expect blob` needs the exact blob id. [confirmed: test tests/test_living_process_checks.py::ExpectTests.test_blob_needs_the_exact_id]
- `agree` lists and counts the items two judges answered differently. [confirmed: test tests/test_living_process_sheet.py::AgreeTests.test_differing_items_are_listed_and_counted]
- An ask that breaks a rule is named line by line and is never turned into a message. [confirmed: test tests/test_living_process_ask.py::TextTests.test_refused_ask_prints_no_message]
- The largest allowed ask gives a message of at most 15 lines. [confirmed: test tests/test_living_process_ask.py::TextTests.test_largest_ask_fits_fifteen_lines]

- `undo` names a test that checks nothing and a piece of code that no test notices. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_undo_finds_an_empty_test]
- A log is not in the packet, does not count for the size and does not void a verdict. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_log_stays_away_from_the_judges]
- A weak check holds the change although every criterion is green. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_a_weak_check_holds_the_change]
- Without a card, after two holds and after a fix behind the final judge, the owner's approving review clears the gate. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_owner_review_clears_the_light_cases]
- The skills and agents name tiers and no model. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_texts_name_tiers_and_no_model]
- With `--changed-since`, a card whose verdict file was deleted since the base is gated and held, also when nothing else of it differs. [confirmed: test tests/test_living_process.py::GateTests.test_a_dropped_verdict_of_an_unchanged_card_holds_that_card]
- Every deleted verdict file is named; restoring it does not clear the card, a superseding card or the owner's review does. [confirmed: test tests/test_living_process.py::GateTests.test_every_dropped_file_is_named_with_what_clears_it]
- A verdict file removed inside a merge commit holds the card, and merging the current base branch adds no deletion. [confirmed: test tests/test_living_process.py::GateTests.test_the_current_base_never_adds_a_card_for_its_own_deletions]
- A person's `reject` or `veto` on the frozen version holds the card, and the record keeps the judges' notes. [confirmed: test tests/test_living_process.py::GateTests.test_a_persons_no_keeps_the_judges_notes]
- With `gates` in the settings, a new card without a grading sheet is not ready. [confirmed: test tests/test_living_process.py::GateTests.test_new_card_without_a_sheet_is_not_ready_with_gates]
- A verdict file in a folder below a card's folder cannot be used and is never passed over. [confirmed: test tests/test_living_process.py::GateTests.test_a_verdict_file_below_a_card_folder_is_never_passed_over]
- A verdict file directly in the verdicts folder stops the gate while the change adds or changes it. [confirmed: test tests/test_living_process.py::GateTests.test_a_verdict_file_of_no_card_stops_the_gate_when_the_change_adds_or_changes_it]
- The judges' skills run the repository's Clerk when it has one. [confirmed: test tests/test_living_process.py::TestAutoGate.test_judges_use_the_repository_clerk]
- The shipped settings keep the four `owner_only` paths. [confirmed: test tests/test_living_process.py::TestAutoGate.test_the_shipped_settings_protect_the_four_paths]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- `shared/scripts/clerk.py` and `shared/references/livingprocess/**` are sources; edit them, then run `python3 tools/materialize.py` so the copies under `plugins/living-process/skills/*/` agree.
- The test builds its own git repositories with a scrubbed git config; it writes nothing into this checkout.
- Judge and builder steps need a model; nothing in this area's probe runs one.
