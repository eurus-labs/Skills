"""Shared interface and data types for eval host adapters under tools/eval_hosts/."""

from dataclasses import dataclass, field
import os

JUDGE_TIMEOUT = 180
RAW_CAP = 2000  # characters of a bad judge reply kept in the error


class SetupError(Exception):
    """A workspace could not be built: a setup problem, not a result."""


class Refused(Exception):
    """The invocation is refused before any host is started."""


@dataclass
class CheckOptions:
    """Invocation-level options checked by `Host.check(options)` before any run starts."""

    chosen: list
    repo: str
    plugin: str
    plugin_dir: str
    model: str | None = None
    effort: str | None = None
    no_sandbox: bool = False


@dataclass
class RunContext:
    """Everything a host adapter needs to prepare and run one case arm."""

    case: dict
    arm: str
    workspace: str
    plugin_copy: str | None
    out_dir: str
    base: str
    model: str | None
    effort: str | None
    timeout: int
    sandbox: bool
    temp_dir: str | None
    budget: object
    plugin: str
    skills: tuple[str, ...] = ()


@dataclass
class RunRecord:
    """The result of one agent run returned by `Host.run_agent(run)`."""

    host: str
    transcript: list[str]
    seconds: float
    costUsd: float | None
    toolCalls: list[dict]
    toolCallsVerified: bool
    skillCallsVerified: bool | None = None
    reply: str = ""
    replySource: str = ""
    stopped: str | None = None
    error: str | None = None
    fatal: bool = False
    isolation: str = "unverified"
    loaded: dict | None = None
    command: list[str] = field(default_factory=list)
    transcriptText: str = ""
    hostVersion: str | None = None
    usage: dict | None = None


class Host:
    """Interface that every eval host adapter implements.

    Adding a host means: one file in `tools/eval_hosts/` subclassing `Host`, one entry in `HOSTS`
    in `tools/eval_hosts/__init__.py`, one canned transcript and one test class.
    """

    id: str = ""
    label: str = ""
    short: str = ""
    exe: str = ""
    reports_cost: bool = False
    tool_events_verified: bool = False
    skill_events_verified: bool = False
    can_judge: bool = False
    install_actions: bool = False
    efforts: tuple[str, ...] = ()
    cost_note: str | None = None
    default_judge_model: str | None = None
    sandbox_read_supported: bool = False
    version_key: str | None = None
    missing_judge_message: str = ""
    ignored_workspace_paths: tuple[str, ...] = ()

    def env(self, temp: str) -> dict[str, str]:
        """Environment of an agent process, pointing its temp directory at `temp`."""
        return dict(os.environ, TMPDIR=temp, TMP=temp, TEMP=temp)

    def check(self, options: CheckOptions) -> None:
        """Refuse the invocation before any call (bad flag, missing executable, preflight failure, etc.)."""
        if options.effort and options.effort not in self.efforts:
            if not self.efforts:
                raise Refused("--reasoning-effort is not supported by %s" % self.label)
            raise Refused("--reasoning-effort for %s must be one of: %s" % (self.label, ", ".join(self.efforts)))

    def sandbox_problem(self) -> str | None:
        """Why this host's OS sandbox cannot start here, or None."""
        return None

    def prepare(self, run: RunContext) -> None:
        """Per-workspace setup before the pre-run snapshot is taken (for example host settings files)."""

    def run_agent(self, run: RunContext) -> RunRecord:
        """Run one arm of one case and return a `RunRecord`."""
        raise NotImplementedError

    def judge(self, prompt: str, schema: str, model: str | None, budget, timeout: int = JUDGE_TIMEOUT):
        """Run one LLM judge prompt with `schema` and return `(verdict or None, error or None, raw)`."""
        raise Refused("%s cannot run as the LLM judge" % self.label)
