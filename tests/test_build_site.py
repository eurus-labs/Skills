#!/usr/bin/env python3
"""The public page is assembled from exactly the files Decision 4 names, and its catalog is the repository's.

A stray file in site/ (a test, a note) must not reach the published folder, the catalog beside the page must be
the committed one byte for byte, and a folder that already holds something must be left alone without --force.

    python3 tests/test_build_site.py
"""

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import build_site as bs  # noqa: E402

EXPECTED = ["app.js", "catalog.json", "index.html", "model.js", "site.css",
            "vendor/catalog.js", "vendor/commands.js", "vendor/theme.js"]


def listing(root):
    found = []
    for base, _dirs, files in os.walk(root):
        for name in files:
            found.append(os.path.relpath(os.path.join(base, name), root).replace(os.sep, "/"))
    return sorted(found)


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def run(*argv, repo=bs.REPO):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = bs.main(list(argv), repo)
    return code, out.getvalue(), err.getvalue()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.out = os.path.join(self.tmp, "site")


class Files(Fixture):
    def test_writes_exactly_the_files_of_the_decision(self):
        code, _out, err = run("--out", self.out)
        self.assertEqual(code, 0, err)
        self.assertEqual(listing(self.out), EXPECTED)
        self.assertEqual(sorted(bs.published_paths()), EXPECTED)

    def test_the_catalog_is_the_root_one_byte_for_byte(self):
        run("--out", self.out)
        self.assertEqual(read(os.path.join(self.out, "catalog.json")), read(os.path.join(bs.REPO, "catalog.json")))

    def test_the_vendor_files_are_the_extensions_modules_unchanged(self):
        run("--out", self.out)
        for name in ("theme.js", "commands.js", "catalog.js"):
            self.assertEqual(read(os.path.join(self.out, "vendor", name)),
                             read(os.path.join(bs.REPO, "extensions", "vscode", "src", name)), name)

    def test_the_page_files_are_the_site_folder_unchanged(self):
        run("--out", self.out)
        for name in ("index.html", "site.css", "model.js", "app.js"):
            self.assertEqual(read(os.path.join(self.out, name)), read(os.path.join(bs.REPO, "site", name)), name)

    def test_nothing_else_in_site_is_copied(self):
        repo = os.path.join(self.tmp, "repo")
        for _name, relative in bs.FILES:
            target = os.path.join(repo, *relative.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(os.path.join(bs.REPO, *relative.split("/")), target)
        for stray in ("site/test/model.test.js", "site/.hidden", "site/notes.md", "extensions/vscode/src/extension.js",
                      "extensions/vscode/eurus-skills-0.1.0.vsix"):
            path = os.path.join(repo, *stray.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("stray")
        code, _out, err = run("--out", self.out, repo=repo)
        self.assertEqual(code, 0, err)
        self.assertEqual(listing(self.out), EXPECTED)

    def test_the_page_has_no_inline_script_or_style_and_names_a_csp(self):
        run("--out", self.out)
        page = read(os.path.join(self.out, "index.html")).decode("utf-8")
        self.assertIn("Content-Security-Policy", page)
        self.assertIn("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                      "img-src 'self' data:; base-uri 'none'; form-action 'none'", page)
        self.assertNotIn("<style", page)
        self.assertNotIn(" style=", page)
        for name in ("app.js", "model.js"):
            self.assertNotRegex(read(os.path.join(self.out, name)).decode("utf-8"),
                                r"\.(innerHTML|outerHTML)\b|insertAdjacentHTML|document\.write|\beval\(|new Function")
        for script in page.split("<script")[1:]:
            self.assertRegex(script, r"^ src=\"[a-z/.]+\"></script>")
        self.assertNotRegex(page, r"https?://[^\"']*\.(js|css|woff2?)")


class Refusal(Fixture):
    def test_a_second_run_into_the_same_folder_exits_1_and_writes_nothing(self):
        self.assertEqual(run("--out", self.out)[0], 0)
        marker = os.path.join(self.out, "app.js")
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("edited")
        before = {name: read(os.path.join(self.out, *name.split("/"))) for name in listing(self.out)}
        code, _out, err = run("--out", self.out)
        self.assertEqual(code, 1)
        self.assertIn("not empty", err)
        self.assertIn("--force", err)
        self.assertEqual({name: read(os.path.join(self.out, *name.split("/"))) for name in listing(self.out)}, before)

    def test_a_folder_with_a_foreign_file_is_left_alone(self):
        os.makedirs(self.out)
        with open(os.path.join(self.out, "keep.txt"), "w", encoding="utf-8") as fh:
            fh.write("mine")
        code, _out, _err = run("--out", self.out)
        self.assertEqual(code, 1)
        self.assertEqual(listing(self.out), ["keep.txt"])

    def test_an_empty_existing_folder_is_fine(self):
        os.makedirs(self.out)
        self.assertEqual(run("--out", self.out)[0], 0)
        self.assertEqual(listing(self.out), EXPECTED)

    def test_force_replaces_the_site_files_and_keeps_other_files(self):
        self.assertEqual(run("--out", self.out)[0], 0)
        with open(os.path.join(self.out, "app.js"), "w", encoding="utf-8") as fh:
            fh.write("edited")
        with open(os.path.join(self.out, "keep.txt"), "w", encoding="utf-8") as fh:
            fh.write("mine")
        self.assertEqual(run("--out", self.out, "--force")[0], 0)
        self.assertEqual(read(os.path.join(self.out, "app.js")), read(os.path.join(bs.REPO, "site", "app.js")))
        self.assertEqual(read(os.path.join(self.out, "keep.txt")), b"mine")

    def test_a_file_in_place_of_the_folder_is_refused(self):
        with open(self.out, "w", encoding="utf-8") as fh:
            fh.write("a file")
        code, _out, err = run("--out", self.out, "--force")
        self.assertEqual(code, 1)
        self.assertIn("not a folder", err)

    def test_a_missing_source_fails_before_anything_is_written(self):
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo)
        code, _out, err = run("--out", self.out, repo=repo)
        self.assertEqual(code, 1)
        self.assertIn("missing", err)
        self.assertFalse(os.path.exists(self.out))


if __name__ == "__main__":
    unittest.main()
