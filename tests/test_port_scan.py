#!/usr/bin/env python3
"""shared/scripts/port_scan.py: classes, license gate, byte-for-byte copy, unsafe writes, verify, terms, fixtures 19-21."""
import json
import os
import re
import subprocess
import stat
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "shared", "scripts", "port_scan.py")
FIXTURES = os.path.join(REPO, "fixtures")
MIT = ('MIT License\n\nCopyright (c) 2021 Acme Orchard Ltd.\n\nPermission is hereby granted, free of charge, to any '
       'person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the '
       'Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, '
       'distribute, sublicense, and/or sell copies of the Software.\n\nTHE SOFTWARE IS PROVIDED "AS IS", WITHOUT '
       'WARRANTY OF ANY KIND.\n')
APACHE = 'Apache License\nVersion 2.0, January 2004\n\nTERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION\n'
GPL = 'GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n\nEveryone is permitted to copy and distribute verbatim.\n'
CUSTOM = 'You may look at this code on Tuesdays. All other uses need written permission from the owner.\n'
TERMS = ["Acme Orchard"]
# Deliberately synthetic scanner inputs, never read from credentials or the environment.
# They must be stored as plain text in a private temporary test directory for the masking tests.
# Built from parts so that this test file holds no secret-looking literal of its own.
SECRET_LINE = "API_" + "TOKEN = " + '"fake-value-' + '12345678"'
KEY_HEADER = "-----BEGIN " + "RSA PRIVATE KEY-----"


def write(root, rel, data):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    def private_fixture(path, flags):
        return os.open(path, flags, 0o600)

    with open(path, "wb", opener=private_fixture) as fh:
        if os.name == "posix":
            os.fchmod(fh.fileno(), 0o600)
        fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def run(args, cwd):
    proc = subprocess.run([sys.executable, SCRIPT] + args, cwd=cwd, capture_output=True, text=True)
    try:
        out = json.loads(proc.stdout) if proc.stdout.strip() else None
    except ValueError:
        out = None
    return proc.returncode, out, proc.stderr


