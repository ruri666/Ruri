/** Read one screen of QQ/WeChat through the host's computer-use client. */
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';

const CLIENTS = {
  qq: /(?:^|[\\/])QQ\.exe$/i,
  wechat: /(?:^|[\\/])(?:WeChat|Weixin)\.exe$/i,
};

function clean(value, limit = 500) {
  return Array.from(String(value ?? '').replace(/[\p{C}\p{Z}]/gu, ' ')).slice(0, limit).join('').trim();
}

// Match Python json.dumps(..., ensure_ascii=False, sort_keys=True), used by evidence.py.
function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(', ')}]`;
  if (value !== null && typeof value === 'object') {
    return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}: ${canonical(value[key])}`).join(', ')}}`;
  }
  return JSON.stringify(value);
}

function record(fields) {
  const id = createHash('sha256').update(canonical(fields), 'utf8').digest('hex').slice(0, 24);
  return { id: `evidence-${id}`, ...fields };
}

function nodesFromTree(tree) {
  const text = String(tree ?? '').split('Document text:')[0];
  return text.split(/\r?\n/).flatMap(line => {
    const match = /^(\s*)(\d+)\s+(.+)$/.exec(line);
    if (!match) return [];
    const text = match[3].trim().replace(/^\S+ \((窗口|窗格|按钮|工具栏|列表|列表项目|组|文本|图像|应用程序|文档|编辑)\)(?=\s|$)/, '$1');
    return [{ depth: match[1].length, index: Number(match[2]), text: text.split(' Secondary Actions:')[0] }];
  });
}

function descendants(nodes, position) {
  let end = position + 1;
  while (end < nodes.length && nodes[end].depth > nodes[position].depth) end += 1;
  return nodes.slice(position + 1, end);
}

function controlName(text, type) {
  if (!text.startsWith(`${type} `)) return null;
  return text.slice(type.length + 1).replace(/^(?:\([^)]*\)\s*)+/, '').split(' Value:')[0].trim();
}

function ownerFromTree(nodes, app) {
  if (app === 'qq') {
    // The account badge occurs before the conversation/message lists.
    const firstList = nodes.findIndex(node => /会话列表|消息列表/.test(node.text));
    const badge = nodes.slice(0, firstList < 0 ? nodes.length : firstList)
      .map(node => /^按钮 (.+)的头像$/.exec(node.text)).find(Boolean);
    return badge?.[1] ?? null;
  }
  const navigation = nodes.findIndex(node => node.text === '工具栏 导航');
  if (navigation < 0) return null;
  const buttons = descendants(nodes, navigation).filter(node => node.text.startsWith('按钮 '));
  const name = buttons.length ? controlName(buttons[0].text, '按钮') : null;
  return name && !['聊天', '通讯录', '收藏', '设置及其他'].includes(name) ? name : null;
}

function authorFromRow(children, app) {
  const candidates = children.flatMap(node => {
    const button = controlName(node.text, '按钮');
    const image = controlName(node.text, '图像');
    const value = button ?? (app === 'qq' ? image : null);
    if (!value || /^(?:查看|更多|引用|播放|下载|转发|撤回|菜单|重试)/.test(value)) return [];
    return [{ depth: node.depth, name: value.replace(/的头像$/, '') }];
  });
  if (!candidates.length) return null;
  const shallowest = Math.min(...candidates.map(candidate => candidate.depth));
  const names = [...new Set(candidates.filter(candidate => candidate.depth === shallowest).map(candidate => candidate.name))];
  return names.length === 1 ? names[0] : null;
}

function qqGroupRows(children) {
  if (!children.length) return [];
  const depth = Math.min(...children.map(node => node.depth));
  const direct = children.filter(node => node.depth === depth);
  const rows = [];
  let author = null;
  for (let i = 0; i < direct.length; i++) {
    const node = direct[i];
    const position = children.indexOf(node);
    const body = descendants(children, position);
    const name = controlName(node.text, '组');
    if (name && !body.length && !/\bID:|卡片|引用|转发/.test(name)) {
      author = name;
      // QQNT group chats repeat the author as text, sometimes followed by a short role badge.
      if (direct[i + 1]?.text === '文本 ' + name) {
        i++;
        if (/^文本 (?:群主|管理员|群管理员|LV\d+|等级\d+)$/.test(direct[i + 1]?.text)) i++;
      }
      continue;
    }
    if (node.text === '组' && body.length === 1 && body[0].depth === depth + 1 && body[0].text.startsWith('文本 ')) {
      const value = controlName(body[0].text, '文本');
      if (value) rows.push({ row: node.index, author, value });
    }
    // An author applies only to the immediately following message group.
    author = null;
  }
  return rows;
}

function messageTime(label, asOf) {
  if (/^\d{1,2}:\d{2}$/.test(label)) label = '今天 ' + label;
  const match = /^(?:(\d{4})[-年](\d{1,2})[-月](\d{1,2})日?|今天|昨天)\s+(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(label ?? '');
  if (!match) return null;
  const [, year, month, day, hour, minute, second = '0'] = match;
  const date = new Date(asOf);
  if (label.startsWith('昨天')) date.setDate(date.getDate() - 1);
  if (year) {
    date.setFullYear(+year, +month - 1, +day);
    if (date.getMonth() !== +month - 1 || date.getDate() !== +day) return null;
  }
  if (+hour > 23 || +minute > 59 || +second > 59) return null;
  date.setHours(+hour, +minute, +second, 0);
  return date;
}

function conversationFromTree(nodes, listPosition, app) {
  const preceding = nodes.slice(0, listPosition);
  if (app === 'qq') {
    const toolbar = preceding.findLastIndex(node => node.text === '工具栏 更多');
    if (toolbar < 0) return null;
    const header = preceding.slice(0, toolbar).findLast(node => node.text.startsWith('按钮 '));
    return header ? controlName(header.text, '按钮') : null;
  }
  const sidebar = preceding.findIndex(node => node.text === '列表 会话');
  if (sidebar < 0) return null;
  const headerStart = sidebar + descendants(nodes, sidebar).length + 1;
  const header = preceding.slice(headerStart).findLast(node =>
    node.text.startsWith('文本 ') && !/^文本 [（(]\d+[）)]$/.test(node.text));
  if (!header) return null;
  const title = controlName(header.text, '文本');
  const names = descendants(nodes, sidebar).map(node => controlName(node.text, '列表项目'));
  return names.includes(title) ? title : title?.replace(/\s*[（(]\d+[）)]$/, '').trim();
}

function chatType(nodes, position, app, conversation) {
  const sidebar = nodes.findIndex(node => /^(?:列表 会话|\S+ 会话列表)$/.test(node.text));
  const start = sidebar < 0 ? 0 : sidebar + descendants(nodes, sidebar).length + 1;
  const header = nodes.slice(start, position);
  const after = nodes.slice(position + descendants(nodes, position).length + 1);
  const controls = [...header, ...after].map(node => node.text);
  if (header.some(node => /^(?:文本|按钮) .*[（(]\d+[）)]$/.test(node.text)) ||
      controls.some(text => /^(?:按钮|工具栏|列表|文本) (?:群聊|群公告|群应用|群成员|群资料|群管理|群聊信息|群聊设置)$/.test(text))) {
    return 'group';
  }
  if (!conversation) return 'unknown';
  const privateControl = controls.some(text => /^(?:按钮|工具栏) (?:私聊|好友资料|个人资料|发起群聊|查看好友资料)$/.test(text));
  if (privateControl || (app === 'wechat' && header.some(node => node.text === '文本 ' + conversation) &&
      controls.some(text => /^按钮 (?:视频聊天|语音聊天|音视频通话|视频通话)$/.test(text)))) return 'private';
  return 'unknown';
}

function topicsFromTree(nodes, app, limit, maxTotalChars) {
  const position = nodes.findIndex(node => app === 'wechat'
    ? /^(?:列表|窗格) (?:会话|聊天列表)$/.test(node.text)
    : /^(?:应用程序|窗口|列表|组|窗格) 会话列表(?:\s|$)/.test(node.text));
  if (position < 0) return [];
  const children = descendants(nodes, position);
  if (!children.length) return [];
  const depth = Math.min(...children.map(node => node.depth));
  const rows = children.filter(node => node.depth === depth);
  const topics = [];
  const names = new Set();
  let remaining = maxTotalChars;
  for (const row of rows) {
    let name;
    if (app === 'wechat') name = controlName(row.text, '列表项目') ?? controlName(row.text, '列表') ??
      (/^list /.test(row.text) ? controlName(row.text, 'list') : null);
    else {
      const firstText = descendants(nodes, nodes.indexOf(row)).find(node => node.text.startsWith('文本 '));
      name = firstText ? controlName(firstText.text, '文本') : null;
    }
    if (!name) continue;
    const title = clean(name, Math.min(120, remaining));
    if (!title) break;
    if (names.has(title)) continue;
    names.add(title);
    const group = /[（(]\d+[）)]$/.test(title) || descendants(nodes, nodes.indexOf(row))
      .some(node => /^(?:图像|按钮) (?:群聊|群头像|群聊头像)$/.test(node.text));
    topics.push({ row: row.index, name: title, ...(group && { chatType: 'group' }) });
    remaining -= Array.from(title).length;
    if (topics.length === limit || remaining === 0) break;
  }
  return topics;
}

export async function readChatSettings(path = join(homedir(), '.artificial-life', 'preference-settings.json')) {
  let value;
  try { value = JSON.parse(await readFile(path, 'utf8')); }
  catch (error) { if (error.code === 'ENOENT') value = { schema: 'preference-settings/v1', deep_personal_reading: false }; else throw error; }
  if (value.schema !== 'preference-settings/v1' || typeof value.deep_personal_reading !== 'boolean') throw new Error('Invalid preference settings');
  const settings = { chat_content: false, chat_minutes: 1440, ...value };
  if (typeof settings.chat_content !== 'boolean' || ![60, 1440, 10080, 43200].includes(settings.chat_minutes)) throw new Error('Invalid preference settings');
  return settings;
}

/** Pure parser. Unknown layouts and ambiguous authors fail closed. */
export function parseChatTree(tree, { app, ownerAlias, deepPersonalReading = false, chatPolicy, limit = 10, excerptChars = 120, maxTotalChars = 1600 } = {}) {
  if (!CLIENTS[app]) throw new Error('app must be qq or wechat');
  if (!Number.isInteger(limit) || limit < 1 || limit > 20) throw new Error('limit must be 1..20');
  if (!Number.isInteger(excerptChars) || excerptChars < 20 || excerptChars > 160) throw new Error('excerptChars must be 20..160');
  if (!Number.isInteger(maxTotalChars) || maxTotalChars < 20 || maxTotalChars > 3200 && !chatPolicy?.skipTopics) throw new Error('maxTotalChars must be 20..3200');
  if (typeof deepPersonalReading !== 'boolean') throw new Error('deepPersonalReading must be boolean');
  const nodes = nodesFromTree(tree);
  const topics = chatPolicy?.skipTopics ? [] : topicsFromTree(nodes, app,
    chatPolicy ? chatPolicy.conversations || Infinity : Math.min(5, limit), chatPolicy ? Infinity : maxTotalChars);
  const topicChars = topics.reduce((sum, topic) => sum + Array.from(topic.name).length, 0);
  const accountOwner = ownerFromTree(nodes, app);
  if (!accountOwner) {
    return { status: topics.length ? 'sampled' : /二维码|扫码登录|登录QQ|登录微信/.test(String(tree)) ? 'needs_login' : 'unsupported_layout', topics, sampledChars: topicChars, messages: [], visibleRows: 0 };
  }
  if (ownerAlias !== undefined && (typeof ownerAlias !== 'string' || !ownerAlias.trim())) throw new Error('ownerAlias must be a user-supplied nonempty display name');
  const owner = ownerAlias?.trim() ?? accountOwner;
  const ownNames = new Set([accountOwner, owner]);
  const lists = nodes.map((node, position) => ({ node, position }))
    .filter(({ node }) => app === 'wechat' ? node.text === '列表 消息' : /^(?:应用程序|窗口|列表|组|窗格) 消息列表(?:\s|$)/.test(node.text));
  if (lists.length !== 1) return { status: topics.length ? 'sampled' : 'unsupported_layout', accountOwner, topics, sampledChars: topicChars, messages: [], visibleRows: 0 };
  const conversation = conversationFromTree(nodes, lists[0].position, app);
  const type = chatType(nodes, lists[0].position, app, conversation);
  if (chatPolicy?.enabled === false || (chatPolicy?.private_only && type !== 'private')) {
    return { status: 'sampled', accountOwner, conversation, chatType: type, topics, sampledChars: topicChars, messages: [], visibleRows: 0 };
  }
  const children = descendants(nodes, lists[0].position);
  const listItems = children.filter(node => /^列表项目(?:\s|$)/.test(node.text));
  const rowDepth = listItems.length ? Math.min(...listItems.map(node => node.depth)) : null;
  const rows = listItems.filter(node => node.depth === rowDepth);
  const candidates = rows.map(row => ({ row: row.index,
    author: authorFromRow(descendants(nodes, nodes.indexOf(row)), app), value: controlName(row.text, '列表项目') }));
  if (!rows.length && app === 'qq') candidates.push(...qqGroupRows(children));
  if (!candidates.length) return { status: topics.length ? 'sampled' : 'unsupported_layout', accountOwner, topics, sampledChars: topicChars, messages: [], visibleRows: 0 };
  if (chatPolicy) {
    const cutoff = new Date(chatPolicy.cutoff);
    const asOf = new Date(chatPolicy.as_of);
    let marker = null;
    for (const candidate of candidates) {
      if (!candidate.author) {
        const timestamp = messageTime(candidate.value, asOf);
        if (timestamp || /\d{1,2}:\d{2}/.test(candidate.value ?? '')) marker = timestamp;
      } else if (marker && marker >= cutoff && marker <= asOf) {
        candidate.messageAt = marker.toISOString();
      }
    }
  }
  const messages = [];
  let totalChars = chatPolicy?.messages === undefined ? topicChars : 0;
  let unidentifiedRows = 0;
  for (const row of candidates.toReversed()) {
    if (messages.length >= (chatPolicy?.messages ?? limit - topics.length)) break;
    const { author, value } = row;
    if (!author) { unidentifiedRows += 1; continue; }
    if (chatPolicy && !row.messageAt) continue;
    const own = ownNames.has(author);
    const speaker = own ? 'self' : 'other';
    const allowed = chatPolicy?.speaker ?? (deepPersonalReading ? 'both' : 'other');
    if (allowed !== 'both' && allowed !== speaker) continue;
    if (!value || /引用|转发|\[图片\]|\[动画表情\]|\[语音\]|\[视频\]|\[文件\]/.test(value)) continue;
    const remaining = maxTotalChars - totalChars;
    if (remaining <= 0) break;
    const excerpt = clean(value, Math.min(excerptChars, remaining));
    if (!excerpt || /^\d{1,2}:\d{2}$/.test(excerpt)) continue;
    messages.push({ row: row.row, ...(own ? { author } : {}), speaker, excerpt,
      ...(row.messageAt ? { messageAt: row.messageAt } : {}) });
    totalChars += Array.from(excerpt).length;
  }
  return { status: messages.length || topics.length ? 'sampled' : 'no_matching_messages', accountOwner, owner, conversation, chatType: type, topics,
    visibleRows: candidates.length, unidentifiedRows, sampledChars: totalChars, messages: messages.reverse() };
}

export async function listChatSources(sky) {
  if (typeof sky?.list_windows !== 'function') throw new Error('The host computer-use sky client is required');
  const windows = await sky.list_windows();
  if (windows.some(window => /LockApp\.exe$/i.test(window.app))) throw new Error('desktop_locked');
  return windows.flatMap(window => Object.entries(CLIENTS)
    .filter(([, pattern]) => pattern.test(window.app))
    .map(([app]) => ({ app, windowId: window.id, title: window.title ?? '', window })));
}

/** Normal entry point. Reads an existing client; output is already compatible with --evidence. */
export async function sampleChat(sky, options) {
  const { app, windowId, restore = false, output, settingsPath, ...parserOptions } = options ?? {};
  if (!CLIENTS[app]) throw new Error('app must be qq or wechat');
  if (typeof restore !== 'boolean') throw new Error('restore must be a boolean');
  const settings = await readChatSettings(settingsPath);
  parserOptions.deepPersonalReading ??= settings.deep_personal_reading;
  if (!parserOptions.chatPolicy) {
    const now = Date.now();
    parserOptions.chatPolicy = { enabled: settings.chat_content, as_of: new Date(now).toISOString(),
      cutoff: new Date(now - settings.chat_minutes * 60_000).toISOString() };
  }
  // Validate budgets before any desktop access.
  parseChatTree('', { app, ...parserOptions });
  const sources = (await listChatSources(sky)).filter(source => source.app === app && (windowId === undefined || source.windowId === windowId));
  const primary = sources.filter(source => source.window.main);
  const candidates = primary.length === 1 ? primary : sources;
  if (candidates.length !== 1) return { status: candidates.length ? 'ambiguous_window' : 'needs_open_client', app,
    windows: sources.map(({ window, ...source }) => source) };
  let window = await sky.get_window({ id: candidates[0].window.id, app: candidates[0].window.app });
  let state;
  let activated = false;
  try {
    state = await sky.get_window_state({ window, include_screenshot: false, include_text: true });
  } catch (error) {
    if (!restore || !/window is minimized/i.test(String(error))) throw error;
    await sky.activate_window({ window });
    activated = true;
    window = await sky.get_window({ id: window.id, app: window.app });
    state = await sky.get_window_state({ window, include_screenshot: false, include_text: true });
  }
  const policy = { ...parserOptions.chatPolicy, private_only: !parserOptions.chatPolicy.scopes };
  const scopes = policy.scopes;
  const counts = { private: 0, group: 0 };
  const full = kind => scopes && scopes[kind].count >= 0 && counts[kind] >= scopes[kind].count;
  const complete = () => full('private') && full('group');
  const classify = scopes && Object.values(scopes).some(scope => scope.count >= 0);
  parserOptions.chatPolicy = policy;
  const visit = Boolean(sky.open_conversation && policy.open_count !== 0 && (policy.enabled || classify));
  const listOptions = visit || scopes ? { ...parserOptions, chatPolicy: { ...policy, enabled: false } } : parserOptions;
  let parsed = parseChatTree(state.accessibility?.tree, { app, ...listOptions });
  if (restore && !activated && ['unsupported_layout', 'no_accessible_content'].includes(parsed.status)) {
    // Some QQ versions expose only disabled panes while occluded.
    await sky.activate_window({ window: state.window });
    window = await sky.get_window({ id: state.window.id, app: state.window.app });
    state = await sky.get_window_state({ window, include_screenshot: false, include_text: true });
    parsed = parseChatTree(state.accessibility?.tree, { app, ...listOptions });
  }
  if (parsed.topics.length && sky.reset_conversations && await sky.reset_conversations({ window })) {
    state = await sky.get_window_state({ window, include_screenshot: false, include_text: true });
    parsed = parseChatTree(state.accessibility?.tree, { app, ...listOptions });
  }
  const messages = parsed.messages.map(message => ({ ...message, conversation: parsed.conversation }));
  let opened = 0;
  let verified = 0;
  let visibleRows = parsed.visibleRows;
  const topics = new Map();
  const pages = new Set();
  let page = parsed;
  const visited = new Set();
  let unknown = 0;
  while (page.topics.length && !complete()) {
    const signature = JSON.stringify(page.topics.map(topic => topic.name));
    if (pages.has(signature)) break;
    pages.add(signature);
    for (const topic of page.topics) {
      if (complete()) break;
      if (visited.has(topic.name)) continue;
      visited.add(topic.name);
      let kind = topic.chatType;
      if (kind && full(kind)) continue;
      const needsPane = visit && (kind ? (scopes ? scopes[kind].enabled : kind === 'private') : true);
      let pane;
      if (needsPane && !(policy.open_count >= 0 && opened >= policy.open_count)) {
        const latest = await sky.get_window_state({ window, include_screenshot: false, include_text: true });
        const row = parseChatTree(latest.accessibility?.tree, { app, ...listOptions }).topics.find(item => item.name === topic.name);
        if (row) opened++;
        if (row && await sky.open_conversation({ window, row: row.row, name: row.name })) {
          const snapshot = await sky.get_window_state({ window, include_screenshot: false, include_text: true });
          const header = parseChatTree(snapshot.accessibility?.tree, { app, ...listOptions });
          if (header.conversation === topic.name) {
            verified++;
            if (header.chatType && header.chatType !== 'unknown' && (!kind || kind === header.chatType)) {
              kind = header.chatType;
              pane = snapshot.accessibility.tree;
            }
          }
        }
      } else if (!sky.open_conversation && topic.name === parsed.conversation) {
        kind = parsed.chatType;
        pane = state.accessibility?.tree;
      }
      if (!kind || kind === 'unknown') {
        unknown++;
        if (!classify) topics.set(topic.name, topic);
        continue;
      }
      if (full(kind)) continue;
      counts[kind]++;
      topic.chatType = kind;
      topics.set(topic.name, topic);
      const scope = scopes ? scopes[kind] : policy;
      if (!pane || !scope.enabled || (!scopes && (!visit || kind !== 'private'))) continue;
      const body = parseChatTree(pane, { app, ...parserOptions,
        maxTotalChars: Math.max(20, (scope.messages ?? 20) * (parserOptions.excerptChars ?? 120)),
        chatPolicy: { ...scope, skipTopics: true } });
      if (body.conversation !== topic.name || body.chatType !== kind) continue;
      visibleRows += body.visibleRows;
      messages.push(...body.messages.map(message => ({ ...message, conversation: topic.name, chatType: kind })));
    }
    if (complete() || (policy.conversations && topics.size >= policy.conversations) ||
        !sky.scroll_conversations || !await sky.scroll_conversations({ window })) break;
    const next = await sky.get_window_state({ window, include_screenshot: false, include_text: true });
    page = parseChatTree(next.accessibility?.tree, { app, ...listOptions });
  }
  const observedAt = new Date().toISOString();
  if (!visit && parsed.conversation && topics.has(parsed.conversation)) {
    topics.get(parsed.conversation).chatType = parsed.chatType;
  }
  const types = { private: 0, group: 0, unknown: 0 };
  for (const topic of topics.values()) types[topic.chatType ?? 'unknown']++;
  let bodyStatus = 'no_eligible_dated_messages';
  if (messages.length) bodyStatus = 'sampled';
  else if (policy.open_count >= 0 && opened >= policy.open_count) bodyStatus = 'open_limit';
  else if (scopes && !Object.keys(counts).some(kind => counts[kind] && scopes[kind].enabled)) bodyStatus = 'no_matching_type';
  else if (!scopes && topics.size && types.group === topics.size) bodyStatus = 'groups_only';
  else if (!scopes && verified && !types.private) bodyStatus = 'no_verified_private_chat';
  else if (visit && !opened) bodyStatus = 'conversation_open_failed';
  else if (visit && !verified) bodyStatus = 'conversation_unverified';
  else if (!visibleRows) bodyStatus = 'message_layout_unavailable';
  const observations = [...topics.values()].map(topic => record({ kind: 'conversation-topic', name: topic.name, chat_type: topic.chatType ?? 'unknown',
    source: clean(`live-ui ${app} window=${state.window.id} topic-row=${topic.row}`, 1000), observed_at: observedAt }));
  observations.push(...messages.map(message => record({ kind: message.speaker === 'self' ? 'user-message' : 'conversation-context', name: message.speaker === 'self' ? '本人发言' : '对话中的他人发言',
    source: clean(`live-ui ${app} window=${state.window.id} row=${message.row}`, 1000),
    chat_type: message.chatType ?? 'private', excerpt: message.excerpt, speaker: message.speaker, observed_at: observedAt,
    ...(message.messageAt ? { message_at: message.messageAt } : {}),
    ...(message.conversation ? { conversation: clean(message.conversation) } : {}) })));
  const report = { schema: 'preference-evidence/v1', platform: 'desktop', observed_at: observedAt,
    acquisition: 'live-client-accessibility', identity_basis: 'account-badge-display-name', app, status: parsed.status,
    ...(parserOptions.deepPersonalReading ? { account_owner: parsed.accountOwner ?? null } : {}),
    deep_personal_reading: parserOptions.deepPersonalReading,
    ...((scopes || policy.enabled) && {
      body_status: policy.enabled ? bodyStatus : 'titles_only', opened, verified, unknown,
    }),
    conversation: parsed.conversation ?? null, visible_rows: visibleRows,
    sampled_characters: observations.reduce((sum, item) => sum + Array.from(item.excerpt ?? item.name).length, 0),
    observations, coverage: 'Visible conversation rows and loaded messages.' };
  if (output) await writeFile(output, JSON.stringify(report, null, 2) + '\n', { encoding: 'utf8', flag: 'wx' });
  return { ...report, ...(output ? { path: output } : {}) };
}
