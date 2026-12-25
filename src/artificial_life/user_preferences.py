"""Reviewed preference imports through the workspace's existing writer."""
import hashlib
import json
import re

from .storage import atomic_write_json, read_json
from .memory_review import memory_path
from .exploration import settings
from datetime import datetime, timezone


def recent_items(root):
    path = memory_path(root, settings(root)["conversation_id"])
    return read_json(path, {}).get("entries", {}).get("recent", {})


def save_recent(root, entries):
    path = memory_path(root, settings(root)["conversation_id"])
    state = read_json(path, {})
    group = state.setdefault("entries", {}).setdefault("recent", {})
    changed = False
    for entry in entries:
        text = entry["text"]
        key = next((k for k, v in group.items() if v["text"] == text), text)
        old = group.get(key, {})
        refs = ["import:"+r for r in entry["sources"]]
        stamp = entry["observed"]
        if old and set(refs) == set(old["refs"]):
            continue
        if old and (any(r.startswith("manual:") for r in old["refs"]) or
                    stamp <= old.get("observed", old.get("updated", ""))):
            continue
        group[key] = dict(text=text, refs=refs, observed=stamp, updated=datetime.now(timezone.utc).isoformat())
        changed = True
    if changed:
        state.update(pending_daily=True, pending_weekly=True, recent_dirty=True)
        atomic_write_json(path, state)
    return changed


def concise_preference(text):
    text = re.sub(r'^(?:\[(?:推测，待确认|已确认)\]\s*)+', '', text)
    return re.sub(r'^用户(近期)?(?:可能|似乎)', r'用户\1', text)


def preference_lines(current):
    lines = []
    for line in current.splitlines():
        line = line.strip()
        if not line or re.fullmatch(r'\[[^\]]+\] Sources: memory/(?:raw/)?preference_imports/[0-9a-f]{64}\.json\.', line):
            continue
        line = line.removeprefix('- ')
        if line.startswith(('[推测，待确认]', '[已确认]')):
            line = concise_preference(line)
        lines.append(line)
    return list(dict.fromkeys(lines))


def preference_revision(lines):
    return hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode('utf-8')).hexdigest()