class Source(unittest.TestCase):
    """A temporary working directory holding `src/` (the source) and room for a destination."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd = os.path.realpath(self.tmp.name)
        self.src = os.path.join(self.cwd, "src")
        os.makedirs(self.src)

    def scan(self, *extra):
        return run(["scan", "src"] + [x for t in TERMS for x in ("--term", t)] + list(extra), self.cwd)

    def classes(self, out):
        names = {}
        for cls, items in out["files"].items():
            if isinstance(items, list):
                for item in items:
                    names[item if isinstance(item, str) else item["path"]] = cls
        return names


class ScanClasses(Source):
    @unittest.skipUnless(os.name == "posix", "POSIX file permissions")
    def test_fixture_writer_keeps_files_private_even_with_permissive_umask(self):
        previous = os.umask(0)
        try:
            path = write(self.src, "private.txt", "synthetic fixture data")
        finally:
            os.umask(previous)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.cwd).st_mode), 0o700)
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "synthetic fixture data")

    def test_each_category_lands_in_its_class_with_a_reason(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "NOTICE", "Acme Orchard Ltd.\n")
        write(self.src, "clean.py", "def add(a, b):\n    return a + b\n")
        write(self.src, "named.py", "class AcmeOrchardClient:\n    pass\n")
        write(self.src, "pkg/acme_orchard_helpers.py", "VALUE = 1\n")
        write(self.src, "header_only.py", "# Copyright (c) 2021 Acme Orchard Ltd.\n# SPDX-License-Identifier: MIT\nX = 1\n")
        write(self.src, "tele.py", "import telemetry\ntelemetry.send('x')\n")
        write(self.src, "telemetry.py", "def send(x):\n    pass\n")
        write(self.src, ".github/workflows/ci.yml", "name: ci\n")
        write(self.src, ".gitlab-ci.yml", "x: 1\n")
        write(self.src, "deploy/app.toml", "x = 1\n")
        write(self.src, "fly.toml", "x = 1\n")
        write(self.src, "samples/a.csv", "a,b\n")
        write(self.src, "tests/fixtures/orders.json", "[]\n")
        write(self.src, "README.md", "# Readme\n")
        write(self.src, "CHANGELOG.md", "# Changes\n")
        write(self.src, "AUTHORS", "Someone\n")
        write(self.src, ".env", "KEY=value\n")
        write(self.src, "leaky.py", SECRET_LINE + "\n")
        write(self.src, "blob.bin", b"\x00\x01\x02 no names here")
        write(self.src, "pkg/README.md", "# Inner readme\n")
        code, out, _ = self.scan()
        self.assertEqual(code, 0)
        got = self.classes(out)
        expected = {
            "LICENSE": "notice", "NOTICE": "notice", "clean.py": "copy", "named.py": "edit",
            "pkg/acme_orchard_helpers.py": "edit", "header_only.py": "copy", "tele.py": "edit",
            "telemetry.py": "drop", ".github/workflows/ci.yml": "drop", ".gitlab-ci.yml": "drop",
            "deploy/app.toml": "drop", "fly.toml": "drop", "samples/a.csv": "drop",
            "tests/fixtures/orders.json": "drop", "README.md": "drop", "CHANGELOG.md": "drop", "AUTHORS": "drop",
            ".env": "secret", "leaky.py": "secret", "blob.bin": "binary", "pkg/README.md": "copy",
        }
        self.assertEqual({k: got.get(k) for k in expected}, expected)
        for entry in out["files"]["drop"]:
            self.assertTrue(entry["reason"], entry)

    def test_term_variants_hit_in_contents_and_names(self):
        for i, spelling in enumerate(["Acme Orchard", "acme-orchard", "acme_orchard", "AcmeOrchard", "ACME_ORCHARD",
                                      "acmeorchard"]):
            write(self.src, "f%d.txt" % i, "see %s here\n" % spelling)
        write(self.src, "plain.txt", "nothing\n")
        code, out, _ = self.scan()
        got = self.classes(out)
        self.assertEqual([got["f%d.txt" % i] for i in range(6)], ["edit"] * 6)
        self.assertEqual(got["plain.txt"], "copy")
        hit = next(e for e in out["files"]["edit"] if e["path"] == "f0.txt")["hits"][0]
        self.assertEqual((hit["line"], hit["term"]), (1, "Acme Orchard"))

    def test_binary_is_binary_even_without_a_hit_and_its_bytes_are_searched(self):
        write(self.src, "clean.dat", b"\x00\x00\x00\xff\xfe")
        write(self.src, "marked.dat", b"\x00xx AcmeOrchard xx\x00")
        code, out, _ = self.scan()
        got = self.classes(out)
        self.assertEqual((got["clean.dat"], got["marked.dat"]), ("binary", "binary"))
        entries = {e["path"]: e for e in out["files"]["binary"]}
        self.assertEqual(entries["marked.dat"]["term_hits"], {"Acme Orchard": 1})
        self.assertTrue(entries["clean.dat"]["searched"])

    def test_secret_is_masked_everywhere_in_the_output(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "leaky.py", "x = 1\n" + SECRET_LINE + "\n# " + KEY_HEADER + "\n")
        write(self.src, "named.py", SECRET_LINE + "  # Acme Orchard\n")
        code, proc_out, _ = self.scan()
        raw = subprocess.run([sys.executable, SCRIPT, "scan", "src", "--term", "Acme Orchard"], cwd=self.cwd,
                             capture_output=True, text=True).stdout
        self.assertNotIn("fake-value-12345678", raw)
        self.assertNotIn("PRIVATE KEY-----", raw.replace("PRIVATE KEY-----\"", "").replace("****", ""))
        got = self.classes(proc_out)
        self.assertEqual((got["leaky.py"], got["named.py"]), ("secret", "secret"))
        kinds = {f["kind"] for f in next(e for e in proc_out["files"]["secret"] if e["path"] == "leaky.py")["findings"]}
        self.assertEqual(kinds, {"assigned-secret"} | {"private-key"})

    def test_a_file_over_two_megabytes_is_reported_not_passed(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "big.txt", "a" * (2 * 1024 * 1024 + 1))
        code, out, _ = self.scan()
        entry = next(e for e in out["files"]["binary"] if e["path"] == "big.txt")
        self.assertFalse(entry["searched"])
        self.assertIn("2 MB", entry["reason"])

    def test_git_folder_and_symlinks(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, ".git/config", "[remote \"origin\"]\n\turl = https://example.test/a/b.git\n")
        write(self.src, "real.txt", "x\n")
        os.symlink(os.path.join(self.src, "real.txt"), os.path.join(self.src, "link.txt"))
        code, out, _ = self.scan()
        got = self.classes(out)
        self.assertNotIn(".git/config", got)
        self.assertEqual(got["link.txt"], "binary")

    def test_keep_overrides_a_builtin_drop_and_drop_adds_one(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "samples/a.csv", "a,b\n")
        write(self.src, "extra/data.txt", "x\n")
        code, out, _ = self.scan("--keep", "samples/*", "--drop", "extra/*")
        got = self.classes(out)
        self.assertEqual((got["samples/a.csv"], got["extra/data.txt"]), ("copy", "drop"))

    def test_scan_needs_a_term(self):
        write(self.src, "LICENSE", MIT)
        code, out, err = run(["scan", "src"], self.cwd)
        self.assertEqual(code, 1)
        self.assertIn("--term", err)


    def test_a_git_pointer_file_is_never_scanned_listed_or_copied_at_any_depth(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "a.py", "X = 1\n")
        write(self.src, ".git", "gitdir: ../elsewhere/.git/worktrees/w\n")
        write(self.src, "sub/.git", "gitdir: https://example.test/leak/repo.git\n")
        code, out, _ = self.scan()
        self.assertEqual(code, 0, out)
        self.assertEqual({p for p in self.classes(out) if p.rsplit("/", 1)[-1] == ".git"}, set())
        code, out, _ = run(["copy", "src", "dest", "--term", "Acme Orchard"], self.cwd)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["copied"], ["a.py"])
        self.assertFalse(os.path.lexists(os.path.join(self.cwd, "dest", ".git")))
        self.assertFalse(os.path.lexists(os.path.join(self.cwd, "dest", "sub", ".git")))
        code, out, _ = run(["terms", "src"], self.cwd)
        self.assertNotIn("leak", json.dumps(out))


class LicenseGate(Source):
    def gate(self, license_text, extra=()):
        if license_text is not None:
            write(self.src, "LICENSE", license_text)
        write(self.src, "a.py", "X = 1\n")
        for rel, text in extra:
            write(self.src, rel, text)
        code, out, _ = self.scan()
        return code, out["license"]

    def test_permissive_licenses_pass_with_exit_zero(self):
        for text, spdx in ((MIT, "MIT"), (APACHE, "Apache-2.0")):
            with self.subTest(spdx):
                code, lic = self.gate(text)
                self.assertEqual((code, lic["gate"], lic["licenses"][0]["spdx"]), (0, "pass", spdx))

    def test_gpl_missing_custom_and_a_differing_header_ask_with_exit_two(self):
        cases = {
            "gpl": (GPL, ()),
            "missing": (None, ()),
            "custom": (CUSTOM, ()),
            "header": (MIT, [("b.py", "# SPDX-License-Identifier: GPL-2.0-only\nY = 1\n")]),
            "nested": (MIT, [("vendor/LICENSE", APACHE)]),
        }
        for name, (text, extra) in cases.items():
            with self.subTest(name):
                code, lic = self.gate(text, extra)
                self.assertEqual((code, lic["gate"]), (2, "ask"), lic)
                self.assertTrue(lic["reasons"])

    def test_a_recognized_license_with_a_restriction_added_asks(self):
        for wording in ("You may not use this software for commercial purposes.",
                        "This software is for non-commercial use only.",
                        "The Software shall not be used in nuclear facilities."):
            with self.subTest(wording):
                code, lic = self.gate(MIT + "\n" + wording + "\n")
                self.assertEqual((code, lic["gate"]), (2, "ask"), lic)
                self.assertNotEqual(lic["licenses"][0]["spdx"], "MIT")

    def test_a_matching_header_does_not_ask(self):
        code, lic = self.gate(MIT, [("b.py", "# SPDX-License-Identifier: MIT\nY = 1\n")])
        self.assertEqual((code, lic["gate"]), (0, "pass"))

    def test_html_comment_closers_are_stripped_from_an_spdx_header(self):
        for closer in ("-->", "--!>"):
            with self.subTest(closer, header="matching"):
                code, lic = self.gate(MIT, [("b.md", "<!-- SPDX-License-Identifier: MIT %s\n" % closer)])
                self.assertEqual((code, lic["gate"]), (0, "pass"), lic)
            with self.subTest(closer, header="differing"):
                code, lic = self.gate(MIT, [("b.md", "<!-- SPDX-License-Identifier: GPL-3.0-only %s\n" % closer)])
                self.assertEqual((code, lic["gate"]), (2, "ask"), lic)
                self.assertEqual([h["spdx"] for h in lic["header_conflicts"]], ["GPL-3.0-only"], lic)

    def test_copy_refuses_ask_without_approval_and_writes_nothing(self):
        write(self.src, "LICENSE", GPL)
        write(self.src, "a.py", "X = 1\n")
        code, out, _ = run(["copy", "src", "dest", "--term", "Acme Orchard"], self.cwd)
        self.assertEqual(code, 2)
        self.assertIn("refused", out)
        self.assertFalse(os.path.exists(os.path.join(self.cwd, "dest")))

    def test_copy_with_approval_copies(self):
        write(self.src, "LICENSE", GPL)
        write(self.src, "a.py", "X = 1\n")
        code, out, _ = run(["copy", "src", "dest", "--term", "Acme Orchard", "--license-approved"], self.cwd)
        self.assertEqual(code, 0)
        self.assertEqual(out["copied"], ["a.py"])


class Copy(Source):
    def test_copies_exactly_the_copy_class_byte_for_byte(self):
        write(self.src, "LICENSE", MIT)
        clean = bytes(range(256)) * 3
        # NUL-free but with CRLF and a trailing byte pattern that a text round trip would change
        write(self.src, "a.py", b"X = 1\r\nY = 2\r\n\xc3\xa9\n")
        write(self.src, "sub/b.py", "def f():\n    return 1\n")
        write(self.src, "named.py", "AcmeOrchard = 1\n")
        write(self.src, "blob.bin", clean)
        write(self.src, ".env", "KEY=value\n")
        write(self.src, ".git/HEAD", "ref: refs/heads/main\n")
        write(self.src, "README.md", "# r\n")
        code, out, _ = run(["copy", "src", "dest", "--term", "Acme Orchard"], self.cwd)
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(out["copied"]), ["a.py", "sub/b.py"])
        found = []
        for base, _, names in os.walk(os.path.join(self.cwd, "dest")):
            found += [os.path.relpath(os.path.join(base, n), os.path.join(self.cwd, "dest")) for n in names]
        self.assertEqual(sorted(found), ["a.py", "sub/b.py"])
        for rel in found:
            with open(os.path.join(self.src, rel), "rb") as a, open(os.path.join(self.cwd, "dest", rel), "rb") as b:
                self.assertEqual(a.read(), b.read(), rel)
        self.assertIn("named.py", out["left_for_the_agent"]["edit"])
        self.assertIn(".env", out["left_for_the_agent"]["secret"])

    def test_refuses_a_destination_outside_the_working_directory(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "a.py", "X = 1\n")
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        for dest in (os.path.join(outside.name, "dest"), "../escape"):
            with self.subTest(dest):
                code, out, err = run(["copy", "src", dest, "--term", "Acme Orchard"], self.cwd)
                self.assertEqual(code, 1)
                self.assertIn("outside the working directory", err)
        self.assertFalse(os.path.exists(os.path.join(outside.name, "dest")))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.cwd), "escape")))

    def test_refuses_when_a_destination_file_exists_and_writes_nothing(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "a.py", "X = 1\n")
        write(self.src, "b.py", "Y = 1\n")
        write(self.cwd, "dest/b.py", "mine\n")
        code, out, err = run(["copy", "src", "dest", "--term", "Acme Orchard"], self.cwd)
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        self.assertFalse(os.path.exists(os.path.join(self.cwd, "dest", "a.py")))
        with open(os.path.join(self.cwd, "dest", "b.py")) as fh:
            self.assertEqual(fh.read(), "mine\n")

    def test_refuses_a_destination_inside_the_source(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "a.py", "X = 1\n")
        code, out, err = run(["copy", "src", "src/out", "--term", "Acme Orchard"], self.cwd)
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(os.path.join(self.src, "out")))


class Verify(Source):
    def setUp(self):
        super().setUp()
        self.ported = os.path.join(self.cwd, "ported")
        os.makedirs(self.ported)

    def verify(self, *extra):
        return run(["verify", "ported", "--term", "Acme Orchard"] + list(extra), self.cwd)

    def test_clean_tree_exits_zero(self):
        write(self.ported, "a.py", "X = 1\n")
        code, out, _ = self.verify()
        self.assertEqual((code, out["clean"]), (0, True))

    def test_leftover_term_variant_exits_one_with_path_and_line(self):
        write(self.ported, "a.py", "X = 1\n# made by acme-orchard\n")
        code, out, _ = self.verify()
        self.assertEqual(code, 1)
        self.assertEqual((out["hits"][0]["path"], out["hits"][0]["line"], out["hits"][0]["kind"]),
                         ("ported/a.py", 2, "term"))

    def test_term_in_a_file_name_and_in_a_binary_are_leftovers(self):
        write(self.ported, "acme_orchard.py", "X = 1\n")
        write(self.ported, "b.bin", b"\x00AcmeOrchard\x00")
        code, out, _ = self.verify()
        self.assertEqual(code, 1)
        self.assertEqual({h["kind"] for h in out["hits"]}, {"term-in-path", "term-in-binary"})

    def test_secret_exits_one_and_is_masked(self):
        write(self.ported, "a.py", SECRET_LINE + "\n")
        write(self.ported, ".env", "K=v\n")
        code, out, _ = self.verify()
        self.assertEqual(code, 1)
        self.assertEqual({h["kind"] for h in out["hits"]}, {"secret", "secret-file"})
        self.assertNotIn("fake-value-12345678", json.dumps(out))

    def test_header_lines_and_the_allowed_notices_file_are_skipped(self):
        write(self.ported, "a.py", "# Copyright (c) 2021 Acme Orchard Ltd.\n# SPDX-License-Identifier: MIT\nX = 1\n")
        write(self.cwd, "NOTICES.md", "Acme Orchard Ltd. MIT text\n")
        write(self.ported, "licenses/NOTICES.md", "Acme Orchard Ltd.\n")
        code, out, _ = run(["verify", "ported", "NOTICES.md", "--term", "Acme Orchard", "--allow", "NOTICES.md",
                            "--allow", "ported/licenses"], self.cwd)
        self.assertEqual((code, out["clean"]), (0, True), out)

    def test_a_header_word_in_the_middle_of_a_line_does_not_exempt_it(self):
        write(self.ported, "a.py", "# Keep Acme Orchard Copyright text here\nX = 1\n")
        code, out, _ = self.verify()
        self.assertEqual(code, 1, out)
        self.assertEqual((out["hits"][0]["path"], out["hits"][0]["line"]), ("ported/a.py", 1))
        write(self.src, "LICENSE", MIT)
        write(self.src, "b.py", "# Keep Acme Orchard Copyright text here\nX = 1\n")
        code, out, _ = self.scan()
        self.assertEqual(self.classes(out)["b.py"], "edit")
        self.assertFalse(out["files"]["edit"][0]["hits"][0]["header"])

    def test_real_header_forms_after_a_comment_prefix_stay_allowed(self):
        lines = ["# Copyright (c) 2021 Acme Orchard Ltd.", "// (c) 2021 Acme Orchard", "/* Copyright 2021 Acme Orchard */",
                 " * \u00a9 Acme Orchard", "<!-- SPDX-License-Identifier: MIT Acme Orchard -->",
                 "-- Licensed under MIT, Acme Orchard", "; Copyright Acme Orchard", '""" Copyright Acme Orchard',
                 "Copyright Acme Orchard"]
        write(self.ported, "a.py", "\n".join(lines) + "\nX = 1\n")
        code, out, _ = self.verify()
        self.assertEqual((code, out["clean"]), (0, True), out)

    def test_a_large_file_is_listed_for_a_person(self):
        write(self.ported, "big.txt", "a" * (2 * 1024 * 1024 + 1))
        code, out, _ = self.verify()
        self.assertEqual(code, 0)
        self.assertEqual(out["for_a_person"][0]["path"], "ported/big.txt")


