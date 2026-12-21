import json
import re


class Refusal(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.body = {"error": {"code": code, "message": message}}


def require(condition, message):
    if not condition:
        raise Refusal(422, "validation_failed", message)


def missing():
    raise Refusal(404, "not_found", "The requested record was not found.")


def conflict(code, message):
    raise Refusal(409, code, message)


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def decode(raw):
    def unique_fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate field")
        return result

    def invalid_constant(value):
        raise ValueError(value)

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields,
                          parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        require(False, "Expected a valid UTF-8 JSON body.")


ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
PACKAGE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def name(pattern, value, field):
    require(matches(pattern, value), f"Invalid {field}.")


def version(value):
    return tuple(map(int, value.split(".")))


def fields(value, required, optional=()):
    require(isinstance(value, dict), "Expected an object.")
    require(set(required).issubset(value) and value.keys() <= set(required) | set(optional),
            "An object has missing or unknown fields.")


def number(value, field, upper=None, lower=0):
    require(type(value) is int and value >= lower and (upper is None or value <= upper),
            f"Invalid {field}.")


def sequence(value, field, lower=0, upper=None):
    require(isinstance(value, list) and len(value) >= lower
            and (upper is None or len(value) <= upper), f"Invalid {field}.")


def token(value):
    require(isinstance(value, str) and value, "Expected a non-empty token.")
    try:
        value.encode("utf-8")
    except UnicodeError:
        require(False, "Invalid token text.")


def windows(value):
    sequence(value, "windows", 1, 7)
    for day in value:
        number(day, "window day", 6)
    require(len(value) == len(set(value)), "Window days must be distinct.")


def inventory(items):
    sequence(items, "packages")
    seen = set()
    for item in items:
        fields(item, ("package", "version"))
        name(PACKAGE, item["package"], "package")
        name(VERSION, item["version"], "version")
        require(item["package"] not in seen, "A package appears more than once.")
        seen.add(item["package"])


def advisory_ranges(ranges):
    sequence(ranges, "ranges", 1, 10)
    for bounds in ranges:
        fields(bounds, ("introduced", "fixed"))
        introduced, fixed = bounds["introduced"], bounds["fixed"]
        for boundary in (introduced, fixed):
            if boundary is not None:
                name(VERSION, boundary, "range boundary")
        if introduced is not None and fixed is not None:
            require(version(introduced) < version(fixed), "A range must have increasing bounds.")


def validate_reset(data):
    fields(data, ("teams", "deployments", "feed_token", "scanner_token", "ops_token"))
    sequence(data["teams"], "teams")
    sequence(data["deployments"], "deployments")
    tokens = [data[role + "_token"] for role in ("feed", "scanner", "ops")]
    teams = set()
    for team in data["teams"]:
        fields(team, ("team_id", "token"))
        name(ID, team["team_id"], "team_id")
        require(team["team_id"] not in teams, "Team IDs must be unique.")
        teams.add(team["team_id"])
        tokens.append(team["token"])
    for value in tokens:
        token(value)
    require(len(tokens) == len(set(tokens)), "Tokens must be unique.")
    deployments = set()
    for deployment in data["deployments"]:
        fields(deployment, ("deployment_id", "team_id", "criticality", "windows"))
        name(ID, deployment["deployment_id"], "deployment_id")
        name(ID, deployment["team_id"], "team_id")
        require(deployment["deployment_id"] not in deployments, "Deployment IDs must be unique.")
        require(deployment["team_id"] in teams, "Deployment team is unknown.")
        number(deployment["criticality"], "criticality", 5, 1)
        windows(deployment["windows"])
        deployments.add(deployment["deployment_id"])


def validate_write(action, data):
    if action == "release":
        fields(data, ("day", "package", "version"))
        name(PACKAGE, data["package"], "package")
        name(VERSION, data["version"], "version")
    elif action == "advisory":
        fields(data, ("day", "advisory_id", "package", "ranges", "severity", "likelihood"))
        name(ID, data["advisory_id"], "advisory_id")
        name(PACKAGE, data["package"], "package")
        advisory_ranges(data["ranges"])
        number(data["severity"], "severity", 100)
        number(data["likelihood"], "likelihood", 1000)
    elif action == "exploit":
        fields(data, ("day",))
    elif action == "scan":
        fields(data, ("day", "packages"))
        inventory(data["packages"])
    elif action == "change":
        fields(data, ("day",), ("criticality", "windows"))
        require(len(data) > 1, "A deployment change needs a setting.")
        if "criticality" in data:
            number(data["criticality"], "criticality", 5, 1)
        if "windows" in data:
            windows(data["windows"])
    elif action == "rotate":
        fields(data, ("day", "token"), ("team_id", "role"))
        require(("team_id" in data) != ("role" in data), "Name one token recipient.")
        if "team_id" in data:
            name(ID, data["team_id"], "team_id")
        else:
            require(data["role"] in ("feed", "scanner"), "Invalid token role.")
        token(data["token"])
    elif action == "plan":
        fields(data, ("day", "slots"))
        number(data["slots"], "slots", 1000)
    number(data["day"], "day")
