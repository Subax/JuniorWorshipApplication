export interface CardEntry {
  id: number;
  name: string;
  grade: number;
  class_name: string | null;
  /** 내가 담임이거나 오늘 대타로 맡은 반의 아이. */
  mine: boolean;
  /** null은 묻지 않은 것, 빈 목록은 없음. */
  allergies: string[] | null;
}
/** 전화번호는 목록에 없고, 아이를 고른 뒤에만 읽는다. */
export interface SafetyCard extends Omit<CardEntry, "mine"> {
  health_note: string | null;
  going_home: string | null;
  emergency_contacts: string[] | null;
  pickup_people: string[] | null;
  guardian: string | null;
  phone: string | null;
  /** 비어 있는 칸의 이름. */
  missing: string[];
  can_edit: boolean;
}

interface Report {
  id: number;
  happened_at: string;
  place: string;
  what: string;
  action: string;
  guardian_told: boolean;
  /** 정정한 이유. 처음 기록에는 없다. */
  reason: string | null;
  recorded_at: string;
  teacher: string;
}
export interface Incident extends Report {
  /** 정정하기 전의 내용. 최근 것이 먼저다. */
  earlier: Report[];
  /** 내가 남겼거나 이 아이의 문서를 고칠 수 있다. */
  can_correct: boolean;
}

/** "할머니 010-0000-1002"를 이름과 번호로 나눈다. 번호를 찾지 못하면 적힌 대로 보여 준다. */
export function contactOf(text: string): { who: string; phone: string | null } {
  const phone = /0\d{1,2}[- ]?\d{3,4}[- ]?\d{4}/.exec(text)?.[0] ?? null;
  return { who: (phone ? text.replace(phone, "") : text).trim() || "비상 연락처", phone };
}
export const telOf = (phone: string) => `tel:${phone.replace(/\D/g, "")}`;
