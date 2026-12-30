import type { IconName } from "../../icons";
import { monthDay } from "../../ui";

export type Kind = "event" | "idea" | "place" | "supply" | "lesson";
export interface PageLink {
  id: number;
  kind: Kind;
  title: string;
}
export interface Contents {
  contents: { kind: Kind; name: string; pages: (PageLink & { event_id: number | null; starts_on: string | null; saved_at: string })[] }[];
  /** 저장하기 전의 초안. 정리하는 선생님에게는 모두, 다른 선생님에게는 직접 만든 초안만 온다. */
  drafts: { id: number; event_id: number | null; discussion_id: number | null; created_at: string; title: string }[];
  can_edit: boolean;
}
export interface Sentence {
  section: string;
  text: string;
  sources: number[];
}
export type SourceKind = "record" | "review" | "discussion" | "drive" | "note";
export interface Source {
  id: number;
  kind: SourceKind;
  name: string;
}
export interface WikiPage extends PageLink {
  event_id: number | null;
  revision: number;
  sentences: Sentence[];
  links: PageLink[];
  linked_from: PageLink[];
  saved_at: string;
  teacher: string;
  summary: { name: string; value: string }[];
  sources: Source[];
  sections: string[];
  can_edit: boolean;
}
/** 고친 뒤의 답에는 아이 이름일 수 있는 낱말의 안내가 함께 온다. */
export type SavedPage = WikiPage & { warning: string | null };

export interface DraftSentence extends Sentence {
  id: number;
  /** 바꾸기 전의 문장. */
  old: string | null;
  reasons: string[];
  /** open은 확인할 문장, out은 제외한 문장. */
  state: "open" | "ok" | "done" | "out";
  by_ai: boolean;
}
export interface DraftPage {
  page_id: number | null;
  kind: Kind;
  title: string;
  sentences: DraftSentence[];
  sections: string[];
  summary: { name: string; value: string }[];
  /** 저장하기 전에 정할 제목. name은 가린 이름이 있는 제목, similar는 비슷한 제목의 페이지(page)가 있는 제목. */
  ask: { reason: "name"; page: null } | { reason: "similar"; page: { id: number; title: string } } | null;
}
export interface Draft {
  id: number;
  event_id: number | null;
  discussion_id: number | null;
  pages: DraftPage[];
  /** 확인할 문장의 수. */
  left: number;
  /** 제목을 정할 페이지의 수. */
  titles_left: number;
  /** 위키에 저장할 수 있는 선생님인지. 초안을 만든 선생님은 고칠 수만 있다. */
  can_save: boolean;
  dropped: number;
  reason_names: Record<string, string>;
  sources: (Source & { text: string })[];
  warning: string | null;
}
export interface AiStatus {
  on: boolean;
  /** 쓸 수 없는 이유. */
  reason: string | null;
}

export const WIKI = "#/wiki";
export const KINDS: Record<Kind, { name: string; icon: IconName }> = {
  event: { name: "행사", icon: "tent" },
  idea: { name: "아이디어", icon: "lightbulb" },
  place: { name: "장소와 업체", icon: "map-pin" },
  supply: { name: "준비물", icon: "backpack" },
  lesson: { name: "배운 점", icon: "graduation-cap" },
};
export const SOURCE_ICONS: Record<SourceKind, IconName> = {
  record: "database",
  review: "message-square-text",
  discussion: "lightbulb",
  drive: "folder",
  note: "pencil",
};

/** 저장된 시각을 날짜로 바꾼다. */
export const dayOf = (at: string) => {
  const day = new Date(at).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
  return `${day.slice(0, 4)}년 ${monthDay(day)}`;
};
/** 연도별로 모아 보여 줄 때는 제목 앞의 연도를 뺀다. */
export const withoutYear = (title: string) => title.replace(/^\d{4}(년)? /, "");
