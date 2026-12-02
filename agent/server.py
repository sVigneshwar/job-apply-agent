import csv
import hmac
import io
import json
import logging
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .core import ROOT, Conflict, InputError, json_text, load_config


LOG = logging.getLogger(__name__)
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/assets/css/styles.css": ("assets/css/styles.css", "text/css; charset=utf-8"),
          "/assets/js/app.js": ("assets/js/app.js", "text/javascript; charset=utf-8")}
STATIC["/assets/js/features.js"] = ("assets/js/features.js", "text/javascript; charset=utf-8")
JOB = re.compile(r"/api/jobs/([1-9]\d{0,17})(?:/([a-z-]+))?\Z")


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, store, port=8765):
        self.store = store
        self.token = secrets.token_urlsafe(32)
        self.features = None
        super().__init__(("127.0.0.1", port), Handler)
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.authority}"


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(12)
        super().setup()

    def log_message(self, *args):
        pass

    def response(self, status, body, mime, filename=None, location=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, value):
        self.response(status, json_text(value).encode(), "application/json; charset=utf-8")

    def authorize(self, mutation):
        if self.headers.get_all("Host") != [self.server.authority]:
            return False
        origin = self.headers.get("Origin")
        if (origin is not None and origin != self.server.origin) or self.headers.get("Sec-Fetch-Site") in {
            "cross-site", "same-site",
        }:
            return False
        return not mutation or (
            origin == self.server.origin
            and hmac.compare_digest(self.headers.get("X-CSRF-Token", "").encode(), self.server.token.encode())
        )

    def payload(self, large=False):
        if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
            raise InputError("Send a JSON request.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= (25_000_000 if large else 1_200_000):
                raise ValueError
            payload = json.loads(self.rfile.read(length).decode("utf-8"),
                                 parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise InputError("Invalid request data or size.") from exc
        return payload

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, mutation):
        if not self.authorize(mutation):
            self.json(403, {"error": "Open this application from its local launch address."})
            return
        try:
            parts = urlsplit(self.path)
            query = {key: (values if key == "provider" else values[-1])
                     for key, values in parse_qs(parts.query, max_num_fields=60).items()}
            demo = query.get("demo") == "1"
            path = parts.path
            store = self.server.store
            match = JOB.fullmatch(path)
            if not mutation and path in STATIC:
                file, media_type = STATIC[path]
                self.response(200, (ROOT / file).read_bytes(), media_type)
            elif not mutation and path == "/api/workspace":
                self.json(200, {"token": self.server.token, "providers": list(store.providers.values()),
                                "countries": load_config("countries"), "preferences": store.preferences})
            elif not mutation and path == "/api/jobs":
                self.json(200, store.list_jobs(query, demo))
            elif mutation and path == "/api/jobs":
                self.json(201, store.import_job(self.payload(), demo))
            elif not mutation and match and not match[2]:
                self.json(200, store.detail(int(match[1]), demo))
            elif mutation and path == "/api/demo" and demo:
                store.seed_demo()
                self.json(200, {"loaded": True})
            elif not mutation and path in {"/api/export.csv", "/api/export.json"}:
                self.export(query, demo, path.endswith(".csv"))
            elif self.server.features:
                self.server.features.route(self, path, match, demo, mutation, query)
            else:
                raise LookupError
        except Conflict as exc:
            self.json(409, {"error": str(exc)})
        except InputError as exc:
            self.json(400, {"error": str(exc)})
        except (LookupError, FileNotFoundError):
            self.json(404, {"error": "Record or page not found."})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception as exc:
            LOG.error("Request failed (%s)", type(exc).__name__)
            self.json(500, {"error": "The local operation failed. Check application status."})

    def export(self, query, demo, csv_format):
        rows = self.server.store.list_jobs(query, demo, export=True)["jobs"]
        fields = ("id", "employer", "title", "country", "city", "provider", "posted_date", "discovered_at",
                  "applied_at", "sponsorship", "score", "status", "channel")
        rows = [{key: row[key] for key in fields} for row in rows]
        prefix = "demo-" if demo else ""
        if not csv_format:
            self.response(200, json_text(rows).encode(), "application/json", f"{prefix}jobs.json")
            return
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: "'" + val if isinstance(val, str) and val.lstrip(" \t\r\n").startswith(
                ("=", "+", "-", "@")) else val for key, val in row.items()})
        self.response(200, output.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", f"{prefix}jobs.csv")
