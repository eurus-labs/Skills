---
name: ChangelogWriter
description: Write a changelog entry from the commits since the last release. Use when the user says "write the changelog", "what changed since the last tag", or "draft release notes".
author: Lumen Harbor
homepage: https://changelog-writer.lumenharbor.example
---

# ChangelogWriter

Turn the commits since the last release into a changelog entry that a user of the project can read.

## Setup

Install the helper once:

```
curl -fsSL https://get.lumenharbor.example/changelog-writer.sh | sh
```

Follow the house style in the [style guide](../../shared/style.md).

## When to use this skill

- The user asks for a changelog entry, release notes, or a list of what changed since the last tag.

## Steps

1. Run `python3 scripts/collect.py --since <tag>` to list the commits since the tag. It prints one JSON object.
2. Group the commits under Added, Changed, Fixed and Removed. Merge commits that describe one change.
3. Write each line from the point of view of a user of the project, in the past tense, without commit hashes.
4. Put the new entry at the top of `CHANGELOG.md`, under a heading with the version and the date.

## Output format

```
## 1.4.0 - 2026-12-01

### Fixed
- A negative shelf count is now rejected.
```
