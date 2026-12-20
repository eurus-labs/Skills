"""Host-neutral child-process helpers shared by every eval host adapter."""

import os
import signal
import subprocess
import threading
import time

IS_WINDOWS = os.name == "nt"
POLL = 0.25            # seconds between looks at the stop file while a child runs
STOP = {"file": None}  # the --stop-file path; its existence asks the runner to stop and save a partial result


def kill_tree(proc, is_windows=None):
    """Stop a process and what it started. On Windows that is `taskkill /T /F`, which also ends the host
    child; `proc.kill()` alone would leave it running and billing."""
    if IS_WINDOWS if is_windows is None else is_windows:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            proc.kill()
        except OSError:
            pass
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def stop_requested():
    """True once the file named by --stop-file exists: the Skill Manager's Stop, which a Windows terminate() could not
    deliver as a signal."""
    return bool(STOP["file"]) and os.path.exists(STOP["file"])


def wait_polled(proc, timeout):
    """Wait for `proc`: its exit code, "timeout" (killed) or "stop" (killed, a stop was requested)."""
    deadline = time.time() + timeout
    while True:
        try:
            return proc.wait(timeout=POLL)
        except subprocess.TimeoutExpired:
            pass
        if stop_requested():
            kill_tree(proc)
            proc.wait()
            return "stop"
        if time.time() >= deadline:
            kill_tree(proc)
            proc.wait()
            return "timeout"


def run_captured(command, cwd, timeout, input_text=None):
    """(exit code, stdout, stderr, "timeout" or None) of a short command. When `input_text` is None, stdin is
    closed (`subprocess.DEVNULL`); otherwise `input_text` is fed on stdin. A stop request kills it and raises
    KeyboardInterrupt."""
    stdin = subprocess.DEVNULL if input_text is None else subprocess.PIPE
    proc = subprocess.Popen(command, cwd=cwd, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", start_new_session=not IS_WINDOWS)
    deadline, data = time.time() + timeout, input_text
    try:
        while True:
            try:
                out, err = proc.communicate(input=data, timeout=POLL)
                return proc.returncode, out, err, None
            except subprocess.TimeoutExpired:
                data = None  # the input is sent once; later calls only wait
            if stop_requested():
                kill_tree(proc)
                proc.communicate()
                raise KeyboardInterrupt
            if time.time() >= deadline:
                kill_tree(proc)
                out, err = proc.communicate()
                return None, out, err, "timeout"
    except BaseException:
        if proc.poll() is None:
            kill_tree(proc)
            proc.communicate()
        raise


def run_streaming(command, cwd, timeout, log_path, err_path, on_line, env=None):
    """Run `command`, saving its stdout to `log_path` and handing each line to `on_line`, which returns True to stop.

    `env` is the child's environment (None keeps this process's).

    Returns {"code", "timed_out", "stopped", "seconds", "stderr", "start_error"}. A process past `timeout` seconds
    is killed; a stop requested by `on_line` kills it too, and neither is a crash."""
    started = time.time()
    out = {"code": None, "timed_out": False, "stopped": False, "seconds": 0.0, "stderr": "", "start_error": None,
           "interrupted": False}
    try:
        with open(err_path, "w", encoding="utf-8") as err:
            proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
                                    env=env, text=True, encoding="utf-8", errors="replace",
                                    start_new_session=not IS_WINDOWS)
    except OSError as exc:
        out["start_error"] = "could not start %s: %s" % (os.path.basename(command[0]), exc)
        return out

    def expire():
        out["timed_out"] = True
        kill_tree(proc)

    timer = threading.Timer(timeout, expire)
    timer.daemon = True
    timer.start()
    finished = threading.Event()

    def watch():
        while not finished.wait(POLL):
            if stop_requested():
                out["interrupted"] = True
                kill_tree(proc)
                return

    threading.Thread(target=watch, daemon=True).start()
    try:
        with open(log_path, "w", encoding="utf-8", newline="\n") as log:
            for line in proc.stdout:
                log.write(line)
                if on_line(line):
                    out["stopped"] = True
                    kill_tree(proc)
                    break
        out["code"] = proc.wait()
    except BaseException:
        kill_tree(proc)
        proc.wait()
        raise
    finally:
        finished.set()
        timer.cancel()
        proc.stdout.close()
    if out["interrupted"]:
        raise KeyboardInterrupt
    out["seconds"] = round(time.time() - started, 1)
    try:
        with open(err_path, encoding="utf-8", errors="replace") as fh:
            out["stderr"] = fh.read()
    except OSError:
        pass
    if not out["stderr"].strip():
        try:
            os.remove(err_path)
        except OSError:
            pass
    return out


def tail(text, lines=6):
    kept = [ln.rstrip()[:220] for ln in text.splitlines() if ln.strip()]
    return " | ".join(kept[-lines:])
