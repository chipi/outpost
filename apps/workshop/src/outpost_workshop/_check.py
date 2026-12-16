"""The small checks both schemas share: a date, a string, a list; each raises ValueError naming the path."""
import datetime
import re

DATE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


def obj(raw, where: str, required=(), optional=()) -> None:
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be an object")
    for k in required:
        if k not in raw:
            raise ValueError(f"{where}: {k} is required")
    extra = set(raw) - set(required) - set(optional)
    if extra:
        raise ValueError(f"{where}: unknown fields {sorted(extra)} (the fields are {sorted((*required, *optional))})")


def text(v, where: str) -> None:
    if not (isinstance(v, str) and v.strip()):
        raise ValueError(f"{where} must be a non-empty string, not {v!r}")


def integer(v, where: str, minimum: int = 0) -> None:
    if not (isinstance(v, int) and not isinstance(v, bool) and v >= minimum):
        raise ValueError(f"{where} must be an integer of at least {minimum}, not {v!r}")


def flag(v, where: str) -> None:
    if not isinstance(v, bool):
        raise ValueError(f"{where} must be true or false, not {v!r}")


def array(v, where: str) -> None:
    if not isinstance(v, list):
        raise ValueError(f"{where} must be a list")


def date(v, where: str, nullable: bool = False) -> None:
    """ISO 8601, YYYY-MM-DD or YYYY-MM; a bare year is refused; null only where the date may be unknown."""
    if v is None and nullable:
        return
    if not (isinstance(v, str) and DATE.match(v)):
        raise ValueError(f"{where} must be a date, YYYY-MM-DD or YYYY-MM (a bare year is refused){', or null' if nullable else ''}, not {v!r}")
    try:
        datetime.date.fromisoformat(v if len(v) == 10 else v + "-01")
    except ValueError:
        raise ValueError(f"{where}: {v!r} is not a real date") from None
