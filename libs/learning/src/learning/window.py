"""The window (RFC-0057 section 3, FR1.4): a job fits an entry only if its start is outside every `keep_clear` span and

    start + smoke + max_runtime + setup_min + teardown_min <= the entry's ends_before (of the start's own UTC day) and the job's own requirements.ends_before.

The smoke is counted only when the job has the smoke gate. The numbers (a machine's hours, its set-up and tear-down minutes) are entry data, never code. A span is
`HH:MM-HH:MM` UTC and may cross midnight; its end is outside it. An entry's `ends_before` is a time of day on the day the job starts, so a run that would cross
midnight into it is refused. A start with no timezone is refused. Standard library only."""

from datetime import datetime, timedelta, timezone

from .job import Job, duration_s, parse_time


def _minute(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:])


def _in_span(minute: int, span: str) -> bool:
    a, b = _minute(span[:5]), _minute(span[6:])
    return a <= minute < b if a < b else minute >= a or minute < b


def window_ok(job: Job, entry, start: datetime) -> tuple:
    """(True, "") when the job fits, else (False, why)."""
    if start.tzinfo is None or start.utcoffset() is None:
        return False, "the start has no timezone: give it in UTC"
    start = start.astimezone(timezone.utc)
    minute = start.hour * 60 + start.minute
    for span in entry.keep_clear:
        if _in_span(minute, span):
            return False, f"{start:%H:%M}Z is inside {entry.name}'s keep_clear span {span}"
    smoke = duration_s(job.smoke_runtime) if "smoke" in job.gates else 0
    total = timedelta(seconds=smoke + duration_s(job.max_runtime) + (entry.setup_min + entry.teardown_min) * 60)
    end = start + total
    if entry.ends_before:
        deadline = start.replace(hour=int(entry.ends_before[:2]), minute=int(entry.ends_before[3:]), second=0, microsecond=0)
        if end > deadline:
            return False, f"the job ends {end:%Y-%m-%d %H:%M}Z (smoke, run, setup and teardown counted), after {entry.name}'s ends_before {entry.ends_before}Z of that day"
    if "ends_before" in job.requirements:
        deadline = parse_time(job.requirements["ends_before"])
        if end > deadline:
            return False, f"the job ends {end:%Y-%m-%d %H:%M}Z, after the job's own ends_before {job.requirements['ends_before']}"
    return True, ""
