#!/usr/bin/env python3
"""configure.py applies a config to the files the state file lists, can be rerun, and refuses bad input.

Every case builds a throwaway tree, so nothing in this repository is touched. A refusal must leave every file
byte for byte as it was.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import configure

DEFAULTS = {
    "marketplace": ("sample-org-skills", "kebab"),
    "owner": ("sample-org", "kebab"),
    "repository": ("sample-org/skills", "owner/name"),
    "repository_url": ("https://git.sample.test/sample-org/skills", "https"),
    "marketplace_source": ("https://git.sample.test/sample-org/skills.git", "https"),
    "display_name": ("Sample Org Skills", "text"),
}

FILES = {
    "README.md": "# Sample Org Skills\n\nInstall with `plugin install testing@sample-org-skills`.\n"
                 "Clone https://git.sample.test/sample-org/skills or add sample-org/skills.\n"
                 "Then run: plugin marketplace add https://git.sample.test/sample-org/skills.git\n",
    "manifest.json": '{\n  "name": "sample-org-skills",\n  "owner": {\n    "name": "sample-org"\n  }\n}\n',
    "docs/guide.md": "Use sample-org-skills from sample-org/skills. Sample Org Skills help.\n",
    "unrelated.txt": "nothing configurable here\n",
}

# A stand-in for tools/build_catalog.py: it writes catalog.json from the manifest as it is now.
BUILDER = ('import json, sys\n'
           'name = json.load(open("manifest.json"))["name"]\n'
           'open("catalog.json", "w").write(json.dumps({"marketplace": name}) + "\\n")\n')


def write(root, rel, text):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def read(root, rel):
    with open(os.path.join(root, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


def snapshot(root):
    """Every file's content hash, so a refusal can be shown to have written nothing."""
    out = {}
    for base, _dirs, names in os.walk(root):
        for name in names:
            full = os.path.join(base, name)
            with open(full, "rb") as fh:
                out[os.path.relpath(full, root)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def make_tree(builder=True):
    root = tempfile.mkdtemp(prefix="configure-test-")
    for rel, text in FILES.items():
        write(root, rel, text)
    if builder:
        write(root, "tools/build_catalog.py", BUILDER)
        write(root, "catalog.json", '{"marketplace": "sample-org-skills"}\n')
    values = {k: v[0] for k, v in DEFAULTS.items()}
    pattern = configure.pattern_for(values.values())
    owners = {v: k for k, v in values.items()}
    found = configure.count_tree(root, pattern, owners)
    state = {"source_commit": "0" * 40, "keys": {
        k: {"default": DEFAULTS[k][0], "value": DEFAULTS[k][0], "rule": DEFAULTS[k][1],
            "files": dict(sorted(found.get(k, {}).items()))} for k in DEFAULTS}}
    write(root, configure.STATE, json.dumps(state, indent=2, sort_keys=True) + "\n")
    write(root, configure.CONFIG, json.dumps(values, indent=2, sort_keys=True) + "\n")
    return root


def set_config(root, **changes):
    values = json.loads(read(root, configure.CONFIG))
    values.update(changes)
    write(root, configure.CONFIG, json.dumps(values, indent=2, sort_keys=True) + "\n")


ACME = {"marketplace": "acme-skills", "owner": "acme", "repository": "acme/skills",
        "repository_url": "https://git.acme.dev/acme/skills",
        "marketplace_source": "https://ghe.acme.dev/acme/skills.git", "display_name": "Acme Skills"}
OTHER = {"marketplace": "beta-tools", "owner": "beta", "repository": "beta/tools",
         "repository_url": "https://code.beta.dev/beta/tools",
         "marketplace_source": "https://code.beta.dev/beta/tools.git", "display_name": "Beta Tools"}


def run(root, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = configure.main(["--root", root] + list(args))
    return code, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        self.root = make_tree()
        self.addCleanup(shutil.rmtree, self.root, True)

    def refused(self, *args, mention=""):
        before = snapshot(self.root)
        code, _out, err = run(self.root, *args)
        self.assertEqual(code, 1, err)
        self.assertEqual(snapshot(self.root), before, "a refusal must write nothing")
        self.assertIn(mention, err)
        return err


class Apply(Case):
    def test_every_listed_place_changes_and_check_then_passes(self):
        set_config(self.root, **ACME)
        code, out, err = run(self.root)
        self.assertEqual(code, 0, err)
        self.assertEqual(read(self.root, "manifest.json"), '{\n  "name": "acme-skills",\n  "owner": {\n    "name": "acme"\n  }\n}\n')
        self.assertIn("# Acme Skills", read(self.root, "README.md"))
        self.assertIn("testing@acme-skills", read(self.root, "README.md"))
        self.assertIn("https://git.acme.dev/acme/skills", read(self.root, "README.md"))
        self.assertIn("add acme/skills", read(self.root, "README.md"))
        self.assertEqual(read(self.root, "docs/guide.md"), "Use acme-skills from acme/skills. Acme Skills help.\n")
        self.assertEqual(read(self.root, "unrelated.txt"), FILES["unrelated.txt"])
        code, out, err = run(self.root, "--check")
        self.assertEqual(code, 0, err)
        state = json.loads(read(self.root, configure.STATE))
        self.assertEqual(state["keys"]["owner"]["value"], "acme")
        self.assertEqual(state["keys"]["owner"]["files"], {"manifest.json": 1})
        self.assertEqual(state["source_commit"], "0" * 40, "the source commit is not touched")

    def test_the_marketplace_source_changes_only_where_the_command_is(self):
        # The repository URL is the beginning of the marketplace source; each is replaced on its own.
        set_config(self.root, **ACME)
        self.assertEqual(run(self.root)[0], 0)
        text = read(self.root, "README.md")
        self.assertIn("plugin marketplace add https://ghe.acme.dev/acme/skills.git\n", text)
        self.assertIn("Clone https://git.acme.dev/acme/skills or add acme/skills.", text)
        self.assertNotIn("sample-org", text)
        set_config(self.root, repository_url="https://git.other.dev/acme/skills")
        self.assertEqual(run(self.root)[0], 0)
        text = read(self.root, "README.md")
        self.assertIn("marketplace add https://ghe.acme.dev/acme/skills.git\n", text)
        self.assertIn("Clone https://git.other.dev/acme/skills or", text)
        self.assertEqual(run(self.root, "--check")[0], 0)

    def test_a_value_inside_a_longer_one_is_not_mistaken_for_it(self):
        # owner "sample-org" sits inside "sample-org-skills", "sample-org/skills" and the URL.
        set_config(self.root, owner="acme")
        self.assertEqual(run(self.root)[0], 0)
        text = read(self.root, "README.md")
        self.assertIn("testing@sample-org-skills", text)
        self.assertIn("https://git.sample.test/sample-org/skills", text)
        self.assertEqual(read(self.root, "manifest.json").count("acme"), 1)

    def test_a_second_config_replaces_the_first(self):
        set_config(self.root, **ACME)
        self.assertEqual(run(self.root)[0], 0)
        set_config(self.root, **OTHER)
        code, out, err = run(self.root)
        self.assertEqual(code, 0, err)
        everything = "".join(read(self.root, rel) for rel in ("README.md", "manifest.json", "docs/guide.md"))
        for old in list(ACME.values()) + [v[0] for v in DEFAULTS.values()]:
            self.assertNotIn(old, everything)
        self.assertIn("beta-tools", read(self.root, "manifest.json"))
        self.assertEqual(run(self.root, "--check")[0], 0)

    def test_running_it_again_changes_nothing(self):
        set_config(self.root, **ACME)
        self.assertEqual(run(self.root)[0], 0)
        before = snapshot(self.root)
        code, out, err = run(self.root)
        self.assertEqual(code, 0, err)
        self.assertIn("nothing to change", out)
        self.assertEqual(snapshot(self.root), before)

    def test_the_catalog_is_rebuilt_from_the_new_values(self):
        set_config(self.root, **ACME)
        code, out, err = run(self.root)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(read(self.root, "catalog.json")), {"marketplace": "acme-skills"})
        self.assertIn("catalog.json rebuilt", out)

    def test_a_failing_catalog_build_is_reported_after_the_files_changed(self):
        write(self.root, "tools/build_catalog.py", "import sys\nsys.exit('catalog boom')\n")
        set_config(self.root, **ACME)
        code, _out, err = run(self.root)
        self.assertEqual(code, 1)
        self.assertIn("could not be rebuilt", err)
        self.assertIn("catalog boom", err)
        self.assertIn("acme-skills", read(self.root, "manifest.json"))

    def test_without_a_catalog_builder_the_step_is_skipped_and_said(self):
        root = make_tree(builder=False)
        self.addCleanup(shutil.rmtree, root, True)
        set_config(root, **ACME)
        code, out, err = run(root)
        self.assertEqual(code, 0, err)
        self.assertIn("skipped", out)

    def test_a_listed_file_keeps_its_permissions(self):
        path = os.path.join(self.root, "docs", "guide.md")
        os.chmod(path, 0o755)
        set_config(self.root, **ACME)
        self.assertEqual(run(self.root)[0], 0)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o755)


