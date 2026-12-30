import type { Attendee } from "../api";

export const STATES = [
  { state: "on_time", label: "정시", look: "aria-pressed:bg-main" },
  { state: "late", label: "지각", look: "aria-pressed:bg-main" },
  { state: "absent", label: "결석", look: "aria-pressed:bg-line" },
] as const;

export const ATTITUDES = [
  { score: 3, label: "아주 좋음" },
  { score: 2, label: "좋음" },
  { score: 1, label: "노력 중" },
];

export type Mark = Pick<Attendee, "state" | "attitude">;

/** 저장된 값을 화면의 글로 바꾼다. */
export const labelOf = (value: Mark["state"] | Mark["attitude"]) =>
  STATES.find(({ state }) => state === value)?.label ?? ATTITUDES.find(({ score }) => score === value)?.label ?? "미입력";
