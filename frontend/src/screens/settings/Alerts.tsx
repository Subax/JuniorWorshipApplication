import { useRef, useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { Actions, Button, Choices, Dialog, Field, Picker, Problem, Section, useAttempt, useToast } from "../../ui";
import { AlertKinds } from "./AlertKinds";
import { type AlertName, useDraft, useDrafts, useSettings } from "./drafts";

const ALERTS: { name: AlertName; label: string; when: string }[] = [
  { name: "duty", label: "순서 안내", when: "기도나 광고를 맡은 선생님에게 보냅니다." },
  { name: "manito_hello", label: "마니또 소개", when: "새로 온 선생님의 마니또에게 보냅니다." },
  { name: "manito_meet", label: "만남 안내", when: "마니또와 만나는 주일 아침에 보냅니다." },
];

/** '신청과 입금' 기능을 켠 교회에서만 보인다. */
const ORDER_ALERTS: typeof ALERTS = [
  { name: "order_received", label: "신청 확인", when: "신청을 접수하면 시각과 관계없이 바로 보호자에게 보냅니다." },
  { name: "order_paid", label: "입금 확인", when: "입금을 확인하면 시각과 관계없이 바로 보호자에게 보냅니다." },
];

/** '행사 신청' 기능을 켠 교회에서만 보인다. 행사마다 적는 문구는 '안내' 자리에 들어간다. */
const EVENT_ALERTS: typeof ALERTS = [
  { name: "event_received", label: "행사 신청", when: "행사 신청을 접수하면 바로 보호자에게 보냅니다." },
  { name: "event_paid", label: "행사 확정", when: "행사 입금을 확인하면 바로 보호자에게 보냅니다." },
  { name: "event_unpaid", label: "입금 마감", when: "마감 3일 전에 아직 입금하지 않은 보호자에게 보냅니다." },
  { name: "event_soon", label: "행사 준비", when: "행사 7일 전과 전날에 참가가 확정된 보호자에게 보냅니다." },
  { name: "event_after", label: "행사 감사", when: "행사가 끝난 다음 날 참가한 보호자에게 보냅니다." },
  { name: "event_seat", label: "자리 안내", when: "빈자리가 생기면 대기 순서가 된 보호자에게 보냅니다." },
];

const SAMPLES: Record<string, string> = {
  이름: "가상 하늘",
  날짜: "1월 3일",
  순서: "기도",
  신입교사: "가상 바다",
  상대: "가상 노을",
  시각: "오전 10시 30분",
  교회: "가상 교회",
  신청: "가상 QT책 1월호",
  번호: "12",
  금액: "9,000",
  계좌: "가상은행 000-0000-0000 가상 교회",
  마감일: "1월 10일",
  모임: "오전 10시 교회 앞",
  준비물: "세면도구, 겉옷",
  기한: "1월 5일 21시",
  안내: "행사마다 적는 문구가 들어갑니다.",
};
const EVENT_SAMPLES: Record<string, string> = { ...SAMPLES, 신청: "가상 겨울캠프", 금액: "50,000" };
const filled = (text: string, samples: Record<string, string>) => text.replace(/#\{(.+?)\}/g, (whole, name: string) => samples[name] ?? whole);

const STATES = {
  미등록: { icon: "circle-dashed", text: "승인받은 번호가 없어서 아직 발송하지 않습니다." },
  "승인 대기": { icon: "clock", text: "문구가 바뀌어 카카오의 승인이 다시 필요합니다. 승인 번호를 등록하기 전에는 이전 문구로 발송합니다." },
  승인: { icon: "circle-check", text: "승인받은 문구로 발송합니다." },
} as const;

const hourName = (hour: number) => (hour < 12 ? `오전 ${hour}시` : hour === 12 ? "낮 12시" : `오후 ${hour - 12}시`);

export function AlertTexts() {
  const { settings, refresh } = useSettings();
  const { changed } = useDrafts(["alerts"]);
  const [alerts, change] = useDraft("alerts");
  const [name, setName] = useState<AlertName>("duty");
  const [approving, setApproving] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const toast = useToast();
  const { on } = settings.values.modules;
  const shown = [...ALERTS, ...(on.includes("orders") ? ORDER_ALERTS : []), ...(on.includes("events") ? EVENT_ALERTS : [])];
  const chosen = shown.find((each) => each.name === name)!;
  const text = alerts.texts[name];
  const saved = settings.alert_states[name];
  const state = saved === "승인" && text !== settings.values.alerts.texts[name] ? "승인 대기" : saved;
  const write = (next: string) => change({ ...alerts, texts: { ...alerts.texts, [name]: next } });

  /** 글자를 적던 자리에 넣고, 이어서 적을 수 있게 커서를 그 뒤로 옮긴다. */
  const insert = (variable: string) => {
    const area = box.current!;
    const { selectionStart: from, selectionEnd: to } = area;
    const word = `#{${variable}}`;
    write(text.slice(0, from) + word + text.slice(to));
    requestAnimationFrame(() => {
      area.focus();
      area.setSelectionRange(from + word.length, from + word.length);
    });
  };

  return (
    <div className="w-full max-w-184">
      <AlertKinds />
      <Section title="기본 알림" icon="bell">
        <Choices label="알림 종류" options={shown.map((each) => ({ value: each.name, label: each.label }))} value={name} onChange={setName} />
        <p className="mt-2 text-soft">{chosen.when}</p>
        <div className="mt-5 grid grid-cols-2 gap-6 tight:grid-cols-1">
          <div>
            <label className="block">
              <span className="font-semibold">문구</span>
              <textarea ref={box} rows={6} maxLength={1000} className="field mt-1 leading-relaxed" value={text} onChange={(event) => write(event.target.value)} />
            </label>
            <p className="mt-3 mb-1 text-soft">누르면 문구에 들어가고, 보낼 때 실제 내용으로 바뀝니다.</p>
            <div className="flex flex-wrap gap-2">
              {settings.alert_variables[name].map((variable) => (
                <button key={variable} type="button" className="press min-h-11 rounded-full bg-leaf px-4 font-medium" onClick={() => insert(variable)}>
                  {variable}
                </button>
              ))}
            </div>
          </div>
          <div>
            <p className="font-semibold">카톡 미리보기</p>
            <div className="mt-1 rounded-2xl bg-paper p-5">
              <p className="w-fit max-w-full rounded-2xl rounded-tl-sm bg-white p-4 leading-relaxed whitespace-pre-line shadow-[0_0_0_1px_var(--color-line)]">
                {filled(text, EVENT_ALERTS.includes(chosen) ? EVENT_SAMPLES : SAMPLES)}
              </p>
            </div>
            <div className="mt-3 flex items-start gap-2.5">
              <Icon name={STATES[state].icon} className="mt-0.5 size-5.5 text-button" />
              <p className="flex-1 leading-snug">
                <b className="block font-semibold">{state}</b>
                <span className="text-soft">{STATES[state].text}</span>
              </p>
            </div>
            <Button tone="plain" className="mt-3" disabled={changed.length > 0} onClick={() => setApproving(true)}>
              승인 번호 등록
            </Button>
            {changed.length > 0 && <p className="mt-1 text-soft">바꾼 문구를 먼저 적용해 주세요.</p>}
          </div>
        </div>
      </Section>
      <Section title="기본 알림 발송 설정" icon="clock">
        <div className="grid grid-cols-3 gap-4 tight:grid-cols-2 phone:grid-cols-1">
          <Picker
            label="보내는 시각"
            options={Array.from({ length: 13 }, (_, n) => ({ value: n + 8, label: hourName(n + 8) }))}
            value={alerts.hour}
            onChange={(hour) => change({ ...alerts, hour })}
          />
          <Field
            label="카카오 채널 번호"
            hint="솔라피에 등록한 채널의 번호"
            autoComplete="off"
            maxLength={100}
            value={alerts.channel_id}
            onChange={(event) => change({ ...alerts, channel_id: event.target.value })}
          />
          <Field
            label="문자 발신 번호"
            hint="카톡이 안 되면 문자로 보냅니다."
            type="tel"
            autoComplete="off"
            value={alerts.sender_phone}
            onChange={(event) => change({ ...alerts, sender_phone: event.target.value.replace(/\D/g, "").slice(0, 11) })}
          />
        </div>
      </Section>
      {approving && (
        <Dialog title={`${chosen.label} 승인 번호 등록`} onClose={() => setApproving(false)}>
          <Approve
            name={name}
            before={alerts.approved[name]?.template_id ?? ""}
            onClose={() => setApproving(false)}
            onSaved={async () => {
              await refresh();
              setApproving(false);
              toast({ text: "승인 번호를 등록했습니다." });
            }}
          />
        </Dialog>
      )}
    </div>
  );
}

function Approve({ name, before, onSaved, onClose }: { name: AlertName; before: string; onSaved: () => Promise<void>; onClose: () => void }) {
  const [id, setId] = useState(before);
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      onSubmit={submit(async () => {
        await post(`/settings/alerts/${name}/approve`, { template_id: id.trim() });
        await onSaved();
      })}
    >
      <p className="mb-4">솔라피에서 지금 문구로 알림톡 템플릿을 등록하고, 카카오의 승인을 받은 뒤 나오는 번호를 입력합니다.</p>
      <Field label="승인된 템플릿 번호" required maxLength={100} autoComplete="off" value={id} onChange={(event) => setId(event.target.value)} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          등록
        </Button>
      </Actions>
    </form>
  );
}
