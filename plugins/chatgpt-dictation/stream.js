if (location.hash === '#life-dictation') {
  const devices = navigator.mediaDevices;
  const original = devices.getUserMedia.bind(devices);
  let audio, output, next;
  devices.getUserMedia = async options => {
    if (!options.audio || options.video) return original(options);
    audio ??= new AudioContext({sampleRate: 24000});
    output = audio.createMediaStreamDestination();
    next = audio.currentTime;
    window.dispatchEvent(new Event('life-capture'));
    return output.stream;
  };
  window.addEventListener('life-audio', ({detail}) => {
    if (!output) return;
    const bytes = Uint8Array.from(atob(detail), c => c.charCodeAt(0));
    const source = audio.createBufferSource();
    source.buffer = audio.createBuffer(1, bytes.length / 4, 24000);
    source.buffer.copyToChannel(new Float32Array(bytes.buffer), 0);
    source.connect(output);
    source.start(next = Math.max(next, audio.currentTime));
    next += source.buffer.duration;
  });
}
