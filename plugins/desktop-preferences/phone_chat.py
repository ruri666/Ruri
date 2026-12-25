"""Bounded, read-only Android QQ/WeChat UI sampling over an authorized ADB connection."""
import re
import subprocess
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

PACKAGES = {'qq': 'com.tencent.mobileqq', 'wechat': 'com.tencent.mm'}
LAUNCHERS = {'qq': 'com.tencent.mobileqq/.activity.SplashActivity', 'wechat': 'com.tencent.mm/.ui.LauncherUI'}


def bounds(node):
    match = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', node.get('bounds', ''))
    return tuple(map(int, match.groups())) if match else None


def is_message_time(node):
    return re.search(r'timestamp|message.?time|消息时间',
                     node.get('resource-id', '') + ' ' + node.get('content-desc', ''), re.I)


def message_time(value, as_of, zone):
    local = as_of.astimezone(zone) if zone else as_of
    relative = re.fullmatch(r'(今天|昨天)?\s*(\d{1,2}):(\d{2})', value)
    if relative and zone and int(relative[2]) < 24 and int(relative[3]) < 60:
        day = local - timedelta(days=relative[1] == '昨天')
        return day.replace(hour=int(relative[2]), minute=int(relative[3]), second=0, microsecond=0)
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?', value):
        return None
    timestamp = datetime.fromisoformat(value)
    return timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=zone) if zone else None


def android_chat_type(root, title):
    labels = []
    for node in root.iter('node'):
        resource = node.get('resource-id', '').lower()
        if re.search(r'title|toolbar|actionbar|chat_info|chatting_info|header', resource):
            labels.extend([node.get('text', ''), node.get('content-desc', '')])
    if not any(re.sub(r'\s*[（(]\d+[）)]$', '', label) == title or label == title for label in labels):
        return 'unknown'
    if any(re.search(r'[（(]\d+[）)]$', label) or label in ('群公告', '群资料', '群聊信息', '群成员') for label in labels):
        return 'group'
    if title in labels and any(label in ('好友资料', '个人资料', '私聊', '发起群聊', '查看好友资料') for label in labels):
        return 'private'
    return 'unknown'


