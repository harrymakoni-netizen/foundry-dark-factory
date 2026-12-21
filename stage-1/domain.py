from bisect import bisect_left, bisect_right
from collections import defaultdict
import json

from contract import ID, conflict, encode, matches, missing, require, version


def clock(db):
    return int(db.execute("SELECT day FROM clock").fetchone()[0])


def deployment_row(db, ident):
    row = db.execute("SELECT team, criticality, windows, scan_day FROM deployments WHERE id = ?",
                     (ident,)).fetchone()
    if row is None:
        missing()
    return row


def deployment(db, ident):
    team, criticality, windows, scan_day = deployment_row(db, ident)
    packages = db.execute("SELECT package, version FROM inventory WHERE deployment = ? ORDER BY package",
                          (ident,))
    return {"deployment_id": ident, "team_id": team, "criticality": criticality,
            "windows": json.loads(windows), "last_scan_day": None if scan_day is None else int(scan_day),
            "packages": [{"package": package, "version": running} for package, running in packages]}


def advisory(db, ident):
    row = db.execute("SELECT record FROM advisories WHERE id = ?", (ident,)).fetchone()
    if row is None:
        missing()
    return json.loads(row[0])


def bounds(record):
    return [(version(r["introduced"]) if r["introduced"] is not None else None,
             version(r["fixed"]) if r["fixed"] is not None else None) for r in record["ranges"]]


def affected(running, ranges):
    return any((lo is None or lo <= running) and (hi is None or running < hi) for lo, hi in ranges)


def fix_by(day, severity):
    for threshold, duration in ((90, 7), (70, 30), (40, 90), (0, 180)):
        if severity >= threshold:
            return day + duration


def release(db, data, _ident):
    package, released = data["package"], data["version"]
    if db.execute("SELECT 1 FROM releases WHERE package = ? AND version = ?", (package, released)).fetchone():
        conflict("already_released", "The package version has already been released.")
    db.execute("INSERT INTO releases VALUES (?, ?, ?)", (package, released, str(data["day"])))
    return 201, {"release": data}


def publish_advisory(db, data, _ident):
    ident, package, day = data["advisory_id"], data["package"], data["day"]
    if db.execute("SELECT 1 FROM advisories WHERE id = ?", (ident,)).fetchone():
        conflict("already_exists", "The advisory ID already exists.")
    record = {key: value for key, value in data.items() if key != "day"}
    record.update(published_day=day, exploited_day=None)
    db.execute("INSERT INTO advisories VALUES (?, ?, ?)", (ident, package, encode(record)))
    ranges = bounds(record)
    opening, deadline = str(day), str(fix_by(day, record["severity"]))
    installed = db.execute("SELECT deployment, version FROM inventory WHERE package = ?", (package,))
    db.executemany(
        "INSERT INTO exposures VALUES (?, ?, ?, ?, ?)",
        [(deploy, ident, running, opening, deadline) for deploy, running in installed
         if affected(version(running), ranges)],
    )
    return 201, {"advisory": record}


def exploit(db, data, ident):
    record = advisory(db, ident)
    if record["exploited_day"] is not None:
        conflict("already_exploited", "This advisory is already flagged as exploited.")
    record["exploited_day"] = data["day"]
    db.execute("UPDATE advisories SET record = ? WHERE id = ?", (encode(record), ident))
    return 200, {"advisory": record}


