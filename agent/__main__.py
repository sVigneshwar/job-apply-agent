import argparse
import logging

from .core import ROOT
from .features import Features
from .instance import instance_lock
from .server import LocalServer
from .store import Store


def main():
    parser = argparse.ArgumentParser(description="Run the local Job Apply Agent.")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    data = ROOT / "data"
    with instance_lock(data):
        database = data / "jobs.sqlite3"
        if database.is_symlink():
            raise SystemExit("Use a database file in this project’s data directory.")
        with LocalServer(Store(database), args.port) as server:
            server.features = Features(server.store)
            print(f"Job Apply Agent is ready at {server.origin}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.features.browser.stop()
                server.features.run_chrome.stop()
                server.features.runs.close()


if __name__ == "__main__":
    main()