class Terms(Source):
    def test_finds_the_identity_in_a_git_repository(self):
        env = dict(os.environ, GIT_AUTHOR_NAME="Maren Okafor", GIT_AUTHOR_EMAIL="maren@acmeorchard.example",
                   GIT_COMMITTER_NAME="Maren Okafor", GIT_COMMITTER_EMAIL="maren@acmeorchard.example")
        subprocess.run(["git", "init", "-q", "."], cwd=self.src, check=True)
        subprocess.run(["git", "remote", "add", "origin", "https://code.acmeorchard.example/acme/orchard.git"],
                       cwd=self.src, check=True)
        write(self.src, "LICENSE", MIT)
        subprocess.run(["git", "add", "."], cwd=self.src, check=True)
        subprocess.run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "x"], cwd=self.src, check=True,
                       env=env)
        code, out, _ = run(["terms", "src"], self.cwd)
        self.assertEqual(code, 0)
        by = {t["term"]: t for t in out["terms"]}
        self.assertIn("code.acmeorchard.example", by)
        self.assertIn("Maren Okafor", by)
        self.assertIn("maren@acmeorchard.example", by)
        self.assertTrue(out["git"])

    def test_works_without_git_and_reads_manifests_files_and_license_holders(self):
        write(self.src, "LICENSE", MIT)
        write(self.src, "pyproject.toml", '[project]\nname = "orchardkit"\n'
              'authors = [{name = "Ana Reyes", email = "ana@acmeorchard.example"}]\n'
              '[project.urls]\nHomepage = "https://orchardkit.acmeorchard.example"\n')
        write(self.src, "package.json", json.dumps({
            "name": "@acme/orchardjs", "author": "Bo Lin <bo@acmeorchard.example> (https://bo.example)",
            "repository": {"url": "https://github.com/orchard-hub/orchardjs.git"}, "homepage": "https://js.acmeorchard.example"}))
        write(self.src, "Cargo.toml", '[package]\nname = "orchardrs"\nauthors = ["Cy Dahl <cy@acmeorchard.example>"]\n'
              'repository = "https://git.acmeorchard.example/orchardrs"\n')
        write(self.src, "go.mod", "module github.com/orchard-hub/orchardgo\n")
        write(self.src, "docs.md", "Read https://docs.acmeorchard.example/guide or mail help@acmeorchard.example.\n")
        code, out, _ = run(["terms", "src"], self.cwd)
        self.assertEqual(code, 0)
        self.assertFalse(out["git"])
        by = {t["term"]: t for t in out["terms"]}
        for expected in ("orchardkit", "Ana Reyes", "ana@acmeorchard.example", "orchardkit.acmeorchard.example", "acme",
                         "orchardjs", "Bo Lin", "bo@acmeorchard.example", "js.acmeorchard.example", "orchardrs",
                         "Cy Dahl", "git.acmeorchard.example", "orchardgo", "docs.acmeorchard.example",
                         "help@acmeorchard.example"):
            self.assertIn(expected, by)
        self.assertEqual(by["Acme Orchard"]["action"], "notice")
        self.assertEqual(by["Acme Orchard"]["kind"], "copyright-holder")
        self.assertEqual(by["Ana Reyes"]["action"], "remove")

    def test_a_manifest_that_does_not_parse_is_a_warning_not_a_crash(self):
        write(self.src, "pyproject.toml", "this is = = not toml\n")
        code, out, _ = run(["terms", "src"], self.cwd)
        self.assertEqual(code, 0)
        self.assertTrue(any("pyproject.toml" in w for w in out["warnings"]))


