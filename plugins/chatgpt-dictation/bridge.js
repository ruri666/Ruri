const sessions = chrome.storage.session;

async function route(message, tab) {
  const peer = (await sessions.get(String(tab.id)))[tab.id];
  if (message.action === 'prepare') {
    if (peer?.chat) return chrome.tabs.reload(peer.chat);
    const chat = await chrome.tabs.create({active: false, windowId: tab.windowId});
    await sessions.set({[tab.id]: {chat: chat.id}, [chat.id]: {panel: tab.id}});
    await chrome.tabs.update(chat.id, {url: 'https://chatgpt.com/?temporary-chat=true#life-dictation'});
    return;
  }
  if (!peer) return;
  if (message.action === 'cancel') return chrome.tabs.reload(peer.chat);
  return chrome.tabs.sendMessage(peer.panel ?? peer.chat, message);
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  route(message, sender.tab).then(reply, error => reply({error: error.message}));
  return true;
});

chrome.tabs.onRemoved.addListener(async id => {
  const peer = (await sessions.get(String(id)))[id];
  if (!peer) return;
  await sessions.remove([String(id), String(peer.panel ?? peer.chat)]);
  if (peer.chat) await chrome.tabs.remove(peer.chat);
  else await chrome.tabs.sendMessage(peer.panel, {action: 'closed'});
});
