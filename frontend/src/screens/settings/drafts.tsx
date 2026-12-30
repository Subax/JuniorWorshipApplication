import { type Dispatch, type ReactNode, type SetStateAction, createContext, useCallback, useContext, useMemo, useState } from "react";
import { ApiError, type Award, type Duties, type Place, type Theme, type Week, call, get, post } from "../../api";
import { useToast } from "../../ui";

/** 배경 사진 한 장. 기간이 없으면 평소에 쓴다. */
export interface Background {
  picture: string;
  places: Place[];
  starts_on: string | null;
  ends_on: string | null;
}
export type AlertName = "duty" | "manito_hello" | "manito_meet" | "order_received" | "order_paid" | "event_received" | "event_paid" | "event_unpaid" | "event_soon" | "event_after" | "event_seat";
export interface Values {
  church: { name: string; ministry: string; logo: string | null };
  theme: Theme;
  backgrounds: { items: Background[] };
  mottos: { years: Record<string, string> };
  worship: { starts_at: string };
  grades: { min: number; max: number };
  absence: { weeks: number };
  talents: { presets: { reason: string; amount: number }[]; amounts: number[] };
  awards: { kinds: Award[] };
  faces: { auto: number; ask: number; margin: number; near: number; template_days: number };
  alerts: {
    channel_id: string;
    sender_phone: string;
    hour: number;
    texts: Record<AlertName, string>;
    approved: Partial<Record<AlertName, { template_id: string; text: string }>>;
  };
  textbook: { weeks: Week[] };
  orders: { bank: string; number: string; holder: string; keep_days: number; auto_send: boolean };
  choices: { records: string[]; receipts: string[] };
  perspectives: { cards: { name: string; question: string }[] };
  captions: { style: { long_chars: number; service_minutes: number; template: string; font: string } };
  modules: { on: string[] };
  ai: { provider: "off" | "gemini"; model: string; monthly_limit: number };
  studio_ai: { on: boolean };
  /** 역할마다 숨긴 화면. none은 역할이 없는 선생님. */
  screens: { hidden: Record<Duties | "none", string[]> };
}
export type Key = keyof Values;
export interface Settings {
  values: Values;
  names: Record<Key, string>;
  alert_states: Record<AlertName, "미등록" | "승인 대기" | "승인">;
  alert_variables: Record<AlertName, string[]>;
  modules: string[];
}
export interface Change {
  id: number;
  key: string;
  name: string;
  before: unknown;
  after: unknown;
  changed_at: string;
  teacher: string | null;
}

type Draft = Partial<Values>;
/** 미리보기에서 크게 보는 화면. picture가 없으면 오늘 나오는 배경을 보여 준다. */
interface Look {
  place: Place;
  picture?: string | null;
}
const Drafts = createContext<{
  draft: Draft;
  setDraft: (update: (now: Draft) => Draft) => void;
  look: Look;
  setLook: Dispatch<SetStateAction<Look>>;
}>({ draft: {}, setDraft: () => undefined, look: { place: "tablet" }, setLook: () => undefined });

/** 아직 적용하지 않은 값. 다른 메뉴에 다녀와도 남도록 화면보다 바깥에 둔다. */
export function DraftHost({ children }: { children: ReactNode }) {
  const [draft, setDraft] = useState<Draft>({});
  const [look, setLook] = useState<Look>({ place: "tablet" });
  return <Drafts value={useMemo(() => ({ draft, setDraft, look, setLook }), [draft, look])}>{children}</Drafts>;
}
export function useLook() {
  const { look, setLook } = useContext(Drafts);
  return [look, setLook] as const;
}
/** 골라 본 사진 대신 지금 설정의 배경을 보여 준다. */
const settled = ({ place }: Look): Look => ({ place });

const Saved = createContext<{ settings: Settings; refresh: () => Promise<void> } | null>(null);

/** 관리자의 설정 화면을 감싼다. refresh는 설정과 교회의 색, 이름을 다시 읽는다. */
export const SavedSettings = Saved.Provider;

export function useSettings() {
  const saved = useContext(Saved);
  if (!saved) throw new Error("설정 화면 안에서만 쓸 수 있습니다.");
  return saved;
}

const same = (one: unknown, other: unknown) => JSON.stringify(one) === JSON.stringify(other);

/** 바꾸면 화면에만 남고, 적용을 눌러야 저장된다. 원래 값으로 돌아오면 바꾸지 않은 것으로 본다. */
export function useDraft<K extends Key>(key: K): [Values[K], (next: Values[K]) => void] {
  const { settings } = useSettings();
  const { draft, setDraft } = useContext(Drafts);
  const saved = settings.values[key];
  const change = useCallback(
    (next: Values[K]) =>
      setDraft((now) => {
        const { [key]: _, ...rest } = now;
        return same(next, saved) ? (rest as Draft) : { ...rest, [key]: next };
      }),
    [key, saved, setDraft],
  );
  return [draft[key] ?? saved, change];
}

const NO_KEYS: Key[] = [];
/** 적용하지 않은 값이 있는 항목과, 그것을 저장하거나 버리는 방법. */
export function useDrafts(keys: Key[] = NO_KEYS) {
  const { settings, refresh } = useSettings();
  const { draft, setDraft, setLook } = useContext(Drafts);
  const toast = useToast();
  const changed = keys.filter((key) => key in draft);
  const drop = () => {
    setDraft((now) => Object.fromEntries(Object.entries(now).filter(([key]) => !changed.includes(key as Key))));
    setLook(settled);
  };
  const apply = async () => {
    // 하나라도 잘못된 값이 있으면 아무것도 저장하지 않도록 먼저 모두 확인한다.
    for (const key of changed)
      await post(`/settings/${key}/preview`, draft[key]).catch((error: unknown) => {
        throw error instanceof ApiError ? new ApiError(error.status, `${settings.names[key]}: ${error.message}`) : error;
      });
    const [last] = await get<Change[]>("/settings/changes");
    for (const key of changed) await call("PUT", `/settings/${key}`, draft[key]);
    const done = (await get<Change[]>("/settings/changes")).filter((change) => change.id > (last?.id ?? 0) && changed.includes(change.key as Key));
    await refresh();
    drop();
    toast({
      text: `${changed.map((key) => settings.names[key]).join(", ")} 설정을 적용했습니다.`,
      undo: () =>
        void (async () => {
          for (const change of done) await post(`/settings/changes/${change.id}/undo`);
          await refresh();
          setLook(settled);
        })().catch(() => toast({ text: "이전 값으로 돌리지 못했습니다. 변경 기록에서 다시 시도해 주세요." })),
    });
  };
  return { changed, drop, apply };
}
/** 왼쪽 목록에서 아직 적용하지 않은 묶음을 알린다. */
export const useDraftKeys = () => Object.keys(useContext(Drafts).draft);
