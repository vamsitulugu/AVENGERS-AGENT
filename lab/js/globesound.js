// Sound for the globe data fountain: plays lab/assets/globe_sound.mp3 quietly, looping while the fountain shows.
const VOLUME = 0.00125;   // 0 = silent, 1 = the file's full loudness. Was 0.025 (earlier 0.1); now 5% of that = 0.125% of the file's loudness.

export function createGlobeSound() {
  let ac = null, master = null, buffer = null, src = null;
  const file = fetch('assets/globe_sound.mp3').then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(r.status))));
  file.catch((e) => console.warn('[globe sound] file not loaded:', e));
  const unlock = () => {   // browsers only allow sound after a click or key press
    if (!ac) {
      ac = new AudioContext(); master = ac.createGain(); master.gain.value = 0; master.connect(ac.destination);
      file.then((data) => ac.decodeAudioData(data)).then((b) => { buffer = b; }).catch((e) => console.warn('[globe sound] cannot play file:', e));
    }
    if (ac.state === 'suspended' && !document.hidden) ac.resume();
  };
  addEventListener('pointerdown', unlock, true); addEventListener('keydown', unlock, true);   // capture: the chat panel stops key events
  document.addEventListener('visibilitychange', () => { if (ac) document.hidden ? ac.suspend() : ac.resume(); });   // silent behind other windows

  return {
    get report() { return { state: ac ? ac.state : 'locked', loaded: !!buffer, playing: !!src, level: master ? master.gain.value : 0 }; },
    update(level) {   // level 0..1 = how strong the fountain is now
      if (!ac || ac.state !== 'running' || !buffer) return;
      const now = ac.currentTime;
      master.gain.setTargetAtTime(level * VOLUME, now, 0.12);
      if (level > 0.02 && !src) { src = ac.createBufferSource(); src.buffer = buffer; src.loop = true; src.connect(master); src.start(); }   // from the beginning each time
      else if (level <= 0.02 && src) { src.stop(now + 0.4); src = null; }
    },
  };
}
