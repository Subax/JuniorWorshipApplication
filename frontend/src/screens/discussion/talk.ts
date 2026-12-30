import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, call, get } from "../../api";
import { momentOf, usePolling } from "../../ui";

export type Mode = "meeting" | "days";
export type Result = "keep" | "fix" | "stop";
export const ASK = 1;
export const WRITE = 2;
export const REPLY = 3;
export const VOTE = 4;
export const PLAN = 5;
export const STAGE_NAMES = ["질문 등록", "아이디어 작성", "의견 추가", "아이디어 투표", "실행 계획"];

/** by는 실행 계획 단계부터 나온다. 그전에는 서버가 이름을 보내지 않는다. */
interface Written {
  text: string;
  mine: boolean;
  by: string | null;
}
export interface Card extends Written {
  id: string;
  replies: Written[];
}
/** 비슷한 카드를 묶은 하나의 안. votes는 투표를 마감한 뒤에만 있다. */
export interface Idea {
  id: string;
  cards: string[];
  votes: number | null;
  my_vote: boolean;
  good: number | null;
  easy: number | null;
  top: boolean;
  worries: string[];
}
export interface Trial {
  title: string;
  owner_id: number;
  owner: string;
  due_on: string;
  look_for: string;
  result: Result | null;
  note: string | null;
}
export interface PollOption {
  emoji: string;
  label: string;
}
export interface Talk {
  id: number;
  question: string;
  limits: string[];
  mode: Mode;
  stage: number;
  due_at: string | null;
  now: string;
  /** 토론을 연 사람, 결정할 사람, 관리자. */
  leads: boolean;
  decides: boolean;
  can_go_on: boolean;
  people: number;
  done: number;
  i_am_done: boolean;
  cards: Card[];
  hidden_cards: number;
  ideas: Idea[];
  voting_closed: boolean;
  votes_left: number;
  decision: { idea: string; reason: string; against_votes: boolean } | null;
  plan: Trial | null;
  finished: boolean;
  poll: { options: PollOption[]; counts: number[]; open: boolean } | null;
  draft: { decider_id: number | null; people: number[] } | null;
  names: { host: string; decider: string; people: string[] } | null;
  /** 저장은 했지만 아이 이름일 수 있는 낱말이 있을 때의 안내. */
  warning: string | null;
}
export interface Seed {
  id: string;
  text: string;
  discussion_id: number;
  question: string;
}

export const RESULTS: { value: Result; label: string; note: string }[] = [
  { value: "keep", label: "계속", note: "효과가 있어서 이어 갑니다." },
  { value: "fix", label: "수정", note: "고쳐서 다시 해 봅니다." },
  { value: "stop", label: "중단", note: "이번에는 여기에서 마칩니다." },
];
export const MODES: { value: Mode; label: string; note: string }[] = [
  { value: "meeting", label: "30분 모임", note: "모인 자리에서 단계마다 3분에서 12분씩 진행합니다." },
  { value: "days", label: "3일 진행", note: "각자 편한 시간에 하루에 한 단계씩 참여합니다." },
];

const POLL_MS: Record<Mode, number> = { meeting: 3_000, days: 8_000 };

export type Change = (method: "POST" | "PUT" | "DELETE", path: string, body?: unknown) => Promise<Talk>;

/** 열어 둔 토론. 다른 선생님이 진행한 내용도 몇 초마다 자동으로 들어온다. */
export function useTalk(id: string) {
  const path = `/discussions/${id}`;
  const [talk, setTalk] = useState<Talk | null>(null);
  const [trouble, setTrouble] = useState<unknown>(null);
  /** 늦게 온 답이 방금 바꾼 내용을 덮지 않도록 마지막 요청의 답만 쓴다. */
  const turn = useRef(0);
  const changing = useRef(false);

  const read = useCallback(async () => {
    const mine = ++turn.current;
    try {
      const found = await get<Talk>(path);
      if (mine !== turn.current) return;
      setTalk(found);
      setTrouble(null);
    } catch (error) {
      if (mine === turn.current) setTrouble(error);
    }
  }, [path]);

  const change = useCallback<Change>(
    async (method, rest, body) => {
      const mine = ++turn.current;
      changing.current = true;
      try {
        const next = await call<Talk>(method, `${path}${rest}`, body);
        if (mine === turn.current) {
          setTalk(next);
          setTrouble(null);
        }
        return next;
      } catch (error) {
        // 그사이 단계가 넘어갔을 수 있으므로 지금 모습을 다시 읽는다.
        if (error instanceof ApiError && error.status === 409) void read();
        throw error;
      } finally {
        changing.current = false;
      }
    },
    [path, read],
  );

  useEffect(() => void read(), [read]);
  usePolling(() => changing.current || read(), POLL_MS[talk?.mode ?? "days"]);
  return { talk, trouble, read, change };
}

/** 적던 글. 단계가 넘어가거나 화면을 새로 열어도 이 창을 닫기 전까지 남는다. key가 바뀌면 부르는 화면도 새로 그려야 한다. */
export function useKept<T>(key: string, blank: T): [T, (next: T) => void] {
  const name = `kept/${key}`;
  const [value, setValue] = useState<T>(() => {
    const kept = sessionStorage.getItem(name);
    return kept === null ? blank : (JSON.parse(kept) as T);
  });
  const write = useCallback(
    (next: T) => {
      setValue(next);
      if (JSON.stringify(next) === JSON.stringify(blank)) sessionStorage.removeItem(name);
      else sessionStorage.setItem(name, JSON.stringify(next));
    },
    // blank는 비었는지 비교할 때만 쓰므로 처음 값이면 충분하다.
    [name],
  );
  return [value, write];
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** 서버의 시계로 잰 남은 시간. 1초마다 줄어든다. */
export function useLeft(talk: Pick<Talk, "due_at" | "now">): number | null {
  const skew = useMemo(() => Date.parse(talk.now) - Date.now(), [talk.now]);
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  return talk.due_at === null ? null : Math.max(0, Date.parse(talk.due_at) - Date.now() - skew);
}

export const clockOf = (left: number) => {
  const seconds = Math.ceil(left / 1000);
  return `${Math.floor(seconds / 60)}:${`${seconds % 60}`.padStart(2, "0")}`;
};

/** "1일 2시간 남음". 하루가 안 남으면 시간과 분까지 적는다. */
export function leftText(left: number): string {
  if (left <= 0) return "시간 종료";
  if (left >= DAY) return `${Math.floor(left / DAY)}일 ${Math.floor((left % DAY) / HOUR)}시간 남음`;
  if (left >= HOUR) return `${Math.floor(left / HOUR)}시간 ${Math.floor((left % HOUR) / MINUTE)}분 남음`;
  return `${Math.ceil(left / MINUTE)}분 남음`;
}
export const untilText = (due: string) => `${momentOf(due)}까지`;

/** 안에 든 카드의 글. 묶음이면 여러 줄이다. */
export const cardsOf = (talk: Talk, idea: Idea) => talk.cards.filter((card) => idea.cards.includes(card.id));
/** 짧게 부르는 이름. 묶음은 첫 카드의 글을 쓴다. */
export function nameOf(talk: Talk, idea: Idea): string {
  const [first, ...rest] = cardsOf(talk, idea);
  return `${first?.text ?? ""}${rest.length > 0 ? ` 외 ${rest.length}장` : ""}`;
}
