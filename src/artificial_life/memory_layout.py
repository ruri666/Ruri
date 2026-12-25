"""Move flat memory files without changing their contents or record IDs."""
from pathlib import Path


FILES = {
    "core_memory.md": "core/self.md",
    "user_core_memory.md": "core/user.md",
    "core_before_migration.md": "metadata/core_before_migration.md",
    "activity_memory.md": "trees/activity.md",
    "conversation_memory.md": "trees/conversation.md",
    "temporal_memory.md": "trees/temporal.md",
    "cursors.json": "metadata/cursors.json",
    "preference_imports": "raw/preference_imports",
    "agent_raw_dialogue.jsonl": "raw/agent_raw_dialogue.jsonl",
    "user_raw_dialogue.jsonl": "raw/user_raw_dialogue.jsonl",
    "dialogue.jsonl": "raw/dialogue.jsonl",
    "life.jsonl": "raw/life.jsonl",
}


def migrate_memory(folder: Path) -> None:
    moves = []
    for old in folder.iterdir():
        name = old.name
        target = FILES.get(name)
        if name.startswith("long-term-") and name.endswith(".json"):
            target = "long_term/" + name.removeprefix("long-term-")
        elif name.startswith("continuity-") and name.endswith(".json"):
            target = "metadata/" + name
        if target:
            new = folder / target
            if new.exists() or old.is_symlink() or new.resolve() != folder.resolve() / target:
                raise FileExistsError(f"无法安全迁移记忆文件 {old} → {new}")
            moves.append((old, new))
    for name in ("core", "long_term", "raw", "trees", "metadata"):
        (folder / name).mkdir(exist_ok=True)
    for old, new in moves:
        old.rename(new)
