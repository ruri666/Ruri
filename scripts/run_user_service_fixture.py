"""Short deterministic producer using the same frozen fixture as regression tests."""
import argparse
import hashlib
from pathlib import Path
import shutil
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from test_user_service import completed
from artificial_life.storage import atomic_write_json


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if directory.exists():
        raise FileExistsError("Use a fresh evidence directory")
    directory.mkdir(parents=True)
    for source in [Path(__file__), REPO / "scripts/verify_user_service.py", REPO / "tests/test_user_service.py",
                   REPO / "docs/user_service_acceptance.md"]:
        shutil.copy2(source, directory / source.name)
    atomic_write_json(directory / "protocol.json", {"real_model": False, "fixture": "completed",
        "acceptance_policy": "final persisted artifacts only; no prose grading", "user_acceptance": "pending",
        "source_hashes": {str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted((REPO / "src/artificial_life").rglob("*.py"))}})
    root = directory / "workspace"
    service, life, _, _ = completed(root)
    service.call("dialogue_begin", {"text": "刚才在做什么？", "conversation_id": "owner"})
    life.dialogue.tick()
    atomic_write_json(root / "fixture.json", {"real_model": False, "user_acceptance": "pending", "kind": "deterministic_fixture"})
    atomic_write_json(directory / "final.json", {"root": str(root), "state": service.state(), "quality_verified": False})
