if (location.origin === 'http://127.0.0.1:8771' && location.pathname === '/') {
  const button = document.getElementById('voice-input');
  const input = document.getElementById('message');
  const status = document.getElementById('voice-status');
  const send = action => chrome.runtime.sendMessage({action});
  let audio, processor, track, timer;
  button.hidden = false;

  function stopMic() {
    processor?.disconnect();
    track?.stop();
    track = null;
  }

  function reset(message, retry = true) {
    clearTimeout(timer);
    stopMic();
    audio?.close();
    audio = null;
    delete button.dataset.recording;
    button.textContent = '请刷新面板';
    button.disabled = true;
    status.textContent = message;
    if (retry) prepare('cancel');
  }

  function waitFor(label, seconds, error) {
    clearTimeout(timer);
    button.textContent = label;
    button.disabled = true;
    timer = setTimeout(() => reset(error, !!button.dataset.recording), seconds * 1000);
  }

  function prepare(action) {
    waitFor('听写准备中…', 30, '请检查 ChatGPT 登录和听写入口');
    audio = new AudioContext({sampleRate: 24000});
    send(action);
  }

  function ready() {
    clearTimeout(timer);
    button.textContent = '开始听写';
    button.disabled = false;
    delete button.dataset.recording;
  }

  async function start() {
    status.textContent = '';
    const current = audio;
    button.dataset.recording = 'starting';
    waitFor('正在开启麦克风…', 15, '请允许本机面板使用麦克风，并检查 ChatGPT 听写按钮');
    try {
      await current.resume();
      const stream = await navigator.mediaDevices.getUserMedia({audio: true});
      const mic = stream.getAudioTracks()[0];
      if (audio !== current) return mic.stop();
      track = mic;
      processor = audio.createScriptProcessor(2048, 1, 1);
      processor.onaudioprocess = ({inputBuffer}) => {
        if (!track) return;
        const bytes = new Uint8Array(inputBuffer.getChannelData(0).buffer);
        chrome.runtime.sendMessage({action: 'audio', data: btoa(String.fromCharCode(...bytes))});
      };
      audio.createMediaStreamSource(stream).connect(processor);
      processor.connect(audio.destination);
      const result = await send('start');
      if (result?.error) reset(result.error);
    } catch (error) {
      reset('麦克风启动失败：' + error.message);
    }
  }

  async function finish() {
    button.dataset.recording = 'transcribing';
    status.textContent = '转写完成后自动发送';
    waitFor('正在转写…', 30, 'ChatGPT 未返回文字，请检查听写页面');
    stopMic();
    const result = await send('finish');
    if (result?.error) reset(result.error);
  }

  button.onclick = event => {
    if (!event.isTrusted) return;
    if (track) return finish();
    if (document.getElementById('send').disabled) {
      status.textContent = '请等待当前回复完成';
      return;
    }
    start();
  };
  input.form.addEventListener('submit', event => {
    const phase = button.dataset.recording;
    if (!phase) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (phase === 'recording') finish();
  }, true);
  button.addEventListener('dictation-cancel', () => {
    if (button.dataset.recording) reset('听写已取消');
  });
  window.addEventListener('pagehide', stopMic);

  chrome.runtime.onMessage.addListener(({action, text}, senderTab, reply) => {
    if (action === 'closed') reset('听写页已关闭，请刷新面板', false);
    if (action === 'failed' && audio) reset(text);
    if (action === 'prepared') ready();
    if (action === 'recording' && button.dataset.recording === 'starting') {
      clearTimeout(timer);
      button.dataset.recording = 'recording';
      button.textContent = '说完了';
      status.textContent = '请说话';
      button.disabled = false;
    }
    if (action === 'draft' && button.dataset.recording === 'transcribing') {
      input.setRangeText(text, input.selectionStart, input.selectionEnd, 'end');
      input.dispatchEvent(new Event('input', {bubbles: true}));
      input.focus();
      status.textContent = '';
      ready();
      const submit = document.getElementById('send');
      if (!submit.disabled) {
        input.form.requestSubmit();
        if (submit.disabled) input.value = '';
      }
      reply(true);
    }
  });
  prepare('prepare');
}