def scan(db, data, ident):
    installed = {item["package"]: item["version"] for item in data["packages"]}
    old = dict(db.execute("SELECT package, version FROM inventory WHERE deployment = ?", (ident,)))
    changed = {package for package in old.keys() | installed.keys()
               if old.get(package) != installed.get(package)}
    for package in changed & installed.keys():
        if not db.execute("SELECT 1 FROM releases WHERE package = ? AND version = ?",
                          (package, installed[package])).fetchone():
            conflict("unknown_release", "A scanned package version has not been released.")

    day = data["day"]
    for package in changed:
        new = installed.get(package)
        if new is None:
            db.execute("DELETE FROM inventory WHERE deployment = ? AND package = ?", (ident, package))
            db.execute("""DELETE FROM exposures WHERE deployment = ?
                          AND advisory IN (SELECT id FROM advisories WHERE package = ?)""", (ident, package))
            continue
        db.execute("""INSERT INTO inventory VALUES (?, ?, ?)
                      ON CONFLICT(deployment, package) DO UPDATE SET version = excluded.version""",
                   (ident, package, new))
        running = version(new)
        records = db.execute("SELECT id, record FROM advisories WHERE package = ?", (package,))
        closing, opening = [], []
        for advisory_id, raw in records:
            record = json.loads(raw)
            if affected(running, bounds(record)):
                opening.append((ident, advisory_id, new, str(day), str(fix_by(day, record["severity"]))))
            else:
                closing.append((ident, advisory_id))
        db.executemany("DELETE FROM exposures WHERE deployment = ? AND advisory = ?", closing)
        db.executemany("""INSERT INTO exposures VALUES (?, ?, ?, ?, ?)
                         ON CONFLICT(deployment, advisory) DO UPDATE SET version = excluded.version""",
                       opening)
    db.execute("UPDATE deployments SET scan_day = ? WHERE id = ?", (str(day), ident))
    return 200, {"deployment": deployment(db, ident)}


def change(db, data, ident):
    _, criticality, windows, _ = deployment_row(db, ident)
    if "windows" in data:
        windows = encode(data["windows"])
    db.execute("UPDATE deployments SET criticality = ?, windows = ? WHERE id = ?",
               (data.get("criticality", criticality), windows, ident))
    return 200, {"deployment": deployment(db, ident)}


def rotate(db, data, _ident):
    selector = "team_id" if "team_id" in data else "role"
    value, token = data[selector], data["token"]
    caller = value
    if selector == "team_id":
        if not db.execute("SELECT 1 FROM teams WHERE id = ?", (value,)).fetchone():
            missing()
        caller = "team:" + value
    if db.execute("SELECT 1 FROM tokens WHERE token = ?", (token,)).fetchone():
        conflict("token_taken", "The token has already been used.")
    db.execute("UPDATE tokens SET active = 0 WHERE caller = ? AND active = 1", (caller,))
    db.execute("INSERT INTO tokens VALUES (?, ?, 1)", (token, caller))
    return 200, {"token": {selector: value, "day": data["day"]}}


def exposures(db, team, query):
    selected = query.get("deployment_id")
    limit_raw = query.get("limit", "100")
    require(limit_raw.isascii() and limit_raw.isdecimal(), "Invalid exposure limit.")
    limit = int(limit_raw)
    require(1 <= limit <= 500, "Invalid exposure limit.")
    after = query.get("after")
    conditions, params = [], []
    if after is not None:
        cursor = after.split("/")
        require(len(cursor) == 2 and all(matches(ID, item) for item in cursor), "Invalid exposure cursor.")
        conditions.append("(e.deployment, e.advisory) > (?, ?)")
        params.extend(cursor)
    if selected is not None:
        conditions.append("e.deployment = ?")
        params.append(selected)
    if team is not None:
        conditions.append("d.team = ?")
        params.append(team)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    rows = db.execute(
        """SELECT e.deployment, e.advisory, a.package, e.version, e.opened_day, e.fix_by, a.record
           FROM exposures e JOIN advisories a ON a.id = e.advisory
           JOIN deployments d ON d.id = e.deployment""" + where
        + " ORDER BY e.deployment, e.advisory LIMIT ?",
        [*params, limit + 1],
    ).fetchall()
    day = clock(db)
    return {"exposures": [
        {"deployment_id": deploy, "advisory_id": ident, "package": package, "version": running,
         "opened_day": int(opened), "fix_by": int(deadline),
         "exploited": json.loads(raw)["exploited_day"] is not None, "overdue": day > int(deadline)}
        for deploy, ident, package, running, opened, deadline, raw in rows[:limit]
    ], "has_more": len(rows) > limit}


def advisory_records(db):
    return {ident: json.loads(raw) for ident, raw in db.execute("SELECT id, record FROM advisories")}