class Refusals(Case):
    def test_invalid_values_are_refused_and_nothing_is_written(self):
        bad = [
            ("marketplace", "Acme-Skills", "kebab-case"),
            ("marketplace", "acme_skills", "kebab-case"),
            ("owner", "-acme", "kebab-case"),
            ("repository", "acme", "owner/name"),
            ("repository", "acme/skills/extra", "owner/name"),
            ("repository_url", "http://git.acme.dev/acme/skills", "https://"),
            ("repository_url", "git.acme.dev/acme/skills", "https://"),
            ("repository_url", "https://git.acme.dev/a b", "spaces"),
            ("repository_url", "https://", "https://"),
            ("marketplace_source", "http://ghe.acme.dev/acme/skills.git", "https://"),
            ("marketplace_source", "acme/skills", "https://"),
            ("marketplace_source", "https://ghe.acme.dev/acme/my skills.git", "spaces"),
            ("display_name", "", "non-empty"),
            ("display_name", "   ", "non-empty"),
            ("display_name", 'Acme "Skills"', "quotes"),
            ("display_name", "Acme <Skills>", "angle brackets"),
            ("display_name", "Acme\nSkills", "control"),
            ("display_name", " Acme", "start or end"),
            ("owner", 7, "non-empty string"),
            ("repository_url", "https://git.acme.dev/a\x00b", "control characters"),
            ("repository_url", "https://git.acme.dev/a\x7fb", "control characters"),
            ("repository_url", "https://git.acme.dev/a\x1fb", "control characters"),
            ("marketplace", "acme\x7f", "control characters"),
            ("repository", "acme/skills\x00", "control characters"),
            ("display_name", "Acme\x7f", "control characters"),
        ]
        for key, value, words in bad:
            with self.subTest(key=key, value=value):
                set_config(self.root, **{key: value})
                self.refused(mention=words)
                set_config(self.root, **{key: DEFAULTS[key][0]})

    def test_two_keys_with_one_value_are_refused(self):
        set_config(self.root, owner="acme", marketplace="acme")
        self.refused(mention="share the value")

    def test_a_config_that_does_not_list_the_state_keys_is_refused(self):
        values = json.loads(read(self.root, configure.CONFIG))
        del values["owner"]
        values["surprise"] = "x"
        write(self.root, configure.CONFIG, json.dumps(values))
        err = self.refused()
        self.assertIn("surprise", err)
        self.assertIn("missing 'owner'", err)

    def test_a_value_edited_away_by_hand_is_refused_and_the_file_is_named(self):
        write(self.root, "docs/guide.md", "Use something else here.\n")
        set_config(self.root, owner="acme", marketplace="acme-skills", repository="acme/skills")
        err = self.refused(mention="docs/guide.md")
        self.assertIn("edited by hand", err)

    def test_a_missing_listed_file_is_refused(self):
        os.remove(os.path.join(self.root, "docs", "guide.md"))
        set_config(self.root, **ACME)
        self.refused(mention="docs/guide.md")

    def test_a_new_value_that_already_occurs_in_a_recorded_file_is_refused(self):
        write(self.root, "docs/guide.md", FILES["docs/guide.md"] + "acme-skills\n")
        set_config(self.root, marketplace="acme-skills")
        err = self.refused(mention="already occurs")
        self.assertIn("docs/guide.md", err)

    def test_a_new_value_in_a_file_another_changing_key_rewrites_is_refused(self):
        # README.md is recorded for marketplace, not owner; changing both rewrites it, so "acme" there would be mistaken.
        write(self.root, "README.md", FILES["README.md"] + "The word acme is already here.\n")
        set_config(self.root, owner="acme", marketplace="acme-skills")
        err = self.refused(mention="already occurs")
        self.assertIn("owner", err)
        self.assertIn("README.md", err)

    def test_unconfigured_keys_are_left_alone_when_others_change(self):
        set_config(self.root, display_name="Acme Skills")
        self.assertEqual(run(self.root)[0], 0)
        self.assertIn("sample-org-skills", read(self.root, "manifest.json"))


