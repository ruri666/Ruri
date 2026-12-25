"""Loopback settings panel and read-only Android diagnostics."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import socket
import subprocess
import os
import threading
import time
from urllib.parse import urlsplit
import webbrowser
import xml.etree.ElementTree as ET

from chat_settings import reads_self, read_settings, settings_path, validate_scope, write_settings, chat_policy
from phone_chat import PACKAGES, capture_android_chat
from preferences import workspace_writer
from workflow import adb_inventory, discover_target
from page_run import model_options, run_from_page

ASSETS = Path(__file__).resolve().parent
STATIC = {'/settings.css': ('settings.css', 'text/css'), '/settings.js': ('settings.js', 'text/javascript')}


def android_status():
    adb, devices = adb_inventory()
    for device in devices:
        if device['state'] != 'device':
            continue
        try:
            result = subprocess.run([adb, '-s', device['serial'], 'shell', 'pm', 'list', 'packages'],
                                    capture_output=True, encoding='utf-8', timeout=8, check=True)
            packages = set(result.stdout.splitlines())
            device['apps'] = [app for app, package in PACKAGES.items() if f'package:{package}' in packages]
        except (OSError, subprocess.SubprocessError):
            device['apps'] = None
    return adb, devices


def windows_usb_status():
    if os.name != 'nt':
        return None
    command = (
        '[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);'
        '$devices=@(Get-PnpDevice -PresentOnly | Where-Object {'
        '($_.Class -eq "WPD" -and $_.InstanceId -like "USB\\*") -or '
        '$_.Class -eq "AndroidUsbDeviceClass" -or $_.FriendlyName -match "ADB Interface|MTP USB"} | '
        'Select-Object Class,Status,FriendlyName); ConvertTo-Json -InputObject $devices -Compress'
    )
    try:
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                                capture_output=True, check=True, encoding='utf-8', timeout=8,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return json.loads(result.stdout)
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def create_settings_server(path=None, *, port=0, life_endpoint=None, life_root=None, codex=None, clock=time.time):
    token = secrets.token_urlsafe(24)
    job_lock = threading.Lock()
    schedule_lock = threading.Lock()
    stopping = threading.Event()
    job = {'state': 'idle'}
    endpoint = life_endpoint or os.environ.get('ARTIFICIAL_LIFE_CONNECT', 'http://127.0.0.1:8771')
    root = Path(life_root or os.environ.get('ARTIFICIAL_LIFE_ROOT', Path.home() / '.artificial-life/native'))

    def update_job(state, **details):
        with job_lock:
            job.clear()
            job.update(state=state, **details)

    def run_job(settings, expected_root, lease):
        try:
            result = run_from_page(settings, update_job, endpoint=endpoint, base=root, codex=codex,
                                   expected_root=expected_root)
            update_job('done', result=result)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, ET.ParseError) as error:
            update_job('error', error=str(error) if isinstance(error, ValueError) else '采集或写入失败，请检查来源与生命周期服务。')
        finally:
            lease.__exit__(None, None, None)

    def start_job(settings, schedule=None):
        with job_lock:
            if job['state'] in ('collecting', 'summarizing', 'writing'):
                return False
            target = settings_path(path).resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            lease = workspace_writer(target.parent, target.name + '.run.lock')
            try:
                lease.__enter__()
            except ValueError:
                return False
            try:
                if schedule:
                    if read_settings(path) != settings:
                        lease.__exit__(None, None, None)
                        return False
                    interval = settings['interval_minutes'] * 60
                    write_settings({'scheduled_run': {**schedule, 'due_at': clock() + interval}}, path)
            except BaseException:
                lease.__exit__(None, None, None)
                raise
            job.clear()
            job.update(state='collecting')
            try:
                threading.Thread(target=run_job, args=(settings, schedule['root'] if schedule else None, lease), daemon=True).start()
            except RuntimeError:
                lease.__exit__(None, None, None)
                job.update(state='error', error='无法启动采集工作线程。')
                raise
        return True

    def tick_schedule():
        with schedule_lock:
            settings = read_settings(path)
            schedule = settings.get('scheduled_run')
            if not settings['interval_minutes'] or not schedule or clock() < schedule['due_at']:
                return
            if discover_target(endpoint, root)['root'] == schedule['root']:
                start_job(settings, schedule)

    def schedule_loop():
        while not stopping.is_set():
            try:
                tick_schedule()
            except (OSError, ValueError):
                pass
            stopping.wait(5)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def send_body(self, status, body, media='application/json'):
            self.send_response(status)
            self.send_header('Content-Type', media + '; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', f"default-src 'self'; frame-ancestors {frame_parent}; form-action 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, status, value):
            self.send_body(status, json.dumps(value, ensure_ascii=False).encode())

        def dispatch(self):
            try:
                if self.headers.get('Host') != host:
                    self.send_json(403, {'error': '请用设置页提供的本机地址访问。'})
                    return
                route = urlsplit(self.path).path
                if self.command == 'GET':
                    if route == '/':
                        html = (ASSETS / 'settings.html').read_text(encoding='utf-8').replace('__SETTINGS_TOKEN__', token)
                        self.send_body(200, html.encode(), 'text/html')
                        return
                    if route in STATIC:
                        filename, media = STATIC[route]
                        self.send_body(200, (ASSETS / filename).read_bytes(), media)
                        return
                    if route == '/api/settings':
                        self.send_json(200, {**read_settings(path), 'chat_scope_version': 2})
                        return
                    if route == '/api/models':
                        self.send_json(200, model_options())
                        return
                    if route == '/api/run':
                        with job_lock:
                            current = dict(job)
                        current['next_run'] = (read_settings(path).get('scheduled_run') or {}).get('due_at')
                        self.send_json(200, current)
                        return
                    if route == '/memory':
                        memory = Path(discover_target(endpoint, root)['root']) / 'memory/core/user.md'
                        self.send_body(200, memory.read_bytes(), 'text/plain')
                        return
                    if route == '/report':
                        with job_lock:
                            report = job.get('result', {}).get('report')
                        if report:
                            self.send_body(200, Path(report).read_text(encoding='utf-8-sig').encode(), 'text/plain')
                            return
                elif self.command == 'POST' and route in ('/api/settings', '/api/run', '/api/android', '/api/android/probe'):
                    if self.headers.get('Origin') != address or self.headers.get('X-Settings-Token') != token:
                        self.send_json(403, {'error': '页面会话已失效，请刷新后重试。'})
                        return
                    length = int(self.headers.get('Content-Length', '0'))
                    if self.headers.get_content_type() != 'application/json' or not 0 < length <= 8192:
                        raise ValueError('请求格式无效。')
                    payload = json.loads(self.rfile.read(length))
                    if route == '/api/settings':
                        settings = validate_scope(payload)
                        with schedule_lock:
                            previous = read_settings(path)
                            interval = settings.get('interval_minutes', previous['interval_minutes'])
                            schedule = None
                            if interval:
                                target = discover_target(endpoint, root)['root']
                                saved = previous.get('scheduled_run') or {}
                                due = saved.get('due_at') if saved.get('root') == target and interval == previous['interval_minutes'] else None
                                schedule = {'root': target, 'due_at': due if due is not None else clock() + interval * 60}
                            self.send_json(200, write_settings({**settings, 'scheduled_run': schedule}, path))
                        return
                    if route == '/api/run':
                        settings = validate_scope(payload)
                        if not settings['sources']:
                            raise ValueError('请至少勾选一个信息来源。')
                        if not start_job(settings):
                            self.send_json(409, {'error': '已有采集正在进行。'})
                            return
                        self.send_json(202, {'state': 'collecting'})
                        return
                    adb, devices = android_status()
                    if route == '/api/android':
                        self.send_json(200, {'devices': devices, 'windows_usb': windows_usb_status()})
                        return
                    if not isinstance(payload, dict):
                        raise ValueError('请选择一台设备和一个客户端。')
                    app = payload.get('app')
                    device = next((item for item in devices if item['serial'] == payload.get('serial') and item['state'] == 'device'), None)
                    if not device or app not in PACKAGES:
                        raise ValueError('请选择一台已授权设备和一个客户端。')
                    if device['apps'] is not None and app not in device['apps']:
                        raise ValueError('所选设备未检测到该客户端。')
                    settings = validate_scope(payload['settings'])
                    source = f'android.{app}'
                    if source not in settings['sources']:
                        raise ValueError('请勾选对应的 Android 来源。')
                    policy = chat_policy(settings, source=source)
                    report = capture_android_chat(adb, device['serial'], app, open_app=True,
                                                  deep_personal_reading=reads_self(policy),
                                                  chat_policy=policy)
                    count = len(report['observations'])
                    conversations = sum(item['kind'] == 'conversation-topic' for item in report['observations'])
                    self.send_json(200, {'status': report['status'], 'count': count,
                                         'conversations': conversations, 'messages': count - conversations})
                    return
                self.send_json(404, {'error': '页面不存在。'})
            except (ValueError, OSError, subprocess.SubprocessError, ET.ParseError) as error:
                # ADB command failures may contain a device ID. UI needs only the error type.
                message = str(error) if isinstance(error, ValueError) else '设备或本机服务暂时不可用，请检查连接后重试。'
                self.send_json(400, {'error': message})

        do_GET = do_POST = dispatch

    class LocalServer(ThreadingHTTPServer):
        def service_actions(self):
            if not getattr(self, 'schedule_thread', None):
                self.schedule_thread = threading.Thread(target=schedule_loop, daemon=True)
                self.schedule_thread.start()

        def server_close(self):
            stopping.set()
            super().server_close()

        def server_bind(self):
            if os.name == 'nt':
                self.allow_reuse_address = False
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    server = LocalServer(('127.0.0.1', port), Handler)
    host = f'127.0.0.1:{server.server_port}'
    address = f'http://{host}'
    frame_parent = life_endpoint or "'none'"
    return server


def serve_settings(path=None, *, port=8767, open_browser=True):
    with create_settings_server(path, port=port) as server:
        address = f'http://127.0.0.1:{server.server_port}'
        print(address, flush=True)
        if open_browser:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
