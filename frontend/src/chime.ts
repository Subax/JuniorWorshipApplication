/** 소리 파일 없이 짧은 효과음을 만든다. */
const NOTES = {
  pop: [[660, 0]],
  wrong: [[330, 0], [262, 0.12]],
  right: [[523, 0], [659, 0.09], [784, 0.18], [1047, 0.27]],
  cheer: [[523, 0], [659, 0.1], [784, 0.2], [1047, 0.3], [784, 0.45], [1047, 0.55], [1319, 0.68]],
} as const;

export type Chime = keyof typeof NOTES;

let speaker: AudioContext | undefined;

export function chime(name: Chime) {
  speaker ??= new AudioContext();
  void speaker.resume();
  for (const [pitch, delay] of NOTES[name]) {
    const start = speaker.currentTime + delay;
    const tone = speaker.createOscillator();
    const volume = speaker.createGain();
    tone.type = "triangle";
    tone.frequency.value = pitch;
    volume.gain.setValueAtTime(0, start);
    volume.gain.linearRampToValueAtTime(0.16, start + 0.01);
    volume.gain.exponentialRampToValueAtTime(0.001, start + 0.35);
    tone.connect(volume).connect(speaker.destination);
    tone.start(start);
    tone.stop(start + 0.4);
  }
}
