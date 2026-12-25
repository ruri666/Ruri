"""External measurement and one final immutable copy. Standard library only."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix():digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--evidence-source", type=Path, required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    case, source = args.case.resolve(), args.evidence_source.resolve()
    seal = json.loads((case / "seal.json").read_text())
    if digest(Path(__file__)) != seal["observer_sha256"] or digest(case / "standard.json") != seal["standard_sha256"]:
        raise SystemExit("Acceptance seal mismatch")
    if (case / "evidence").exists() or (case / "observer.json").exists() or case.is_relative_to(source):
        raise SystemExit("Use a fresh acceptance case outside the evidence source")
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        raise SystemExit("Supply the explicit producer command after --")
    started = datetime.now(timezone.utc).isoformat()
    monotonic_start = time.monotonic()
    with (case / "producer.stdout.log").open("wb") as out, (case / "producer.stderr.log").open("wb") as err:
        process = subprocess.Popen(command, stdout=out, stderr=err, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        returncode = process.wait()
    elapsed = time.monotonic()-monotonic_start
    # No business-state reads or polling occurred before the producer exited.
    source_before = inventory(source)
    shutil.copytree(source, case / "evidence")
    copied = inventory(case / "evidence")
    record = {"version":1, "started_at":started, "finished_at":datetime.now(timezone.utc).isoformat(),
              "elapsed_monotonic_seconds":elapsed, "producer_returncode":returncode, "command":command,
              "collection_count":1, "source_unchanged_during_copy":source_before == inventory(source),
              "evidence_manifest":copied, "copy_matches_source":copied == source_before,
              "observer_sha256":digest(Path(__file__))}
    (case / "observer.json").write_text(json.dumps(record, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
