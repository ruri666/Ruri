"""Two offline example plugin processes; no network or model calls.

JSON stdin: {arguments: {...}, input: <earlier plugin result or null>}.
JSON stdout is the only capability result. The catalog is deliberately tiny.
"""
import json
import sys

CATALOG = [
    {"id": "video-101", "title": "港口夜景与灯塔", "tags": "港口 夜景 灯塔 创作", "url": "fixture://videos/101"},
    {"id": "video-102", "title": "旧书店的一天", "tags": "书店 日常 创作", "url": "fixture://videos/102"},
    {"id": "video-103", "title": "雨夜港口声音", "tags": "港口 雨夜 声音 创作", "url": "fixture://videos/103"},
]


def main():
    request = json.load(sys.stdin)
    if sys.argv[1] == "search":
        query = request["arguments"]["query"]
        tokens = query.split()
        rows = [r for r in CATALOG if any(t in r["tags"] + r["title"] for t in tokens)]
        result = {"fixture": True, "query": query, "items": rows, "count": len(rows)}
    elif sys.argv[1] == "notes":
        source = request["input"]
        if not isinstance(source, dict) or not isinstance(source.get("items"), list):
            raise ValueError("notes requires a search result")
        result = {"fixture": True, "topic": request["arguments"]["topic"],
                  "source_ids": [r["id"] for r in source["items"]],
                  "notes": [{"title": r["title"], "source": r["url"]} for r in source["items"]]}
    else:
        raise ValueError("Unknown fixture capability")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    main()
