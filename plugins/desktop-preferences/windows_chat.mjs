/** Loopback page capture bridge for already open Windows chat clients. */
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { collectWorkflowChats } from './workflow.mjs';

const script = fileURLToPath(new URL('./windows_chat.ps1', import.meta.url));
const accessibility = fileURLToPath(new URL('./windows_accessibility.py', import.meta.url));
const exec = promisify(execFile);
const python = process.argv[3] || 'python';
const options = { timeout: 18000, maxBuffer: 8_000_000, windowsHide: true };

async function windowAction(action, id) {
  const { stdout } = await exec('powershell.exe', [
    '-NoProfile', '-NonInteractive', '-File', script, '-Action', action,
    ...(id === undefined ? [] : ['-WindowId', String(id)]),
  ], options);
  return stdout;
}

async function accessibilityAction(action, window, row, name) {
  const pending = exec(python, [
    '-X', 'utf8', accessibility, action, String(window.id),
    ...(row === undefined ? [] : [String(row)]),
  ], options);
  pending.child.stdin.on('error', () => {});
  pending.child.stdin.end(name);
  let stdout;
  try {
    ({ stdout } = await pending);
  } catch (error) {
    throw new Error(/No module named 'comtypes'/.test(error.stderr) ? 'desktop_dependency_missing' : 'desktop_access_failed');
  }
  return action === 'tree' ? stdout : JSON.parse(stdout);
}

const adapter = {
  list_windows: async () => JSON.parse(await windowAction('list')),
  list_apps: async () => [],
  get_window: async ({ id, app }) => {
    const windows = await adapter.list_windows();
    const window = windows.find(item => item.id === id && item.app === app);
    if (!window) throw new Error('Chat window is no longer available');
    return window;
  },
  activate_window: async ({ window }) => {
    await windowAction('activate', window.id);
    await new Promise(resolve => setTimeout(resolve, 500));
  },
  get_window_state: async ({ window }) => {
    if (window.minimized) throw new Error('window is minimized');
    return { window, accessibility: { tree: await accessibilityAction('tree', window) } };
  },
  open_conversation: async ({ window, row, name }) => accessibilityAction('open', window, row, name),
  scroll_conversations: async ({ window }) => accessibilityAction('scroll', window),
  reset_conversations: async ({ window }) => accessibilityAction('reset', window),
};

if (!process.argv[2]) throw new Error('Missing preference run directory');
await collectWorkflowChats(adapter, process.argv[2]);
