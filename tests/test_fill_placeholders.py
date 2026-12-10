#!/usr/bin/env python3
"""tools/fill_placeholders.py fills {{NAME}} from a TOML config, refuses a bad config, and leaves nothing behind.

Every case builds a throwaway tree, so the real repository is never touched.
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import fill_placeholders as fp  # noqa: E402

GOOD = """
ORG_NAME         = "acme-corp"
MARKETPLACE_NAME = "acme-skills"
AUTHOR_NAME      = "Acme Team"
PRODUCT_NAME     = "Acme Skills"
REPO_SLUG        = "acme-corp/skills"
REPO_URL         = "https://git.example.com/acme-corp/skills"
PAGES_URL        = "https://pages.example.com/skills/"
CATALOG_URL      = "https://raw.example.com/skills/catalog.json"
"""


def write(root, rel, text, mode="w"):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, **({"encoding": "utf-8"} if mode == "w" else {})) as fh:
        fh.write(text)
    return path


def read(root, rel):
    with open(os.path.join(root, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = fp.main(list(argv))
        except SystemExit as exc:  # argparse errors
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fill-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = os.path.join(self.tmp, "src")
        write(self.src, "a.json", '{"name": "{{MARKETPLACE_NAME}}", "owner": "{{ORG_NAME}}"}\n')
        write(self.src, "dir/b.md", "Install: plugin install x@{{MARKETPLACE_NAME}} from {{REPO_URL}}\n{{ORG_NAME}} again {{ORG_NAME}}\n")
        write(self.src, "image.bin", b"\x00\x01{{ORG_NAME}}\x02", mode="wb")
        write(self.src, ".github/ci.yml", "run: echo ${{ github.sha }}\n")
        write(self.src, "doc/placeholders.md", "The {{ORG_NAME}} placeholder is documented here.\n")
        write(self.src, ".git/config", "{{ORG_NAME}}\n")
        self.config = write(self.tmp, "config.toml", GOOD)


class Filling(Base):
    def test_in_place_fills_every_use_and_skips_binaries_docs_and_git(self):
        # fill() works on a folder; main() is aimed at the repository, so use the function directly.
        config = fp.load_config(self.config)
        files, count = fp.fill(self.src, config)
        self.assertEqual((files, count), (2, 6))
        self.assertEqual(read(self.src, "a.json"), '{"name": "acme-skills", "owner": "acme-corp"}\n')
        self.assertIn("x@acme-skills from https://git.example.com/acme-corp/skills\nacme-corp again acme-corp", read(self.src, "dir/b.md"))
        with open(os.path.join(self.src, "image.bin"), "rb") as fh:
            self.assertIn(b"{{ORG_NAME}}", fh.read())
        self.assertIn("{{ORG_NAME}}", read(self.src, "doc/placeholders.md"))
        self.assertIn("{{ORG_NAME}}", read(self.src, ".git/config"))

    def test_github_actions_expressions_are_not_placeholders(self):
        self.assertEqual(fp.find_tokens(self.src).get(".github/ci.yml"), None)

    def test_check_lists_what_is_left_then_passes_once_filled(self):
        code, out, _ = run("--check", self.src)
        self.assertEqual(code, 1)
        self.assertIn("a.json: {{MARKETPLACE_NAME}}, {{ORG_NAME}}", out)
        self.assertNotIn("placeholders.md", out)
        fp.fill(self.src, fp.load_config(self.config))
        code, out, _ = run("--check", self.src)
        self.assertEqual((code, out.strip()), (0, "No placeholder is left."))

    def test_an_unknown_placeholder_is_reported_not_silently_kept(self):
        write(self.src, "c.md", "{{NOT_A_KEY}}\n")
        fp.fill(self.src, fp.load_config(self.config))
        self.assertEqual(fp.find_tokens(self.src), {"c.md": ["NOT_A_KEY"]})


class Config(Base):
    def bad(self, text):
        path = write(self.tmp, "bad.toml", text)
        with self.assertRaises(fp.ConfigError) as ctx:
            fp.load_config(path)
        return str(ctx.exception)

    def test_a_good_config_loads(self):
        self.assertEqual(fp.load_config(self.config)["ORG_NAME"], "acme-corp")

    def test_a_missing_key_is_named(self):
        self.assertIn("missing key PAGES_URL", self.bad(GOOD.replace('PAGES_URL        = "https://pages.example.com/skills/"\n', "")))

    def test_an_unknown_key_is_named(self):
        self.assertIn("unknown key EXTRA", self.bad(GOOD + 'EXTRA = "x"\n'))

    def test_each_rule_is_enforced(self):
        self.assertIn("ORG_NAME must be lowercase", self.bad(GOOD.replace('"acme-corp"\nMARKET', '"Acme Corp"\nMARKET')))
        self.assertIn("REPO_SLUG must look like owner/name", self.bad(GOOD.replace('"acme-corp/skills"', '"skills"')))
        self.assertIn("CATALOG_URL must start with https://", self.bad(GOOD.replace('"https://raw.example.com', '"http://raw.example.com')))
        self.assertIn("REPO_URL must start with https:// and have no trailing /",
                      self.bad(GOOD.replace('acme-corp/skills"\nPAGES', 'acme-corp/skills/"\nPAGES')))

    def test_a_value_that_could_break_json_or_code_is_refused(self):
        for evil in ('say \\"hi\\"', "it's", "a\\\\b", "x{{ORG_NAME}}", "a<b>"):
            self.assertIn("must not contain", self.bad(GOOD.replace('"Acme Team"', '"%s"' % evil)), evil)

    def test_a_broken_toml_file_is_an_error_not_a_crash(self):
        self.assertIn("not valid TOML", self.bad("ORG_NAME = "))


class Output(Base):
    def test_out_must_be_new_or_empty_and_outside_the_repository(self):
        full = os.path.join(self.tmp, "full")
        write(full, "x", "x")
        code, _, err = run(self.config, "--out", full)
        self.assertEqual(code, 2)
        self.assertIn("not empty", err)
        code, _, err = run(self.config, "--out", os.path.join(fp.REPO, "inside"))
        self.assertEqual(code, 2)
        self.assertIn("outside this repository", err)
        self.assertFalse(os.path.exists(os.path.join(fp.REPO, "inside")))

    def test_one_of_out_or_in_place_is_required(self):
        code, _, _ = run(self.config)
        self.assertEqual(code, 2)

    def test_the_real_repository_fills_completely_into_a_copy(self):
        out = os.path.join(self.tmp, "real")
        example = os.path.join(fp.REPO, "config.example.toml")
        code, text, err = run(example, "--out", out)
        self.assertEqual(code, 0, text + err)
        self.assertEqual(fp.find_tokens(out), {})


if __name__ == "__main__":
    unittest.main()