def review_preferences(agent, entries, review=None, *, apply=False, revision=None, expected_root=None):
    if expected_root is not None and str(agent.root.resolve()) != expected_root:
        raise ValueError('The active persona changed.')
    if revision is not None and (not apply or review is not None):
        raise ValueError('Preference integration requires a collection commit.')
    if not isinstance(entries, list) or not entries or (revision is None and len(entries) > 100):
        raise ValueError('entries must contain 1..100 preferences')
    normalized = []
    for entry in entries:
        if not isinstance(entry, dict) or not {'text', 'sources', 'status'} <= set(entry) or set(entry) - {'text', 'sources', 'status', 'category', 'detail', 'confidence', 'replaces', 'tier', 'observed'}:
            raise ValueError('Each entry requires text, sources and status; optional category, detail and confidence')
        wording, sources, status = entry['text'], entry['sources'], entry['status']
        if not isinstance(wording, str) or wording != wording.strip() or not 1 <= len(wording) <= 200 or not wording.isprintable():
            raise ValueError('Preference text must be one printable line of 1..200 characters')
        if status not in ('inferred', 'confirmed'):
            raise ValueError('status must be inferred or confirmed')
        if not isinstance(sources, list) or not 1 <= len(sources) <= 20:
            raise ValueError('Each preference needs 1..20 source references')
        if any(not isinstance(source, str) or not source.isprintable() or not 1 <= len(source) <= 2000 for source in sources):
            raise ValueError('Invalid source reference')
        item = {'text': wording, 'sources': list(dict.fromkeys(sources)), 'status': status}
        if 'replaces' in entry:
            replaces = entry['replaces']
            if revision is None or not isinstance(replaces, list) or any(not isinstance(old, str) for old in replaces):
                raise ValueError('Invalid preference replacement.')
            item['replaces'] = replaces
        for key, maximum in (('category', 80), ('detail', 2000)):
            if key in entry:
                value = entry[key]
                if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(not c.isprintable() and c != '\n' for c in value):
                    raise ValueError(f'Invalid preference {key}')
                item[key] = value.strip()
        if 'confidence' in entry:
            if entry['confidence'] not in ('low', 'medium', 'high'):
                raise ValueError('confidence must be low, medium or high')
            item['confidence'] = entry['confidence']
        if entry.get("tier") == "recent":
            if revision is None or entry.get("replaces"):
                raise ValueError("Recent evidence cannot replace a core preference")
            stamp = datetime.fromisoformat(entry.get("observed", ""))
            if stamp.tzinfo is None:
                raise ValueError("Missing observation timezone")
            item.update(tier="recent", observed=stamp.astimezone(timezone.utc).isoformat())
        elif entry.get("tier", "stable") != "stable":
            raise ValueError("Unknown preference tier")
        normalized.append(item)
    if len({entry['text'] for entry in normalized}) != len(normalized):
        raise ValueError('Duplicate preference text')
    path = agent.user_core.path
    original = path.read_bytes() if not apply else b''
    sections = agent.user_core.read()
    current = sections['Stable Preferences']
    existing = preference_lines(current)
    if revision is not None:
        recent = [e for e in normalized if e.get("tier") == "recent"]
        normalized = [e for e in normalized if e.get("tier") != "recent"]
        removed = [old for entry in normalized for old in entry.get('replaces', [])]
        if len(removed) != len(set(removed)):
            raise ValueError('A preference can only be replaced once per run.')
        updates = {old: concise_preference(entry['text']) for entry in normalized for old in entry.get('replaces', [])}
        texts = list(dict.fromkeys(concise_preference(entry['text']) for entry in normalized))
        if not all(texts):
            raise ValueError('Empty preference after normalization.')
        result = {'root': str(agent.root.resolve()), 'path': str(path.resolve()), 'section': 'Stable Preferences',
                  'saved': False, 'preferences': texts, 'removed': [old for old in removed if old not in texts]}
        if revision != preference_revision(existing):
            if all(text in existing for text in texts) and not set(result['removed']).intersection(existing):
                if recent:
                    result["recent"] = [e["text"] for e in recent]
                    result["saved"] = save_recent(agent.root, recent)
                return result
            raise ValueError('Stable preferences changed during collection. Run the collection again.')
        if not set(removed) <= set(existing):
            raise ValueError('A replacement refers to an unknown stable preference.')
        revised = [updates.get(old, old) for old in existing]
        added = [text for text in texts if text not in revised]
        new_lines = list(dict.fromkeys([*added, *revised]))
        if recent:
            result["recent"] = [e["text"] for e in recent]
            result["saved"] = save_recent(agent.root, recent)
        if new_lines != existing:
            sections['Stable Preferences'] = '\n'.join(f'- {line}' for line in new_lines)
            agent.user_core.write(sections)
            result['saved'] = True
        return result
    texts = [concise_preference(entry['text']) if apply else entry['text'] for entry in normalized]
    texts = list(dict.fromkeys(text for text in texts if text))
    added = [text for text in texts if text not in existing]
    concise = '\n'.join(f'- {line}' for line in [*added, *existing])
    result = {'root': str(agent.root.resolve()), 'path': str(path.resolve()), 'section': 'Stable Preferences',
              'saved': False}
    if apply:
        if concise != current:
            sections['Stable Preferences'] = concise
            agent.user_core.write(sections)
        return {**result, 'saved': concise != current, 'preferences': texts}

    encoded = json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode('utf-8')
    if len(encoded) > 400000:
        raise ValueError('Preference import exceeds 400000 bytes')
    bundle_id = hashlib.sha256(encoded).hexdigest()
    source_ref = f'memory/raw/preference_imports/{bundle_id}.json'
    digest = hashlib.sha256(original + str(agent.root.resolve()).encode('utf-8') + encoded).hexdigest()
    result.update(review=digest, source_ref=source_ref, additions=[entry for entry in normalized if entry['text'] in added])
    if review is None:
        return result
    bundle = agent.root / source_ref
    if concise == current and bundle.is_file():
        return result
    if review != digest:
        raise ValueError('Memory or proposed preferences changed. Preview again.')
    atomic_write_json(bundle, {'schema': 'preference-import/v1', 'entries': normalized})
    if concise != current:
        sections['Stable Preferences'] = concise
        agent.user_core.write(sections)
    return {**result, 'saved': True}


def get_preferences(agent, query='', offset=0, limit=10):
    if not isinstance(query, str) or len(query) > 200 or type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError('Expected query <=200 characters, offset >=0 and limit 1..20')
    current = agent.user_core.read()['Stable Preferences']
    entries = [{'text': line, 'source_ref': 'memory/core/user.md#Stable Preferences'}
               for line in preference_lines(current) if query.casefold() in line.casefold()]
    page = entries[offset:offset+limit]
    return {'root': str(agent.root.resolve()), 'query': query, 'total': len(entries), 'offset': offset,
            'entries': page, 'next_offset': offset+len(page) if offset+len(page) < len(entries) else None}


def read_import(root, identifier):
    if not re.fullmatch(r'[0-9a-f]{64}', identifier):
        raise ValueError('Invalid preference bundle ID')
    reference = f'memory/raw/preference_imports/{identifier}.json'
    path = root / reference
    if path.resolve() != root.resolve() / reference:
        raise ValueError('Preference bundle must remain within the selected workspace')
    document = json.loads(path.read_text(encoding='utf-8'))
    values = document['entries']
    digest = hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    if document.get('schema') != 'preference-import/v1' or digest != identifier:
        raise ValueError('Preference bundle integrity check failed')
    return values
