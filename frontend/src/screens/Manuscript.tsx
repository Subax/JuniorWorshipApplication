import { useState } from "react";
import { ApiError, type Church, post } from "../api";
import { Icon } from "../icons";
import { Button, Notice, Picker, Problem, monthDay, useAttempt } from "../ui";
import { type Kind, KINDS, comingSundays } from "./captions/week";

const MOST = 20_000;
const SUNDAYS = 5;
const BOXES: { kind: Kind; hint: string }[] = [
  { kind: "songs", hint: "예:\n1. 첫 번째 찬양\n2. 두 번째 찬양 - AR" },
  { kind: "sermon", hint: "예:\n본문 : 눅 2:25-32\n제목 : 설교 제목\n\n자료 1.\n자막으로 나올 글" },
];

/** 목사님용 화면. 로그인 없이 링크로 열고, 글을 보내기만 한다. 휴대폰에서 쓰는 것을 먼저 생각했다. */
export function ManuscriptScreen({ church, token }: { church: Church; token: string }) {
  const [texts, setTexts] = useState<Record<Kind, string>>({ songs: "", sermon: "" });
  const [day, setDay] = useState("");
  const [sent, setSent] = useState<Kind[]>([]);
  const [done, setDone] = useState(false);
  const { busy, problem, submit } = useAttempt();
  const given = BOXES.filter(({ kind }) => texts[kind].trim());

  if (!church.modules.includes("captions"))
    return (
      <main className="flex min-h-dvh light">
        <Notice title="지금은 원고를 받지 않습니다. 담당 선생님께 문의해 주세요." />
      </main>
    );

  const top = (
    <p className="font-semibold text-soft">
      {church.name} {church.ministry}
    </p>
  );
  if (done)
    return (
      <main className="flex min-h-dvh flex-col justify-center light px-5 py-10">
        <div role="status" className="card mx-auto w-full max-w-md p-7 text-center">
          <Icon name="circle-check" className="mx-auto mb-3 size-12 text-button" />
          {top}
          <h1 className="mt-1 text-2xl leading-snug font-bold tracking-tight">원고를 보냈습니다. 감사합니다.</h1>
          <p className="mt-3">보낸 글: {sent.map((kind) => KINDS[kind]).join(", ")}</p>
          <p className="mt-1 text-soft">내용이 바뀌면 다시 보내 주세요. 마지막에 보낸 글을 사용합니다.</p>
          <Button
            tone="plain"
            className="mt-6 w-full"
            onClick={() => {
              setDone(false);
              setSent([]);
            }}
          >
            다른 원고 보내기
          </Button>
        </div>
      </main>
    );

  const sundays = comingSundays(SUNDAYS);
  return (
    <main className="min-h-dvh light px-4 py-6">
      <form
        className="mx-auto w-full max-w-xl"
        onSubmit={submit(async () => {
          // 하나만 보내지고 끊겼을 때 두 번 보내지 않도록, 보낸 글은 바로 비운다.
          for (const { kind } of given) {
            const body = new FormData();
            body.append("text", texts[kind]);
            body.append("kind", kind);
            if (day) body.append("held_on", day);
            await post(`/manuscript/${encodeURIComponent(token)}`, body).catch((error: unknown) => {
              throw error instanceof ApiError && error.status === 0 ? new ApiError(0, "보내지 못했습니다. 인터넷 연결을 확인하고 다시 눌러 주세요.") : error;
            });
            setSent((now) => [...now, kind]);
            setTexts((now) => ({ ...now, [kind]: "" }));
          }
          setDone(true);
          scrollTo(0, 0);
        })}
      >
        {top}
        <h1 className="mt-1 text-[1.75rem] leading-tight font-bold tracking-tight">주일 원고</h1>
        <p className="mt-2 mb-5">카톡에 쓰신 글을 그대로 붙여 넣어 주세요. 하나만 보내셔도 됩니다.</p>
        <div className="space-y-4">
          {BOXES.map(({ kind, hint }) => (
            <label key={kind} className="card block p-4">
              <span className="flex min-h-8 items-center gap-2 text-lg font-bold">
                {KINDS[kind]}
                {sent.includes(kind) && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-leaf px-3 text-base leading-8 font-medium">
                    <Icon name="check" className="size-4.5" />
                    보냄
                  </span>
                )}
              </span>
              <textarea
                className="field mt-2 min-h-44 field-sizing-content max-h-[60dvh] leading-relaxed"
                maxLength={MOST}
                placeholder={hint}
                value={texts[kind]}
                onChange={(event) => setTexts({ ...texts, [kind]: event.target.value })}
              />
            </label>
          ))}
          <div className="card p-4">
            <Picker
              label="예배 날짜"
              options={[{ value: "", label: `글에 적힌 날짜 (없으면 ${monthDay(sundays[0]!.value)})` }, ...sundays]}
              value={day}
              onChange={setDay}
            />
          </div>
        </div>
        <p className="mt-4 text-soft">학생의 이름과 전화번호는 적지 말아 주세요.</p>
        <div className="sticky bottom-0 -mx-4 mt-4 bg-linear-to-t from-white from-60% to-transparent px-4 pt-6 pb-[max(1rem,env(safe-area-inset-bottom))]">
          {/* 화면을 내리지 않아도 보이도록 단추 바로 위에 둔다. */}
          {problem && (
            <div className="card mb-2 px-4 pb-3">
              <Problem>{problem}</Problem>
            </div>
          )}
          <Button type="submit" icon="send" className="min-h-14 w-full text-lg" disabled={busy || given.length === 0}>
            {busy ? "보내는 중" : "원고 전송"}
          </Button>
        </div>
      </form>
    </main>
  );
}
