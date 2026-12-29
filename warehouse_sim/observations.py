"""Convert disjoint reported work intervals into paired trial blocks without modeling."""

from collections import Counter, defaultdict
from .validation import choice, label, require

EVENT_HEADER = "block,method,sequence,workload,job,trip,resource,task,start_s,end_s,value,urgent"
WORK = (
    "travel",
    "pick",
    "place",
    "wait",
    "sort",
    "check",
    "failed_check",
    "correct",
    "deliver",
    "replenish",
    "other",
)
MACHINE = ("starved", "unavailable", "processing")
JOB = (
    "release",
    "pick",
    "place",
    "failed_check",
    "correct",
    "check",
    "deliver",
    "starved",
    "processing",
)


def _number(raw, line):
    require(raw.isascii() and raw.isdigit() and len(raw) <= 12, f"Line {line} requires whole units")
    return int(raw)


def _read(row, line):
    require(None not in row and None not in row.values(), f"Line {line} has the wrong width")
    task = choice(row["task"], ("release", *WORK, *MACHINE), f"Line {line} task")
    for k in ["block", "method", "workload", "resource", "trip"]:
        label(row[k], k)
    if task in JOB or row["job"]:
        label(row["job"], f"Line {line} job")
    choice(row["method"], ("current", "candidate"), "method")
    choice(row["sequence"], ("1", "2"), "sequence")
    for k in ("start_s", "end_s"):
        row[k] = _number(row[k], line)
    require(row["start_s"] <= row["end_s"], f"Time runs backwards on line {line}")
    if task == "release":
        require(row["start_s"] == row["end_s"], "Release is an instant")
        choice(row["urgent"], ("0", "1"), "urgent")
    else:
        require(not row["urgent"], "Only release records specify urgency")
    if task in ("release", "travel"):
        row["value"] = _number(row["value"], line)
    else:
        require(not row["value"], "Only release and travel need a value")
    return row


def _nonoverlap(events, resource):
    end = 0
    for row in sorted(events, key=lambda r: (r["start_s"], r["end_s"])):
        require(row["start_s"] >= end, f"Overlapping work for {resource}")
        end = row["end_s"]


def _job(name, log, ready):
    def unique(task):
        matches = [r for r in log if r["task"] == task]
        require(len(matches) == 1, f"{name} needs one {task} record")
        return matches[0]

    released = unique("release")
    checked = unique("check")
    delivered = unique("deliver")
    require(all(r["trip"] == released["trip"] for r in log), f"Mixed trips for {name}")
    require(
        all(r["start_s"] >= released["start_s"] for r in log if r["task"] in WORK),
        f"Work before release for {name}",
    )
    require(any(r["task"] == "pick" for r in log), f"No pick for {name}")
    attempts = sorted(
        [r for r in log if r["task"] in ("failed_check", "correct", "check")],
        key=lambda r: (r["start_s"], r["end_s"]),
    )
    last = ready
    failed = False
    for r in attempts:
        require(r["start_s"] >= last, f"Check before picking, sort or repair for {name}")
        require(
            (r["task"] == "correct") == failed, f"Unresolved or unexpected correction for {name}"
        )
        if r["task"] == "check":
            require(r is attempts[-1], f"Work after final check for {name}")
        failed = r["task"] == "failed_check"
        last = r["end_s"]
    require(
        not failed and checked["end_s"] <= delivered["start_s"],
        f"Delivery before final verification for {name}",
    )
    for event in log:
        if event["task"] == "starved":
            require(
                event["start_s"] >= released["start_s"],
                f"Starvation before release for {name}",
            )
            require(event["end_s"] <= delivered["end_s"], f"Starvation after handoff for {name}")
        if event["task"] == "processing":
            require(event["start_s"] >= delivered["end_s"], f"Early machine start for {name}")
    return released, checked["end_s"], delivered["end_s"]


def _summarize(group):
    resources = defaultdict(list)
    by_job = defaultdict(list)
    by_task = Counter()
    people = Counter()
    ready = Counter()
    counts = Counter()
    for row in group:
        task = row["task"]
        resource = row["resource"]
        duration = row["end_s"] - row["start_s"]
        if task != "release":
            resources[resource].append(row)
        if task in WORK:
            people[resource] += duration
        if row["job"]:
            by_job[row["job"]].append(row)
        by_task[task] += duration
        counts[task] += 1
        if task in ("travel", "pick", "place", "sort"):
            t = row["trip"]
            ready[t] = max(ready[t], row["end_s"])
    for resource, intervals in resources.items():
        _nonoverlap(intervals, resource)
        require(
            len({r["task"] in WORK for r in intervals}) == 1,
            "Use different aliases for people and machines",
        )
    require(by_job, "Missing reported jobs")
    releases = {}
    checks = []
    delivered = []
    late = urgent = 0
    for name, log in by_job.items():
        start, check, end = _job(name, log, ready[log[0]["trip"]])
        releases[name] = start["start_s"], start["value"], start["urgent"]
        checks.append(check)
        delivered.append(end)
        if end > start["value"]:
            late += 1
            urgent += int(start["urgent"])
    require(
        min(r[0] for r in releases.values()) == 0, "Start the reported clock at the first release"
    )
    require(
        all(r["end_s"] <= max(delivered) for r in group if r["task"] in WORK),
        "Worker log extends beyond the last reported handoff",
    )
    require(
        {r["trip"] for r in group if r["task"] in WORK}
        <= {r["trip"] for r in group if r["task"] == "release"},
        "Unknown trip in worker log",
    )
    header = {k: group[0][k] for k in ("block", "method", "workload", "sequence")}
    pick = sum(by_task[k] for k in ("travel", "pick", "place", "wait"))
    sort = by_task["sort"]
    metrics = dict(
        **header,
        kits=len(releases),
        first_checked_s=min(checks),
        last_checked_s=max(checks),
        elapsed_s=max(delivered),
        pick_labor_s=pick,
        sort_labor_s=sort,
        other_labor_s=sum(people.values()) - pick - sort,
        walk_m=sum(r["value"] for r in group if r["task"] == "travel"),
        late=late,
        urgent_late=urgent,
        starvation_s=by_task["starved"],
        mispicks=counts["failed_check"],
        corrections=counts["correct"],
    )
    detail = dict(
        **header,
        people=dict(people),
        seconds_by_task=dict(by_task),
        first_delivery_s=min(delivered),
        last_delivery_s=max(delivered),
        intervals=len(group),
    )
    return {k: str(v) for k, v in metrics.items()}, detail, releases


def summarize(reader):
    groups = defaultdict(list)
    for raw in reader:
        row = _read(raw, reader.line_num)
        groups[row["block"], row["method"]].append(row)
    times = []
    data = []
    demands = {}
    for (block, _), group in groups.items():
        require(
            len({(r["workload"], r["sequence"]) for r in group}) == 1,
            f"Inconsistent trial identifiers in {block}",
        )
        metrics, detail, jobs = _summarize(group)
        require(jobs == demands.setdefault(block, jobs), f"Unmatched releases in {block}")
        times.append(detail)
        data.append(metrics)
    return data, times
