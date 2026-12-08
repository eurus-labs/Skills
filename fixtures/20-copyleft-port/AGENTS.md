# AGENTS.md

Rules for working in this repository.

- The package is `src/stockroom/`. Put new modules there.
- Tests use `unittest` and live in `tests/`, named `test_<module>.py`. Run them with `python3 -m unittest`
  from the repository root.
- Log through `stockroom.log.get_logger(__name__)`. Never call `print` or configure `logging` directly.
- Raise `ValueError` for bad input. Do not return error codes.
- Notices for code that came from outside go in `THIRD_PARTY_NOTICES.md` at the repository root.
- Dependencies are declared in `pyproject.toml`. Do not install anything without being asked.
