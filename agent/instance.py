import os
from contextlib import contextmanager


@contextmanager
def instance_lock(directory):
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_symlink():
        raise SystemExit("The local data directory must belong to this project.")
    path = directory / "agent.lock"
    if path.is_symlink():
        raise SystemExit("The local instance lock is not a regular project file.")
    with path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            take = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            take = lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock.seek(0)
        try:
            take()
        except OSError as exc:
            raise SystemExit("A Job Apply Agent instance is already using this project database.") from exc
        yield
