import type { ReactNode } from "react";
import type { Church, Me } from "../../api";
import { LinkTabs, Stage } from "../../Stage";
import { LinkButton, Loaded, Notice, shortDate, useLoad } from "../../ui";
import { Applications } from "./Applications";
import { Check } from "./Check";
import { Costs } from "./Costs";
import { Meals } from "./Meals";
import { Notices } from "./Notices";
import { Overview } from "./Overview";
import { Review } from "./Review";
import { Rooms } from "./Rooms";
import { SignupForm } from "./SignupForm";
import { type PlannedEvent, type Planner, type Signup, type Step, isOn, isOver } from "./event";
import { VIEWS, savedView } from "./plan";

/** 행사 한 건. 주소의 셋째 마디로 화면을 고른다. */
export function EventScreen({
  church,
  me,
  event,
  planner,
  rest,
  reload,
}: {
  church: Church;
  me: Me;
  event: PlannedEvent;
  planner: Planner;
  rest: string[];
  /** 행사 목록을 다시 읽는다. */
  reload: () => Promise<void>;
}) {
  const [load, reloadSignup] = useLoad<Signup>(`/events/${event.id}/signup`);
  const refresh = async () => {
    await Promise.all([reloadSignup(), reload()]);
  };
  if (load.state !== "ready")
    return (
      <Stage title={event.name} back="#/events" backName={VIEWS[savedView()]} scrollKey="loading">
        <Loaded load={load} retry={reloadSignup}>
          {() => null}
        </Loaded>
      </Stage>
    );

  const signup = load.data;
  const { state, can_see_list: sees, can_edit: edits } = signup;
  const [at = "", ...inside] = rest;
  const base = `#/events/${event.id}`;
  const key = [event.id, ...rest].join("/");
  const started = state !== null && state !== "draft";
  const over = isOver(signup);
  const uses = (step: Step) => event.steps.includes(step);

  if (at === "form" && edits && uses("signup"))
    return (
      <Stage title={`${event.name} 신청 양식`} back={base} backName="행사" scrollKey={key}>
        <SignupForm church={church} signup={signup} steps={event.steps} refresh={refresh} />
      </Stage>
    );
  if (at === "check" && uses("check")) {
    const [kind, point] = inside;
    const open = started && (sees || isOn(signup));
    return (
      <Stage title={`${event.name} 인원 확인`} back={open && point ? `${base}/check` : base} backName={open && point ? "목록" : "행사"} scrollKey={key}>
        {!open ? (
          <Closed>인원 확인은 행사 날에만 열립니다.</Closed>
        ) : (
          <Check signup={signup} base={`${base}/check`} kind={kind} point={point} />
        )}
      </Stage>
    );
  }

  const screens: { route: "" | Step | "applications"; name: string; on: boolean; why: string; render: () => ReactNode }[] = [
    { route: "", name: "개요", on: true, why: "", render: () => <Overview church={church} me={me} event={event} planner={planner} signup={signup} reload={reload} refresh={refresh} /> },
    {
      route: "applications",
      name: "신청",
      on: sees && started,
      why: "신청을 시작하면 이곳에 명단이 나옵니다.",
      render: () => <Applications me={me} signup={signup} refresh={refresh} />,
    },
    {
      route: "meals",
      name: "식사 인원",
      on: sees && state !== null && signup.meals.length > 0,
      why: "신청 양식에서 식사를 정하면 인원을 셉니다.",
      render: () => <Meals me={me} signup={signup} teachers={planner.teachers} />,
    },
    {
      route: "rooms",
      name: "방과 조",
      on: sees && started,
      why: "신청한 아이가 있으면 방과 조를 나눕니다.",
      render: () => <Rooms key={inside[0]} signup={signup} kind={inside[0] === "team" ? "team" : "room"} />,
    },
    { route: "notices", name: "공지", on: sees && state !== null, why: "신청 양식을 저장하면 공지 문구를 준비합니다.", render: () => <Notices signup={signup} refresh={refresh} /> },
    { route: "costs", name: sees ? "결산" : "영수증", on: true, why: "", render: () => <Costs me={me} signup={signup} /> },
    { route: "review", name: "후기", on: over, why: `후기는 행사가 끝난 다음 날부터 작성합니다. 행사는 ${shortDate(signup.ends_on)}에 끝납니다.`, render: () => <Review signup={signup} /> },
  ];
  const used = screens.filter(({ route }) => route === "" || uses(route === "applications" ? "signup" : route));
  const current = used.find(({ route }) => route === at) ?? used[0]!;
  const shown = used.filter(({ on }) => on);
  const tabs = shown.length > 1 && (
    <LinkTabs label="행사 화면" tabs={shown.map(({ route, name }) => ({ href: route ? `${base}/${route}` : base, name, current: route === current.route }))} />
  );
  return (
    <Stage title={event.name} back="#/events" backName={VIEWS[savedView()]} tabs={tabs} scrollKey={key}>
      {current.on ? current.render() : <Closed>{sees || current.route === "review" ? current.why : "행사 담당과 교역자만 볼 수 있는 화면입니다."}</Closed>}
    </Stage>
  );
}

/** 아직 열 수 없는 화면. 까닭을 적는다. */
const Closed = ({ children }: { children: string }) => (
  <Notice icon="clock" title={children}>
    <LinkButton href={location.hash.split("/").slice(0, 3).join("/")}>행사 개요</LinkButton>
  </Notice>
);
