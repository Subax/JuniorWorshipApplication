import { useState } from "react";
import { type Church, post } from "../api";
import { Icon } from "../icons";
import { Choices, Field, Loaded, monthDay, useAttempt, useLoad } from "../ui";
import { type EventInfo, EventOrder } from "./EventForm";
import { MAX_QUANTITY, Quantity } from "./Quantity";
import { Agree, Consent, Mine, PHONE, PhoneField, childProblem, keptUntil, won } from "./fields";
import { keepOrder } from "./kept";
import { Next, Sheet } from "./parts";

interface FormInfo {
  name: string;
  price: number;
  closes_on: string;
  note: string;
  state: "open" | "closed";
  grades: number[];
  receipt: string;
  /** 정보를 보관하는 날수. */
  keep_days?: number;
  /** 행사 신청에만 있다. */
  event: EventInfo["event"] | null;
}
/** 입력하는 화면 세 개와 입금 안내. */
export const STEPS = 4;

/** 단톡방의 링크로 여는 신청 화면. 로그인 없이 한 화면에 한 묶음씩 묻는다. */
export function OrderForm({ church, token, step }: { church: Church; token: string; step: number }) {
  const [load, reload] = useLoad<FormInfo>(`/order-form/${encodeURIComponent(token)}`);
  return (
    <Loaded load={load} retry={reload}>
      {(info) =>
        info.state !== "open" ? (
          <Closed church={church} token={token} info={info} />
        ) : info.event ? (
          <EventOrder church={church} token={token} info={{ ...info, event: info.event }} asked={step} />
        ) : (
          <Steps church={church} token={token} info={info} asked={step} />
        )
      }
    </Loaded>
  );
}

const Closed = ({ church, token, info }: { church: Church; token: string; info: FormInfo }) => (
  <Sheet church={church} name={info.name} title="신청이 마감되었습니다">
    <p>필요하시면 담당 선생님께 문의해 주세요.</p>
    <div className="mt-6">
      <Mine token={token} />
    </div>
  </Sheet>
);

function Steps({ church, token, info, asked }: { church: Church; token: string; info: FormInfo; asked: number }) {
  const [name, setName] = useState("");
  const [grade, setGrade] = useState<number | null>(null);
  const [quantity, setQuantity] = useState(1);
  const [phone, setPhone] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [guardian, setGuardian] = useState(false);
  /** 빠진 것이 있는데 다음을 누른 화면. 다 채우면 안내가 바로 사라진다. */
  const [stuck, setStuck] = useState<number | null>(null);
  /** '다음'을 눌러 연 가장 먼 화면. */
  const [reached, setReached] = useState(1);
  const { busy, problem, attempt } = useAttempt();

  const child = name.trim();
  const hasChild = childProblem(child, grade) === null;
  // 새로고침이나 뒤로 가기로 적은 내용이 사라지면 주소는 뒤 화면이어도 처음부터 묻는다. 채우는 도중에 화면이 자동으로 넘어가지 않는다.
  const step = hasChild ? Math.min(asked, reached) : 1;
  const at = (to: number) => `#/order/${encodeURIComponent(token)}/${to}`;
  const go = (to: number) => {
    setReached(Math.max(reached, to));
    location.hash = at(to);
  };
  const reason =
    step === 1
      ? childProblem(child, grade)
      : step === 3 && (!PHONE.test(phone) ? "휴대폰 번호를 다시 확인해 주세요.\n예: 010-0000-0000" : !(agreed && guardian) && "개인정보 동의와 보호자 확인을 모두 선택해 주세요.");
  const missing = stuck === step && reason;
  /** 빠진 것이 있으면 이유를 보여 주고, 없으면 다음 일을 한다. */
  const check = (next: () => void) => (event: React.FormEvent) => {
    event.preventDefault();
    setStuck(step);
    if (!reason) next();
  };
  const send = () =>
    attempt(async () => {
      const made = await post<{ receipt: string; deposit_name: string }>(`/order-form/${encodeURIComponent(token)}`, {
        receipt: info.receipt,
        child_name: child,
        grade,
        phone,
        quantity,
        agreed,
        guardian,
      });
      keepOrder({ token, receipt: made.receipt, deposit_name: made.deposit_name });
      location.replace(`#/my-order/${encodeURIComponent(made.receipt)}`);
    });
  const common = { church, name: info.name };

  if (step === 1)
    return (
      <form noValidate onSubmit={check(() => go(2))}>
        <Sheet
          {...common}
          step={[1, STEPS]}
          title="누가 볼 책인가요?"
          note={`한 권에 ${won(info.price)}, ${monthDay(info.closes_on)}까지 신청을 받습니다.`}
          problem={missing}
          action={<Next>다음</Next>}
        >
          <Mine token={token} note="다른 아이의 책은 아래에서 새로 신청해 주세요." />
          <Field label="아이 이름" placeholder="예: 김노을" autoComplete="off" maxLength={20} value={name} onChange={(event) => setName(event.target.value)} />
          <div className="mt-5 [&_label]:min-w-[30%]">
            <Choices label="학년" options={info.grades.map((value) => ({ value, label: `${value}학년` }))} value={grade} onChange={setGrade} />
          </div>
          {info.note && (
            <p className="mt-6 flex gap-2.5 rounded-2xl bg-paper p-4 leading-snug whitespace-pre-line">
              <Icon name="message-circle" className="mt-0.5 size-5.5 text-button" />
              <span className="flex-1">{info.note}</span>
            </p>
          )}
        </Sheet>
      </form>
    );
  if (step === 2)
    return (
      <form onSubmit={check(() => go(3))}>
        <Sheet {...common} back={at(1)} step={[2, STEPS]} title="몇 권 필요하신가요?" note={`한 번에 ${MAX_QUANTITY}권까지 신청할 수 있습니다.`} action={<Next>다음</Next>}>
          <Quantity value={quantity} onChange={setQuantity} />
          <p className="mt-5 flex items-baseline justify-between px-2">
            입금할 금액
            <b className="text-2xl font-bold tabular-nums">{won(quantity * info.price)}</b>
          </p>
          <p className="mt-6 text-soft">형제자매의 책은 신청을 마친 뒤 같은 링크에서 한 번 더 신청해 주세요.</p>
        </Sheet>
      </form>
    );
  return (
    <form noValidate onSubmit={check(send)}>
      <Sheet
        {...common}
        back={at(2)}
        step={[3, STEPS]}
        title="연락처를 적어 주세요"
        note={`${child}, ${grade}학년, ${quantity}권입니다.`}
        problem={missing || problem}
        action={<Next disabled={busy}>{busy ? "신청하는 중" : `${won(quantity * info.price)} 신청`}</Next>}
      >
        <PhoneField value={phone} onChange={setPhone} />
        <div className="mt-6 divide-y divide-line overflow-hidden rounded-3xl bg-white shadow-[0_0_0_1px_var(--color-line)]">
          <Agree checked={agreed} onChange={setAgreed} title="개인정보 수집과 이용에 동의합니다">
            <Consent
              items="아이 이름, 학년, 보호자 휴대폰 번호"
              uses="신청 확인, 입금 확인, 카톡 안내, 책 전달"
              kept={keptUntil("신청 마감 뒤", info.keep_days)}
              sent="휴대폰 번호와 안내 내용을 솔라피와 카카오에 전달합니다."
              refusal="동의하지 않으셔도 됩니다. 이때는 담당 선생님께 직접 신청해 주세요."
            />
          </Agree>
          <Agree checked={guardian} onChange={setGuardian} title="아이의 보호자가 직접 작성했습니다" />
        </div>
      </Sheet>
    </form>
  );
}
