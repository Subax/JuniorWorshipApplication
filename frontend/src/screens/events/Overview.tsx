import { type ReactNode, useState } from "react";
import { type Church, type Me, post } from "../../api";
import { Icon } from "../../icons";
import { periodOf } from "../../meals";
import { Button, LinkButton, Section, momentOf, monthDay, shortDate, todayInKorea, useAction, useLoad, useToast } from "../../ui";
import { EventCard } from "../Events";
import { NoAccount } from "../orders/OfferForm";
import { ShareButtons } from "../orders/Share";
import { Chip, OFFER_STATES, untilText, won } from "../orders/order";
import { GuardianPreview } from "./GuardianPreview";
import { ManageEvent } from "./Manage";
import { MyPart } from "./MyPart";
import type { ReviewSheet } from "./Review";
import { type PlannedEvent, type Planner, type Signup, isOn, isOver } from "./event";

/** 행사의 첫 화면. 지금 할 일 하나를 크게 보여 주고, 그 아래에 전체 순서를 둔다. */
export function Overview({
  church,
  me,
  event,
  planner,
  signup,
  reload,
  refresh,
}: {
  church: Church;
  me: Me;
  event: PlannedEvent;
  planner: Planner;
  signup: Signup;
  reload: () => Promise<void>;
  refresh: () => Promise<void>;
}) {
  const { state, can_edit, can_see_list } = signup;
  const over = isOver(signup);
  const facts = [
    signup.price !== null && (signup.price > 0 ? `참가비 ${won(signup.price)}` : "참가비 없음"),
    signup.capacity && `정원 ${signup.capacity}명`,
    state && signup.closes_on && !over && `신청 ${untilText({ state, closes_on: signup.closes_on })}`,
  ].filter(Boolean);
  /** 담당이 아닌 선생님에게는 행사 전까지 내 참석이 가장 중요한 일이다. */
  const mine = !can_edit && !over && !isOn(signup);
  return (
    <div className="w-full max-w-208 pb-4">
      <div className="mb-5 leading-snug">
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-lg font-semibold">
          {periodOf(signup)}
          {signup.place && `, ${signup.place}`}
          {state && !over && <Chip tone={state === "open" ? "leaf" : "plain"}>{isOn(signup) ? "진행 중" : `신청 ${OFFER_STATES[state]}`}</Chip>}
        </p>
        {facts.length > 0 && <p className="mt-1 text-soft">{facts.join(", ")}</p>}
        <ManageEvent event={event} me={me} refresh={refresh} />
      </div>
      {!mine && <Now church={church} me={me} signup={signup} refresh={refresh} />}
      {!over && (
        <Section title="내 참석">
          <MyPart eventId={event.id} main={mine} />
        </Section>
      )}
      {can_see_list && !over && <Steps signup={signup} />}
      <Section title="할 일과 문서">
        <EventCard event={event} planner={planner} reload={reload} />
      </Section>
    </div>
  );
}

/** 지금 할 일 하나. 이 화면의 초록 버튼은 여기에만 있다. */
function Now({ church, me, signup, refresh }: { church: Church; me: Me; signup: Signup; refresh: () => Promise<void> }) {
  const { id, state, can_edit, notices_approved, share, price, account_ready } = signup;
  const [previewing, setPreviewing] = useState(false);
  const { busy, run } = useAction();
  const toast = useToast();
  const base = `#/events/${id}`;
  if (isOver(signup)) return <Finished signup={signup} />;
  // 행사 날에 양식을 저장했으면 신청부터 시작한다.
  if (isOn(signup) && state !== "draft")
    return state === null ? null : (
      <Card title="아이들이 모두 왔는지 확인해 주세요" note="버스를 타기 전과 식사 전에 한 명씩 누르면 남은 인원이 바로 나옵니다.">
        <LinkButton tone="solid" icon="list-checks" href={`${base}/check`}>
          인원 확인
        </LinkButton>
      </Card>
    );
  if (!can_edit) return null;
  if (state === null)
    return (
      <Card title="신청 양식을 만들어 주세요" note="날짜, 참가비, 끼니를 정하면 보호자에게 보낼 신청 화면이 만들어집니다.">
        <LinkButton tone="solid" icon="pencil" href={`${base}/form`}>
          신청 양식 작성
        </LinkButton>
      </Card>
    );
  if (state === "draft")
    return (
      <>
        {!account_ready && !!price && <NoAccount admin={me.role === "admin"} />}
        <Card title="보호자 화면을 확인하고 신청을 시작해 주세요" note="시작하면 단톡방에 보낼 링크가 만들어집니다. 시작한 뒤에도 양식을 고칠 수 있습니다.">
          <Button tone="plain" icon="smartphone" onClick={() => setPreviewing(true)}>
            보호자 화면
          </Button>
          <Button
            icon="play"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await post(`/events/${id}/signup/open`);
                await refresh();
                toast({ text: "신청을 받기 시작했습니다. 공지 문구를 확인해 주세요." });
              })
            }
          >
            신청 시작
          </Button>
        </Card>
        {previewing && <GuardianPreview church={church} grades={church.grades} signup={signup} onClose={() => setPreviewing(false)} />}
      </>
    );
  if (!notices_approved)
    return (
      <Card title="보호자에게 보낼 공지를 승인해 주세요" note="승인하기 전에는 신청 확인과 준비 안내가 발송되지 않습니다.">
        <LinkButton tone="solid" icon="megaphone" href={`${base}/notices`}>
          공지 확인
        </LinkButton>
      </Card>
    );
  if (share)
    return (
      <Card
        title="단톡방에 신청 링크를 공유해 주세요"
        note={share.url ? `${monthDay(signup.closes_on!)}까지 신청을 받습니다. 신청부터 입금 안내까지 이 링크 하나로 끝납니다.` : "교회 밖에서 여는 주소가 정해지지 않았습니다. 앱을 설치한 분께 문의해 주세요."}
      >
        {share.url && <ShareButtons share={share} admin={me.role === "admin"} />}
      </Card>
    );
  return (
    <Card title="방과 조를 나누어 주세요" note="학년과 성별을 보고 초안을 만들어 드립니다. 친한 친구나 형제는 직접 옮겨 주세요.">
      <LinkButton tone="solid" icon="users-round" href={`${base}/rooms`}>
        방과 조 배정
      </LinkButton>
    </Card>
  );
}

