import { type ReactNode, useState } from "react";
import { type Church, type Me, post } from "../../api";
import { periodOf } from "../../meals";
import { Button, LinkButton, Section, monthDay, useAction, useLoad, useToast } from "../../ui";
import { EventCard } from "../Events";
import { NoAccount } from "../orders/OfferForm";
import { ShareButtons } from "../orders/Share";
import { Chip, OFFER_STATES, untilText, won } from "../orders/order";
import { GuardianPreview } from "./GuardianPreview";
import { ManageEvent } from "./Manage";
import { MyPart } from "./MyPart";
import { detailOf, useOwnSteps } from "./OwnStep";
import type { ReviewSheet } from "./Review";
import { Steps } from "./Steps";
import { type PlannedEvent, type Planner, type Signup, type Step, isOn, isOver } from "./event";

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
  const { can_edit } = signup;
  const over = isOver(signup);
  const takes = event.steps.includes("signup");
  /** 신청을 받지 않는 행사에는 신청 상태가 없다. */
  const state = takes ? signup.state : null;
  const facts = takes && [
    signup.price !== null && (signup.price > 0 ? `참가비 ${won(signup.price)}` : "참가비 없음"),
    signup.capacity && `정원 ${signup.capacity}명`,
    state && signup.closes_on && !over && `신청 ${untilText({ state, closes_on: signup.closes_on })}`,
  ].filter(Boolean).join(", ");
  /** 담당이 아닌 선생님에게는 행사 전까지 내 참석이 가장 중요한 일이다. */
  const mine = !can_edit && !over && !isOn(signup);
  return (
    <div className="w-full max-w-208 pb-4">
      <div className="mb-5 leading-snug">
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-lg font-semibold">
          {periodOf(signup)}
          {signup.place && `, ${signup.place}`}
          {(state || (!takes && isOn(signup))) && !over && <Chip tone={state === "open" ? "leaf" : "plain"}>{!state || isOn(signup) ? "진행 중" : `신청 ${OFFER_STATES[state]}`}</Chip>}
        </p>
        {facts && <p className="mt-1 text-soft">{facts}</p>}
        <ManageEvent event={event} me={me} refresh={refresh} />
      </div>
      {!mine && <Now church={church} me={me} event={event} signup={signup} reload={reload} refresh={refresh} />}
      {!over && (
        <Section title="내 참석">
          <MyPart eventId={event.id} main={mine} />
        </Section>
      )}
      <Steps event={event} signup={signup} teachers={planner.teachers} reload={reload} refresh={refresh} />
      <Section title="할 일과 문서">
        <EventCard event={event} planner={planner} reload={reload} />
      </Section>
    </div>
  );
}

