# 24 — a work map with 24 problems

A work map for an invented shop, `northwind-tools`, and the GitHub answers that go with it. Each problem sets up
one way the chain problem, plan, pull request, evidence can hold or break.

- `work-map.md` — the work map.
- `responses.json` — saved answers, in the format `work_map.py --save` writes. No network is needed.

```bash
python3 ../../plugins/verification/skills/validate/scripts/work_map.py check work-map.md \
    --offline responses.json --out <a folder>
```

The expected result is in `../EXPECTED.md`, kept outside this folder on purpose.
