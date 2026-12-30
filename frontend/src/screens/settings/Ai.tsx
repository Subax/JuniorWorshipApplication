import { useEffect, useId, useState } from "react";
import { Icon } from "../../icons";
import { Actions, Button, Dialog, Field, LinkButton, Loaded, Picker, Section, useLoad } from "../../ui";
import type { AiStatus } from "../wiki/data";
import { type Values, useDraft, useSettings } from "./drafts";

interface Usage {
  /** 달러. */
  spent: number;
  uses: { purpose: string; calls: number; failed: number; cost: number }[];
  models: string[];
  notices: string[];
}

/** 월 한도로 정할 수 있는 가장 큰 금액. */
const MOST = 100;
const PURPOSES: Record<string, string> = {
  event_draft: "행사 정리 초안",
  discussion_draft: "토론 정리 초안",
  wiki_answer: "위키 질문의 답",
  wiki_check: "월 1회 위키 점검",
  card_bundles: "토론 카드 묶음 제안",
  missing_view: "빠진 관점 질문",
  lesson_questions: "공과 나눔지 질문",
  calendar_table: "일정표 읽기",
  roster_table: "학생 명단의 칸 찾기",
};
const SENT = ["설교 원고", "이름을 가린 의견과 후기", "직접 고른 행사 문서", "행사의 날짜, 인원 수, 비용 합계", "위키 페이지와 질문", "직접 고른 일정표의 그림과 PDF", "명단 엑셀의 칸 제목과 표 모양"];
const KEPT = ["아이 이름과 아이 문서", "얼굴 정보와 사진", "연락처와 계좌, 입금 내역"];

const WAYS: { value: Values["ai"]["provider"]; name: string; note: string }[] = [
  { value: "off", name: "사용 안 함", note: "글이 교회 밖으로 나가지 않습니다. 직접 작성하는 기능은 그대로 쓸 수 있습니다." },
  { value: "gemini", name: "구글 제미나이", note: "글의 초안과 답을 만듭니다. 쓴 만큼 요금을 냅니다." },
];

/** 고르기 전에 알아야 할 것. 이름은 app/ai.py의 PRICES와 같다. */
const MODEL_NOTES: Record<string, string> = {
  "gemini-3.5-flash": "구글이 이 모델의 요청을 3.6 Flash로 넘겨 답합니다. 금액은 3.5 Flash의 요금으로 계산합니다.",
  "gemini-3.5-flash-lite": "고를 수 있는 모델 중 요금이 가장 낮습니다.",
};

/** "gemini-3.8-flash"를 읽기 쉬운 이름으로 바꾼다. */
const modelName = (id: string) => id.split("-").map((word) => word[0]!.toUpperCase() + word.slice(1)).join(" ");
const dollars = (amount: number) => `${amount.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}달러`;

