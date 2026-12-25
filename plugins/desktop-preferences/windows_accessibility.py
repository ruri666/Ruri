"""Read the native UI Automation tree and act only on the conversation list."""
import argparse
import ctypes
from ctypes import wintypes
import json
import re
import sys
import time
import unicodedata

from comtypes import COMError
from comtypes.client import CreateObject, GetModule


ROLES = {
    50000: '按钮', 50003: '组合框', 50004: '编辑', 50006: '图像', 50007: '列表项目',
    50008: '列表', 50020: '文本', 50021: '工具栏', 50025: '应用程序', 50026: '组',
    50030: '文档', 50032: '窗口', 50033: '窗格',
}
CONVERSATION_LIST = re.compile(r'^(会话列表|会话|聊天列表|Chats|Conversations)(?:\s|$)')


def collect(action, window_id, index, expected):
    uia = GetModule('UIAutomationCore.dll')
    automation = CreateObject(uia.CUIAutomation8, interface=uia.IUIAutomation)
    walker = automation.ControlViewWalker
    root = automation.ElementFromHandle(window_id)
    rows = []

    def pattern(element, name):
        try:
            value = element.GetCurrentPattern(getattr(uia, 'UIA_' + name + 'PatternId'))
            return value.QueryInterface(getattr(uia, 'IUIAutomation' + name + 'Pattern')) if value else None
        except COMError:
            return None

    def walk(element, depth, parent=None):
        name = re.sub(r'[\r\n\t]+', ' ', element.CurrentName or '').strip()[:500]
        role = ROLES.get(element.CurrentControlType, '控件')
        row = len(rows)
        rows.append((element, depth, role, name, parent))
        child = walker.GetFirstChildElement(element)
        while child and depth < 48:
            try:
                walk(child, depth + 1, row)
            except COMError:
                pass
            child = walker.GetNextSiblingElement(child)

    walk(root, 0)
    if action == 'tree' and root.CurrentClassName.startswith('Chrome_WidgetWin') and not any(
        role == '文档' for _, _, role, _, _ in rows
    ):
        # QQNT may publish its Chromium document asynchronously after native focus.
        try:
            root.SetFocus()
        except COMError:
            pass
        for delay in (0.5, 1, 2, 3):
            time.sleep(delay)
            rows.clear()
            walk(automation.ElementFromHandle(window_id), 0)
            if any(role == '文档' for _, _, role, _, _ in rows):
                break
    if action == 'tree':
        return '\n'.join('\t' * depth + f'{number} {role} {name}'.rstrip()
                         for number, (_, depth, role, name, _) in enumerate(rows))
    if action in ('scroll', 'reset'):
        for element, _, _, name, parent in rows:
            if not CONVERSATION_LIST.match(name):
                continue
            containers = (element, rows[parent][0]) if parent is not None else (element,)
            for container in containers:
                scroll = pattern(container, 'Scroll')
                if not scroll or not scroll.CurrentVerticallyScrollable:
                    continue
                if action == 'scroll' and scroll.CurrentVerticalScrollPercent < 100:
                    scroll.Scroll(uia.ScrollAmount_NoAmount, uia.ScrollAmount_LargeIncrement)
                    return True
                if action == 'reset' and scroll.CurrentVerticalScrollPercent > 0:
                    scroll.SetScrollPercent(-1, 0)
                    return True
        return False
    # Live unread badges can shift the row indexes between snapshots.
    matches = []
    for number, (_, depth, _, name, parent) in enumerate(rows):
        if parent is None or not CONVERSATION_LIST.match(rows[parent][3]):
            continue
        label = name
        if rows[parent][3].startswith('会话列表'):
            for _, level, role, value, _ in rows[number + 1:]:
                if level <= depth:
                    break
                if role == '文本' and value:
                    label = value
                    break
        normalized = ''.join(' ' if unicodedata.category(char)[0] in 'CZ' else char for char in label)
        if expected and normalized[:120].strip() == expected:
            matches.append(number)
    if len(matches) != 1:
        return False
    element, _, _, _, parent = rows[matches[0]]
    select = pattern(element, 'SelectionItem')
    invoke = pattern(element, 'Invoke')
    legacy = pattern(element, 'LegacyIAccessible')
    if select and rows[parent][3] == '会话':
        # WeChat's SelectionItem.Select only highlights the row. Deliver the
        # click to the verified client window without moving the system cursor.
        rect = element.CurrentBoundingRectangle
        bounds = rows[parent][0].CurrentBoundingRectangle
        top, bottom = max(rect.top, bounds.top), min(rect.bottom, bounds.bottom)
        if element.CurrentIsOffscreen or bottom - top < 12 or rect.right <= rect.left:
            return False
        point = wintypes.POINT((rect.left + rect.right) // 2, (top + bottom) // 2)
        user = ctypes.windll.user32
        if not user.ScreenToClient(window_id, ctypes.byref(point)):
            return False
        position = (point.y << 16) | (point.x & 0xffff)
        for message, flags in ((0x0201, 1), (0x0202, 0)):
            if not user.SendMessageTimeoutW(window_id, message, flags, position, 2, 1000, None):
                return False
    elif select:
        select.Select()
    elif invoke:
        invoke.Invoke()
    elif legacy and legacy.CurrentDefaultAction:
        legacy.DoDefaultAction()
    else:
        return False
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('tree', 'open', 'scroll', 'reset'))
    parser.add_argument('window', type=int)
    parser.add_argument('row', type=int, nargs='?', default=-1)
    args = parser.parse_args()
    label = sys.stdin.read(1000) if args.action == 'open' else ''
    result = collect(args.action, args.window, args.row, label)
    print(result if isinstance(result, str) else json.dumps(result))
