from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, unquote, urlsplit

from contract import Refusal, conflict, decode, encode, missing, require, validate_reset, validate_write
import domain
from storage import Store, export_state, import_state, reset_state


READ_ROLES = ("ops", "team")
ROUTES = [
    ("POST", r"/releases", ("feed",), "release"),
    ("POST", r"/advisories", ("feed",), "advisory"),
    ("POST", r"/advisories/([^/]+)/exploited", ("feed",), "exploit"),
    ("GET", r"/advisories/([^/]+)", ("ops",), "read_advisory"),
    ("POST", r"/deployments/([^/]+)/scans", ("scanner",), "scan"),
    ("POST", r"/deployments/([^/]+)/changes", ("ops",), "change"),
    ("GET", r"/deployments/([^/]+)", READ_ROLES, "read_deployment"),
    ("POST", r"/tokens", ("ops",), "rotate"),
    ("POST", r"/plans", ("ops",), "plan"),
    ("GET", r"/exposures", READ_ROLES, "exposures"),
    ("GET", r"/summary", ("ops",), "summary"),
]
ROUTES = [(method, re.compile(path), roles, action) for method, path, roles, action in ROUTES]
WRITES = {
    "release": domain.release,
    "advisory": domain.publish_advisory,
    "exploit": domain.exploit,
    "scan": domain.scan,
    "change": domain.change,
    "rotate": domain.rotate,
    "plan": domain.plan,
}


def authenticate(db, authorization):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer" and token:
        try:
            caller = db.execute("SELECT caller FROM tokens WHERE token = ? AND active = 1",
                                (token,)).fetchone()
        except UnicodeError:
            caller = None
        if caller is not None:
            return caller[0]
    raise Refusal(401, "unauthenticated", "A valid bearer token is required.")


def apply_write(db, caller, action, ident, path, key, data):
    validate_write(action, data)
    require(key is not None and 1 <= len(key) <= 200, "A valid Idempotency-Key is required.")
    request = encode(data)
    replay = db.execute("""SELECT path, request, status, response FROM replays
                           WHERE caller = ? AND key = ?""", (caller, key)).fetchone()
    if replay is not None:
        first_path, first_request, status, response = replay
        if (first_path, first_request) != (path, request):
            conflict("idempotency_key_reuse", "The key was used for a different request.")
        return status, response

    db.execute("SAVEPOINT mutation")
    try:
        if data["day"] < domain.clock(db):
            conflict("stale_time", "The day precedes the highest accepted day.")
        status, body = WRITES[action](db, data, ident)
        db.execute("UPDATE clock SET day = ? WHERE id = 1", (str(data["day"]),))
    except Refusal as error:
        db.execute("ROLLBACK TO mutation")
        status, body = error.status, error.body
    db.execute("RELEASE mutation")
    response = encode(body)
    db.execute("INSERT INTO replays VALUES (?, ?, ?, ?, ?, ?)",
               (caller, key, path, request, status, response))
    return status, response


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def body(self):
        raw_length = self.headers.get("Content-Length", "")
        require(raw_length.isascii() and raw_length.isdecimal(), "Expected a JSON request body.")
        length = int(raw_length)
        require(0 < length <= 512 * 1024 * 1024, "Invalid request body length.")
        return decode(self.rfile.read(length))

    def dispatch(self, store, path, query):
        method = self.command
        if method == "GET" and path == "/health":
            return 200, encode({"status": "ok"})
        if method == "GET" and path == "/_test/export":
            with store.transaction() as db:
                return 200, encode(export_state(db))
        if method == "POST" and path in ("/_test/reset", "/_test/import"):
            data = self.body()
            with store.transaction(write=True) as db:
                if path == "/_test/reset":
                    validate_reset(data)
                    reset_state(db, data)
                else:
                    import_state(db, data)
            return 204, ""

        for verb, pattern, roles, action in ROUTES:
            match = pattern.fullmatch(path)
            if verb == method and match is not None:
                break
        else:
            missing()

        # Read the wire body before taking a database lock. Defer any body error until
        # after authorization and path validation inside the transaction.
        data = None
        body_error = None
        if method == "POST":
            try:
                data = self.body()
            except Refusal as error:
                body_error = error

        with store.transaction(write=method == "POST") as db:
            caller = authenticate(db, self.headers.get("Authorization", ""))
            role, _, team = caller.partition(":")
            if role not in roles:
                raise Refusal(403, "forbidden", "This caller cannot use the endpoint.")
            ident = match[1] if match.lastindex else None
            if action in ("scan", "change", "read_deployment"):
                owner, *_ = domain.deployment_row(db, ident)
                if role == "team" and owner != team:
                    missing()
            if action in ("exploit", "read_advisory"):
                record = domain.advisory(db, ident)
            if method == "POST":
                if body_error is not None:
                    raise body_error
                keys = self.headers.get_all("Idempotency-Key", [])
                key = keys[0] if len(keys) == 1 else None
                return apply_write(db, caller, action, ident, path, key, data)
            if action == "read_deployment":
                return 200, encode({"deployment": domain.deployment(db, ident)})
            if action == "read_advisory":
                return 200, encode({"advisory": record})
            if action == "exposures":
                filters = parse_qs(query, keep_blank_values=True)
                recognized = ("deployment_id", "after", "limit")
                selected = filters.get("deployment_id", [])
                if len(selected) == 1:
                    owner, *_ = domain.deployment_row(db, selected[0])
                    if role == "team" and owner != team:
                        missing()
                require(all(len(filters.get(key, [])) <= 1 for key in recognized),
                        "An exposure filter was repeated.")
                args = {key: filters[key][0] for key in recognized if key in filters}
                return 200, encode(domain.exposures(db, team if role == "team" else None, args))
            return 200, encode(domain.summary(db))

    def handle_request(self):
        try:
            target = urlsplit(self.path)
            path = unquote(target.path)
            status, payload = self.dispatch(self.server.store, path, target.query)
        except Refusal as error:
            status, payload = error.status, encode(error.body)
        body = payload.encode("ascii")
        try:
            self.send_response(status)
            if status != 204:
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            return

    def log_request(self, code="-", size="-"):
        # The standard access log includes the complete caller-supplied request line.
        pass


class Service(ThreadingHTTPServer):
    request_queue_size = 128


def main():
    sys.set_int_max_str_digits(0)
    port = int(os.environ.get("PORT", "8080"))
    database = Path(os.environ.get("EXPOSURE_DB", "data/exposure.sqlite3"))
    database.parent.mkdir(parents=True, exist_ok=True)
    store = Store(database)
    host = os.environ.get("HOST", "0.0.0.0")
    with Service((host, port), Handler) as server:
        server.store = store
        print(f"Exposure is ready on port {server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
