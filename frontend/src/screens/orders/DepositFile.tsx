import { useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { Private } from "../../privacy";
import { Bar, Button, Picker, Problem, Section, momentOf, monthDay, useAttempt, useToast } from "../../ui";
import { won } from "./order";

type Chosen = Record<"day" | "clock" | "amount" | "payer", number | null>;
interface Reading {
  columns: { index: number; name: string; samples: string[] }[];
  chosen: Chosen;
  rows: { paid_at: string; has_time: boolean; amount: number; payer: string }[];
  /** 열을 다 고르기 전에는 null. */
  counts: { new: number; known: number; old: number; unread: number } | null;
}
const FIELDS: { key: keyof Chosen; label: string }[] = [
  { key: "day", label: "날짜" },
  { key: "clock", label: "시각 (선택)" },
  { key: "amount", label: "입금액" },
  { key: "payer", label: "입금자명" },
];
const NONE = -1;

/** 은행에서 받은 파일을 먼저 읽어 보여 주고, 확인한 뒤 등록한다. */
export function DepositFile({ onAdded }: { onAdded: () => Promise<void> }) {
  const [file, setFile] = useState<File | null>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();

  const send = (chosenFile: File, chosen: Partial<Chosen>, apply: boolean) => {
    const body = new FormData();
    body.append("file", chosenFile);
    for (const [name, index] of Object.entries(chosen)) if (index !== null) body.append(name, `${index}`);
    body.append("apply", `${apply}`);
    return post<Reading>("/orders/deposits/file", body);
  };
  const open = (picked: File) =>
    attempt(async () => {
      setReading(null);
      setFile(picked);
      setReading(await send(picked, {}, false));
    });
  const choose = (key: keyof Chosen, index: number) =>
    attempt(async () => {
      const chosen = { ...reading!.chosen, [key]: index === NONE ? null : index };
      setReading({ ...reading!, chosen });
      setReading(await send(file!, chosen, false));
    });
  const add = () =>
    attempt(async () => {
      const { counts } = await send(file!, reading!.chosen, true);
      await onAdded();
      toast({ text: `입금 ${counts!.new}건을 등록했습니다.` });
      location.hash = "#/orders/deposits";
    });

  const counts = reading?.counts;
  return (
    <>
      <div className="w-full max-w-184 pb-2">
        <p className="mb-4 text-soft">은행 앱이나 인터넷 뱅킹에서 내려받은 엑셀이나 CSV 파일입니다. 휴대폰 연결이 없어도 이 파일만으로 입금 확인이 가능합니다. 파일은 저장하지 않습니다.</p>
        <label className="press inline-flex min-h-11.5 max-w-full items-center gap-2 rounded-xl px-4.5 py-2 leading-snug font-semibold inset-ring inset-ring-rim hover:bg-paper has-focus-visible:outline-3">
          <Icon name="upload" className="size-4.5" />
          {file ? "다른 파일 선택" : "파일 선택"}
          <input
            type="file"
            accept=".xlsx,.csv"
            className="sr-only"
            disabled={busy}
            onChange={(event) => {
              const [picked] = event.target.files ?? [];
              event.target.value = "";
              if (picked) void open(picked);
            }}
          />
        </label>
        {!reading && <Problem>{problem}</Problem>}
        {reading && (
          <>
            <Section title="열 확인" icon="list-checks">
              <p className="mb-3 text-soft">앱이 찾은 열입니다. 아래 미리보기가 맞지 않으면 바꿔 주세요.</p>
              <div className="grid grid-cols-2 gap-4 phone:grid-cols-1">
                {FIELDS.map(({ key, label }) => {
                  const column = reading.columns.find((each) => each.index === reading.chosen[key]);
                  const sample = column?.samples.find(Boolean);
                  return (
                    <div key={key}>
                      <Picker
                        label={label}
                        disabled={busy}
                        options={[
                          { value: NONE, label: key === "clock" ? "따로 없음" : "선택해 주세요" },
                          ...reading.columns.map((each) => ({ value: each.index, label: each.name })),
                        ]}
                        value={reading.chosen[key] ?? NONE}
                        onChange={(index) => void choose(key, index)}
                      />
                      {sample && (
                        <p className="mt-1 text-soft">
                          예: <Private>{sample}</Private>
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            </Section>
            {counts ? (
              <Section title="미리보기" icon="eye">
                <ul className="mb-3 space-y-0.5">
                  <li>
                    <b className="font-semibold">새로 등록할 입금 {counts.new}건</b>
                  </li>
                  {counts.known > 0 && <li>이미 기록한 입금 {counts.known}건은 다시 넣지 않습니다.</li>}
                  {counts.old > 0 && <li>신청을 받기 전의 입금 {counts.old}건은 제외합니다.</li>}
                  {counts.unread > 0 && (
                    <li className="flex items-start gap-2 rounded-xl bg-sun px-3 py-2 leading-snug font-semibold text-sun-ink">
                      <Icon name="triangle-alert" className="mt-0.5 size-5" />
                      읽지 못한 줄이 {counts.unread}건 있습니다. 은행 앱에서 직접 확인해 주세요.
                    </li>
                  )}
                </ul>
                <ul className="divide-y divide-line border-y border-line">
                  {reading.rows.map((row, at) => (
                    <li key={at} className="flex flex-wrap items-center gap-x-4 py-2.5">
                      <span className="min-w-44 text-soft">{row.has_time ? momentOf(row.paid_at) : monthDay(row.paid_at.slice(0, 10))}</span>
                      <b className="min-w-28 flex-1 font-semibold">
                        <Private>{row.payer}</Private>
                      </b>
                      <span className="tabular-nums">{won(row.amount)}</span>
                    </li>
                  ))}
                </ul>
                {reading.rows.length === 0 && <p className="text-soft">입금으로 읽은 줄이 없습니다. 입금액 열을 다시 확인해 주세요.</p>}
                {counts.new + counts.known + counts.old > reading.rows.length && <p className="mt-2 text-soft">앞의 {reading.rows.length}건만 보여 드립니다.</p>}
              </Section>
            ) : (
              <p className="mt-5 text-soft">날짜, 입금액, 입금자명 열을 모두 선택하면 미리보기가 나옵니다.</p>
            )}
          </>
        )}
      </div>
      {reading && (
        <Bar
          title={counts ? (counts.new > 0 ? `새 입금 ${counts.new}건` : "새로 등록할 입금이 없습니다") : "열을 먼저 선택해 주세요"}
          note={
            <>
              {counts && counts.new > 0 && "등록하면 신청과 바로 대조합니다."}
              <Problem>{problem}</Problem>
            </>
          }
        >
          <Button icon="check" disabled={busy || !counts || counts.new === 0} onClick={() => void add()}>
            {counts?.new ? `${counts.new}건 등록` : "등록"}
          </Button>
        </Bar>
      )}
    </>
  );
}
