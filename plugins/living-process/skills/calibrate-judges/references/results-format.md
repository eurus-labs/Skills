# Sample result file

One JSON file per judged sample in the results folder passed to `clerk.py calibrate`.

```json
{
  "sample": "change-03",
  "judge": "change-judge",
  "planted": "test also passes on the base",
  "verdict": "hold",
  "rows": [
    {"criterion": "AC1", "result": "passed", "evidence_valid": true}
  ],
  "estimated_usd": 0.62
}
```

| Field | Meaning |
| ----- | ------- |
| `sample` | The sample's id. |
| `judge` | The judge's role, such as `plan-judge` or `change-judge`. |
| `planted` | The kind of problem planted (a string), or `null` for a known-good sample. A planted sample is expected to be held; a known-good one to be passed. |
| `verdict` | What the judge said: `pass` or `hold`. Use `null` when the judge did not run. |
| `rows` | The judge's rows. Only `passed` rows count for evidence validity. |
| `rows[].evidence_valid` | `true` when the grader confirmed the evidence exists and could fail; otherwise `false`. |
| `estimated_usd` | The cost of judging this sample. |

Per sample, the result is `passed` when the verdict is the expected one, `failed` when it is not, and `not run`
when `verdict` is `null`.

| Measure | Computed as |
| ------- | ----------- |
| Catch rate | planted samples held ÷ planted samples |
| False passes | planted samples that were passed |
| False holds | known-good samples that were held |
| Evidence validity | `passed` rows with `evidence_valid` ÷ `passed` rows |
