"""Executable feature-area verification probes for this repository.

What this runs: repository validation tools, feature-scoped unit tests, a temporary read-only static HTTP server
on 127.0.0.1:0 for built site files, the read-only Skill Manager probe (token kept in memory only), and the
internal-export dry run in a temporary directory under the system temp directory (outside the repository, as
`tools/export_internal.py` requires, removed before returning). Never calls Skill Manager POST endpoints, never runs
paid evals, and reaches no external network.

What this writes: captures and temporary build directories inside `.verify/<run-id>/`, plus the temporary out-of-repo
directory cleaned up by `probe_internal_export`.
Standard library only.
"""

from functools import partial
import http.server
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.request


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def _run_cmd(cli, root, run_path, label, argv):
    shown = " ".join(argv)
    meta = cli.save_capture(
        root,
        run_path,
        label,
        shown,
        lambda: cli.run_command(argv, root, run_path),
        [],
    )
    return meta


def _run_steps(cli, root, run_path, area, steps):
    """Run a list of (suffix, argv) steps and return (status, detail)."""
    failed = []
    passed = 0
    for suffix, argv in steps:
        label = "probe-%s-%s" % (area, suffix)
        meta = _run_cmd(cli, root, run_path, label, argv)
        if meta["exit"] == 0:
            passed += 1
        else:
            failed.append("%s (exit %d)" % (suffix, meta["exit"]))
    if failed:
        return "failed", "; ".join(failed)
    return "passed", "%d step(s) passed" % passed


def probe_marketplace_structure(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "marketplace-structure",
        [("validate", [sys.executable, "tools/validate.py"])],
    )


def probe_shared_materialization(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "shared-materialization",
        [("materialize", [sys.executable, "tools/materialize.py", "--check"])],
    )


def probe_catalog_and_site(cli, root, run_path):
    fresh = _run_cmd(
        cli, root, run_path, "probe-catalog-and-site-catalog",
        [sys.executable, "tools/build_catalog.py", "--check"],
    )
    if fresh["exit"] != 0:
        return "failed", "catalog.json is out of date (exit %d)" % fresh["exit"]

    site_dir = os.path.join(run_path, "probe-site")
    if os.path.exists(site_dir):
        shutil.rmtree(site_dir)
    built = _run_cmd(
        cli, root, run_path, "probe-catalog-and-site-build",
        [sys.executable, "tools/build_site.py", "--out", site_dir],
    )
    if built["exit"] != 0:
        return "failed", "build_site.py failed (exit %d)" % built["exit"]

    handler = partial(_QuietHandler, directory=site_dir)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    http_ok = False
    http_detail = ""
    try:
        base = "http://127.0.0.1:%d" % port
        with urllib.request.urlopen(base + "/index.html", timeout=10) as resp:
            index_status = resp.status
            index_body = resp.read()
        with urllib.request.urlopen(base + "/catalog.json", timeout=10) as resp:
            cat_status = resp.status
            served_cat = resp.read()
        with open(os.path.join(root, "catalog.json"), "rb") as fh:
            root_cat = fh.read()
        if index_status != 200 or b"<html" not in index_body.lower():
            http_detail = "GET /index.html unexpected response (%d)" % index_status
        elif cat_status != 200 or served_cat != root_cat:
            http_detail = "GET /catalog.json mismatch (status %d)" % cat_status
        else:
            http_ok = True
            http_detail = "HTTP 200 on /index.html and /catalog.json"
    except (OSError, urllib.error.URLError) as exc:
        http_detail = "HTTP check failed: %s" % exc
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)

    def _save_http():
        code = 0 if http_ok else 1
        return code, (http_detail + "\n").encode("utf-8"), b""

    cli.save_capture(
        root,
        run_path,
        "probe-catalog-and-site-http",
        "http://127.0.0.1:<port>/index.html,/catalog.json",
        _save_http,
        [],
    )
    if not http_ok:
        return "failed", http_detail

    if not shutil.which("node"):
        return "not run", "missing node for site/test/ (%s)" % http_detail
    node_meta = _run_cmd(
        cli, root, run_path, "probe-catalog-and-site-node",
        ["node", "--test", "site/test/"],
    )
    if node_meta["exit"] != 0:
        return "failed", "node --test site/test/ failed (exit %d)" % node_meta["exit"]
    return "passed", "catalog fresh, site built & served (200), node site/test passed"


def probe_evals(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "evals",
        [
            ("eval-defs", [sys.executable, "tools/check_eval_definitions.py"]),
            ("archive-check", [sys.executable, "tools/archive_eval_results.py", "--check"]),
        ],
    )


def probe_skill_manager(cli, root, run_path):
    try:
        results, summary = cli.probe_manager(root, run_path)
    except cli.Fail as exc:
        return "failed", str(exc)
    return "passed", summary