/** 끝난 행사. 후기를 아직 쓰지 않았으면 후기, 썼으면 결산. */
function Finished({ signup: { id, can_see_list } }: { signup: Signup }) {
  const [load] = useLoad<ReviewSheet>(`/events/${id}/review`);
  if (load.state !== "ready") return null;
  const wrote = Object.keys(load.data.mine).length > 0;
  return wrote ? (
    <Card title={can_see_list ? "결산을 확인해 주세요" : "낸 영수증이 모두 있는지 확인해 주세요"} note={`후기는 ${load.data.written}명이 작성했습니다.`}>
      <LinkButton tone="solid" icon="wallet" href={`#/events/${id}/costs`}>
        {can_see_list ? "결산 확인" : "영수증 확인"}
      </LinkButton>
    </Card>
  ) : (
    <Card title="기억이 생생할 때 후기를 남겨 주세요" note="질문은 세 개이고 2분이면 끝납니다. 다음 행사를 준비하는 선생님에게 전해집니다.">
      <LinkButton tone="solid" icon="notebook-pen" href={`#/events/${id}/review`}>
        후기 작성
      </LinkButton>
    </Card>
  );
}

const Card = ({ title, note, children }: { title: string; note: string; children: ReactNode }) => (
  <section aria-label="지금 할 일" className="mb-7 rounded-3xl bg-leaf p-6 phone:p-5">
    <p className="font-semibold text-button">지금 할 일</p>
    <h2 className="mt-1 text-[1.625rem] leading-tight font-bold tracking-tight">{title}</h2>
    <p className="mt-2 leading-snug">{note}</p>
    <div className="mt-5 flex flex-wrap gap-2 phone:*:flex-1">{children}</div>
  </section>
);

/** 준비 순서. 끝난 것, 지금 것, 나중 것을 한눈에 보고 바로 연다. */
function Steps({ signup }: { signup: Signup }) {
  const { id, state, can_edit, notices_approved, meals, meals_lock_at, starts_on, ends_on } = signup;
  const today = todayInKorea();
  const started = state !== null && state !== "draft";
  const locked = meals_lock_at !== null && new Date(meals_lock_at) <= new Date();
  const steps: { name: string; note: string; done: boolean; route?: string | false }[] = [
    { name: "신청 양식", note: state ? "날짜, 참가비, 끼니, 받을 항목" : "아직 만들지 않았습니다", done: state !== null, route: can_edit && "form" },
    { name: "신청 받기", note: signup.closes_on ? `${monthDay(signup.closes_on)} 마감` : "양식을 저장한 뒤에 시작합니다", done: state === "closed" || today > (signup.closes_on ?? today), route: started && "applications" },
    { name: "공지 승인", note: notices_approved ? "정해진 날에 보낼 편지함으로 들어갑니다" : "승인하면 카톡 안내가 준비됩니다", done: notices_approved, route: state !== null && "notices" },
    {
      name: "식수 마감",
      note: meals.length === 0 ? "정한 끼니가 없습니다" : meals_lock_at ? momentOf(meals_lock_at) : "마감 시각을 정하지 않았습니다",
      done: locked,
      route: meals.length > 0 && "meals",
    },
    { name: "방과 조 배정", note: "초안을 만들고 직접 옮깁니다", done: false, route: started && "rooms" },
    { name: "당일 인원 확인", note: starts_on === ends_on ? shortDate(starts_on) : `${shortDate(starts_on)}부터`, done: false, route: started && "check" },
    { name: "후기와 결산", note: `${monthDay(ends_on)} 다음 날부터`, done: false, route: "costs" },
  ];
  return (
    <Section title="준비 순서">
      <ol className="divide-y divide-line border-y border-line">
        {steps.map(({ name, note, done, route }) => {
          const line = (
            <>
              <Icon name={done ? "circle-check" : "circle-dashed"} className={`size-6.5 ${done ? "text-button" : "text-edge"}`} />
              <span className="min-w-0 flex-1 leading-snug">
                <b className="font-semibold">{name}</b>
                <span className="block text-soft">
                  {done && <span className="sr-only">완료. </span>}
                  {note}
                </span>
              </span>
              {route && <Icon name="chevron-right" className="size-5.5 text-edge" />}
            </>
          );
          const row = "flex min-h-16 items-center gap-3.5 px-2 py-2";
          return (
            <li key={name}>
              {route ? (
                <a href={`#/events/${id}/${route}`} className={`${row} rounded-xl hover:bg-paper`}>
                  {line}
                </a>
              ) : (
                <span className={row}>{line}</span>
              )}
            </li>
          );
        })}
      </ol>
    </Section>
  );
}
