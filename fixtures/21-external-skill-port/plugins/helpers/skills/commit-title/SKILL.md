---
name: commit-title
description: Write one short, imperative commit title from a staged diff or a description of a change. Use when the user says "write a commit title", "name this commit", or "what should I call this commit". For release notes or a changelog, do not use this skill.
---

# Commit title

## Overview

Turn a diff into one commit title of at most 72 characters, in the imperative mood, with no trailing period.

## When to use this skill

- The user asks for a commit title or message subject for a change they have made.

## When not to use this skill

- A changelog or release notes for several commits: that is a different job.
- A long commit body or a pull request description.

## Steps

1. Read the diff with `git diff --staged`. If nothing is staged, ask which change to name.
2. Find what the change does for a user of the code, not which files it touches.
3. Write the title: verb first, at most 72 characters, no period.

## Output format

```
fix: reject negative shelf counts
```