class UnrecordedFiles(Case):
    """A file the state file does not list is never touched, so what it holds cannot block a value."""

    def test_a_value_that_occurs_only_in_an_unrecorded_file_is_accepted_and_that_file_is_left_alone(self):
        text = "acme-skills and acme/skills, Acme Skills of acme, see https://git.acme.dev/acme/skills\n"
        write(self.root, "unrelated.txt", text)
        write(self.root, "notes/platform.txt", "platform platform\n")
        before = snapshot(self.root)
        set_config(self.root, **ACME)
        code, _out, err = run(self.root)
        self.assertEqual(code, 0, err)
        after = snapshot(self.root)
        for rel in ("unrelated.txt", "notes/platform.txt"):
            self.assertEqual(after[rel], before[rel], rel + " must be byte-identical")
        self.assertIn("acme-skills", read(self.root, "manifest.json"))
        state = json.loads(read(self.root, configure.STATE))
        for key, info in state["keys"].items():
            self.assertNotIn("unrelated.txt", info["files"], key)

    def test_such_a_file_is_still_left_alone_by_a_second_config_and_check_passes(self):
        write(self.root, "unrelated.txt", "acme-skills here, and beta-tools too\n")
        set_config(self.root, **ACME)
        self.assertEqual(run(self.root)[0], 0)
        set_config(self.root, **OTHER)
        code, _out, err = run(self.root)
        self.assertEqual(code, 0, err)
        self.assertEqual(read(self.root, "unrelated.txt"), "acme-skills here, and beta-tools too\n")
        self.assertNotIn("acme-skills", read(self.root, "manifest.json"))
        self.assertEqual(run(self.root, "--check")[0], 0)

    def test_a_common_word_as_the_owner_is_accepted_when_it_only_occurs_in_unrecorded_files(self):
        write(self.root, ".gitignore", "platform\nplatform-specific\n")
        set_config(self.root, owner="platform")
        code, _out, err = run(self.root)
        self.assertEqual(code, 0, err)
        self.assertEqual(read(self.root, ".gitignore"), "platform\nplatform-specific\n")
        self.assertIn('"name": "platform"', read(self.root, "manifest.json"))


