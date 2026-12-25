const form = document.querySelector('#settings');
const save = form.querySelector('[type=submit]');
const start = document.querySelector('#start-run');
const model = document.querySelector('#model');
const budget = document.querySelector('#model-budget');
const scheduleEnabled = document.querySelector('#schedule-enabled');
const interval = document.querySelector('#schedule-interval');
const frequency = document.querySelector('#schedule-frequency');
const nextRun = document.querySelector('#schedule-next');
const saveStatus = document.querySelector('#save-status');
const refresh = document.querySelector('#refresh');
const device = document.querySelector('#device');
const app = document.querySelector('#app');
const probe = document.querySelector('#probe');
const probeStatus = document.querySelector('#probe-status');
const token = document.querySelector('meta[name=settings-token]').content;

async function api(path, payload) {
  const response = await fetch(path, payload === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-Settings-Token': token},
    body: JSON.stringify(payload),
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error);
  return value;
}

function status(element, message, error = false) {
  element.textContent = message;
  element.classList.toggle('error', error);
}

const sourceControls = new Map();
let legacy = {};
let pollTimer;

function toggleSchedule() {
  frequency.hidden = !scheduleEnabled.checked;
  interval.disabled = !scheduleEnabled.checked;
}
scheduleEnabled.addEventListener('change', toggleSchedule);

function showSchedule(due) {
  nextRun.textContent = due ? '下次计划运行 ' + new Intl.DateTimeFormat('zh-CN', {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Taipei',
  }).format(new Date(due * 1000)) : '';
}
for (const input of form.querySelectorAll('[name=source]')) {
  if (input.value === 'settings') continue;
  const kind = /^(software|android\.apps)$/.test(input.value) ? 'app'
    : /^(chrome|edge)$/.test(input.value) ? 'browser' : 'conversation';
  const controls = document.createElement('div');
  controls.className = 'source-options';
  controls.setAttribute('role', 'group');
  controls.setAttribute('aria-label', input.parentElement.textContent.trim() + '读取深度');
  controls.append(document.querySelector('#' + kind + '-options').content.cloneNode(true));
  input.parentElement.after(controls);
  const personal = controls.querySelector('[data-scope]');
  if (personal) {
    const group = personal.cloneNode(true);
    personal.querySelector('h3').textContent = '私聊';
    personal.querySelector('[data-option=count]').dataset.option = 'private_count';
    group.querySelector('h3').textContent = '群聊';
    for (const field of group.querySelectorAll('[data-option]')) field.dataset.option = 'group_' + field.dataset.option;
    controls.append(group);
  }
  function toggle() {
    controls.hidden = !input.checked;
    for (const field of controls.querySelectorAll('input, select')) {
      const scope = field.closest('[data-scope]');
      const count = scope?.querySelector('[data-option$="_count"]');
      const messages = scope?.querySelector('[data-option$="messages"]');
      field.disabled = !input.checked || Boolean(scope && field !== count &&
        (count.value === '0' || (field !== messages && messages.value === '0')));
    }
  }
  input.addEventListener('change', toggle);
  controls.addEventListener('input', toggle);
  sourceControls.set(input.value, {controls, toggle});
}

function applySettings(settings) {
  for (const input of form.querySelectorAll('[name=source]')) input.checked = settings.sources.includes(input.value);
  legacy = {chat_content: settings.chat_content, deep_personal_reading: settings.deep_personal_reading, chat_minutes: settings.chat_minutes};
  for (const [source, {controls, toggle}] of sourceControls) {
    const options = {open_count: -1, private_count: -1, group_count: -1, group_messages: 0,
      group_minutes: settings.chat_minutes, group_speaker: 'self', days: 0, limit: 20, messages: settings.chat_content ? 10 : 0,
      minutes: settings.chat_minutes, speaker: settings.deep_personal_reading ? 'both' : 'other',
      ...settings.source_options?.[source]};
    for (const field of controls.querySelectorAll('[data-option]')) {
      const key = field.dataset.option;
      field.value = options[key] === -1 ? '' : options[key];
    }
    toggle();
  }
  model.value = settings.model ?? '';
  budget.value = settings.model_budget ?? 7200;
  scheduleEnabled.checked = Boolean(settings.interval_minutes);
  interval.value = settings.interval_minutes || 60;
  toggleSchedule();
  showSchedule(settings.scheduled_run?.due_at);
}

