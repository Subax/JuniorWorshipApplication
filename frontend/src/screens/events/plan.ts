import type { IconName } from "../../icons";
import { periodOf } from "../../meals";
import { todayInKorea } from "../../ui";
import { shiftDay, shiftMonth, sundayBefore } from "../DayPicker";

export type Kind = "season" | "program" | "event" | "staff";
/** 달력의 한 줄. 일정과 이어지지 않은 행사는 id가 없고, 행사와 이어진 일정은 event_id가 있다. */
export interface Item {
  id: number | null;
  event_id: number | null;
  title: string;
  kind: Kind;
  starts_on: string;
  ends_on: string;
  /** false면 달만 정해진 일정. 날짜는 그 달의 1일이다. */
  dated: boolean;
  /** 아직 확정되지 않은 일정. */
  tentative: boolean;
  note: string;
  /** 일정표를 읽을 때 원본과 비교해 보라고 남긴 말. */
  checks: string[];
}
export interface YearPlan {
  items: Item[];
  can_edit: boolean;
}

/** 색은 바탕과 점에 쓰고, 이름은 언제나 글자로도 보여 준다. */
export const KINDS: Record<Kind, { name: string; icon: IconName; tint: string; dot: string }> = {
  season: { name: "교회력", icon: "church", tint: "bg-[#e8e1f5]", dot: "bg-[#7a5fb5]" },
  program: { name: "교육활동", icon: "book-open", tint: "bg-[#d5ecf0]", dot: "bg-[#2b7d92]" },
  event: { name: "행사", icon: "tent", tint: "bg-leaf-deep", dot: "bg-button" },
  staff: { name: "교사 모임", icon: "users-round", tint: "bg-[#fbe4d0]", dot: "bg-[#b0622a]" },
};
export const KIND_LIST = Object.keys(KINDS) as Kind[];

export const CALENDAR = "#/events/calendar";
export const IMPORT = `${CALENDAR}/import`;

export const keyOf = (item: Item) => `${item.id ?? "event"}-${item.event_id}`;
export const monthOf = (day: string) => day.slice(0, 7);
export const monthName = (month: string) => `${Number(month.slice(0, 4))}년 ${Number(month.slice(5))}월`;
export const monthsOf = (year: number) => Array.from({ length: 12 }, (_, n) => `${year}-${`${n + 1}`.padStart(2, "0")}`);

/** 그 달이 들어 있는 주. 주일부터 토요일까지 일곱 날씩이다. */
export function weeksOf(month: string): string[][] {
  const weeks: string[][] = [];
  for (let sunday = sundayBefore(`${month}-01`); sunday < `${shiftMonth(month, 1)}-01`; sunday = shiftDay(sunday, 7))
    weeks.push(Array.from({ length: 7 }, (_, n) => shiftDay(sunday, n)));
  return weeks;
}

export const isIn = (item: Item, first: string, last: string) => item.dated && item.starts_on <= last && item.ends_on >= first;
/** 그 달에 하루라도 걸친 일정. 날짜 미정은 넣지 않는다. */
export const inMonth = (items: Item[], month: string) => items.filter((item) => isIn(item, `${month}-01`, `${month}-31`));
export const undatedIn = (items: Item[], month: string) => items.filter((item) => !item.dated && monthOf(item.starts_on) === month);

export const daysBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);

/** 한 주에 놓을 띠. 겹치는 일정은 다음 줄로 내리고, 먼저 시작한 일정이 위에 온다. */
export function bandsOf(items: Item[], week: string[]) {
  const [first, last] = [week[0]!, week[6]!];
  const taken: number[] = [];
  return items
    .filter((item) => isIn(item, first, last))
    .map((item) => {
      const from = Math.max(0, daysBetween(first, item.starts_on));
      const to = Math.min(6, daysBetween(first, item.ends_on));
      let lane = taken.findIndex((until) => until < from);
      if (lane === -1) lane = taken.length;
      taken[lane] = to;
      return { item, from, to, lane, begins: item.starts_on >= first, ends: item.ends_on <= last };
    });
}

export const whenOf = (item: Pick<Item, "dated" | "starts_on" | "ends_on">) => (item.dated ? periodOf(item) : `${Number(item.starts_on.slice(5, 7))}월 중, 날짜 미정`);

/** 저장할 때 보내는 모양. 저장을 취소하려면 이전 모습을 checks까지 그대로 보낸다. */
export const bodyOf = ({ title, kind, starts_on, ends_on, dated, tentative, note }: Item) => ({ title, kind, starts_on, ends_on, dated, tentative, note });

/** 행사 화면에서 마지막으로 고른 보기. 다음에 메뉴를 열 때 그대로 나온다. */
const SAVED = "events-view";
export type View = "list" | "calendar";
export const VIEWS: Record<View, string> = { list: "목록", calendar: "캘린더" };
export const savedView = (): View => (localStorage.getItem(SAVED) === "calendar" ? "calendar" : "list");
export const saveView = (view: View) => localStorage.setItem(SAVED, view);

/** 마지막으로 본 달이나 해. 다른 화면에 다녀와도 그대로 이어서 본다. */
let seen: string | null = null;
export const lastSeen = () => seen ?? monthOf(todayInKorea());
export const remember = (at: string) => {
  seen = at;
};
