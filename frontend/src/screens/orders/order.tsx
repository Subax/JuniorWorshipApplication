import { type ReactNode, useEffect, useRef } from "react";
import type { Me } from "../../api";
import { Icon, type IconName } from "../../icons";
import { monthDay } from "../../ui";

export type OfferState = "draft" | "open" | "closed";
export interface OfferFields {
  name: string;
  price: number;
  closes_on: string;
  /** 보호자의 신청 화면에 보이는 안내. */
  note: string;
}
export interface OfferRow extends OfferFields {
  id: number;
  state: OfferState;
  orders: number;
  quantity: number;
  paid: number;
}
export interface Overview {
  offers: OfferRow[];
  account_ready: boolean;
  /** 사람이 확인할 입금. */
  deposits_open: number;
  /** 보내지 못했거나 결과를 모르는 안내. */
  letters_stopped: number;
  /** 자동 안내가 나가지 않는 이유. 모두 나갈 수 있으면 null. */
  letters_off: string | null;
}
/** 입금이 없는 신청에서 확인할 것: 입금 기한이 지남, 짧은 시간에 몰림, 같은 번호로 여러 건. */
export type Sign = "late" | "together" | "same_phone";
/** received, queued, offered는 행사 신청에만 있다: 입금 없는 확정, 대기, 자리 안내. */
export type OrderState = "waiting" | "paid" | "cancelled" | "received" | "queued" | "offered";
export interface Order {
  number: number;
  quantity: number;
  amount: number;
  ordered_at: string;
  handed_at: string | null;
  /** 보관 기한이 지나 삭제했으면 이름, 학년, 연락처가 null이다. */
  child_name: string | null;
  grade: number | null;
  phone: string | null;
  student_id: number | null;
  student: string | null;
  class_name: string | null;
  state: OrderState;
  paid_amount: number;
  /** 금액보다 적게 입금했지만 선생님이 직접 확정한 이유. */
  short_reason: string | null;
  signs: Sign[];
  /** 이름과 학년이 같은 학생이 한 명뿐일 때만 있다. */
  suggestion: { id: number; name: string; grade: number; class_name: string | null } | null;
}
export interface Offer extends OfferFields {
  id: number;
  state: OfferState;
  forgotten_at: string | null;
  share: Share | null;
  summary: {
    orders: number;
    quantity: number;
    paid_orders: number;
    waiting_amount: number;
    handed: number;
    by_grade: { grade: number; quantity: number }[];
    by_class: { class_name: string; quantity: number }[];
  };
  orders: Order[];
}
export interface Share {
  title: string;
  description: string;
  /** 교회 밖에서 여는 주소가 아직 없으면 null. */
  url: string | null;
  text: string;
  kakao_js_key: string | null;
}

/** 교역자는 보기만 한다. 서버도 같은 기준으로 막는다. */
export const editsOrders = (me: Me) => me.role === "admin" || me.roles.includes("events");

export const won = (amount: number) => `${amount.toLocaleString("ko-KR")}원`;

export const OFFER_STATES: Record<OfferState, string> = { draft: "받기 전", open: "받는 중", closed: "마감" };
export const untilText = ({ state, closes_on }: { state: OfferState; closes_on: string }) =>
  state === "closed" ? `마감일 ${monthDay(closes_on)}` : `${monthDay(closes_on)}까지`;

const TONES = { sun: "bg-sun text-sun-ink", leaf: "bg-leaf text-ink", plain: "text-soft inset-ring inset-ring-rim" };
/** 짧은 상태. 노랑은 사람이 확인할 곳에만 쓴다. */
export const Chip = ({ tone, icon, children }: { tone: keyof typeof TONES; icon?: IconName; children: ReactNode }) => (
  <span className={`inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-full px-3 text-base leading-snug font-semibold ${TONES[tone]}`}>
    {icon && <Icon name={icon} className="size-4.5" />}
    {children}
  </span>
);

/** 일부만 입금되어 아직 확정하지 않은 신청. */
export const partlyPaid = ({ state, paid_amount }: Pick<Order, "state" | "paid_amount">) => state === "waiting" && paid_amount > 0;

/** 입금 상태. 낸 돈이 금액과 다르면 얼마나 다른지 알린다. */
export function Money({ order }: { order: Pick<Order, "state" | "amount" | "paid_amount"> }) {
  if (order.state === "cancelled") return <Chip tone="plain">취소</Chip>;
  if (partlyPaid(order))
    return (
      <Chip tone="sun" icon="triangle-alert">
        일부 입금, {won(order.amount - order.paid_amount)} 남음
      </Chip>
    );
  if (order.state === "waiting") return <Chip tone="plain">입금 전</Chip>;
  if (order.state === "queued") return <Chip tone="plain">대기</Chip>;
  if (order.state === "offered") return <Chip tone="plain">자리 안내</Chip>;
  if (order.state === "received")
    return (
      <Chip tone="leaf" icon="circle-check">
        참가 확정
      </Chip>
    );
  const gap = order.paid_amount - order.amount;
  if (gap === 0)
    return (
      <Chip tone="leaf" icon="circle-check">
        입금 확인
      </Chip>
    );
  // 부족한 채로 확정된 신청은 선생님이 이유를 적고 직접 확정한 것이다.
  if (gap < 0)
    return (
      <Chip tone="leaf" icon="circle-check">
        직접 확정, {won(-gap)} 부족
      </Chip>
    );
  return (
    <Chip tone="sun" icon="triangle-alert">
      {won(gap)} 더 입금
    </Chip>
  );
}

/** 목록에서 센 값이 바뀌었을 때만 자세한 내용을 다시 읽는다. 명단을 읽을 때마다 조회 기록이 남기 때문이다. */
export function useFollow(value: string | number, reload: () => unknown) {
  const last = useRef(value);
  useEffect(() => {
    if (last.current === value) return;
    last.current = value;
    void reload();
  }, [value, reload]);
}
