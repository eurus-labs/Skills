#!/usr/bin/env python3
"""Run the test classes of the named test files at the same time, each in its own process.

    python3 tools/run_test_classes.py <test file>...

A check may take 120 seconds, which the Clerk's tests run one after another do not fit. Exits 0 only when every class
passed and every named file ran at least one test (a skipped test did not run). Exits 1 when a test fails or a file
does not exist, cannot be imported or ran no test, and names what failed with the end of its output; 2 without a
file. A class without a test is left out. The tests of a file are those `python3 -m unittest` loads from it, `runTest` and
`load_tests` included; a file whose `load_tests` returns a suite that runs in its own way is refused. A test that
fails only through state that classes share is not found: each class has a process of its own. A traceback comes after
the output, so that nothing a test prints, however late, hides it. Standard library only; writes only to a temporary folder of its own.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import traceback
import unittest
from concurrent.futures import ThreadPoolExecutor

TAIL = 2000  # characters of a failed process's output that are shown


def load(path):
    """The test file as a module, imported as `python3 <file>` and `-m unittest` would find its neighbors."""
    sys.path[0:1] = [os.path.dirname(path), os.getcwd()]
    name = os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class Result(unittest.TextTestResult):
    """Counts the tests that really ran: not skipped, and not left with nothing but skipped subtests. A class or a
    module that is skipped as a whole starts no test."""

    ran = 0

    def startTest(self, test):
        self.skips = [False, False]  # the test itself, a subtest
        self.subtest_ran = False
        super().startTest(test)

    def addSkip(self, test, reason):
        if hasattr(self, "skips"):  # not set when a module or a class is skipped before any test
            self.skips[hasattr(test, "test_case")] = True
        super().addSkip(test, reason)

    def addSubTest(self, test, subtest, err):
        self.subtest_ran = True
        super().addSubTest(test, subtest, err)

    def stopTest(self, test):
        itself, subtest = self.skips
        self.ran += not itself and (self.subtest_ran or not subtest)
        super().stopTest(test)


def classes(suite, own):
    """{class name: its tests} of a loaded suite, in the order they were loaded; a class of the module `own` is named
    without it."""
    kind = type(suite)
    if kind.run is not unittest.TestSuite.run or kind.__call__ is not unittest.TestSuite.__call__:
        raise ValueError("load_tests returns a suite that runs in its own way (%s): its classes cannot run apart"
                         % kind.__qualname__)
    found = {}
    for test in suite:
        more = classes(test, own) if isinstance(test, unittest.TestSuite) else \
            {type(test).__qualname__ if type(test).__module__ == own
             else "%s.%s" % (type(test).__module__, type(test).__qualname__): [test]}
        for key, tests in more.items():
            found.setdefault(key, []).extend(tests)
    return found


def child(report, path, name=None):
    """In a process of its own: list the classes of `path` that have a test, or run the class `name`. Writes the
    answer and the tracebacks to `report`: in the output, a buffered or late print could follow them."""
    answer, why = None, []
    try:
        module = load(path)
        found = classes(unittest.defaultTestLoader.loadTestsFromModule(module), module.__name__)
        if name is None:
            answer = [(key, len(tests)) for key, tests in found.items()]
        else:
            suite = unittest.TestSuite(found.get(name, ()))
            size = suite.countTestCases()
            result = unittest.TextTestRunner(resultclass=Result).run(suite)
            why = ["%s\n%s" % (test, text[-TAIL:]) for test, text in result.errors + result.failures]
            why += ["%s\nunexpected success" % test for test in result.unexpectedSuccesses]
            if result.wasSuccessful():
                answer = [size, result.ran]
    except BaseException:  # an import that ends the process is a failure too
        why = [traceback.format_exc()[-TAIL:]]
    with open(report, "w", encoding="utf-8") as fh:
        json.dump([answer, why], fh)
    return 1 if answer is None else 0


def start(folder, number, path, name=None):
    """(what the child reported, or None when it failed; the end of its output, then its tracebacks)"""
    report = os.path.join(folder, "%d.json" % number)
    argv = [sys.executable, "-B", os.path.abspath(__file__), "--child", report, path] + ([name] if name else [])
    proc = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    answer, why = None, []
    # A test that ends the process leaves no report: that is a failure too, even with exit 0.
    if os.path.isfile(report):
        with open(report, encoding="utf-8") as fh:
            answer, why = json.load(fh)
    if proc.returncode != 0:
        answer = None
    return answer, "\n".join([proc.stdout.decode("utf-8", "replace")[-TAIL:]] + why)


def main(argv):
    if argv[:1] == ["--child"]:
        return child(*argv[1:])
    if not argv:
        print("usage: run_test_classes.py <test file>...", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(errors="replace")
    failed, ran, broken = [], dict.fromkeys(argv, 0), set()
    with tempfile.TemporaryDirectory(prefix="test-classes-") as folder, \
            ThreadPoolExecutor(max(4, (os.cpu_count() or 1) * 3 // 2)) as pool:
        listed = {}
        for number, path in enumerate(ran):
            if os.path.isfile(path):
                listed[path] = pool.submit(start, folder, number, os.path.abspath(path))
            else:
                failed.append((path, "does not exist"))
                broken.add(path)
        jobs, sizes = [], {}
        for path, job in listed.items():
            names, output = job.result()
            if names is None:
                failed.append((path, "cannot be imported\n" + output))
                broken.add(path)
            for name, size in names or []:
                jobs.append((path, name))
                sizes[path, name] = size
        jobs.sort(key=lambda job: -sizes[job])  # the classes with most tests start first, so none is left for last
        runs = [pool.submit(start, folder, len(ran) + number, os.path.abspath(path), name)
                for number, (path, name) in enumerate(jobs)]
        for (path, name), job in zip(jobs, runs):
            answer, output = job.result()
            if answer is None:
                failed.append(("%s::%s" % (path, name), "failed\n" + output))
                broken.add(path)
            elif answer[0] != sizes[path, name]:
                failed.append(("%s::%s" % (path, name), "loaded %d tests, then %d: load_tests gives other tests each "
                                                        "time" % (sizes[path, name], answer[0])))
                broken.add(path)
            else:
                ran[path] += answer[1]
    # A file that is already named is not named again for having no test.
    failed += [(path, "ran no test") for path, count in ran.items() if not count and path not in broken]
    for what, why in failed:
        print("FAILED %s: %s" % (what, why.rstrip()))
    print("%d classes, %d tests ran in the classes that passed; failed: %s"
          % (len(jobs), sum(ran.values()), ", ".join(what for what, _ in failed) or "nothing"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