def probe_internal_export(cli, root, run_path):
    if not os.path.isfile(os.path.join(root, "tools", "export_internal.py")):
        if os.path.isfile(os.path.join(root, "internal.config.json")):
            return _run_steps(
                cli, root, run_path, "internal-export",
                [("configure-check", [sys.executable, "tools/configure.py", "--check"])],
            )
        return "not applicable", "tools/export_internal.py is absent"
    tmp_dir = tempfile.mkdtemp(prefix="verify-internal-export-")
    try:
        out_dir = os.path.join(tmp_dir, "export")
        return _run_steps(
            cli, root, run_path, "internal-export",
            [("export", [sys.executable, "tools/export_internal.py", "--out", out_dir, "--no-tests"])],
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def probe_ci_and_rules(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "ci-and-rules",
        [("instructions", [sys.executable, "tests/test_instructions.py"])],
    )


def probe_verification_harness(cli, root, run_path):
    manifest = cli.load_manifest(cli.HARNESS_DIR)
    rows = manifest["checks"]
    workflows = []
    wf_dir = os.path.join(root, ".github", "workflows")
    if os.path.isdir(wf_dir):
        for name in sorted(os.listdir(wf_dir)):
            if name.endswith((".yml", ".yaml")):
                with open(os.path.join(wf_dir, name), encoding="utf-8") as fh:
                    workflows.append(fh.read())
    drift = cli.mirror_problems(rows, workflows, root) if workflows else []
    with_states, state_problems = cli.states_report()
    problems = list(drift) + list(state_problems)

    def _save_mirror():
        report = {
            "drift": drift,
            "states": with_states,
            "state_problems": state_problems,
        }
        return (1 if problems else 0), (json.dumps(report, indent=2) + "\n").encode("utf-8"), b""

    cli.save_capture(
        root,
        run_path,
        "probe-verification-harness-mirror",
        "mirror_problems + states_report",
        _save_mirror,
        [],
    )
    if problems:
        return "failed", "; ".join(problems[:3])
    return _run_steps(
        cli, root, run_path, "verification-harness",
        [("handoff-spec", [sys.executable, "tests/test_handoff_spec.py"])],
    )


def probe_plugin_development(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-development",
        [("port-scan", [sys.executable, "tests/test_port_scan.py"])],
    )


def probe_plugin_docs(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-docs",
        [
            ("product-scope", [sys.executable, "tests/test_product_scope.py"]),
            ("pipeline", [sys.executable, "tests/test_pipeline.py"]),
        ],
    )


def probe_plugin_living_process(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-living-process",
        [("living-process", [sys.executable, "-B", "tests/test_living_process.py"])],
    )


def probe_plugin_planning(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-planning",
        [("requirements-script", [sys.executable, "tests/test_requirements_script.py"])],
    )


def probe_plugin_presentation(cli, root, run_path):
    missing = [pkg for pkg in ("pptx", "PIL", "defusedxml") if importlib.util.find_spec(pkg) is None]
    if missing:
        return "not run", "missing optional Python package(s): %s" % ", ".join(missing)
    return _run_steps(
        cli, root, run_path, "plugin-presentation",
        [
            ("workflow-slides", [sys.executable, "tests/test_workflow_slides.py"]),
            ("presentation-prep", [sys.executable, "tests/test_presentation_prep.py"]),
        ],
    )


def probe_plugin_reasoning(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-reasoning",
        [("handoff-spec", [sys.executable, "tests/test_handoff_spec.py"])],
    )


def probe_plugin_review(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-review",
        [("detect-stack", [sys.executable, "shared/scripts/detect_stack.py", "fixtures/04-security"])],
    )


def probe_plugin_skill_authoring(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-skill-authoring",
        [("eval-defs", [sys.executable, "tools/check_eval_definitions.py"])],
    )


def probe_plugin_testing(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-testing",
        [
            ("check-env", [sys.executable, "tests/test_check_env.py"]),
            ("detect-stack", [sys.executable, "shared/scripts/detect_stack.py", "fixtures/02-wrong-test"]),
        ],
    )


def probe_plugin_verification(cli, root, run_path):
    return _run_steps(
        cli, root, run_path, "plugin-verification",
        [("contract", [sys.executable, "tests/test_verification_contract.py"])],
    )


PROBES = {
    "marketplace-structure": probe_marketplace_structure,
    "shared-materialization": probe_shared_materialization,
    "catalog-and-site": probe_catalog_and_site,
    "evals": probe_evals,
    "skill-manager": probe_skill_manager,
    "internal-export": probe_internal_export,
    "ci-and-rules": probe_ci_and_rules,
    "verification-harness": probe_verification_harness,
    "plugin-development": probe_plugin_development,
    "plugin-docs": probe_plugin_docs,
    "plugin-living-process": probe_plugin_living_process,
    "plugin-planning": probe_plugin_planning,
    "plugin-presentation": probe_plugin_presentation,
    "plugin-reasoning": probe_plugin_reasoning,
    "plugin-review": probe_plugin_review,
    "plugin-skill-authoring": probe_plugin_skill_authoring,
    "plugin-testing": probe_plugin_testing,
    "plugin-verification": probe_plugin_verification,
}


def run_area(area_name, cli, root, run_path):
    """Run the probe registered for `area_name` and return (result, detail)."""
    probe = PROBES.get(area_name)
    if probe is None:
        return "not run", "no probe registered for area %r" % area_name
    return probe(cli, root, run_path)
