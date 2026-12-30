import { useState } from "react";
import type { IconName } from "../../icons";
import { koreanDate, momentOf, todayInKorea } from "../../ui";

/** 서버가 저장하지 않고 계산하는 상태. 확인 완료 뒤 방송실 검사를 기다리는 동안도 review다. */
export type State = "draft" | "review" | "ready";
export const STATES: { state: State; name: string }[] = [
  { state: "draft", name: "초안" },
  { state: "review", name: "확인 중" },
  { state: "ready", name: "방송 준비 완료" },
];

export type Kind = "songs" | "sermon";
export const KINDS: Record<Kind, string> = { songs: "송리스트", sermon: "설교 자료" };

export interface Check {
  key: string;
  kind: "empty" | "unsure" | "song" | "video" | "bible" | "added" | "long" | "mark" | "label" | "name";
  where: string;
  reason: string;
  slide_id: number | null;
  song_id: number | null;
  done: boolean;
}
export interface Slide {
  id: number;
  name: string;
  /** < >로 묶은 구절은 빨간 글씨. 빈 줄이 있으면 두 장으로 나뉜다. */
  body: string;
  source: string;
  note: string;
  video: boolean;
}
export interface Title {
  uuid: string;
  title: string;
  library: string;
  /** 표기만 다르고 같은 제목. */
  exact: boolean;
}
export interface Song {
  id: number;
  title: string;
  marks: string[];
  note: string;
  how: "library" | "by_hand" | "lyrics" | "missing";
  linked: { uuid: string; title: string } | null;
  lyrics: string | null;
  /** 가사로 만든 자막. 한 칸이 한 장이다. */
  slides: string[];
}
export interface Paper {
  id: number;
  kind: Kind;
  sender: string;
  received_at: string;
  text: string;
}
/** 방송실 도우미에게 맡긴 전달. 도우미가 없으면 null. */
export interface Delivery {
  requested_at: string;
  checked_at: string | null;
  result: FileResult[] | null;
  playlist: string | null;
  playlist_problem: string | null;
}
export interface FileResult {
  title: string;
  state: "missing" | "different" | "same";
  slides: number;
  slides_found: number;
  /** null은 그 장이 없다는 뜻이다. */
  differences: { slide: number; expected: string | null; found: string | null }[];
}
/** 방송실 맥의 연결 상태. 도우미가 여러 대면 가장 최근에 접속한 때. */
export interface StudioState {
  connected: boolean;
  online: boolean;
  seen_at: string | null;
  /** 보관함의 곡 목록을 마지막으로 받은 때와 곡의 수. */
  library_at: string | null;
  library_songs: number;
}
/** 방송 준비를 마친 사람과 때. 방송실 도우미가 비교해 마쳤으면 by가 null이다. */
export type Prepared = { by: string | null; at: string };
export const preparedText = ({ by, at }: Prepared) => `${by ? `${by} 선생님이` : "방송실 도우미가 글자를 비교해"} ${momentOf(at)}에 준비를 마쳤습니다.`;

export interface Week {
  held_on: string;
  state: State;
  /** 글이나 곡 연결을 고칠 때마다 오르는 판. */
  revision: number;
  confirmed: { by: string; at: string } | null;
  ready: Prepared | null;
  /** 확인 완료한 뒤에 글이 바뀌어 다시 확인을 받아야 한다. */
  reopened: boolean;
  studio: StudioState;
  title: string | null;
  passage: string | null;
  notes: string[];
  manuscripts: Paper[];
  slides: Slide[];
  songs: Song[];
  checks: Check[];
  checks_left: number;
  font: string;
  delivery: Delivery | null;
  can_edit: boolean;
  /** 저장은 했지만 학생 이름일 수 있는 낱말이 있을 때. */
  warning: string | null;
}

/** 한 주의 화면 안에서 고른 자리. 원고를 다시 등록하면 번호(id)가 바뀌므로 몇 번째인지로 가리킨다. */
export type Spot = "papers" | "send" | `song-${number}` | `slide-${number}`;

export const weekPath = (day: string) => `/captions/${day}`;
export const hrefTo = (day: string, spot?: Spot | "add") => `#/captions/${day}${spot ? `/${spot}` : ""}`;

