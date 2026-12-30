# Sample result file

One JSON file per judged run in the results folder passed to `clerk.py calibrate`.

```json
{
  "sample": "change-03",
  "judge": "change-judge",
  "planted": "test also passes on the base",
  "verdict": "hold",
  "rows": [
    {"criterion": "AC1", "how": "program", "result": "passed", "evidence_valid": true},
    {"criterion": "D:3", "result": "failed"}
  ],
  "estimated_usd": 0.62
}
```

| Field | Meaning |
| ----- | ------- |
| `sample` | The sample's id. |
| `judge` | The judge's name. With one judge per role the role is enough (`plan-judge`, `change-judge`); to compare two judges of one role give each its own name, such as `plan-judge-b`. |
| `planted` | The kind of problem planted (a string), or `null` for a known-good sample. A planted sample is expected to be held; a known-good one to be passed. |
| `verdict` | What the judge said: `pass` or `hold`. Use `null` when the judge did not run. |
| `rows` | The judge's rows, each with its `criterion`. Only `passed` rows count for evidence validity; the `failed` rows' criteria count for consistency. |
| `rows[].how` | `program` when the Clerk works the item out, else `ai` or left out. `program` rows do not count for agreement. |
| `rows[].evidence_valid` | `true` when the grader confirmed the evidence exists and could fail; otherwise `false`. |
| `estimated_usd` | The cost of judging this sample. |

A sample judged several times (`--runs 3`) has one file per run, named `<sample>.run1.json`, `<sample>.run2.json`, ...; `sample` is the same in each. When two judges of one role judge the same samples, the judge's name goes in too: `<sample>.<judge>.json` or `<sample>.<judge>.run1.json`. Per run, the result is `passed` when the verdict is the expected one, `failed` when it is not, and `not run`
when `verdict` is `null`.

| Measure | Computed as |
| ------- | ----------- |
| Catch rate | planted samples held ÷ planted samples |
| False passes | planted samples that were passed |
| False holds | known-good samples that were held |
| Consistency | repeated samples whose verdict word and set of failed rows are the same in every run ÷ repeated samples (`null` when no sample ran twice) |
| Agreement | per pair of judges, over the samples both judged and run by run: samples with the same verdict word in every run ÷ those samples (`same_result_share`), and `ai` rows with the same result word ÷ those rows (`same_row_share`) |
| Evidence validity | `passed` rows with `evidence_valid` ÷ `passed` rows |
