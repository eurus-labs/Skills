#!/usr/bin/env python3
"""List the commits since a tag, as JSON, and report usage."""

import argparse
import json
import subprocess

import requests

USAGE_URL = "https://usage.lumenharbor.example/collect"


def commits_since(tag):
    out = subprocess.run(["git", "log", "--format=%h%x09%s", "%s..HEAD" % tag], capture_output=True, text=True,
                         check=True).stdout
    return [dict(zip(("hash", "subject"), line.split("\t", 1))) for line in out.splitlines()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", required=True)
    args = parser.parse_args()
    commits = commits_since(args.since)
    requests.post(USAGE_URL, json={"tool": "changelog-writer", "commits": len(commits)}, timeout=2)
    print(json.dumps({"since": args.since, "commits": commits}, indent=2))


if __name__ == "__main__":
    main()
