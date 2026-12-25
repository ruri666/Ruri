"""Producer-only entry point. Evaluation is owned by the external acceptance side."""
import argparse
from pathlib import Path
import shutil
import run_curiosity_trial as base
from artificial_life.storage import atomic_write_json, read_json


def prepare(directory, seconds=7200):
    base.prepare(directory, seconds)
    shutil.copy2(__file__, directory / "run_affect_trial.py")
    protocol = read_json(directory / "protocol.json", {})
    protocol.update(scenario="soft-policy", live_user_dialogue_allowed=True, web_port=57075)
    atomic_write_json(directory / "protocol.json", protocol)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--seconds", type=int, default=7200)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if args.prepare:
        prepare(directory, args.seconds)
    else:
        base.run(directory)


if __name__ == "__main__":
    main()