def parse_android_chat(xml, app, *, screen='auto', deep_personal_reading=False, limit=10,
                       excerpt_chars=120, max_total_chars=1600, chat_policy=None, device_zone=None):
    from evidence import clean
    if app not in PACKAGES or screen not in ('auto', 'conversations', 'messages'):
        raise ValueError('Select qq/wechat and conversations/messages.')
    if type(deep_personal_reading) is not bool or type(limit) is not int or limit < 0 or not 20 <= excerpt_chars <= 160 or not 20 <= max_total_chars <= max(3200, limit * excerpt_chars):
        raise ValueError('Invalid collection settings or budgets.')
    if len(xml.encode('utf-8')) > 2 * 1024 * 1024:
        raise ValueError('Android UI hierarchy exceeds 2 MiB.')
    root = ET.fromstring(xml)
    nodes = list(root.iter('node'))
    selected = [node for node in nodes if node.get('package') == PACKAGES[app]]
    if not selected:
        return {'status': 'needs_open_client', 'items': []}
    if len(selected) == 1 and selected[0].get('bounds') == '[0,0][0,0]':
        return {'status': 'no_accessible_content', 'items': []}
    parents = {child: parent for parent in root.iter() for child in parent}
    lists = [node for node in selected if re.search(r'ListView|RecyclerView', node.get('class', '')) and
             (re.search(r'conversation|session|会话|聊天列表|群聊列表', node.get('resource-id', '') + ' ' + node.get('content-desc', ''), re.I)
              or (app == 'qq' and node.get('resource-id') == 'com.tencent.mobileqq:id/oc3'))]
    if chat_policy and not chat_policy['enabled']:
        screen = 'conversations'
    if screen == 'auto':
        if lists:
            screen = 'conversations'
        else:
            height = max((bounds(node)[3] for node in selected if bounds(node)), default=0)
            composer = any('EditText' in node.get('class', '') and bounds(node) and bounds(node)[1] > height / 2 for node in selected)
            if not composer:
                return {'status': 'unsupported_layout', 'items': []}
            screen = 'messages'
    items, seen = [], set()
    remaining = max_total_chars
    if screen == 'conversations':
        if not lists:
            return {'status': 'unsupported_layout', 'items': []}
        for container in lists:
            for row in container:
                if app == 'qq' and container.get('resource-id') == 'com.tencent.mobileqq:id/oc3':
                    title = row.find(".//node[@resource-id='com.tencent.mobileqq:id/aua']")
                    if title is None:
                        continue
                    raw, separator, _ = title.get('content-desc', '').partition(', ,')
                    if not separator:
                        continue
                else:
                    title = next((node for node in row.iter('node') if node.get('text', '').strip()), None)
                    raw = title.get('text') if title is not None else ''
                if title is None:
                    continue
                name = clean(raw, excerpt_chars if limit == 0 else min(excerpt_chars, remaining))
                if not name or name in seen:
                    continue
                chat_type = 'group' if re.search(r'[（(]\d+[）)]$', name) or any(
                    child.get('content-desc') in ('群聊', '群头像', '群聊头像') for child in row.iter('node')
                ) else 'unknown'
                items.append({'kind': 'conversation-topic', 'name': name, 'node': nodes.index(title), 'chat_type': chat_type})
                seen.add(name)
                remaining -= len(name)
                if limit and (len(items) == limit or remaining <= 0):
                    return {'status': 'sampled', 'items': items}
    else:
        cutoff = datetime.fromisoformat(chat_policy['cutoff']) if chat_policy else None
        as_of = datetime.fromisoformat(chat_policy['as_of']) if chat_policy else None
        dimensions = [bounds(node) for node in selected if bounds(node)]
        width = max((value[2] for value in dimensions), default=0)
        avatars = [node for node in selected if re.search(r'头像$', node.get('content-desc', '')) and bounds(node)]
        for avatar in avatars:
            location = bounds(avatar)
            center = (location[0] + location[2]) / 2
            speaker = 'other' if center < width / 3 else 'self' if center > width * 2 / 3 else None
            allowed = (chat_policy or {}).get('speaker', 'both' if deep_personal_reading else 'other')
            if not speaker or allowed not in (speaker, 'both'):
                continue
            row = parents.get(avatar)
            while row is not None and row is not root:
                descendants = list(row.iter('node'))
                if sum(node in avatars for node in descendants) > 1:
                    break
                texts = [node for node in descendants if node.get('text', '').strip() and
                         'TextView' in node.get('class', '') and not is_message_time(node)]
                if texts:
                    if not any(re.search(r'引用|转发|reply|forward', node.get('content-desc', '') + ' ' + node.get('resource-id', ''), re.I) for node in descendants):
                        text = texts[-1]
                        timestamp = None
                        if chat_policy:
                            for node in descendants:
                                if not is_message_time(node):
                                    continue
                                timestamp = message_time(node.get('text') or node.get('content-desc', ''), as_of, device_zone)
                                if timestamp:
                                    break
                            if not timestamp or not cutoff <= timestamp <= as_of:
                                break
                        index = nodes.index(text)
                        excerpt = clean(text.get('text'), min(excerpt_chars, remaining))
                        if excerpt and index not in seen:
                            items.append({'kind': 'user-message' if speaker == 'self' else 'conversation-context',
                                          'name': '本人发言' if speaker == 'self' else '对话中的他人发言',
                                          'speaker': speaker, 'excerpt': excerpt, 'node': index,
                                          **({'message_at': timestamp.isoformat()} if timestamp else {})})
                            seen.add(index)
                            remaining -= len(excerpt)
                    break
                row = parents.get(row)
            if len(items) == limit or remaining <= 0:
                break
    status = 'sampled' if items else 'message_dates_unavailable' if chat_policy and screen == 'messages' and avatars else 'unsupported_layout'
    return {'status': status, 'items': items}


