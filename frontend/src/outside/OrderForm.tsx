import { type ReactNode, useState } from "react";
import { type Church, post } from "../api";
import { Icon } from "../icons";
import { Choices, Field, LinkButton, Loaded, Problem, monthDay, useAttempt, useLoad } from "../ui";
import { MAX_QUANTITY, Quantity } from "./Quantity";
import { keepOrder, keptOrders } from "./kept";
import { Next, Sheet } from "./parts";

interface FormInfo {
  name: string;
  price: number;
  closes_on: string;
  note: string;
  state: "open" | "closed";
  grades: number[];
  receipt: string;
}
/** 서버가 받는 이름과 같은 규칙. */
const NAME = /^[가-힣A-Za-z][가-힣A-Za-z .'-]*$/;
const PHONE = /^01\d{8,9}$/;
/** 입력하는 화면 세 개와 입금 안내. */
export const STEPS = 4;

export const won = (amount: number) => `${amount.toLocaleString("ko-KR")}원`;
const dashed = (digits: string) =>
  digits.length < 4 ? digits : digits.length < 8 ? `${digits.slice(0, 3)}-${digits.slice(3)}` : `${digits.slice(0, 3)}-${digits.slice(3, -4)}-${digits.slice(-4)}`;

/** 단톡방의 링크로 여는 신청 화면. 로그인 없이 한 화면에 한 묶음씩 묻는다. */
export function OrderForm({ church, token, step }: { church: Church; token: string; step: number }) {
  const [load, reload] = useLoad<FormInfo>(`/order-form/${encodeURIComponent(token)}`);
  return (
    <Loaded load={load} retry={reload}>
      {(info) => (info.state === "open" ? <Steps church={church} token={token} info={info} asked={step} /> : <Closed church={church} token={token} info={info} />)}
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
  const [missing, setMissing] = useState<string | null>(null);
  const { busy, problem, attempt } = useAttempt();

  const child = name.trim();
  const hasChild = NAME.test(child) && grade !== null;
  // 새로고침으로 적은 내용이 사라졌으면 처음부터 묻는다.
  const step = hasChild ? Math.min(asked, 3) : 1;
  const at = (to: number) => `#/order/${encodeURIComponent(token)}/${to}`;
  const go = (to: number) => {
    setMissing(null);
    location.hash = at(to);
  };
  /** 빠진 것이 있으면 이유를 보여 주고, 없으면 다음 일을 한다. */
  const check = (reason: string | null | false, next: () => void) => (event: React.FormEvent) => {
    event.preventDefault();
    setMissing(reason || null);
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
      <form
        noValidate
        onSubmit={check(
          !child ? "아이 이름을 적어 주세요." : !NAME.test(child) ? "이름은 한글이나 영문으로 적어 주세요." : grade === null && "학년을 선택해 주세요.",
          () => go(2),
        )}
      >
        <Sheet
          {...common}
          step={[1, STEPS]}
          title="누가 볼 책인가요?"
          note={`한 권에 ${won(info.price)}, ${monthDay(info.closes_on)}까지 신청을 받습니다.`}
          action={<Next>다음</Next>}
        >
          <Mine token={token} more />
          <Field label="아이 이름" placeholder="예: 김노을" autoComplete="off" maxLength={20} value={name} onChange={(event) => setName(event.target.value)} />
          <div className="mt-5 [&_label]:min-w-[30%]">
            <Choices label="학년" options={info.grades.map((value) => ({ value, label: `${value}학년` }))} value={grade} onChange={setGrade} />
          </div>
          <Problem>{missing}</Problem>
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
      <form onSubmit={check(null, () => go(3))}>
        <Sheet {...common} back={at(1)} step={[2, STEPS]} title="몇 권 필요하신가요?" note={`한 번에 ${MAX_QUANTITY}권까지 신청이 가능합니다.`} action={<Next>다음</Next>}>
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
    <form
      noValidate
      onSubmit={check(
        !PHONE.test(phone) ? "휴대폰 번호를 다시 확인해 주세요. 예: 010-0000-0000" : !(agreed && guardian) && "아래 두 가지를 확인하고 선택해 주세요.",
        send,
      )}
    >
      <Sheet
        {...common}
        back={at(2)}
        step={[3, STEPS]}
        title="연락처를 적어 주세요"
        note={`${child}, ${grade}학년, ${quantity}권입니다.`}
        action={<Next disabled={busy}>{busy ? "신청하는 중" : `${won(quantity * info.price)} 신청`}</Next>}
      >
        <Field
          label="보호자 휴대폰 번호"
          hint="신청과 입금 안내를 받을 번호입니다."
          type="tel"
          inputMode="numeric"
          autoComplete="tel-national"
          placeholder="010-0000-0000"
          value={dashed(phone)}
          onChange={(event) => setPhone(event.target.value.replace(/\D/g, "").slice(0, 11))}
        />
        <div className="mt-6 divide-y divide-line overflow-hidden rounded-3xl bg-white shadow-[0_0_0_1px_var(--color-line)]">
          <Agree checked={agreed} onChange={setAgreed} title="개인정보 수집과 이용에 동의합니다">
            <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-base leading-snug text-soft">
              <dt className="font-semibold">항목</dt>
              <dd>아이 이름, 학년, 보호자 휴대폰 번호</dd>
              <dt className="font-semibold">쓰는 곳</dt>
              <dd>신청 확인, 입금 확인, 카톡 안내, 책 전달</dd>
              <dt className="font-semibold">보관</dt>
              <dd>신청 마감 뒤 교회가 정한 기간(최대 1년)까지. 그 뒤 삭제합니다.</dd>
              <dt className="font-semibold">카톡 발송</dt>
              <dd>휴대폰 번호와 안내 내용을 솔라피와 카카오에 전달합니다.</dd>
            </dl>
            <p className="mt-2 text-base leading-snug text-soft">동의하지 않으셔도 됩니다. 이때는 담당 선생님께 직접 신청해 주세요.</p>
          </Agree>
          <Agree checked={guardian} onChange={setGuardian} title="아이의 보호자가 직접 작성했습니다" />
        </div>
        <Problem>{missing ?? problem}</Problem>
      </Sheet>
    </form>
  );
}

const Agree = ({ checked, onChange, title, children }: { checked: boolean; onChange: (checked: boolean) => void; title: string; children?: ReactNode }) => (
  <div className="p-4">
    <label className="flex min-h-12 items-center gap-3 leading-snug font-semibold">
      <input type="checkbox" className="size-7 shrink-0 accent-button" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      {title}
    </label>
    {children}
  </div>
);

/** 링크를 다시 누른 보호자는 대부분 계좌나 입금 확인을 찾는다. */
function Mine({ token, more = false }: { token: string; more?: boolean }) {
  const mine = keptOrders().filter((each) => each.token === token);
  if (mine.length === 0) return null;
  return (
    <section className="mb-7 rounded-3xl bg-leaf p-4">
      <h2 className="px-1 font-semibold">이 휴대폰에서 신청한 내역</h2>
      <ul className="mt-2 space-y-2">
        {mine.map((each) => (
          <li key={each.receipt}>
            <LinkButton href={`#/my-order/${encodeURIComponent(each.receipt)}`} className="w-full">
              {each.deposit_name} 신청 확인
              <Icon name="chevron-right" className="size-5" />
            </LinkButton>
          </li>
        ))}
      </ul>
      {more && <p className="mt-3 px-1 text-base text-soft">다른 아이의 책은 아래에서 새로 신청해 주세요.</p>}
    </section>
  );
}
