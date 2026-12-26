"""A training job's states (RFC-0057 section 4, RFC-0031 section 6.1 plus `interrupted` and `expired`). A timed run ends `stopped_with_checkpoint`: that is not a failure."""

REQUESTED, WINDOW_GIVEN, UP, RUNNING = "requested", "window_given", "up", "running"
DONE, STOPPED_WITH_CHECKPOINT, INTERRUPTED, FAILED, CANCELLED, EXPIRED = "done", "stopped_with_checkpoint", "interrupted", "failed", "cancelled", "expired"

LIVE = (REQUESTED, WINDOW_GIVEN, UP, RUNNING)
TERMINAL = (DONE, STOPPED_WITH_CHECKPOINT, INTERRUPTED, FAILED, CANCELLED, EXPIRED)
STATES = LIVE + TERMINAL
# the states a result can carry: it brought files, so it ran (`cancelled` and `expired` ended before `running`'s first save; nothing was fetched)
RESULT_STATES = (DONE, STOPPED_WITH_CHECKPOINT, INTERRUPTED, FAILED)


def is_terminal(state: str) -> bool:
    return state in TERMINAL