export function spotOf(week: Week, check: Check): Spot {
  if (check.slide_id !== null) return `slide-${week.slides.findIndex((slide) => slide.id === check.slide_id) + 1}`;
  if (check.song_id !== null) return `song-${week.songs.findIndex((song) => song.id === check.song_id) + 1}`;
  return "papers";
}
export const checksAt = (week: Week, spot: Spot) => week.checks.filter((check) => spotOf(week, check) === spot);
export const waitingAt = (week: Week, spot: Spot) => checksAt(week, spot).filter((check) => !check.done).length;

/** 왼쪽 목록의 순서. 확인할 곳도 이 순서로 넘긴다. */
export const spotsOf = (week: Week): Spot[] => [
  "papers",
  ...week.songs.map((_, at) => `song-${at + 1}` as const),
  ...week.slides.map((_, at) => `slide-${at + 1}` as const),
];

/** 지금 자리의 다음부터 찾아, 끝까지 가면 처음으로 돌아간다. 다른 곳이 없으면 null. */
export function nextSpot(week: Week, here: Spot | null): Spot | null {
  const order = spotsOf(week);
  const from = here ? order.indexOf(here) + 1 : 0;
  return [...order.slice(from), ...order.slice(0, from)].find((spot) => spot !== here && waitingAt(week, spot) > 0) ?? null;
}

export const nameOf = (week: Week, spot: Spot) => {
  const [kind, number] = spot.split("-");
  if (kind === "song") return week.songs[Number(number) - 1]?.title;
  if (kind === "slide") return week.slides[Number(number) - 1]?.name;
  return kind === "send" ? "방송실 전달" : "받은 원고";
};

const keyOf = (day: string, spot: Spot) => `captions/${day}/${spot}`;
/** 아직 저장하지 않은 글. 다른 자막에 다녀와도 남고, 저장하거나 취소하면 null이다. */
export function useUnsaved<T>(day: string, spot: Spot): [T | null, (next: T | null) => void] {
  const key = keyOf(day, spot);
  const [value, setValue] = useState(() => JSON.parse(sessionStorage.getItem(key) ?? "null") as T | null);
  const write = (next: T | null) => {
    setValue(next);
    if (next === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, JSON.stringify(next));
  };
  return [value, write];
}
export const isUnsaved = (week: Week, spot: Spot) => sessionStorage.getItem(keyOf(week.held_on, spot)) !== null;

/** 빈 줄마다 한 장. lines를 주면 한 장을 그 줄 수 이하로 더 나눈다. 서버가 글 파일을 만드는 규칙과 같다. */
export function pagesOf(text: string, lines: number | null = null): string[] {
  return text.split(/\n\s*\n/).flatMap((paragraph) => {
    const kept = paragraph.split("\n").map((line) => line.trim()).filter(Boolean);
    const size = lines ?? Math.max(kept.length, 1);
    return Array.from({ length: Math.ceil(kept.length / size) }, (_, at) => kept.slice(at * size, (at + 1) * size).join("\n"));
  });
}

/** 확인할 곳마다의 이름과, 문제가 없을 때 누르는 버튼. 버튼이 없는 것은 고쳐야만 끝난다. */
export const CHECKS: Record<Check["kind"], { name: string; accept?: string }> = {
  empty: { name: "빈 곳", accept: "없이 진행" },
  unsure: { name: "확실하지 않은 글", accept: "확인" },
  song: { name: "찬양 연결 필요" },
  video: { name: "영상 대기", accept: "확인" },
  bible: { name: "성경 구절", accept: "구절 확인" },
  added: { name: "원고에 없는 말", accept: "그대로 사용" },
  long: { name: "긴 글", accept: "그대로 사용" },
  mark: { name: "빨간 글씨 기호", accept: "그대로 사용" },
  label: { name: "자막에서 빠질 수 있는 줄", accept: "그대로 사용" },
  name: { name: "학생 정보" },
};

export const SONG_STATES: Record<Song["how"], { name: string; icon: IconName }> = {
  library: { name: "보관함 연결", icon: "link" },
  by_hand: { name: "방송실에서 확인", icon: "circle-check" },
  lyrics: { name: "가사 등록", icon: "captions" },
  missing: { name: "연결 필요", icon: "triangle-alert" },
};

const DAY_MS = 86_400_000;
/** 오늘부터 앞으로의 주일들. */
export function comingSundays(count: number): { value: string; label: string }[] {
  const today = Date.parse(todayInKorea());
  const first = today + ((7 - new Date(today).getUTCDay()) % 7) * DAY_MS;
  return Array.from({ length: count }, (_, week) => {
    const value = new Date(first + week * 7 * DAY_MS).toISOString().slice(0, 10);
    return { value, label: koreanDate(value) };
  });
}
