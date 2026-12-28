"""The navigator's one source of time (RFC-0062): runfile's, under the name every module here imports. None imports the standard `time`."""

from runfile.clock import current, stepped, thread, time, use, wait

__all__ = ["current", "stepped", "thread", "time", "use", "wait"]
