import { type ReactNode, useState } from "react";
import { type Church, post } from "../api";
import { Icon } from "../icons";
import { type Meal, MealPicker, mealsText, periodOf } from "../meals";
import { Choices, Field, Pill, monthDay, useAttempt } from "../ui";
import { Agree, Consent, Mine, PHONE, PhoneField, childProblem, keptUntil, won } from "./fields";
import { keepOrder } from "./kept";
import { Facts, Next, Sheet } from "./parts";

export type Ask = "gender" | "bus" | "allergies" | "medicine";
export interface EventInfo {
  name: string;
  /** 0이면 입금 없이 바로 확정된다. */
  price: number;
  closes_on: string;
  note: string;
  grades: number[];
  /** 정보를 보관하는 날수. */
  keep_days?: number;
  event: {
    starts_on: string;
    ends_on: string;
    place: string;
    asks: Ask[];
    meals: Meal[];
    /** 눌러서 고르는 알레르기 재료. */
    allergies: string[];
    /** 자리가 없어 대기로 접수된다. */
    full: boolean;
  };
}
interface Answers {
  child_name: string;
  grade: number | null;
  phone: string;
  meals: number[];
  gender: "남" | "여" | null;
  bus: boolean | null;
  /** 빈 목록은 '없음', null은 답하지 않음. */
  allergies: string[] | null;
  medicine: string | null;
  health_agreed: boolean;
  agreed: boolean;
  guardian: boolean;
}
const YES_NO = [
  { value: 0, label: "없음" },
  { value: 1, label: "있음" },
];
/** 서버가 받는 알레르기 이름의 길이. */
const MAX_ITEM = 20;

/** 행사 신청. 다 보내면 본인 신청 화면으로 간다. */
export function EventOrder({ church, token, info, asked }: { church: Church; token: string; info: EventInfo & { receipt: string }; asked: number }) {
  const { busy, problem, attempt } = useAttempt();
  const at = (to: number) => `#/order/${encodeURIComponent(token)}/${to}`;
  return (
    <EventSteps
      church={church}
      info={info}
      step={asked}
      back={at}
      go={(to) => (location.hash = at(to))}
      top={<Mine token={token} note="다른 아이는 아래에서 새로 신청해 주세요." />}
      busy={busy}
      problem={problem}
      onSend={(answers) =>
        attempt(async () => {
          const made = await post<{ receipt: string; deposit_name: string }>(`/order-form/${encodeURIComponent(token)}`, { ...answers, receipt: info.receipt });
          keepOrder({ token, receipt: made.receipt, deposit_name: made.deposit_name });
          location.replace(`#/my-order/${encodeURIComponent(made.receipt)}`);
        })
      }
    />
  );
}

type Name = "child" | "meals" | "health" | "contact";
export const stepsOf = ({ asks, meals }: Pick<EventInfo["event"], "asks" | "meals">): Name[] => [
  "child",
  ...(meals.length > 0 ? ["meals" as const] : []),
  ...(asks.includes("allergies") || asks.includes("medicine") ? ["health" as const] : []),
  "contact",
];

