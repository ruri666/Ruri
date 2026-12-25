"""Shared desktop/phone preference collection settings."""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

SOURCES = ('software', 'settings', 'chrome', 'edge', 'qq', 'wechat',
           'android.apps', 'android.qq', 'android.wechat', 'ios.apps', 'ios.qq', 'ios.wechat')
CHAT_MINUTES = (60, 1440, 10080, 43200)
CHAT_SOURCES = ('qq', 'wechat', 'android.qq', 'android.wechat', 'ios.qq', 'ios.wechat')
APP_SOURCES = ('software', 'android.apps', 'ios.apps')
BROWSERS = ('chrome', 'edge')
DEFAULTS = {'schema': 'preference-settings/v1', 'deep_personal_reading': False,
            'sources': [], 'chat_content': False, 'chat_minutes': 1440, 'model': '',
            'source_options': {}, 'model_budget': 7200, 'interval_minutes': 0}


def source_options(settings, source):
    if source in CHAT_SOURCES:
        defaults = {'open_count': -1, 'private_count': -1, 'group_count': -1, 'group_messages': 0,
                    'group_minutes': settings['chat_minutes'], 'group_speaker': 'self', 'messages': 10 if settings['chat_content'] else 0,
                    'minutes': settings['chat_minutes'], 'speaker': 'both' if settings['deep_personal_reading'] else 'other'}
    elif source in APP_SOURCES:
        defaults = {'days': 0}
    else:
        defaults = {'limit': 20}
    overrides = settings.get('source_options', {}).get(source, {})
    return {**defaults, **{key: item for key, item in overrides.items() if key != 'conversations'}}


def chat_policy(settings, now=None, *, source=None):
    now = now or datetime.now(timezone.utc)
    options = source_options(settings, source or 'qq')
    if source is None:
        options = source_options({**settings, 'source_options': {}}, 'qq')
    scopes = {}
    for kind, prefix in (('private', ''), ('group', 'group_')):
        minutes = options[prefix + 'minutes']
        count = options[kind + '_count']
        messages = options[prefix + 'messages']
        scopes[kind] = dict(count=count, messages=messages, speaker=options[prefix + 'speaker'],
                            minutes=minutes, enabled=count != 0 and messages > 0, as_of=now.isoformat(),
                            cutoff=(now - timedelta(minutes=minutes)).isoformat())
    return {**scopes['private'], 'open_count': options['open_count'], 'conversations': 0, 'scopes': scopes,
            'enabled': any(scope['enabled'] for scope in scopes.values())}


def reads_self(policy):
    return any(scope['enabled'] and scope['speaker'] != 'other' for scope in policy['scopes'].values())


def settings_path(path=None):
    return Path(path) if path else Path.home() / '.artificial-life' / 'preference-settings.json'


def read_settings(path=None):
    target = settings_path(path)
    if not target.exists():
        return {**DEFAULTS, 'sources': []}
    value = json.loads(target.read_text(encoding='utf-8'))
    if not isinstance(value, dict) or value.get('schema') != 'preference-settings/v1' or type(value.get('deep_personal_reading')) is not bool:
        raise ValueError('Invalid preference settings.')
    return {**value, **validate_scope({key: value.get(key, default) for key, default in DEFAULTS.items() if key != 'schema'})}


def validate_scope(value):
    scope_fields = {'sources', 'chat_content', 'chat_minutes', 'deep_personal_reading'}
    if not isinstance(value, dict) or not scope_fields <= value.keys() or value.keys() - (DEFAULTS.keys() - {'schema'}):
        raise ValueError('设置字段不完整。')
    sources = value['sources']
    if not isinstance(sources, list) or len(sources) > len(SOURCES) or any(not isinstance(source, str) or source not in SOURCES for source in sources):
        raise ValueError('请选择支持的信息来源。')
    if type(value['chat_content']) is not bool or type(value['deep_personal_reading']) is not bool:
        raise ValueError('聊天正文与本人消息选项必须为开关值。')
    if type(value['chat_minutes']) is not int or value['chat_minutes'] not in CHAT_MINUTES:
        raise ValueError('请选择有效的聊天回看时长。')
    model = value.get('model', '')
    if not isinstance(model, str) or (model and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', model)):
        raise ValueError('模型 ID 格式无效。')
    if type(value.get('model_budget', 7200)) is not int or value.get('model_budget', 7200) not in (7200, 24000, 60000):
        raise ValueError('请选择有效的整理范围。')
    interval = value.get('interval_minutes', 0)
    if type(interval) is not int or not 0 <= interval <= 525600:
        raise ValueError('定时采集间隔须为 1 到 525600 分钟，0 表示关闭。')
    if interval and not sources:
        raise ValueError('启用定时采集前请至少勾选一个来源。')
    options = value.get('source_options', {})
    if not isinstance(options, dict):
        raise ValueError('来源设置格式无效。')
    for source, fields in options.items():
        if source in CHAT_SOURCES:
            choices = {'conversations': range(1, 21), 'open_count': range(-1, 2**53), 'private_count': range(-1, 2**53), 'group_count': range(-1, 2**53),
                       'messages': range(2**53), 'group_messages': range(2**53),
                       'group_minutes': CHAT_MINUTES, 'group_speaker': ('self', 'other', 'both'), 'minutes': CHAT_MINUTES,
                       'speaker': ('self', 'other', 'both')}
        elif source in APP_SOURCES:
            choices = {'days': (0, 7, 30, 90)}
        elif source in BROWSERS:
            choices = {'limit': (20, 50, 100, 250)}
        else:
            raise ValueError('未知的来源设置。')
        if not isinstance(fields, dict) or any(key not in choices or type(item) is not (str if key in ('speaker', 'group_speaker') else int)
                                               or item not in choices[key] for key, item in fields.items()):
            raise ValueError('请选择有效的采集范围。')
    return {**value, 'sources': list(dict.fromkeys(sources))}


def update_settings(enabled, path=None):
    if type(enabled) is not bool:
        raise ValueError('deep_personal_reading must be boolean.')
    return write_settings({'deep_personal_reading': enabled}, path)


def write_settings(changes, path=None):
    target = settings_path(path)
    value = {**read_settings(target), **changes}
    value.update(validate_scope({key: value[key] for key in DEFAULTS if key != 'schema'}))
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile('w', encoding='utf-8', dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return value