try {
  const [settings, catalog] = await Promise.all([
    api('/api/settings'), api('/api/models').catch(() => ({models: [], recommended: ''})),
  ]);
  if (!Object.hasOwn(settings, 'chat_scope_version')) {
    throw new Error('请重启人工生命或独立偏好设置服务，再刷新页面以加载分开设置私聊和群聊的版本。');
  }
  applySettings(settings);
  document.querySelector('#available-models').replaceChildren(
    new Option("跟随 C（含外部 API）", "follow-C"),
    ...catalog.models.map(item => new Option(item.name, item.id)),
  );
  if (!model.value) model.placeholder = '跟随 Codex 记忆模型 C';
  model.dataset.recommended = catalog.recommended;
  for (const fieldset of form.querySelectorAll('fieldset')) fieldset.disabled = false;
  save.disabled = false;
  start.disabled = false;
  status(saveStatus, '');
  showRun(await api('/api/run'));
} catch (error) { status(saveStatus, error.message || '设置加载失败。刷新页面后重试。', true); }

function selectedSettings() {
  const sources = new FormData(form).getAll('source');
  const source_options = {};
  for (const [source, {controls}] of sourceControls) {
    if (!sources.includes(source)) continue;
    source_options[source] = Object.fromEntries([...controls.querySelectorAll('[data-option]')].map(field => [
      field.dataset.option, field.dataset.option.endsWith('speaker') ? field.value :
        field.value === '' && field.dataset.option.endsWith('_count') ? -1 : Number(field.value || 0),
    ]));
  }
  return { sources, ...legacy, source_options, model_budget: Number(budget.value),
    interval_minutes: scheduleEnabled.checked ? Number(interval.value) : 0,
    model: model.value.trim() };
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  save.disabled = true;
  try {
    const saved = await api('/api/settings', selectedSettings());
    showSchedule(saved.scheduled_run?.due_at);
    status(saveStatus, '已保存。下次采集将使用这些设置。');
  } catch (error) { status(saveStatus, error.message, true); }
  finally { save.disabled = false; }
});

