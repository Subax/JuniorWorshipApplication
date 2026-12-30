import type { Attendee } from "../api";

/** 정시는 초록, 지각은 노랑, 결석은 빨강. 출석이 나오는 모든 화면에서 이 색을 쓴다. fill은 칸의 색, look은 고른 버튼의 색. */
export const STATES = [
  { state: "on_time", label: "정시", fill: "bg-on-time", look: "aria-pressed:bg-on-time aria-pressed:text-mark-ink" },
  { state: "late", label: "지각", fill: "bg-late", look: "aria-pressed:bg-late aria-pressed:text-mark-ink" },
  { state: "absent", label: "결석", fill: "bg-absent", look: "aria-pressed:bg-absent aria-pressed:text-white" },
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
