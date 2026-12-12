"""Checkpoint recovery for the frozen quality evaluator."""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


@contextmanager
def evaluation_lock(directory: Path):
    private = directory / ".phase4-private"
    with (directory / ".phase4-writer.lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            # Windows permits locking a byte beyond end-of-file.
            lock = lambda: msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            lock = lambda: fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            lock()
        except OSError:
            raise ValueError("another evaluator holds the checkpoint lock") from None
        yield private


def journal(path: Path, row: dict):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def records(path: Path, private: Path | None = None, log: Path | None = None) -> list[dict]:
    if not path.exists():
        return []
    content = path.read_bytes()
    if not content or content.endswith(b"\n"):
        return [json.loads(line) for line in content.splitlines()]
    offset = content.rfind(b"\n") + 1
    preceding = [json.loads(line) for line in content[:offset].splitlines()]
    if private is None or log is None:
        raise ValueError(f"incomplete final record in {path.name}; run explicit local recovery")
    fragment = content[offset:]
    sha = hashlib.sha256(fragment).hexdigest()
    private.mkdir(mode=0o700, exist_ok=True)
    saved = private / f"{path.stem}-{sha}.fragment"
    if not saved.exists():
        with saved.open("xb") as handle:
            handle.write(fragment)
            handle.flush()
            os.fsync(handle.fileno())
    try:
        final = json.loads(fragment)
    except (ValueError, UnicodeError):
        with path.open("r+b") as handle:
            handle.truncate(offset)
            os.fsync(handle.fileno())
        action = "fragment_quarantined"
    else:
        with path.open("ab") as handle:
            handle.write(b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        preceding.append(final)
        action = "record_terminated"
    journal(log, {"event": "checkpoint_repair", "file": path.name, "fragment_sha256": sha, "action": action})
    return preceding


def verify_prefixes(directory: Path, checkpoint: Path) -> dict:
    snapshot = json.loads(checkpoint.read_bytes())
    for name, entry in snapshot["journals"].items():
        prefix = b"".join((directory / name).read_bytes().splitlines(keepends=True)[:entry["records"]])
        if hashlib.sha256(prefix).hexdigest() != entry["sha256"]:
            raise ValueError(f"journal changed its checkpoint prefix: {name}")
    return snapshot


def reconcile(results: list[dict], events: list[dict], review_ids: set[str]):
    completed, starts, finished = {}, {}, {}
    counts: Counter[str] = Counter()
    for row in events:
        event = row.get("event")
        if event not in {"request_started", "request_finished"}:
            continue
        rid, number = row["review_id"], row["attempt"]
        key = (rid, number)
        if rid not in review_ids or type(number) is not int or number < 1:
            raise ValueError("attempt references an invalid review or attempt number")
        if event == "request_started":
            if number != counts[rid] + 1:
                raise ValueError(f"duplicate or nonconsecutive attempt for {rid}")
            starts[key] = row
            counts[rid] += 1
        else:
            if key not in starts or key in finished:
                raise ValueError(f"orphan or duplicate finished attempt for {rid}")
            finished[key] = row["outcome"]
    accepted_keys = set()
    for row in results:
        rid, number = row["review_id"], row["attempt"]
        key = (rid, number)
        if (rid in completed or key not in starts or number != counts[rid]
                or (key in finished and finished[key] != "scored")):
            raise ValueError(f"duplicate or inconsistent accepted rating for {rid}")
        completed[rid] = row
        accepted_keys.add(key)
    if any(outcome == "scored" and key not in accepted_keys for key, outcome in finished.items()):
        raise ValueError("attempt journal reports an accepted rating missing from the score journal")
    recovered = [{"event": "request_finished", "review_id": key[0], "attempt": key[1],
                  **({"stage": starts[key]["stage"]} if "stage" in starts[key] else {}),
                  "utc": datetime.now(timezone.utc).isoformat(),
                  "outcome": "scored" if key in accepted_keys else "interrupted",
                  "diagnostic": "reconciled interrupted checkpoint"}
                 for key in starts if key not in finished]
    return completed, counts, recovered


def recovery_ids(path: Path, manifest_sha: str, counts: Counter[str], completed: dict, base: int) -> set[str]:
    grant = json.loads(path.read_bytes())
    ids = grant.get("review_ids")
    reference = grant.get("authorization_reference")
    if (grant.get("evaluator_manifest_sha256") != manifest_sha or not isinstance(reference, str)
            or not reference.strip() or not isinstance(ids, list) or not ids
            or any(not isinstance(rid, str) or not base <= counts[rid] <= base + 1 for rid in ids)
            or len(ids) != len(set(ids))):
        raise ValueError("recovery authorization must identify exhausted reviews and the frozen manifest")
    return set(ids) - completed.keys()