function showRun(job) {
  clearTimeout(pollTimer);
  if ('next_run' in job) showSchedule(job.next_run);
  pollTimer = setTimeout(async () => {
    try { showRun(await api('/api/run')); }
    catch { showRun({ state: 'error', error: '暂时无法查询采集进度。' }); }
  }, ['collecting', 'summarizing', 'writing'].includes(job.state) ? 1200 : 5000);
  if (job.state === 'idle') return;
  document.querySelector('#run-result').hidden = false;
  const summary = document.querySelector('#run-status');
  const details = document.querySelector('#run-details');
  const destination = document.querySelector('#run-destination');
  const report = document.querySelector('#open-report');
  report.hidden = true;
  details.replaceChildren();
  destination.textContent = '';
  const stages = { collecting: '正在采集所选来源…', summarizing: '正在整理偏好…', writing: '正在写入并回读记忆…' };
  start.disabled = Object.hasOwn(stages, job.state);
  if (start.disabled) {
    status(summary, stages[job.state]);
  } else if (job.state === 'error') status(summary, job.error, true);
  else if (job.state === 'done') {
    const {result} = job;
    const heading = result.status === 'partial' ? '部分来源采集完成。' : '采集完成。';
    const outcome = result.saved ? '已写入并回读 ' + result.preference_count + ' 条偏好。'
      : result.readback_verified ? '已核对记忆中的 ' + result.preference_count + ' 条偏好。'
      : result.usage.model_called ? '本轮没有需要新增或更新的偏好。' : '没有可用于整理的线索。';
    status(summary, heading + outcome);
    report.hidden = Boolean(result.profile) || !result.report;
    const entries = result.stable ? [
      ...result.stable.map(text => '核心偏好 · ' + text),
      ...result.recent.map(text => '近期关注 · ' + text)
    ] : [...(result.preferences ?? [])];
    for (const old of result.removed ?? []) entries.push('已替换旧偏好 · ' + old);
    const errors = { needs_open_client: '请打开客户端主窗口', unsupported_layout: '无法识别当前界面',
      no_accessible_content: '客户端已打开，系统未提供可读取的界面内容',
      'Error: desktop_dependency_missing': '缺少 Windows 采集依赖 comtypes，请更新人工生命的 Python 依赖',
      'Error: desktop_access_failed': 'Windows 可访问性接口读取失败，请检查客户端是否仍在运行',
      needs_login: '客户端需要登录', message_dates_unavailable: '未找到日期可确认的消息' };
    const labels = { software: '电脑软件', settings: 'Windows 设置', chrome: 'Chrome', edge: 'Edge',
      qq: '电脑 QQ', wechat: '电脑微信', 'android.apps': '手机应用', 'android.qq': '手机 QQ', 'android.wechat': '手机微信' };
    for (const [source, count] of Object.entries(result.source_counts ?? {})) {
      const sent = result.usage.sent_source_counts?.[source] ?? 0;
      const unique = result.usage.unique_source_counts?.[source] ?? sent;
      const supported = result.supported_counts?.[source] ?? 0;
      entries.push((labels[source] || source) + ' · 采集 ' + count + ' 条，去重后 ' + unique +
        ' 条，送入模型 ' + sent + ' 条，支持本轮新增或更新 ' + supported + ' 条');
    }
    const reasonLabels = {cited: '被引用', duplicate: '已有或重复', insufficient: '线索不足',
      unrelated: '无关或临时页面', sensitive: '敏感内容', unaccounted: '模型未说明',
      weak_update: '替换证据不足', merged: '整合时未保留'};
    for (const [source, decisions] of Object.entries(result.usage.browser_decisions ?? {})) {
      const totals = {};
      for (const reason of Object.values(decisions)) totals[reason] = (totals[reason] ?? 0) + 1;
      entries.push((labels[source] || source) + ' · ' + Object.entries(totals)
        .map(([reason, count]) => reasonLabels[reason] + ' ' + count + ' 条').join('，'));
    }
    for (const [source, coverage] of Object.entries(result.coverage ?? {})) {
      const chat = result.chat_counts?.[source];
      if (chat) {
        const opened = chat.opened == null ? '' : '尝试打开 ' + chat.opened + ' 个，核对标题 ' + chat.verified + ' 个，';
        entries.push((labels[source] || source) + ' · ' + opened + '私聊 ' + chat.private +
          ' 个，正文 ' + chat.private_messages + ' 条，群聊 ' + chat.group + ' 个，正文 ' + chat.group_messages +
          ' 条，类型未知 ' + chat.unknown + ' 个');
      }
      const reason = {
        open_limit: '已达到打开会话上限，未采到符合条件的正文',
        no_matching_type: '没有确认符合所选范围的会话',
        groups_only: '仅发现群聊，已跳过正文',
        no_verified_private_chat: '未能确认私聊，已跳过正文',
        no_eligible_dated_messages: '已读取消息，未找到符合时间和发言者范围的正文',
        conversation_open_failed: '未能打开会话，请检查客户端是否在聊天页',
        conversation_unverified: '无法核对当前会话标题，已跳过正文',
        message_layout_unavailable: '未识别消息列表或本人身份，已跳过正文',
      }[coverage];
      if (reason) entries.push((labels[source] || source) + ' · ' + reason);
    }
    for (const [source, reason] of Object.entries(result.failures)) entries.push((labels[source] || source) + ' · ' + (errors[reason] || reason));
    if (result.usage.model_called) {
      const usage = result.usage;
      entries.push((result.model || 'Codex 默认模型') + ' · ' + (usage.batches ?? 1) + ' 批 · ' +
        (usage.input_tokens === undefined ? usage.prompt_characters + ' 输入字符' : usage.input_tokens + ' 输入 token、' + usage.output_tokens + ' 输出 token'));
    } else entries.push('没有可用线索，未调用模型。');
    for (const text of entries) {
      const row = document.createElement('li');
      row.textContent = text;
      details.append(row);
    }
    destination.textContent = [...new Set([result.memory_file, result.recent_file].filter(Boolean))].join(' · ');
  }
}

