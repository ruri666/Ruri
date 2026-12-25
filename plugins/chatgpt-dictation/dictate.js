if (location.hash === '#life-dictation') {
  const editor = () => document.querySelector('#prompt-textarea[contenteditable="true"], form[data-chatgpt-composer] .ProseMirror');
  const button = label => [...document.querySelectorAll('button[aria-label]:enabled')]
    .find(element => label.test(element.ariaLabel));
  const microphone = () => button(/^(Start dictation|Dictate( button)?|(开始|開始|语音|語音)?(听写|聽寫)(按钮|按鈕)?)$/i);
  const stop = () => button(/^(停止听写|停止聽寫|Stop dictation|Submit dictation|提交听写|提交聽寫)$/i);
  let phase = 'opening', lastText = '', settleTimer;
  window.addEventListener('life-capture', () => {
    if (phase === 'starting') {
      phase = 'capturing';
      update();
    }
  });
  chrome.runtime.onMessage.addListener(({action, data}) => {
    if (action === 'start') {
      phase = 'starting';
      microphone().click();
    }
    if (action === 'audio' && (phase === 'capturing' || phase === 'recording')) {
      window.dispatchEvent(new CustomEvent('life-audio', {detail: data}));
    }
    if (action === 'finish' && phase === 'recording') {
      phase = 'transcribing';
      stop().click();
    }
  });

  function update() {
    if (phase === 'opening' && microphone() && editor() && !editor().innerText.trim()) {
      phase = 'ready';
      chrome.runtime.sendMessage({action: 'prepared'});
    } else if (phase === 'capturing' && stop()) {
      phase = 'recording';
      chrome.runtime.sendMessage({action: 'recording'});
    } else if (phase === 'transcribing') {
      const text = stop() ? '' : editor()?.innerText.trim() || '';
      if (text === lastText) return;
      lastText = text;
      clearTimeout(settleTimer);
      // ChatGPT writes the sentence and punctuation in separate editor updates.
      if (text) settleTimer = setTimeout(deliver, 1000);
    }
  }

  async function deliver() {
    const input = editor();
    if (input?.innerText.trim() !== lastText || stop()) return update();
    phase = 'delivering';
    if (await chrome.runtime.sendMessage({action: 'draft', text: lastText}) !== true) return;
    input.focus();
    const selection = window.getSelection();
    selection.selectAllChildren(input);
    selection.deleteFromDocument();
    input.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'deleteContentBackward'}));
    lastText = '';
    phase = 'ready';
  }
  new MutationObserver(update).observe(document, {
    childList: true, subtree: true, attributes: true, characterData: true
  });
  update();
}