/** 한 화면에 한 묶음씩 묻는다. 선생님의 미리보기에서도 쓰며, 그때는 빠진 것이 있어도 넘어간다. */
export function EventSteps({
  church,
  info,
  step,
  back,
  go,
  top,
  busy = false,
  problem = null,
  preview = false,
  onSend,
}: {
  church: Pick<Church, "name" | "ministry">;
  info: EventInfo;
  /** 1부터 센다. */
  step: number;
  back: (to: number) => string | (() => void);
  go: (to: number) => void;
  top?: ReactNode;
  busy?: boolean;
  problem?: string | null;
  preview?: boolean;
  onSend: (answers: Answers) => void;
}) {
  const { name, price, event } = info;
  const { asks, meals, full } = event;
  const [child, setChild] = useState("");
  const [grade, setGrade] = useState<number | null>(null);
  const [gender, setGender] = useState<Answers["gender"]>(null);
  const [bus, setBus] = useState<number | null>(null);
  const [chosen, setChosen] = useState(() => meals.map(({ id }) => id));
  const [health, setHealth] = useState<number | null>(null);
  const [allergic, setAllergic] = useState<number | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [others, setOthers] = useState("");
  const [takes, setTakes] = useState<number | null>(null);
  const [medicine, setMedicine] = useState("");
  const [phone, setPhone] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [guardian, setGuardian] = useState(false);
  /** 빠진 것이 있는데 다음을 누른 화면. 다 채우면 안내가 바로 사라진다. */
  const [stuck, setStuck] = useState<Name | null>(null);
  /** '다음'을 눌러 연 가장 먼 화면. */
  const [reached, setReached] = useState(1);

  const steps = stepsOf(event);
  const wrote = others.split(",").flatMap((item) => item.trim() || []);
  const allergies = [...new Set([...picked, ...wrote])];
  const problems: Record<Name, string | null | false> = {
    child:
      childProblem(child.trim(), grade) ??
      ((asks.includes("gender") && gender === null && "성별을 선택해 주세요.") || (asks.includes("bus") && bus === null && "차량 이용 여부를 선택해 주세요.")),
    meals: null,
    health:
      health === null
        ? "동의 여부를 선택해 주세요."
        : health === 1 &&
          ((asks.includes("allergies") &&
            (allergic === null
              ? "알레르기가 있는지 선택해 주세요."
              : allergic === 1 && (allergies.length === 0 ? "알레르기가 있는 음식을 골라 주세요." : wrote.some((item) => item.length > MAX_ITEM) && "음식 이름을 쉼표로 나누어 짧게 적어 주세요."))) ||
            (asks.includes("medicine") && (takes === null ? "먹는 약이 있는지 선택해 주세요." : takes === 1 && !medicine.trim() && "약의 이름과 먹는 때를 적어 주세요."))),
    contact: !PHONE.test(phone) ? "휴대폰 번호를 다시 확인해 주세요.\n예: 010-0000-0000" : !(agreed && guardian) && "개인정보 동의와 보호자 확인을 모두 선택해 주세요.",
  };
  // 새로고침이나 뒤로 가기로 적은 내용이 사라지면 주소는 뒤 화면이어도 처음부터 묻는다. 채우는 도중에 화면이 자동으로 넘어가지 않는다.
  const stopped = steps.findIndex((each) => problems[each]) + 1 || steps.length;
  const now = Math.min(Math.max(step, 1), preview ? steps.length : Math.min(stopped, reached));
  const page = steps[now - 1]!;

  const missing = stuck === page ? problems[page] : null;

  const agrees = health === 1;
  const answers: Answers = {
    child_name: child.trim(),
    grade,
    phone,
    meals: chosen,
    gender: asks.includes("gender") ? gender : null,
    bus: asks.includes("bus") ? bus === 1 : null,
    allergies: agrees && asks.includes("allergies") ? (allergic === 1 ? allergies : []) : null,
    medicine: agrees && asks.includes("medicine") ? (takes === 1 ? medicine.trim() : "") : null,
    health_agreed: agrees,
    agreed,
    guardian,
  };
  const next = (submitted: React.FormEvent) => {
    submitted.preventDefault();
    setStuck(preview ? null : page);
    if (!preview && problems[page]) return;
    if (now === steps.length) return onSend(answers);
    setReached(Math.max(reached, now + 1));
    go(now + 1);
  };
  const common = { church, name, back: now > 1 ? back(now - 1) : undefined, step: [now, steps.length] as [number, number] };
  const healthItems = [asks.includes("allergies") && "알레르기", asks.includes("medicine") && "먹는 약"].filter(Boolean).join(", ");

  return (
    <form noValidate onSubmit={next}>
      {page === "child" && (
        <Sheet {...common} title="누가 참석하나요?" problem={missing} action={<Next>다음</Next>}>
          {top}
          <Facts
            rows={[
              ["날짜", periodOf(event)],
              ["장소", event.place],
              ["참가비", price > 0 ? won(price) : "없음"],
              ["신청 마감", monthDay(info.closes_on)],
            ]}
          />
          {full && <Full />}
          <div className="mt-6">
            <Field label="아이 이름" placeholder="예: 김노을" autoComplete="off" maxLength={20} value={child} onChange={(event) => setChild(event.target.value)} />
          </div>
          <div className="mt-5 [&_label]:min-w-[30%]">
            <Choices label="학년" options={info.grades.map((value) => ({ value, label: `${value}학년` }))} value={grade} onChange={setGrade} />
          </div>
          {asks.includes("gender") && (
            <div className="mt-5">
              <Choices
                label="성별 (방 배정에 사용)"
                options={[
                  { value: "남", label: "남자" },
                  { value: "여", label: "여자" },
                ]}
                value={gender}
                onChange={setGender}
              />
            </div>
          )}
          {asks.includes("bus") && (
            <div className="mt-5">
              <Choices
                label="교회 차량"
                options={[
                  { value: 1, label: "이용함" },
                  { value: 0, label: "이용하지 않음" },
                ]}
                value={bus}
                onChange={setBus}
              />
            </div>
          )}
          {info.note && (
            <p className="mt-6 flex gap-2.5 rounded-2xl bg-paper p-4 leading-snug whitespace-pre-line">
              <Icon name="message-circle" className="mt-0.5 size-5.5 text-button" />
              <span className="flex-1">{info.note}</span>
            </p>
          )}
        </Sheet>
      )}
      {page === "meals" && (
        <Sheet {...common} title="함께할 식사를 골라 주세요" note="모두 선택해 두었습니다. 먹지 않는 식사만 눌러 주세요." action={<Next>다음</Next>}>
          <div className="rounded-3xl bg-white p-5 shadow-[0_0_0_1px_var(--color-line),var(--shadow-lift)]">
            <MealPicker meals={meals} chosen={chosen} onChange={setChosen} />
          </div>
          <p aria-live="polite" className="mt-4 flex items-baseline justify-between px-2">
            선택한 식사
            <b className="text-2xl font-bold tabular-nums">
              {chosen.length}회 <span className="text-lg font-medium text-soft">/ {meals.length}회</span>
            </b>
          </p>
        </Sheet>
      )}
      {page === "health" && (
        <Sheet {...common} title="건강 정보를 알려 주세요" note="동의하지 않아도 신청할 수 있습니다." problem={missing} action={<Next>다음</Next>}>
          <div className="rounded-3xl bg-white p-5 shadow-[0_0_0_1px_var(--color-line)]">
            <Choices
              label="건강 정보 수집과 이용"
              options={[
                { value: 1, label: "동의" },
                { value: 0, label: "동의 안 함" },
              ]}
              value={health}
              onChange={setHealth}
            />
            <Consent
              items={healthItems}
              uses="식사 준비, 행사 중 아이의 안전"
              kept={keptUntil("행사가 끝난 뒤", info.keep_days)}
              refusal="동의하지 않으면 알레르기에 맞춘 음식을 준비하지 못할 수 있습니다."
            />
          </div>
          {agrees && asks.includes("allergies") && (
            <div className="mt-6">
              <Choices label="음식 알레르기" options={YES_NO} value={allergic} onChange={setAllergic} />
              {allergic === 1 && (
                <>
                  <div role="group" aria-label="알레르기가 있는 음식" className="mt-3 flex flex-wrap gap-2">
                    {event.allergies.map((item) => {
                      const on = picked.includes(item);
                      return (
                        <Pill key={item} pressed={on} className="bg-white" onClick={() => setPicked(on ? picked.filter((other) => other !== item) : [...picked, item])}>
                          {on && <Icon name="check" className="size-4.5 text-button" />}
                          {item}
                        </Pill>
                      );
                    })}
                  </div>
                  <div className="mt-3">
                    <Field label="목록에 없는 음식 (선택)" placeholder="예: 키위, 망고" autoComplete="off" maxLength={100} value={others} onChange={(event) => setOthers(event.target.value)} />
                  </div>
                </>
              )}
            </div>
          )}
          {agrees && asks.includes("medicine") && (
            <div className="mt-6">
              <Choices label="행사 중에 먹는 약" options={YES_NO} value={takes} onChange={setTakes} />
              {takes === 1 && (
                <div className="mt-3">
                  <Field label="약의 이름과 먹는 때" placeholder="예: 비염약, 아침 식사 뒤" autoComplete="off" maxLength={200} value={medicine} onChange={(event) => setMedicine(event.target.value)} />
                </div>
              )}
            </div>
          )}
        </Sheet>
      )}
      {page === "contact" && (
        <Sheet
          {...common}
          title="확인하고 신청해 주세요"
          problem={missing || problem}
          action={<Next disabled={busy}>{busy ? "신청하는 중" : full ? "대기 신청" : price > 0 ? `${won(price)} 신청` : "참가 신청"}</Next>}
        >
          <Facts
            rows={[
              ["아이", child.trim() && `${child.trim()}, ${grade}학년${gender ? `, ${gender === "남" ? "남자" : "여자"}` : ""}`],
              ["차량", bus !== null && (bus === 1 ? "이용함" : "이용하지 않음")],
              ["식사", meals.length > 0 && mealsText(meals, chosen)],
              ["알레르기", answers.allergies && (answers.allergies.join(", ") || "없음")],
              ["먹는 약", answers.medicine !== null && (answers.medicine || "없음")],
            ]}
          />
          {full && <Full />}
          <div className="mt-6">
            <PhoneField value={phone} onChange={setPhone} />
          </div>
          <div className="mt-6 divide-y divide-line overflow-hidden rounded-3xl bg-white shadow-[0_0_0_1px_var(--color-line)]">
            <Agree checked={agreed} onChange={setAgreed} title="개인정보 수집과 이용에 동의합니다">
              <Consent
                items={["아이 이름", "학년", asks.includes("gender") && "성별", asks.includes("bus") && "차량 이용", meals.length > 0 && "참석할 식사", "보호자 휴대폰 번호"].filter(Boolean).join(", ")}
                uses="신청과 입금 확인, 카톡 안내, 식사와 숙소와 차량 준비, 당일 인원 확인"
                kept={keptUntil("행사가 끝난 뒤", info.keep_days)}
                sent="휴대폰 번호와 안내 내용을 솔라피와 카카오에 전달합니다."
                refusal="동의하지 않으셔도 됩니다. 이때는 담당 선생님께 직접 신청해 주세요."
              />
            </Agree>
            <Agree checked={guardian} onChange={setGuardian} title="아이의 보호자가 직접 작성했습니다" />
          </div>
        </Sheet>
      )}
    </form>
  );
}

const Full = () => (
  <p className="mt-4 flex gap-2.5 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
    <Icon name="clock" className="mt-0.5 size-5.5" />
    <span className="flex-1">
      <b className="block font-semibold">정원이 찼습니다</b>
      지금 신청하시면 대기 순서로 접수합니다. 자리가 나면 순서대로 안내해 드립니다.
    </span>
  </p>
);