/** 지금 할 일 하나. 이 화면의 초록 버튼은 여기에만 있다. */
function Now({
  church,
  me,
  event,
  signup,
  reload,
  refresh,
}: {
  church: Church;
  me: Me;
  event: PlannedEvent;
  signup: Signup;
  reload: () => Promise<void>;
  refresh: () => Promise<void>;
}) {
  const { id, state, can_edit, notices_approved, share, price, account_ready } = signup;
  const [previewing, setPreviewing] = useState(false);
  const { busy, run } = useAction();
  const toast = useToast();
  const base = `#/events/${id}`;
  const uses = (step: Step) => event.steps.includes(step);
  if (isOver(signup)) return uses("review") ? <Finished event={event} signup={signup} /> : uses("costs") ? <Settle signup={signup} /> : null;
  /** 기본 단계에 할 일이 없으면 직접 추가한 단계를 보여 준다. */
  const own = can_edit && <NextOwn event={event} reload={reload} />;
  // 행사 날에 양식을 저장했으면 신청부터 시작한다.
  if (isOn(signup) && (state !== "draft" || !uses("signup")))
    return state === null || !uses("check") ? own : (
      <Card title="아이들이 모두 왔는지 확인해 주세요" note="버스를 타기 전과 식사 전에 한 명씩 누르면 남은 인원이 바로 나옵니다.">
        <LinkButton tone="solid" icon="list-checks" href={`${base}/check`}>
          인원 확인
        </LinkButton>
      </Card>
    );
  if (!can_edit) return null;
  if (!uses("signup")) return own;
  if (state === null)
    return (
      <Card title="신청 양식을 만들어 주세요" note={`${uses("meals") ? "날짜, 참가비, 끼니를" : "날짜와 참가비를"} 정하면 보호자에게 보낼 신청 화면이 만들어집니다.`}>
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
                toast({ text: uses("notices") ? "신청을 받기 시작했습니다. 공지 문구를 확인해 주세요." : "신청을 받기 시작했습니다." });
              })
            }
          >
            신청 시작
          </Button>
        </Card>
        {previewing && <GuardianPreview church={church} grades={church.grades} signup={signup} onClose={() => setPreviewing(false)} />}
      </>
    );
  if (!notices_approved && uses("notices"))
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
  if (!uses("rooms")) return own;
  return (
    <Card title="방과 조를 나누어 주세요" note="학년과 성별을 보고 초안을 만들어 드립니다. 친한 친구나 형제는 직접 옮겨 주세요.">
      <LinkButton tone="solid" icon="users-round" href={`${base}/rooms`}>
        방과 조 배정
      </LinkButton>
    </Card>
  );
}

/** 끝난 행사. 후기를 아직 쓰지 않았으면 후기, 썼으면 결산. */
function Finished({ event, signup }: { event: PlannedEvent; signup: Signup }) {
  const [load] = useLoad<ReviewSheet>(`/events/${event.id}/review`);
  if (load.state !== "ready") return null;
  if (Object.keys(load.data.mine).length > 0) return event.steps.includes("costs") ? <Settle signup={signup} note={`후기는 ${load.data.written}명이 작성했습니다.`} /> : null;
  return (
    <Card title="기억이 생생할 때 후기를 남겨 주세요" note="질문은 세 개이고 2분이면 끝납니다. 다음 행사를 준비하는 선생님에게 전해집니다.">
      <LinkButton tone="solid" icon="notebook-pen" href={`#/events/${event.id}/review`}>
        후기 작성
      </LinkButton>
    </Card>
  );
}

const Settle = ({ signup: { id, can_see_list }, note = "영수증을 모두 등록하면 결산이 끝납니다." }: { signup: Signup; note?: string }) => (
  <Card title={can_see_list ? "결산을 확인해 주세요" : "낸 영수증이 모두 있는지 확인해 주세요"} note={note}>
    <LinkButton tone="solid" icon="wallet" href={`#/events/${id}/costs`}>
      {can_see_list ? "결산 확인" : "영수증 확인"}
    </LinkButton>
  </Card>
);

/** 직접 추가한 단계 중 끝내지 않은 첫 번째. */
function NextOwn({ event, reload }: { event: PlannedEvent; reload: () => Promise<void> }) {
  const { busy, mark } = useOwnSteps(event, reload);
  const step = event.own_steps.find(({ done }) => !done);
  if (!step) return null;
  return (
    <Card title={step.name} note={[detailOf(step), step.note].filter(Boolean).join("\n")}>
      <Button icon="check" disabled={busy} onClick={() => void mark(step, true)}>
        완료
      </Button>
    </Card>
  );
}

const Card = ({ title, note, children }: { title: string; note: string; children: ReactNode }) => (
  <section aria-label="지금 할 일" className="mb-7 rounded-3xl bg-leaf p-6 phone:p-5">
    <p className="font-semibold text-button">지금 할 일</p>
    <h2 className="mt-1 text-[1.625rem] leading-tight font-bold tracking-tight">{title}</h2>
    {note && <p className="mt-2 leading-snug whitespace-pre-line">{note}</p>}
    <div className="mt-5 flex flex-wrap gap-2 phone:*:flex-1">{children}</div>
  </section>
);
