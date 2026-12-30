import { type Me, post } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { Bar, Button, Field, Picker, monthDay, useAttempt, useLoad } from "../../ui";
import { AiWait } from "../AiWait";
import { comingSundays } from "../captions/week";
import { useKept } from "../discussion/talk";
import { Trouble } from "../discussion/writing";
import type { AiStatus } from "../wiki/wiki";
import { LESSON, type Sheet } from "./sheet";

const SUNDAYS = 6;
const MOST = 20_000;
interface Sermon {
  title: string;
  passage: string;
  text: string;
}
const BLANK: Sermon = { title: "", passage: "", text: "" };

/** 주일을 고르고 설교 원고를 넣는다. 확인을 마친 원고가 있으면 바로 불러온다. */
export function NewSheet({ me, onWarning }: { me: Me; onWarning: (text: string | null) => void }) {
  const sundays = comingSundays(SUNDAYS);
  const [day, setDay] = useKept(`lesson/${me.id}/day`, sundays[0]!.value);
  const heldOn = sundays.some(({ value }) => value === day) ? day : sundays[0]!.value;
  const [sermon, setSermon] = useKept(`lesson/${me.id}/sermon`, BLANK);
  const [found] = useLoad<Sermon | null>(`/lesson/sermon?held_on=${heldOn}`);
  const [ai] = useLoad<AiStatus>("/ai/status");
  const { busy, problem, attempt } = useAttempt();
  const on = ai.state === "ready" && ai.data.on;
  const start = (byHand: boolean) =>
    attempt(async () => {
      const sheet = await post<Sheet>("/lesson/sheets", { held_on: heldOn, ...sermon, by_hand: byHand });
      onWarning(sheet.warning);
      setSermon(BLANK);
      setDay(sundays[0]!.value);
      location.hash = `${LESSON}/${sheet.id}`;
    });
  const ready = Boolean(sermon.title.trim() && sermon.text.trim());
  const prepared = found.state === "ready" ? found.data : null;
  const loaded = prepared !== null && prepared.text === sermon.text;
  return (
    <Stage title="나눔지 작성" back={LESSON} scrollKey="new">
      <div className="mx-auto flex w-full max-w-180 flex-1 flex-col">
        <div className="space-y-5 pb-4">
          <div className="max-w-96">
            <Picker label="주일" options={sundays} value={heldOn} onChange={setDay} />
          </div>
          {found.state === "ready" && (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-3xl bg-paper p-5 leading-snug">
              <Icon name={prepared ? "scroll-text" : "clipboard-check"} className="size-6 text-button" />
              <p className="min-w-48 flex-1">
                {prepared ? (
                  <>
                    <b className="font-semibold">{monthDay(heldOn)} 설교 원고가 준비되어 있습니다</b>
                    <span className="block text-soft">{[prepared.title, prepared.passage].filter(Boolean).join(", ")}</span>
                  </>
                ) : (
                  <>
                    <b className="font-semibold">확인을 마친 설교 원고가 아직 없습니다</b>
                    <span className="block text-soft">받은 원고를 아래에 붙여 넣어 주세요.</span>
                  </>
                )}
              </p>
              {prepared &&
                (loaded ? (
                  <span className="flex items-center gap-1.5 font-semibold text-button">
                    <Icon name="check" className="size-4.5" />
                    불러옴
                  </span>
                ) : (
                  <Button tone="plain" onClick={() => setSermon({ ...prepared, title: prepared.title || sermon.title, passage: prepared.passage || sermon.passage })}>
                    설교 불러오기
                  </Button>
                ))}
            </div>
          )}
          <Field label="설교 제목" required maxLength={100} value={sermon.title} onChange={(event) => setSermon({ ...sermon, title: event.target.value })} />
          <Field label="성경 본문 (선택)" placeholder="예: 누가복음 2장 1-7절" maxLength={100} value={sermon.passage} onChange={(event) => setSermon({ ...sermon, passage: event.target.value })} />
          <label className="block">
            <span className="font-semibold">설교 원고</span>
            <textarea className="field mt-1 min-h-64 leading-relaxed" maxLength={MOST} value={sermon.text} onChange={(event) => setSermon({ ...sermon, text: event.target.value })} />
          </label>
        </div>
        <Bar
          title={busy ? "나눔지를 만들고 있습니다" : on ? "학년마다 질문 초안을 만듭니다" : "질문을 적을 나눔지를 만듭니다"}
          note={problem ? <Trouble>{problem}</Trouble> : busy ? <AiWait /> : on ? "초안은 확정하기 전에 고칠 수 있습니다." : ai.state === "ready" && ai.data.reason}
        >
          <Button tone={on ? "plain" : "solid"} disabled={busy || !ready} onClick={() => start(true)}>
            직접 작성
          </Button>
          {on && (
            <Button icon="sparkles" disabled={busy || !ready} onClick={() => start(false)}>
              AI 초안
            </Button>
          )}
        </Bar>
      </div>
    </Stage>
  );
}