def summary(db):
    day = clock(db)
    records = advisory_records(db)
    criticality = dict(db.execute("SELECT id, criticality FROM deployments"))
    total = overdue = exploited = risk = 0
    for deploy, ident, deadline in db.execute("SELECT deployment, advisory, fix_by FROM exposures"):
        record = records[ident]
        late = day > int(deadline)
        confirmed = record["exploited_day"] is not None
        total += 1
        overdue += late
        exploited += confirmed
        risk += criticality[deploy] * record["severity"] * (10 if confirmed else 1) * (5 if late else 1)
    return {"day": day, "open_exposures": total, "overdue": overdue, "exploited_open": exploited, "risk": risk}


def safe_intervals(releases, ranges):
    """Return half-open intervals of release indices outside the union of advisory ranges."""
    covered = sorted(
        (0 if lo is None else bisect_left(releases, lo),
         len(releases) if hi is None else bisect_left(releases, hi))
        for lo, hi in ranges
    )
    safe, end = [], 0
    for start, stop in covered:
        if start > end:
            safe.append((end, start))
        end = max(end, stop)
    if end < len(releases):
        safe.append((end, len(releases)))
    return safe


def best_release(releases, running, exposures_for_pair):
    first = bisect_right(releases, running)
    if first == len(releases):
        return None
    # Each safe interval contributes its weight to a range of candidate releases.
    # Count coverage separately because closing a zero-severity exposure still fills a slot.
    boundaries = defaultdict(lambda: [0, 0])
    for weight, intervals in exposures_for_pair:
        for start, stop in intervals:
            start = max(first, start)
            if start < stop:
                boundaries[start][0] += weight
                boundaries[start][1] += 1
                boundaries[stop][0] -= weight
                boundaries[stop][1] -= 1
    weight = count = 0
    best = None
    for index, (weight_change, count_change) in sorted(boundaries.items()):
        weight += weight_change
        count += count_change
        if count and (best is None or weight > best[0]):
            best = (weight, releases[index])
    return best


def choose_upgrades(db, day, slots):
    if not slots:
        return []
    eligible = {ident: criticality for ident, criticality, raw in
                db.execute("SELECT id, criticality, windows FROM deployments") if day % 7 in json.loads(raw)}
    if not eligible:
        return []
    records = advisory_records(db)
    releases = defaultdict(list)
    for package, released in db.execute("SELECT package, version FROM releases"):
        releases[package].append(version(released))
    for ordered in releases.values():
        ordered.sort()
    intervals = {ident: safe_intervals(releases[record["package"]], bounds(record))
                 for ident, record in records.items()}
    pairs = {}
    weighted = defaultdict(list)
    for deploy, ident, running, deadline in db.execute("SELECT deployment, advisory, version, fix_by FROM exposures"):
        if deploy not in eligible or not intervals[ident]:
            continue
        record = records[ident]
        pair = (deploy, record["package"])
        pairs[pair] = running
        exploited_day = record["exploited_day"]
        exploited = exploited_day is not None and exploited_day <= day
        weight = eligible[deploy] * record["severity"] * (10 if exploited else 1) * (5 if day > int(deadline) else 1)
        weighted[pair].append((weight, intervals[ident]))

    candidates = []
    for (deploy, package), running in pairs.items():
        best = best_release(releases[package], version(running), weighted[deploy, package])
        if best is not None:
            weight, target = best
            candidates.append((-weight, deploy, package, target))
    candidates.sort()
    return [{"deployment_id": deploy, "package": package, "version": ".".join(map(str, target))}
            for _, deploy, package, target in candidates[:slots]]


def plan(db, data, _ident):
    day, slots = data["day"], data["slots"]
    if db.execute("SELECT 1 FROM plans WHERE day = ?", (str(day),)).fetchone():
        conflict("already_planned", "A plan already exists for this day.")
    record = {"day": day, "slots": slots, "upgrades": choose_upgrades(db, day, slots)}
    db.execute("INSERT INTO plans VALUES (?, ?)", (str(day), encode(record)))
    return 201, {"plan": record}
