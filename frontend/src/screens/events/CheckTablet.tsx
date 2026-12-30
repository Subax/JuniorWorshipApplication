import { LinkButton, Loaded, Notice, Section, useLoad } from "../../ui";
import { KIDS_HOME, TeacherLink, TeacherPage, Unlock, useUnlocked } from "../TeacherLock";
import { Away, type Happening, Points, Roll, useCounts } from "./Check";

/** 태블릿에서 선생님이 쓰는 인원 확인. path는 주소에서 check 뒤에 붙은 값. */
export function CheckTablet({ path: [eventId, kind, point], dedicated }: { path: string[]; dedicated: boolean }) {
  const { open, unlock } = useUnlocked();
  const { load, reload, away } = useCounts<Happening[]>("/tablet/events");

  const events = load.state === "ready" ? load.data : [];
  const event = events.find(({ id }) => `${id}` === eventId);
  const picked = open && event?.points.find((each) => each.kind === kind && `${each.id}` === point);
  return (
    <TeacherPage title={event?.name ?? "인원 확인"} back={picked ? { href: "#/check", name: "목록" } : KIDS_HOME} scrollKey={`${eventId}/${kind}/${point}`}>
      <Loaded load={load} retry={reload}>
        {() =>
          events.length === 0 ? (
            <Notice icon="tent" title="오늘은 진행 중인 행사가 없습니다.">
              <LinkButton href="#/">아이들 화면</LinkButton>
            </Notice>
          ) : !open ? (
            <Unlock opens="인원 확인" dedicated={dedicated} onOpen={unlock} />
          ) : event && picked ? (
            <Roll eventId={event.id} point={picked} away={away} />
          ) : (
            <>
              {away && <Away />}
              {events.map(({ id, name, points }) => (
                <Section key={id} title={name} icon="tent">
                  <Points points={points} base={`#/check/${id}`} />
                </Section>
              ))}
            </>
          )
        }
      </Loaded>
    </TeacherPage>
  );
}

/** 행사 날에만 아이들 화면의 위쪽에 나오는 작은 길. */
export function CheckLink() {
  const [load] = useLoad<Happening[]>("/tablet/events");
  if (load.state !== "ready" || load.data.length === 0) return null;
  return <TeacherLink href="#/check">선생님용 인원 확인</TeacherLink>;
}