start.addEventListener('click', async () => {
  if (!form.reportValidity()) return;
  start.disabled = true;
  try { showRun(await api('/api/run', selectedSettings())); }
  catch (error) { showRun({ state: 'error', error: error.message }); }
});

refresh.addEventListener('click', async () => {
  const summary = document.querySelector('#device-status');
  const actions = document.querySelector('#device-actions');
  refresh.disabled = true;
  actions.hidden = true;
  status(summary, '正在检测设备…');
  status(probeStatus, '');
  try {
    const { devices, windows_usb: usb } = await api('/api/android', {});
    const online = devices.filter(item => item.state === 'device');
    device.replaceChildren(...online.map(item => {
      const type = item.emulator ? '模拟器' : 'Android 手机';
      const apps = item.apps === null ? '应用检测失败' : item.apps.map(id => id === 'qq' ? 'QQ' : '微信').join('、') || '未安装 QQ 或微信';
      return new Option(type + ' · ' + item.serial + ' · ' + apps, item.serial);
    }));
    const phones = devices.filter(item => !item.emulator);
    const attached = usb?.filter(item => item.Class === 'WPD') ?? [];
    let detail = '未发现在线手机。请解锁手机并检查 USB 调试。';
    if (phones.some(item => item.state === 'device')) detail = 'ADB 已识别并授权实体手机。';
    else if (phones.some(item => item.state === 'unauthorized')) detail = 'ADB 已识别手机。请在手机上允许 USB 调试。';
    else if (phones.some(item => item.state === 'offline')) detail = 'ADB 手机离线。解锁手机后重新插拔 USB。';
    else if (attached.length) detail = 'Windows 已识别 ' + attached.map(item => item.FriendlyName).join('、') +
      '。ADB 还没检测到手机，请检查 USB 调试及厂商 ADB 驱动。';
    const emulators = online.filter(item => item.emulator).length;
    status(summary, detail + (emulators ? ' 另有 ' + emulators + ' 台模拟器在线。' : ''));
    actions.hidden = !online.length;
  } catch (error) { status(summary, error.message, true); }
  finally { refresh.disabled = false; }
});

probe.addEventListener('click', async () => {
  if (!form.reportValidity()) return;
  probe.disabled = true;
  status(probeStatus, '正在检查前台界面…');
  try {
    const result = await api('/api/android/probe', {serial: device.value, app: app.value, settings: selectedSettings()});
    const messages = {
      sampled: '试读成功，采到 ' + result.count + ' 条符合范围的线索。',
      needs_open_client: '请在手机或模拟器前台打开所选客户端。',
      no_accessible_content: '客户端已打开，系统未提供可读取的界面内容。',
      message_dates_unavailable: '当前界面没有可确认在回看时段内的消息。',
      unsupported_layout: '当前界面未暴露可识别的会话或消息。请打开会话列表后重试。',
    };
    const counts = result.status === 'sampled' ? `会话 ${result.conversations} 条，正文 ${result.messages} 条。` : '';
    status(probeStatus, (messages[result.status] || '当前界面没有可用线索。') + counts);
  } catch (error) { status(probeStatus, error.message, true); }
  finally { probe.disabled = false; }
});