/** AI를 쓸지, 얼마까지 쓸지 정한다. 켜기 전에 무엇이 나가는지 한 번 확인한다. */
export function Ai() {
  const [ai, change] = useDraft("ai");
  const { settings } = useSettings();
  const [usage, reload] = useLoad<Usage>("/ai/usage");
  const [status, readStatus] = useLoad<AiStatus>("/ai/status");
  const [asking, setAsking] = useState(false);
  const group = useId();
  const { provider: saved, monthly_limit: limit } = settings.values.ai;
  // 적용하거나 실행 취소하면 지금 쓸 수 있는지 다시 묻는다.
  useEffect(() => void readStatus(), [readStatus, settings]);
  return (
    <div className="w-full max-w-184">
      <Loaded load={usage} retry={reload}>
        {({ spent, uses, models, notices }) => (
          <>
            <Section title="사용 방식" icon="sparkles">
              <div className="space-y-3">
                {WAYS.map((way) => (
                  <label
                    key={way.value}
                    className="flex min-h-15 items-start gap-3 rounded-2xl p-4 leading-snug inset-ring inset-ring-rim has-checked:bg-paper has-checked:shadow-[0_0_0_2px_var(--color-button)] has-focus-visible:outline-3"
                  >
                    <input
                      type="radio"
                      name={group}
                      className="mt-0.5 size-6 shrink-0 accent-button"
                      checked={ai.provider === way.value}
                      onChange={() => (way.value === "gemini" && saved === "off" ? setAsking(true) : change({ ...ai, provider: way.value }))}
                    />
                    <span>
                      <b className="font-semibold">{way.name}</b>
                      <span className="block text-soft">{way.note}</span>
                    </span>
                  </label>
                ))}
              </div>
              {saved === "gemini" && status.state === "ready" && !status.data.on && (
                <div className="mt-3 flex flex-wrap items-center gap-3 rounded-2xl bg-sun py-2 pr-2 pl-4 leading-snug text-sun-ink">
                  <Icon name="triangle-alert" className="size-5.5" />
                  <p className="min-w-48 flex-1 font-medium">{status.data.reason}</p>
                  <LinkButton href="#/connections">연결 확인</LinkButton>
                </div>
              )}
            </Section>
            {ai.provider !== "off" && (
              <Section title="모델과 한도" icon="sliders-horizontal">
                <div className="grid max-w-160 grid-cols-2 gap-4 phone:grid-cols-1">
                  <Picker label="모델" options={models.map((value) => ({ value, label: modelName(value) }))} value={ai.model} onChange={(model) => change({ ...ai, model })} />
                  <Field
                    label="월 한도 (달러)"
                    type="number"
                    inputMode="numeric"
                    min={0}
                    max={MOST}
                    value={ai.monthly_limit || ""}
                    onChange={(event) => change({ ...ai, monthly_limit: Math.min(MOST, Number(event.target.value)) })}
                  />
                </div>
                {MODEL_NOTES[ai.model] && <p className="mt-2 text-soft">{MODEL_NOTES[ai.model]}</p>}
                <p className="mt-2 text-soft">한도에 닿으면 AI만 멈추고 관리자에게 알립니다. 숫자를 잘못 적어 요금이 크게 나오지 않도록 {MOST}달러까지만 정할 수 있습니다.</p>
                <p className="mt-2 text-soft">보내기 전에 예상 최고액이 한도 안에 드는지 확인합니다. AI가 예상보다 길게 답하면 한도를 조금 넘을 수 있습니다.</p>
              </Section>
            )}
            <Section title="이번 달 사용 금액" icon="wallet">
              <p>
                <b className="text-xl font-bold">{dollars(spent)}</b> <span className="text-soft">한도 {dollars(limit)}</span>
              </p>
              <progress aria-label="한도 중 사용한 금액" className="mt-2 block h-2.5 w-full max-w-160 appearance-none overflow-hidden rounded-full bg-leaf [&::-moz-progress-bar]:bg-main [&::-webkit-progress-bar]:bg-leaf [&::-webkit-progress-value]:bg-main" max={limit || 1} value={spent} />
              {uses.length === 0 ? (
                <p className="mt-3 text-soft">이번 달에는 아직 사용하지 않았습니다.</p>
              ) : (
                <ul className="mt-3 max-w-160 divide-y divide-line border-y border-line">
                  {uses.map((use) => (
                    <li key={use.purpose} className="flex items-center gap-3 py-2.5 leading-snug">
                      <span className="min-w-0 flex-1">
                        {PURPOSES[use.purpose] ?? "그 밖의 일"}
                        <span className="block text-soft">
                          {use.calls}번{use.failed > 0 && `, 실패 ${use.failed}번`}
                        </span>
                      </span>
                      <span className="tabular-nums">{dollars(use.cost)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-3 max-w-160 text-soft">
                앱이 계산한 금액입니다. 답을 받지 못한 요청은 실제 요금을 알 수 없어 예상 최고액으로 더합니다. 실제 청구 금액은 구글 AI Studio에서 확인해 주세요.
              </p>
            </Section>
            <Section title="AI에 보내는 자료" icon="shield-check">
              <Conditions notices={notices} />
            </Section>
            {asking && (
              <Dialog title="AI를 켜기 전에 확인해 주세요" wide onClose={() => setAsking(false)}>
                {/* 작은 화면에서도 처음부터 읽도록 글만 따로 움직인다. */}
                <div className="max-h-[58dvh] overflow-y-auto">
                  <Conditions notices={notices} />
                </div>
                <Actions>
                  <Button tone="plain" onClick={() => setAsking(false)}>
                    취소
                  </Button>
                  <Button
                    onClick={() => {
                      change({ ...ai, provider: "gemini" });
                      setAsking(false);
                    }}
                  >
                    확인하고 선택
                  </Button>
                </Actions>
              </Dialog>
            )}
          </>
        )}
      </Loaded>
    </div>
  );
}

const Conditions = ({ notices }: { notices: string[] }) => (
  <>
    <div className="grid max-w-160 grid-cols-2 gap-6 phone:grid-cols-1 phone:gap-4">
      {(
        [
          ["보내는 자료", "check", SENT],
          ["보내지 않는 자료", "x", KEPT],
        ] as const
      ).map(([title, icon, list]) => (
        <div key={title}>
          <h3 className="font-semibold">{title}</h3>
          <ul className="mt-1 space-y-1 leading-snug">
            {list.map((each) => (
              <li key={each} className="flex items-start gap-2">
                <Icon name={icon} className={`mt-0.5 size-5 ${icon === "check" ? "text-button" : "text-soft"}`} />
                {each}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
    <ul className="mt-4 max-w-160 list-disc space-y-1.5 rounded-2xl bg-paper py-4 pr-4 pl-9 leading-snug marker:text-button">
      {notices.map((notice) => (
        <li key={notice}>{notice}</li>
      ))}
    </ul>
  </>
);