def capture_android_chat(adb, serial, app, *, open_app=False, **options):
    from evidence import record
    if not re.fullmatch(r'[A-Za-z0-9._:-]+', serial):
        raise ValueError('Invalid Android device identifier.')
    def run(*arguments):
        return subprocess.run([adb, '-s', serial, *arguments], capture_output=True, encoding='utf-8', errors='replace', timeout=30, check=True).stdout
    try:
        state = run('get-state').strip()
    except subprocess.SubprocessError as error:
        raise ValueError('Android device is offline, missing or unauthorized. Unlock the phone and allow USB debugging.') from error
    if state != 'device':
        raise ValueError('Android device must be online and authorized.')
    if open_app:
        run('shell', 'am', 'start', '-W', '-n', LAUNCHERS[app])
    policy = options.get('chat_policy') or {}
    if policy.get('enabled'):
        try:
            options['device_zone'] = ZoneInfo(run('shell', 'getprop', 'persist.sys.timezone').strip())
        except (ZoneInfoNotFoundError, ValueError, subprocess.SubprocessError):
            options['device_zone'] = None
    temporary = '/data/local/tmp/codex-preference-ui-' + uuid.uuid4().hex + '.xml'
    def snapshot():
        try:
            run('shell', 'uiautomator', 'dump', temporary)
            return run('exec-out', 'cat', temporary)
        finally:
            run('shell', 'rm', '-f', temporary)

    xml = snapshot()
    messages_read = 0
    if open_app:
        title_options = {**options, 'screen': 'conversations', 'limit': policy.get('conversations', 10)}
        parsed = parse_android_chat(xml, app, **title_options)
        scopes = policy.get('scopes') or {
            'private': {**policy, 'count': -1},
            'group': {'count': -1, 'enabled': False},
        }
        counts = {'private': 0, 'group': 0}
        classify = any(scope['count'] >= 0 for scope in scopes.values())
        opened = verified = unknown = 0

        def full(kind):
            return 0 <= scopes[kind]['count'] <= counts[kind]

        original_topics = parsed['items']
        parsed['items'] = []
        for topic in original_topics:
            if all(full(kind) for kind in scopes):
                break
            kind = topic['chat_type']
            if kind in scopes and full(kind):
                continue
            needs_pane = (policy.get('enabled') or classify) if kind == 'unknown' else scopes[kind]['enabled']
            pane = None
            if needs_pane and not 0 <= policy.get('open_count', -1) <= opened:
                visible = parse_android_chat(xml, app, **title_options)
                row = next((item for item in visible['items'] if item['name'] == topic['name']), None)
                if row is None:
                    continue
                target = bounds(list(ET.fromstring(xml).iter('node'))[row['node']])
                if not target or target[0] == target[2] or target[1] == target[3]:
                    continue
                x1, y1, x2, y2 = target
                run('shell', 'input', 'tap', str((x1 + x2) // 2), str((y1 + y2) // 2))
                opened += 1
                pane = snapshot()
                state = parse_android_chat(pane, app, **title_options)['status']
                if state == 'sampled':
                    xml = pane
                    continue
                if state in ('needs_open_client', 'no_accessible_content'):
                    break
                detected = android_chat_type(ET.fromstring(pane), topic['name'])
                kind = detected if kind in ('unknown', detected) else 'unknown'
                verified += int(kind != 'unknown')
                run('shell', 'input', 'keyevent', 'KEYCODE_BACK')
                xml = snapshot()
            if kind == 'unknown':
                unknown += 1
                if not classify:
                    parsed['items'].append(topic)
                continue
            if full(kind):
                continue
            counts[kind] += 1
            parsed['items'].append({**topic, 'chat_type': kind})
            scope = scopes[kind]
            if pane and scope.get('enabled'):
                content = parse_android_chat(pane, app, **{**options, 'screen': 'messages', 'chat_policy': scope,
                    'limit': scope['messages'], 'max_total_chars': scope['messages'] * options.get('excerpt_chars', 120)})
                parsed['items'].extend({**item, 'conversation': topic['name'], 'chat_type': kind} for item in content['items'])
                messages_read += len(content['items'])
    else:
        parsed = parse_android_chat(xml, app, **options)
        messages_read = sum(item['kind'] != 'conversation-topic' for item in parsed['items'])
    observed_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    observations = []
    for item in parsed['items']:
        detail = {key: value for key, value in item.items() if key not in ('kind', 'name', 'node')}
        observations.append(record(item['kind'], item['name'], f'android-ui {app} node={item["node"]}', observed_at=observed_at, **detail))
    return {'schema': 'preference-evidence/v1', 'platform': 'android', 'acquisition': 'live-client-uiautomator',
            'app': app, 'screen': options.get('screen', 'conversations'), 'status': parsed['status'],
            'deep_personal_reading': options.get('deep_personal_reading', False),
            **({'opened': opened, 'verified': verified, 'unknown': unknown} if open_app else {}),
            'identity_basis': 'explicit-screen-selection-and-avatar-position',
            'observed_at': observed_at, 'observations': observations,
            **({'body_status': 'sampled' if messages_read else 'no_eligible_dated_messages'} if policy.get('enabled') else {}),
            'coverage': 'Titles and loaded messages from visible conversation rows.'}


def add_phone_command(commands):
    parser = commands.add_parser('phone-chat', help='Read the foreground Android QQ/WeChat UI without chat exports')
    parser.add_argument('--app', choices=tuple(PACKAGES), required=True)
    parser.add_argument('--device', required=True)
    parser.add_argument('--adb', default='adb')
    parser.add_argument('--screen', choices=('auto', 'conversations', 'messages'), default='auto')
    parser.add_argument('--deep-personal-reading', choices=('on', 'off'))
    parser.add_argument('--settings')
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--excerpt-chars', type=int, default=120)
    parser.add_argument('--max-total-chars', type=int, default=1600)
    parser.add_argument('--output', required=True)


def phone_command(args):
    import json
    from pathlib import Path
    from chat_settings import read_settings, chat_policy
    settings = read_settings(args.settings)
    deep = settings['deep_personal_reading'] if args.deep_personal_reading is None else args.deep_personal_reading == 'on'
    options = {'screen': args.screen, 'deep_personal_reading': deep, 'limit': args.limit,
               'excerpt_chars': args.excerpt_chars, 'max_total_chars': args.max_total_chars,
               'chat_policy': chat_policy(settings)}
    # Check malformed options before accessing the phone.
    parse_android_chat('<hierarchy/>', args.app, **options)
    output = Path(args.output)
    if output.exists():
        raise ValueError('Evidence output already exists. Select a new file.')
    report = capture_android_chat(args.adb, args.device, args.app, **options)
    with output.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    return {'path': str(output.resolve()), 'status': report['status'], 'count': len(report['observations']),
            'deep_personal_reading': deep, 'next': 'Review this evidence and use --evidence with the existing preview/save workflow.'}
