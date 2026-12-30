import type { Style } from "./scenes";

/** 반복 곡 파일의 앞뒤에 덧붙인 길이(초). media/ceremony/sound.py의 EDGE와 같다. */
const EDGE = 0.5;
/** 바탕 곡의 크기. 사회자의 말이 들리게 작게 두고, 짧은 곡이 나오면 더 줄인다. */
const BED = 0.45;
const UNDER = 0.1;
type Cue = "open" | "announce" | "reveal" | "end";

/** 시상식 음악. 바탕 곡은 끊김 없이 돌고, 장면이 바뀔 때 짧은 곡이 겹친다. */
export class Music {
  private context = new AudioContext();
  private out = this.context.createGain();
  private files = new Map<string, Promise<AudioBuffer | null>>();
  private bed: { source: AudioBufferSourceNode; gain: GainNode } | null = null;
  private cue: { source: AudioBufferSourceNode; gain: GainNode } | null = null;
  private turn = 0;
  private wanted = false;

  constructor(sound: boolean) {
    this.out.gain.value = sound ? 1 : 0;
    this.out.connect(this.context.destination);
  }

  /** 눌러서 시작할 때 부른다. 브라우저는 누르기 전의 소리를 막는다. */
  wake() {
    void this.context.resume();
  }

  prepare(style: Style) {
    return Promise.all(["open", "loop", "announce", "reveal", "end"].map((name) => this.load(`${style}-${name}`)));
  }

  private load(name: string) {
    let file = this.files.get(name);
    if (!file) {
      file = fetch(`/ceremony/${name}.m4a`)
        .then((answer) => (answer.ok ? answer.arrayBuffer() : Promise.reject(new Error(name))))
        .then((bytes) => this.context.decodeAudioData(bytes))
        .catch(() => null); // 소리를 못 읽어도 시상식은 이어진다.
      this.files.set(name, file);
    }
    return file;
  }

  set muted(muted: boolean) {
    this.out.gain.setTargetAtTime(muted ? 0 : 1, this.context.currentTime, 0.08);
  }

  private start(buffer: AudioBuffer, volume: number, rise: number) {
    const source = this.context.createBufferSource();
    const gain = this.context.createGain();
    const now = this.context.currentTime;
    source.buffer = buffer;
    gain.gain.setValueAtTime(rise ? 0 : volume, now);
    if (rise) gain.gain.linearRampToValueAtTime(volume, now + rise);
    source.connect(gain).connect(this.out);
    return { source, gain };
  }

  private fade(sound: { source: AudioBufferSourceNode; gain: GainNode } | null, seconds: number) {
    if (!sound) return;
    const now = this.context.currentTime;
    sound.gain.gain.cancelScheduledValues(now);
    sound.gain.gain.setTargetAtTime(0, now, seconds / 3);
    sound.source.stop(now + seconds * 1.5);
  }

  /** 짧은 곡. 앞의 짧은 곡은 물러나고, 바탕 곡은 그동안 작아진다. */
  async play(style: Style, name: Cue, quiet: number) {
    const turn = ++this.turn;
    const buffer = await this.load(`${style}-${name}`);
    if (turn !== this.turn) return;
    this.fade(this.cue, 0.5);
    this.cue = null;
    if (!buffer) return;
    this.cue = this.start(buffer, 1, 0);
    this.cue.source.start();
    if (!this.bed) return;
    const { gain } = this.bed.gain;
    const now = this.context.currentTime;
    gain.cancelScheduledValues(now);
    gain.setTargetAtTime(UNDER, now, 0.12);
    gain.setTargetAtTime(BED, now + quiet, 0.9);
  }

  /** 여는 음악을 건너뛸 때. */
  hush() {
    this.turn++;
    this.fade(this.cue, 0.8);
    this.cue = null;
  }

  async loop(style: Style, on: boolean, rise = 1.6) {
    this.wanted = on;
    if (!on) {
      this.fade(this.bed, 1.2);
      this.bed = null;
      return;
    }
    if (this.bed) return;
    const buffer = await this.load(`${style}-loop`);
    if (this.bed || !buffer || !this.wanted) return;
    this.bed = this.start(buffer, BED, rise);
    Object.assign(this.bed.source, { loop: true, loopStart: EDGE, loopEnd: buffer.duration - EDGE });
    this.bed.source.start(0, EDGE);
  }

  close() {
    this.turn++;
    this.wanted = false;
    if (this.context.state !== "closed") void this.context.close();
  }
}
