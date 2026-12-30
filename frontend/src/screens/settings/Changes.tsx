import { type ReactNode, useState } from "react";
import { post } from "../../api";
import { pictureUrl } from "../../church";
import { Button, Loaded, Problem, momentOf, plainDate, useAttempt, useLoad, useToast } from "../../ui";
import { hiddenText } from "./RoleScreens";
import { type Change, type Values, useSettings } from "./drafts";

const PLACE_NAMES = { tablet: "태블릿", login: "로그인", home: "홈" };

/** 사람이 알아볼 수 있는 짧은 글이나 그림으로 바꾼다. 길어서 한눈에 볼 수 없는 것은 줄여서 적는다. */
function describe(key: string, value: unknown): ReactNode {
  if (value === null) return "처음 설정";
  const now = value as Values;
  switch (key) {
    case "church": {
      const { name, ministry, logo } = value as Values["church"];
      return `${name}, ${ministry}${logo ? ", 로고 있음" : ""}`;
    }
    case "theme": {
      const { main } = value as Values["theme"];
      return (
        <span className="inline-flex items-center gap-2 align-middle">
          <span className="size-6 rounded-full border border-line" style={{ background: main }} />
          {main}
        </span>
      );
    }
    case "backgrounds": {
      const { items } = value as Values["backgrounds"];
      if (items.length === 0) return "기본 배경";
      return (
        <span className="flex flex-wrap gap-3">
          {items.map((item, index) => (
            <span key={index} className="inline-flex items-center gap-2">
              <img src={pictureUrl(item.picture)} alt="" className="h-9 w-14 rounded-lg object-cover" />
              {item.places.map((place) => PLACE_NAMES[place]).join(", ")}
              {item.starts_on && `, ${plainDate(item.starts_on)}부터`}
            </span>
          ))}
        </span>
      );
    }
    case "mottos":
      return Object.entries((value as Values["mottos"]).years).map(([year, text]) => `${year}년 ${text}`).join(", ") || "없음";
    case "worship":
      return (value as Values["worship"]).starts_at.slice(0, 5);
    case "grades": {
      const { min, max } = value as Values["grades"];
      return `${min}학년부터 ${max}학년까지`;
    }
    case "absence":
      return `${(value as Values["absence"]).weeks}주`;
    case "talents": {
      // 개수 버튼이 생기기 전의 기록에는 버튼이 없다.
      const { presets, amounts = [] } = value as { presets: Values["talents"]["presets"]; amounts?: number[] };
      return [...amounts.map((amount) => `${amount}개`), ...presets.map(({ reason, amount }) => `${reason} ${amount}개`)].join(", ") || "없음";
    }
    case "awards":
      return (value as Values["awards"]).kinds.map(({ name, used }) => (used ? name : `${name}(사용 안 함)`)).join(", ");
    case "faces": {
      const { auto, ask } = value as Values["faces"];
      return `자동 분류 ${Math.round(auto * 1000) / 10}%, 확인 요청 ${Math.round(ask * 1000) / 10}%`;
    }
    case "alerts": {
      const { hour, texts } = value as Values["alerts"];
      return `${hour}시 발송. ${texts.duty}`;
    }
    case "textbook":
      return (value as Values["textbook"]).weeks.map(({ title, pages }) => `${title} ${pages.length}장`).join(", ");
    case "perspectives":
      return (value as Values["perspectives"]).cards.map(({ name }) => name).join(", ");
    case "choices": {
      const { records, receipts } = value as Values["choices"];
      return `기록 종류 ${records.join(", ")}. 영수증 분류 ${receipts.join(", ")}`;
    }
    case "ai": {
      const { provider, monthly_limit } = value as Values["ai"];
      return provider === "off" ? "사용 안 함" : `구글 제미나이, 월 한도 ${monthly_limit}달러`;
    }
    case "studio_ai":
      return (value as Values["studio_ai"]).on ? "사용" : "사용 안 함";
    case "screens":
      return hiddenText(value as Values["screens"]);
    case "modules":
      return `기능 ${(value as Values["modules"]).on.length}개`;
    default:
      return now ? "변경한 설정" : "";
  }
}

/** 원고가 교회 밖으로 나가는 설정이므로, 켤 때는 언제나 설명이 있는 확인 창을 거친다. */
const turnsOnStudioAi = ({ key, before }: Change) => key === "studio_ai" && !!(before as Values["studio_ai"] | null)?.on;

/** 무엇이 달라졌는지 두 값을 나란히 보여 주고, 이전 값으로 돌린다. */
export function Changes() {
  const [load, reload] = useLoad<Change[]>("/settings/changes");
  const { refresh } = useSettings();
  const [failed, setFailed] = useState<number | null>(null);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const undo = (change: Change) => {
    setFailed(change.id);
    void attempt(async () => {
      await post(`/settings/changes/${change.id}/undo`);
      await Promise.all([reload(), refresh()]);
      toast({ text: `${change.name} 설정을 이전으로 되돌렸습니다. 이 일도 기록에 남습니다.` });
    });
  };
  return (
    <div className="w-full max-w-184">
      <p className="mb-4 text-soft">최근 100건입니다. 이전으로 되돌리면 모두에게 바로 반영됩니다.</p>
      <Loaded load={load} retry={reload}>
        {(changes) =>
          changes.length === 0 ? (
            <p className="border-y border-line py-5 text-soft">아직 바꾼 설정이 없습니다.</p>
          ) : (
            <ol className="divide-y divide-line border-y border-line">
              {changes.map((change) => (
                <li key={change.id} className="py-3.5">
                  <div className="flex flex-wrap items-start gap-x-3 gap-y-1">
                    <p className="min-w-48 flex-1 leading-snug">
                      <b className="font-semibold">{change.name}</b>
                      <span className="block text-soft">
                        {change.teacher ? `${change.teacher} 선생님, ` : ""}
                        {momentOf(change.changed_at)}
                      </span>
                    </p>
                    {turnsOnStudioAi(change) ? (
                      <span className="py-2.5 text-soft">다시 켤 때는 '방송실 맥' 화면에서 켭니다.</span>
                    ) : (
                      <Button tone="text" icon="undo-2" disabled={busy} onClick={() => undo(change)}>
                        이전으로 되돌리기
                      </Button>
                    )}
                  </div>
                  <dl className="mt-1.5 grid grid-cols-[4rem_minmax(0,1fr)] items-center gap-x-3 gap-y-1">
                    <dt className="text-soft">변경 전</dt>
                    <dd className="line-clamp-3">{describe(change.key, change.before)}</dd>
                    <dt className="text-soft">변경 후</dt>
                    <dd className="line-clamp-3 font-medium">{describe(change.key, change.after)}</dd>
                  </dl>
                  {failed === change.id && <Problem>{problem}</Problem>}
                </li>
              ))}
            </ol>
          )
        }
      </Loaded>
    </div>
  );
}
