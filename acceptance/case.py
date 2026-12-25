"""Freeze an acceptance case before execution. No application imports."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil


def prepare(case, standard):
    case = Path(case).resolve()
    case.mkdir(parents=True, exist_ok=False)
    here = Path(__file__).resolve().parent
    for name in ("verify.py", "observer.py", "USER_REVIEW.md"):
        shutil.copy2(here / name, case / name)
    shutil.copy2(standard, case / "standard.json")
    hashes = {name: hashlib.sha256((case / name).read_bytes()).hexdigest()
              for name in ("verify.py", "observer.py", "standard.json", "USER_REVIEW.md")}
    seal = {"version":1, "verifier_sha256":hashes["verify.py"], "observer_sha256":hashes["observer.py"],
            "standard_sha256":hashes["standard.json"], "review_sha256":hashes["USER_REVIEW.md"]}
    (case / "seal.json").write_text(json.dumps(seal, indent=2)+"\n", encoding="utf-8")
    return seal


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case", type=Path)
    parser.add_argument("--standard", type=Path, default=Path(__file__).parent / "standards/autonomy-v1.json")
    args = parser.parse_args()
    print(json.dumps(prepare(args.case, args.standard), indent=2))
