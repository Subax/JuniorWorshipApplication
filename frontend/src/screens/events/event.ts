import type { Person } from "../../api";
import { type Meal, daysOf } from "../../meals";
import type { Ask } from "../../outside/EventForm";
import { shortDate, todayInKorea } from "../../ui";
import type { OfferState, Order, Share } from "../orders/order";

export interface Task {
  id: number;
  title: string;
  owner_id: number | null;
  owner: string | null;
  due_on: string;
  done: boolean;
  /** 함께 숨길 준비 단계. */
  step: "costs" | null;
}

/** 행사마다 켜고 끄는 준비 단계. */
export const STEPS = ["signup", "notices", "meals", "rooms", "check", "costs", "review"] as const;
export type Step = (typeof STEPS)[number];
/** 준비 순서에서 기본 단계의 줄. */
export const LINES = ["form", ...STEPS] as const;
export type Line = (typeof LINES)[number];
/** 어느 줄이나 직접 추가한 단계(번호)의 다음인지. null은 맨 앞. */
export type After = Line | number | null;
/** 선생님이 직접 추가한 준비 단계. */
export interface OwnStep {
  id: number;
  name: string;
  owner_id: number | null;
  owner: string | null;
  due_on: string | null;
  note: string;
  done: boolean;
  /** 바로 앞에 있는 기본 단계의 줄. */
  after: Line | null;
}

/** 행사 목록의 한 줄. 끝나는 날은 신청 양식을 저장했거나 캘린더의 여러 날 일정에서 시작한 행사에만 있다. */
export interface PlannedEvent {
  id: number;
  name: string;
  held_on: string;
  ends_on: string | null;
  place: string;
  /** 드라이브 없이 등록했으면 null. 연결한 뒤에 만든다. */
  folder_id: string | null;
  folder_link: string | null;
  tasks: Task[];
  /** 켠 준비 단계. */
  steps: Step[];
  /** 놓인 순서대로. */
  own_steps: OwnStep[];
}
export interface Planner {
  /** 행사 폴더를 만들 구글 드라이브. */
  connected: boolean;
  events: PlannedEvent[];
  teachers: Person[];
}

/** 신청 양식과 진행. 양식을 저장하기 전에는 state가 null이다. */
export interface Signup {
  id: number;
  name: string;
  starts_on: string;
  ends_on: string;
  place: string;
  price: number | null;
  closes_on: string | null;
  note: string | null;
  state: OfferState | null;
  capacity: number | null;
  meals_lock_at: string | null;
  gathering: string | null;
  supplies: string | null;
  asks: Ask[];
  ask_choices: Record<Ask, string>;
  meals: Meal[];
  notices_approved: boolean;
  can_edit: boolean;
  can_see_list: boolean;
  account_ready: boolean;
  share: Share | null;
}

/** 행사에 신청한 아이. */
export interface Application extends Omit<Order, "quantity" | "handed_at"> {
  waiting_number: number | null;
  offered_until: string | null;
  /** 지금 기한의 자리 안내를 알림톡으로 보냈는지. 답을 기다리는 가정이 아니면 null. */
  told: boolean | null;
  /** 기한 안에 답하지 않아 취소된 신청. */
  missed: boolean;
  meals: number[];
  gender: "남" | "여" | null;
  bus: boolean | null;
  /** 빈 목록은 '없음', null은 답을 받지 않음. */
  allergies: string[] | null;
  medicine: string | null;
  health_agreed: boolean | null;
}

export const isOver = ({ ends_on }: { ends_on: string }) => ends_on < todayInKorea();
export const isOn = ({ starts_on, ends_on }: { starts_on: string; ends_on: string }) => starts_on <= todayInKorea() && !isOver({ ends_on });

/** 행사의 첫날부터 마지막 날까지. */
export function datesOf(from: string, to: string): string[] {
  const found: string[] = [];
  const day = new Date(`${from}T00:00:00Z`);
  for (let left = 60; left > 0 && day.toISOString().slice(0, 10) <= to; left--) {
    found.push(day.toISOString().slice(0, 10));
    day.setUTCDate(day.getUTCDate() + 1);
  }
  return found;
}

/** 식사를 날짜로 묶는다. */
export const byDay = <T extends { day: string }>(meals: T[]) => daysOf(meals).map((day) => ({ day, meals: meals.filter((meal) => meal.day === day) }));

export const mealName = ({ day, name }: { day: string; name: string }) => `${shortDate(day)} ${name}`;

/** 날짜마다 눌러서 고르는 식사. */
export const NAMES = ["아침", "점심", "저녁"];
