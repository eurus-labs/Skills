"""Eval host adapters: one module per host, one registry for the runner, the board and the Skill Manager."""

from .agy import AgyHost
from .base import CheckOptions, Host, JUDGE_TIMEOUT, RAW_CAP, Refused, RunContext, RunRecord, SetupError
from .claude import ClaudeHost
from .copilot import CopilotHost

# The only host list in the repository: order is kept for the eval board, the Skill Manager and catalog.json.
HOSTS = {
    "copilot": CopilotHost(),
    "claude": ClaudeHost(),
    "agy": AgyHost(),
}

DEFAULT_JUDGE_HOST = "claude"
DEFAULT_UNVERIFIED_SHORT = HOSTS["copilot"].short


def get(host_id):
    """Return the Host adapter for `host_id`, or raise KeyError when unknown."""
    if host_id not in HOSTS:
        raise KeyError("unknown eval host: %r" % (host_id,))
    return HOSTS[host_id]
