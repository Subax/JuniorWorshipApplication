export interface SafetyCard {
  id: number;
  name: string;
  grade: number;
  class_name: string | null;
  /** null은 묻지 않은 것, 빈 목록은 없음. */
  allergies: string[] | null;
  health_note: string | null;
  going_home: string | null;
  emergency_contacts: string[] | null;
  pickup_people: string[] | null;
  guardian: string | null;
  phone: string | null;
  /** 비어 있는 칸의 이름. */
  missing: string[];
  /** 오늘 대타로 맡은 반의 아이. 아이 문서와 사고 기록은 열 수 없다. */
  cover: boolean;
}

interface Report {
  id: number;
  happened_at: string;
  place: string;
  what: string;
  action: string;
  guardian_told: boolean;
  /** 정정한 까닭. 처음 기록에는 없다. */
  reason: string | null;
  recorded_at: string;
  teacher: string;
}
export interface Incident extends Report {
  /** 정정하기 전의 내용. 최근 것이 먼저다. */
  earlier: Report[];
}

/** "할머니 010-0000-1002"를 이름과 번호로 나눈다. 번호를 찾지 못하면 적힌 대로 보여 준다. */
export function contactOf(text: string): { who: string; phone: string | null } {
  const phone = /0\d{1,2}[- ]?\d{3,4}[- ]?\d{4}/.exec(text)?.[0] ?? null;
  return { who: (phone ? text.replace(phone, "") : text).trim() || "비상 연락처", phone };
}
export const telOf = (phone: string) => `tel:${phone.replace(/\D/g, "")}`;