class Containment(Case):
    """A path in the state file is input, so it must stay inside the root."""

    def outside(self, content):
        """A sibling of the root that a traversal would reach; returns its path and the folder to clean."""
        path = os.path.join(os.path.dirname(self.root), "outside-" + os.path.basename(self.root) + ".txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        self.addCleanup(os.remove, path)
        return path

    def list_in_state(self, rel, key="marketplace"):
        state = json.loads(read(self.root, configure.STATE))
        state["keys"][key]["files"][rel] = 1
        write(self.root, configure.STATE, json.dumps(state, indent=2, sort_keys=True) + "\n")

    def test_a_dotdot_path_in_the_state_file_is_refused_and_the_sibling_is_untouched(self):
        sibling = self.outside("sample-org-skills lives outside\n")
        self.list_in_state("../" + os.path.basename(sibling))
        set_config(self.root, marketplace="acme-skills")
        self.refused(mention="outside")
        with open(sibling, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "sample-org-skills lives outside\n")

    def test_other_escaping_paths_are_refused(self):
        for rel in ("/etc/hostname", "docs/../../x.txt", "docs\\guide.md", "./docs/guide.md", "docs//guide.md", "", "a\0b"):
            with self.subTest(path=rel):
                self.list_in_state(rel)
                set_config(self.root, marketplace="acme-skills")
                self.refused(mention="refusing")
                self.assertEqual(run(self.root, "--check")[0], 1)
                state = json.loads(read(self.root, configure.STATE))
                del state["keys"]["marketplace"]["files"][rel]
                write(self.root, configure.STATE, json.dumps(state, indent=2, sort_keys=True) + "\n")

    def test_a_symlink_that_leaves_the_root_is_refused(self):
        sibling = self.outside("sample-org-skills lives outside\n")
        os.symlink(sibling, os.path.join(self.root, "link.txt"))
        self.list_in_state("link.txt")
        set_config(self.root, marketplace="acme-skills")
        self.refused(mention="outside")
        with open(sibling, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "sample-org-skills lives outside\n")

    def test_a_symlink_that_stays_inside_the_root_is_allowed(self):
        os.symlink(os.path.join(self.root, "docs", "guide.md"), os.path.join(self.root, "alias.md"))
        self.list_in_state("alias.md")
        set_config(self.root, marketplace="acme-skills")
        code, _out, err = run(self.root)
        self.assertEqual(code, 0, err)


class Check(Case):
    def test_a_fresh_tree_matches_its_config(self):
        self.assertEqual(run(self.root, "--check")[0], 0)

    def test_check_fails_while_the_config_has_not_been_applied(self):
        set_config(self.root, **ACME)
        before = snapshot(self.root)
        code, _out, err = run(self.root, "--check")
        self.assertEqual(code, 1)
        self.assertIn("run python3 tools/configure.py", err)
        self.assertEqual(snapshot(self.root), before, "--check writes nothing")

    def test_check_fails_when_a_default_placeholder_remains_after_a_real_value_was_set(self):
        set_config(self.root, **ACME)
        self.assertEqual(run(self.root)[0], 0)
        write(self.root, "added-later.md", "A new page that says sample-org-skills.\n")
        code, _out, err = run(self.root, "--check")
        self.assertEqual(code, 1)
        self.assertIn("added-later.md:1", err)
        self.assertIn("default placeholder", err)

    def test_check_fails_when_a_configured_value_was_edited_by_hand(self):
        set_config(self.root, **ACME)
        self.assertEqual(run(self.root)[0], 0)
        write(self.root, "docs/guide.md", "edited\n")
        code, _out, err = run(self.root, "--check")
        self.assertEqual(code, 1)
        self.assertIn("docs/guide.md", err)

    def test_check_fails_on_an_invalid_config(self):
        set_config(self.root, marketplace="Not Kebab")
        code, _out, err = run(self.root, "--check")
        self.assertEqual(code, 1)
        self.assertIn("kebab-case", err)

    def test_check_without_a_config_says_so(self):
        os.remove(os.path.join(self.root, configure.CONFIG))
        code, _out, err = run(self.root, "--check")
        self.assertEqual(code, 1)
        self.assertIn(configure.CONFIG, err)


if __name__ == "__main__":
    unittest.main()
