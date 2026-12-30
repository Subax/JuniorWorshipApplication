export interface Scene {
  place: number;
  /** 예배 순서의 이름. */
  part: string;
  /** 콘솔에 저장한 장면의 이름. */
  name: string;
}
export interface Channel {
  id: number;
  number: number;
  name: string;
  target_db: number | null;
  level_db: number | null;
  level_at: string | null;
  fader_db: number | null;
  /** 제안하는 조절량. 없으면 note에 이유가 있다. */
  change_db: number | null;
  note: string;
}
export interface Move {
  id: number;
  number: number;
  from_db: number;
  to_db: number;
  state: "approved" | "sent" | "applied" | "refused" | "expired" | "unknown";
  problem: string | null;
  approved_at: string;
  teacher: string;
}
export interface Backup {
  id: number;
  made_on: string;
  kept_at: string;
  restored_on: string | null;
  teacher: string;
}
export interface SoundInfo {
  stages: { stage: number; name: string; available: boolean; note: string }[];
  guides: { console: string; url: string; steps: string[]; caution: string }[];
  /** 방송실 도우미가 알려 준 콘솔. 연결한 적이 없으면 null. */
  console: { console: string | null; connected: boolean; problem: string | null; seen_at: string; notice: string | null } | null;
  backup: Backup | null;
  scenes: Scene[];
  /** 오늘 마지막으로 바꿨다고 표시한 장면. */
  scene: { place: number; name: string; switched_at: string } | null;
  next_scene: Scene | null;
  service: { held_on: string; started_at: string } | null;
  channels: Channel[];
  limits: { step_db: number; span_db: number };
  moves: Move[];
  can_edit: boolean;
}

export const db = (value: number) => `${value < 0 ? "−" : ""}${Math.abs(value).toFixed(1)}dB`;
export const moveText = (change: number) => `${Math.abs(change).toFixed(1).replace(".0", "")}dB ${change > 0 ? "올림" : "내림"}`;

/** 콘솔의 소리 크기는 0보다 작은 값이다. 숫자판에 빼기가 없는 휴대폰이 있어 숫자만 적으면 빼기로 읽는다. */
export function loudness(text: string): number | null {
  const size = Number(text.trim().replace(/^[−-]/, ""));
  return text.trim() === "" || Number.isNaN(size) || size > 150 ? null : -size;
}
export const LOUDNESS_HINT = "콘솔 화면의 숫자를 적습니다. 빼기 표시는 적지 않아도 됩니다.";
