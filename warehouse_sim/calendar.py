"""Staffing and maintenance expressed on an integer-second scenario clock."""

from .validation import array, choice, integer, record, require

FOREVER = 10**15


def windows(raw, name="windows"):
    if raw is None:
        return [(0, FOREVER)]
    result = []
    for entry in array(raw, name):
        require(isinstance(entry, list) and len(entry) == 2, f"{name} needs [open, close] pairs")
        start, end = (integer(n, name, 0, FOREVER) for n in entry)
        require(
            start < end and (not result or result[-1][1] <= start),
            f"{name} must be ordered, positive and nonoverlapping",
        )
        if result and result[-1][1] == start:
            result[-1] = (result[-1][0], end)
        else:
            result.append((start, end))
    return result


def center_calendar(center):
    """Subtract classified interruptions once from otherwise available windows."""
    schedule = windows(center.get("windows"))
    last = 0
    closed = []
    for event in array(center.get("interruptions", []), "center.interruptions"):
        record(event, "interruption", ("kind", "start_s", "end_s"))
        kind = choice(event.get("kind"), ("blocked", "failed", "maintenance"), "interruption.kind")
        start = integer(event.get("start_s"), "interruption.start_s", last, FOREVER)
        end = integer(event.get("end_s"), "interruption.end_s", start + 1, FOREVER)
        last = end
        remain = []
        for a, b in schedule:
            if b <= start or a >= end:
                remain.append((a, b))
            else:
                closed.append((max(a, start), min(b, end), kind))
                if a < start:
                    remain.append((a, start))
                if end < b:
                    remain.append((end, b))
        schedule = remain
    return schedule, closed


def staffed(schedule, after):
    return next((max(after, a) for a, b in schedule if b > after), None)


def overlap(schedule, start, end):
    if end <= start:
        return 0
    return sum(max(0, min(b, end) - max(a, start)) for a, b in schedule)


def work(schedule, at, duration, *, continuous=False):
    """Return actual staffed spans, or None if the remaining horizon cannot fit."""
    if not duration:
        return []
    spans = []
    for a, b in schedule:
        begin = max(a, at)
        if b <= begin or (continuous and b - begin < duration):
            continue
        length = min(b - begin, duration)
        spans.append((begin, begin + length))
        duration -= length
        if not duration:
            return spans
    return None
