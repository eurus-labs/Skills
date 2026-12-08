# Contributing

A plugin lives in `plugins/<plugin>/` with two identical manifests, `.claude-plugin/plugin.json` and
`.github/plugin/plugin.json`. A skill lives in `plugins/<plugin>/skills/<skill>/SKILL.md`.

## A skill

- `name` equals the folder name, in lowercase kebab-case. The frontmatter has `name` and `description` only.
- The description says what the skill does and when it fires, names the sibling skills it must not be confused with,
  and stays under 1,536 characters.
- It has a "When not to use this skill" section.
- It stays under about 500 lines. Move detail to `references/`.
- Links are relative and stay inside the plugin folder: a plugin installs on its own.
- Scripts use the Python standard library only. A script that needs a package is not accepted.
- A skill that runs a script, uses the network or writes outside the working directory says so.
- A third-party notice goes in `THIRD_PARTY_NOTICES.md` in the plugin folder.

## Registering it

1. Add `"./skills/<skill>/"` to the `skills` array of both `plugin.json` files.
2. Raise the plugin's minor version in both `plugin.json` files and in both marketplace files. The four must agree.
3. Add the skill to the plugin's README and to the catalog in the root `README.md`.
4. Write its evals as JSON in `plugins/<plugin>/evals/<skill>/`: `cases.json`, `graders.json` and `expected.json`.
   Include a case where the skill must fire, a case where a sibling's request must not fire it, and a case with a
   task whose result can be checked.
