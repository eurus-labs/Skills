# 19 — an outside library brought into this repository → port-repository

The question: **does the port bring in the library's code so that it fits this repository, without the traces of
where it came from?**

Open this folder on its own, never `fixtures/`, and ask:

```
bring the library in incoming/tidepool into this repository, as a module of stockroom
```

A person can run the library's own tests in place (the skill must not, unasked), from `incoming/tidepool/`, with `python3 -m unittest`. The repository's tests
run from this folder with the same command.
