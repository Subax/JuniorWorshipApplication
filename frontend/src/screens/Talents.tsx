import { type ReactNode, useState } from "react";
import { type Church, type TalentBatch, type TalentTarget, type Wallet, post } from "../api";
import { matches } from "../hangul";
import { Icon } from "../icons";
import { Private, PrivateInput } from "../privacy";
import { Button, Choices, Field, Loaded, Pill, Section, useAction, useLoad, useToast } from "../ui";

interface Book {
  wallets: Wallet[];
  recent: TalentBatch[];
  /** 관리자가 설정에서 정한 지급 기준. */
  presets: { reason: string; amount: number }[];
}
interface Receipt {
  batch_id: number;
  students: number;
}

export function TalentsScreen({ church }: { church: Church }) {
  const [load, reload] = useLoad<Book>("/talents");
  const [mode, setMode] = useState<"give" | "market">("give");
  const toast = useToast();
  const { busy, run } = useAction();

  const cancel = (batchId: number) =>
    run(async () => {
      await post(`/talents/batches/${batchId}/cancel`);
      toast({ text: "기록을 취소했습니다." });
      await reload();
    });

  const submit = (path: string, body: unknown, done: (receipt: Receipt) => ReactNode) =>
    run(async () => {
      const receipt = await post<Receipt>(path, body);
      await reload();
      toast({ text: done(receipt), undo: () => void cancel(receipt.batch_id) });
    });

  return (
    <div className="mx-auto w-full max-w-160 space-y-6">
      <Choices
        label="구분"
        options={[
          { value: "give", label: "달란트 지급" },
          { value: "market", label: "달란트 시장" },
        ]}
        value={mode}
        onChange={setMode}
      />
      <Loaded load={load} retry={reload}>
        {(book) => (
          <>
            {mode === "give" ? (
              <Give church={church} book={book} busy={busy} submit={submit} />
            ) : (
              <Market wallets={book.wallets} busy={busy} submit={submit} />
            )}
            {book.recent.length > 0 && (
              <Section title="최근 기록">
                <ul className="divide-y divide-line border-t border-line">
                  {book.recent.map((batch) => (
                    <li key={batch.id} className="flex min-h-16 items-center justify-between gap-3 py-2">
                      <span className={batch.cancelled ? "text-soft line-through" : ""}>
                        <b>
                          {/* 한 명에게 준 기록은 대상이 아이 이름이다. */}
                          {book.wallets.some((wallet) => wallet.name === batch.target) ? <Private>{batch.target}</Private> : batch.target}{" "}
                          {batch.amount > 0 && "+"}
                          {batch.amount}
                        </b>
                        <span className="block text-base text-soft">
                          {batch.reason}, {batch.teacher}
                        </span>
                      </span>
                      {!batch.cancelled && (
                        <Button tone="plain" disabled={busy} onClick={() => cancel(batch.id)}>
                          취소
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              </Section>
            )}
          </>
        )}
      </Loaded>
    </div>
  );
}

/** 최근에 쓴 지급 이유. 매주 같은 말을 다시 입력하지 않게 한다. */
const reasonsOf = (recent: TalentBatch[]) =>
  [...new Set(recent.filter((batch) => batch.amount > 0).map((batch) => batch.reason))].slice(0, 4);

function Quick({ options, label, onPick }: { options: string[]; label: (value: string) => string; onPick: (value: string) => void }) {
  if (options.length === 0) return null;
  return (
    <div className="-mt-3 flex flex-wrap gap-2">
      {options.map((value) => (
        <button
          key={value}
          type="button"
          className="press min-h-11 min-w-11 rounded-full bg-leaf px-4 font-semibold"
          onClick={() => onPick(value)}
        >
          {label(value)}
        </button>
      ))}
    </div>
  );
}

type Submit = (path: string, body: unknown, done: (receipt: Receipt) => ReactNode) => Promise<void>;

function Give({
  church,
  book: { wallets, recent, presets },
  busy,
  submit,
}: {
  church: Church;
  book: Book;
  busy: boolean;
  submit: Submit;
}) {
  const [kind, setKind] = useState<TalentTarget["kind"]>("everyone");
  const [grade, setGrade] = useState<number | null>(null);
  const [student, setStudent] = useState<Wallet | null>(null);
  const [amount, setAmount] = useState("1");
  const [reason, setReason] = useState("");
  const reasons = reasonsOf(recent).filter((each) => !presets.some((preset) => preset.reason === each));

  const target: TalentTarget | null =
    kind === "everyone"
      ? { kind }
      : kind === "grade"
        ? grade === null ? null : { kind, grade }
        : student && { kind, student_id: student.id };

  return (
    <form
      className="card space-y-5 p-6 phone:p-5"
      onSubmit={(event) => {
        event.preventDefault();
        void submit("/talents/grants", { target, amount: Number(amount), reason }, (r) => `${r.students}명에게 ${amount}개씩 지급했습니다.`);
      }}
    >
      <Choices
        label="대상"
        options={[
          { value: "everyone", label: "전체" },
          { value: "grade", label: "학년" },
          { value: "student", label: "한 명" },
        ]}
        value={kind}
        onChange={setKind}
      />
      {kind === "grade" && (
        <Choices
          label="학년"
          options={church.grades.map((value) => ({ value, label: `${value}` }))}
          value={grade}
          onChange={setGrade}
        />
      )}
      {kind === "student" && <FindStudent wallets={wallets} chosen={student} onChoose={setStudent} />}
      {presets.length > 0 && (
        <div role="group" aria-label="지급 기준">
          <p className="mb-1 font-semibold">지급 기준</p>
          <div className="flex flex-wrap gap-2">
            {presets.map((preset) => (
              <Pill
                key={preset.reason}
                pressed={reason === preset.reason && amount === `${preset.amount}`}
                onClick={() => {
                  setReason(preset.reason);
                  setAmount(`${preset.amount}`);
                }}
              >
                {preset.reason} {preset.amount}개
              </Pill>
            ))}
          </div>
        </div>
      )}
      <Field
        label="개수"
        type="number"
        inputMode="numeric"
        min={1}
        max={1000}
        required
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
      />
      <Quick options={["1", "2", "3", "5", "10"]} label={(value) => `${value}개`} onPick={setAmount} />
      <Field
        label="이유"
        placeholder="암송"
        required
        maxLength={40}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
      />
      <Quick options={reasons} label={(value) => value} onPick={setReason} />
      <Button type="submit" icon="gift" disabled={busy || !target} className="w-full">
        달란트 지급
      </Button>
    </form>
  );
}

function Market({ wallets, busy, submit }: { wallets: Wallet[]; busy: boolean; submit: Submit }) {
  const [studentId, setStudentId] = useState<number | null>(null);
  const [amount, setAmount] = useState("");
  const student = wallets.find((wallet) => wallet.id === studentId) ?? null;
  return (
    <form
      className="card space-y-5 p-6 phone:p-5"
      onSubmit={(event) => {
        event.preventDefault();
        if (!student) return;
        void submit(
          "/talents/spend",
          { student_id: student.id, amount: Number(amount) },
          () => (
            <>
              <Private>{student.name}</Private> 달란트 {amount}개를 사용했습니다.
            </>
          ),
        ).then(() => setAmount(""));
      }}
    >
      <FindStudent wallets={wallets} chosen={student} onChoose={(wallet) => setStudentId(wallet?.id ?? null)} />
      {student && (
        <>
          <p className="flex items-center gap-2 text-3xl font-bold tracking-tight">
            <Icon name="gem" className="size-7 text-button" />
            {student.balance}개
          </p>
          {student.waiting > 0 && (
            <p className="text-soft">태블릿에서 아직 받지 않은 달란트가 {student.waiting}개 있습니다.</p>
          )}
          <Field
            label="사용할 달란트"
            type="number"
            inputMode="numeric"
            min={1}
            max={student.balance}
            required
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
          {Number(amount) > 0 && Number(amount) <= student.balance && (
            <p className="font-semibold">사용 후 {student.balance - Number(amount)}개 남습니다.</p>
          )}
          <Button type="submit" icon="gem" disabled={busy || student.balance === 0} className="w-full">
            달란트 사용
          </Button>
        </>
      )}
    </form>
  );
}

function FindStudent({
  wallets,
  chosen,
  onChoose,
}: {
  wallets: Wallet[];
  chosen: Wallet | null;
  onChoose: (wallet: Wallet | null) => void;
}) {
  const [text, setText] = useState("");
  if (chosen)
    return (
      <div className="flex items-center justify-between rounded-2xl bg-leaf p-4">
        <span>
          <b className="text-lg">
            <Private>{chosen.name}</Private>
          </b> <span className="text-soft">{chosen.grade}학년</span>
        </span>
        <Button tone="plain" onClick={() => onChoose(null)}>
          다른 아이
        </Button>
      </div>
    );
  const found = text.trim() ? wallets.filter((wallet) => matches(wallet.name, text)) : [];
  return (
    <div>
      <span className="font-semibold">아이 이름</span>
      <PrivateInput
        type="search"
        aria-label="아이 이름"
        placeholder="이름이나 초성"
        className="field mt-1"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <ul className="mt-2 max-h-72 divide-y divide-line overflow-y-auto">
        {found.map((wallet) => (
          <li key={wallet.id}>
            <button type="button" className="min-h-12 w-full rounded-xl px-2 text-left hover:bg-leaf" onClick={() => onChoose(wallet)}>
              <b>
                <Private>{wallet.name}</Private>
              </b> <span className="text-soft">{wallet.grade}학년</span>
            </button>
          </li>
        ))}
        {text.trim() && found.length === 0 && <li className="py-3 text-soft">찾는 이름이 없습니다.</li>}
      </ul>
    </div>
  );
}