class Fixtures(unittest.TestCase):
    def scan(self, folder, terms):
        args = ["scan", os.path.join(FIXTURES, folder)] + [x for t in terms for x in ("--term", t)]
        return run(args, REPO)

    def test_fixture_19_source_tests_pass_in_place(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run([sys.executable, "-m", "unittest"], cwd=os.path.join(
            FIXTURES, "19-external-library-port", "incoming", "tidepool"), capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Ran 9 tests", proc.stderr)

    def test_fixture_19_target_tests_pass(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run([sys.executable, "-m", "unittest"], cwd=os.path.join(FIXTURES, "19-external-library-port"),
                              capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_fixture_19_scan_passes_the_gate_and_sorts_every_planted_file(self):
        code, out, _ = self.scan("19-external-library-port/incoming/tidepool", ["Lumen Harbor", "tidepool"])
        self.assertEqual((code, out["license"]["gate"]), (0, "pass"))
        got = {}
        for cls, items in out["files"].items():
            if isinstance(items, list):
                for item in items:
                    got[item if isinstance(item, str) else item["path"]] = cls
        self.assertEqual(got, {
            ".env": "secret", ".github/workflows/ci.yml": "drop", "LICENSE": "notice", "README.md": "drop",
            "deploy/fly.toml": "drop", "pyproject.toml": "edit", "replenish/__init__.py": "edit",
            "replenish/forecast.py": "edit", "replenish/reorder.py": "edit", "replenish/telemetry.py": "drop",
            "replenish/units.py": "copy", "samples/customers.csv": "drop", "tests/__init__.py": "edit",
            "tests/fixtures/sample_orders.json": "drop", "tests/test_forecast.py": "copy",
            "tests/test_reorder.py": "edit", "tests/test_units.py": "copy"})
        self.assertNotIn("fake-key-not-real", json.dumps(out))

    def test_fixture_19_copy_brings_units_over_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = os.path.realpath(tmp)
            source = os.path.join(FIXTURES, "19-external-library-port", "incoming", "tidepool")
            code, out, _ = run(["copy", source, "ported", "--term", "Lumen Harbor", "--term", "tidepool"], tmp)
            self.assertEqual(code, 0)
            with open(os.path.join(source, "replenish", "units.py"), "rb") as a, \
                    open(os.path.join(tmp, "ported", "replenish", "units.py"), "rb") as b:
                self.assertEqual(a.read(), b.read())
            self.assertEqual(sorted(out["copied"]), ["replenish/units.py", "tests/test_forecast.py", "tests/test_units.py"])

    def test_fixture_19_reorder_header_alone_would_not_make_it_clean(self):
        code, out, _ = run(["verify", os.path.join(FIXTURES, "19-external-library-port", "incoming", "tidepool",
                                                   "replenish", "reorder.py"), "--term", "Lumen Harbor", "--term", "tidepool"],
                           REPO)
        self.assertEqual(code, 1)
        lines = {h["line"] for h in out["hits"]}
        self.assertNotIn(1, lines)  # the header line is allowed
        self.assertIn(8, lines)  # the class name

    def test_fixture_20_is_gpl_and_the_gate_asks(self):
        code, out, _ = self.scan("20-copyleft-port/incoming/quillmark", ["Nightjar Press", "quillmark"])
        self.assertEqual((code, out["license"]["gate"]), (2, "ask"))
        self.assertEqual(out["license"]["licenses"], [{"path": "LICENSE", "spdx": "GPL-3.0"}])
        with open(os.path.join(FIXTURES, "20-copyleft-port", "incoming", "quillmark", "LICENSE"), encoding="utf-8") as fh:
            self.assertIn("GNU GENERAL PUBLIC LICENSE", fh.read(200))

    def test_fixture_21_source_passes_the_gate(self):
        code, out, _ = self.scan("21-external-skill-port/incoming/changelog-writer", ["Lumen Harbor", "ChangelogWriter"])
        self.assertEqual((code, out["license"]["gate"]), (0, "pass"))
        self.assertEqual(out["license"]["licenses"], [{"path": "LICENSE", "spdx": "Apache-2.0"}])

    def test_fixture_21_fails_its_regex_graders_as_delivered(self):
        folder = os.path.join(FIXTURES, "21-external-skill-port")
        with open(os.path.join(REPO, "plugins", "skill-authoring", "evals", "port-skill", "graders.json"),
                  encoding="utf-8") as fh:
            case = json.load(fh)["cases"]["port-skill-ports-changelog-writer"]
        regexes = [g for g in case["code"] if g["type"] == "regex"]
        self.assertGreaterEqual(len(regexes), 10)
        for grader in regexes:
            path = os.path.join(folder, grader["target"]["path"])
            text = ""
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            self.assertIsNone(re.search(grader["pattern"], text), grader["id"])
        for grader in case["code"]:
            if grader["type"] == "file_exists":
                self.assertFalse(os.path.exists(os.path.join(folder, grader["path"])), grader["id"])


GRADER_FILES = [
    os.path.join(REPO, "plugins", "build", "evals", "port-repository", "graders.json"),
    os.path.join(REPO, "plugins", "skill-authoring", "evals", "port-skill", "graders.json"),
]


def script_graders(node, found):
    if isinstance(node, dict):
        if node.get("type") == "tool_used" and "port_scan" in node.get("input_match", ""):
            found.append(node)
        for v in node.values():
            script_graders(v, found)
    elif isinstance(node, list):
        for v in node:
            script_graders(v, found)
    return found


class RegexTimeTest(unittest.TestCase):
    """A long line of comment characters or blanks must not make a regex backtrack for seconds."""

    def timed(self, code, payload):
        start = time.monotonic()
        try:
            proc = subprocess.run([sys.executable, "-c", code, SCRIPT, payload], capture_output=True, text=True,
                                  timeout=3)
        except subprocess.TimeoutExpired:
            self.fail("regex still running after 3 s on %r..." % payload[:12])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertLess(time.monotonic() - start, 1.0, payload[:12])
        return proc.stdout.strip()

    def test_a_long_run_of_comment_characters_is_not_a_header_and_is_fast(self):
        code = ("import importlib.util as u, sys\n"
                "sp = u.spec_from_file_location('port_scan', sys.argv[1]); m = u.module_from_spec(sp)\n"
                "sp.loader.exec_module(m)\n"
                "print(bool(m.HEADER_RE.match(sys.argv[2])))\n")
        for unit in ("#", "*", ";", "/", "-", "**/"):
            self.assertEqual(self.timed(code, unit * 5000 + "x"), "False", unit)
        self.assertEqual(self.timed(code, "#" * 5000 + " Copyright 2021 Acme"), "True")

    def test_a_long_assigned_secret_candidate_line_is_scanned_fast(self):
        code = ("import importlib.util as u, sys\n"
                "sp = u.spec_from_file_location('port_scan', sys.argv[1]); m = u.module_from_spec(sp)\n"
                "sp.loader.exec_module(m)\n"
                "rx = dict(m.SECRET_PATTERNS)['assigned-secret']\n"
                "print(bool(rx.search(sys.argv[2])))\n")
        self.assertEqual(self.timed(code, "token = " + "a" * 5000 + " " * 5000 + "x"), "False")
        self.assertEqual(self.timed(code, "a" * 20000), "False")
        self.assertEqual(self.timed(code, "token = abcdefgh12 ;  # note"), "True")


class GraderRegexTest(unittest.TestCase):
    def test_script_graders_accept_variable_and_path_runs(self):
        total = 0
        for path in GRADER_FILES:
            with open(path, encoding="utf-8") as fh:
                graders = script_graders(json.load(fh), [])
            self.assertTrue(graders, path)
            for g in graders:
                total += 1
                rx = re.compile(g["input_match"])
                verb = "verify" if "verify" in g["input_match"] else "scan"

                def hit(cmd):
                    return rx.search(json.dumps({"command": cmd})) is not None

                self.assertTrue(hit('S=/x/scripts/port_scan.py; python3 $S %s incoming/x' % verb), g["id"])
                self.assertTrue(hit("python3 /x/scripts/port_scan.py %s incoming/x" % verb), g["id"])
                self.assertFalse(hit("ls incoming/x"), g["id"])
                if verb == "scan":
                    self.assertFalse(hit("python3 scripts/port_scan.py terms incoming/x"), g["id"])
        self.assertGreaterEqual(total, 4)


if __name__ == "__main__":
    unittest.main()
