import { useEffect, useRef, useState } from "react";
import { call } from "../../api";
import { Stage } from "../../Stage";
import { Icon, type IconName } from "../../icons";
import { useWidth } from "../../screen";
import { LinkButton, Loaded, Notice, monthDay, useLoad, usePolling } from "../../ui";
import { Warning } from "../discussion/writing";
import { DeliveryPane } from "./DeliveryPane";
import { Papers } from "./Papers";
import { Picture } from "./Picture";
import { SlidePane } from "./SlidePane";
import { SongPane } from "./SongPane";
import { type Desk, NextBar } from "./desk";
import { SONG_STATES, STATES, type Spot, type State, type Week, hrefTo, isUnsaved, nameOf, nextSpot, pagesOf, waitingAt, weekPath } from "./week";

const WEEK_MS = 10_000;

/** 한 주의 자막. 왼쪽에서 고르고 오른쪽에서 보고 고친다. 휴대폰에서는 한 화면씩 나온다. */
export function Editor({ day, spot, edits }: { day: string; spot?: string; edits: boolean }) {
  const { phone } = useWidth();
  const [load, reload] = useLoad<Week>(weekPath(day));
  usePolling(reload, WEEK_MS);
  // 원고가 없는 주일은 서버가 404와 이 문구를 함께 보낸다. 기다려도 열리지 않으므로 등록으로 안내한다.
  const empty = load.state === "failed" && load.message.includes("원고가 아직 없습니다");
  const inside = phone && spot !== undefined;
  return (
    <Stage
      title={`${monthDay(day)} 주일 예배`}
      back={inside ? hrefTo(day) : "#/captions"}
      tabs={!inside && load.state === "ready" && <Phases state={load.data.state} />}
    >
      {empty ? (
        <Notice icon="captions" title="이 주일의 원고가 아직 없습니다.">
          {edits && (
            <LinkButton tone="solid" icon="plus" href={hrefTo(day, "add")}>
              원고 등록
            </LinkButton>
          )}
        </Notice>
      ) : (
        <Loaded load={load} retry={reload}>
          {(week) => <Work week={week} spot={spot as Spot | undefined} reload={reload} />}
        </Loaded>
      )}
    </Stage>
  );
}

const Phases = ({ state }: { state: State }) => {
  const now = STATES.findIndex((each) => each.state === state);
  return (
    <ol aria-label="준비 단계" className="flex flex-wrap items-center gap-x-1">
      {STATES.map(({ name }, at) => (
        <li key={name} aria-current={at === now ? "step" : undefined} className="flex items-center gap-1 whitespace-nowrap">
          {at > 0 && <Icon name="chevron-right" className="size-4.5 text-edge" />}
          <span className={`inline-flex items-center gap-1 rounded-full px-2.5 leading-9 ${at === now ? "bg-leaf-deep font-semibold" : "text-soft"}`}>
            {(at < now || state === "ready") && <Icon name="check" className="size-4.5" />}
            {name}
          </span>
        </li>
      ))}
    </ol>
  );
};

function Work({ week, spot, reload }: { week: Week; spot: Spot | undefined; reload: () => Promise<void> }) {
  const { phone } = useWidth();
  const [warning, setWarning] = useState<string | null>(null);
  // 처음 열었을 때 볼 자리. 확인하는 동안 자동으로 넘어가지 않도록 한 번만 정한다.
  const [first] = useState<Spot>(() => nextSpot(week, null) ?? (week.confirmed ? "send" : week.slides.length ? "slide-1" : week.songs.length ? "song-1" : "papers"));
  const here = spot && nameOf(week, spot) !== undefined ? spot : phone ? null : first;
  const desk: Desk = {
    week,
    spot: here,
    reload,
    save: async (method, path, body) => {
      try {
        const next = await call<Week>(method, `/captions${path}`, body);
        setWarning(next.warning);
        return next;
      } finally {
        await reload();
      }
    },
  };
  return (
    <>
      {!(phone && here) && <Contents desk={desk} />}
      {here && (
        <div key={here} className="flex min-w-0 flex-1 flex-col overflow-y-auto overscroll-contain px-7 pt-6 phone:px-5 phone:pt-5">
          <Warning text={warning} onClose={() => setWarning(null)} />
          <Pane desk={desk} spot={here} />
        </div>
      )}
    </>
  );
}

function Pane({ desk, spot }: { desk: Desk; spot: Spot }) {
  const [kind, number] = spot.split("-");
  if (kind === "slide") return <SlidePane desk={desk} at={Number(number) - 1} />;
  if (kind === "song") return <SongPane desk={desk} at={Number(number) - 1} />;
  return kind === "send" ? <DeliveryPane desk={desk} /> : <Papers desk={desk} />;
}

/** 이 주의 원고, 찬양, 말씀, 전달. 위에서 아래로 하나씩 준비한다. */
function Contents({ desk }: { desk: Desk }) {
  const { week, spot } = desk;
  const { phone } = useWidth();
  const list = useRef<HTMLElement>(null);
  useEffect(() => {
    list.current?.querySelector("[aria-current]")?.scrollIntoView({ block: "nearest" });
  }, [spot]);
  const row = (at: Spot, icon: IconName, name: string, note: string) => <Row key={at} week={week} spot={at} here={spot} icon={icon} name={name} note={note} />;
  return (
    <nav ref={list} aria-label="예배 자막 목록" className="flex w-76 shrink-0 flex-col overflow-y-auto border-r border-line bg-linear-to-b from-paper to-white to-60% px-2.5 pt-3 tight:w-66 phone:w-full phone:border-0">
      {row("papers", "scroll-text", "받은 원고", [...new Set(week.manuscripts.map((paper) => (paper.kind === "songs" ? "송리스트" : "설교 자료")))].reverse().join(", "))}
      <Group title={`찬양 ${week.songs.length}곡`} />
      {week.songs.length === 0 && <p className="px-3 pb-1 text-soft">송리스트가 아직 없습니다.</p>}
      {week.songs.map((song, at) =>
        row(`song-${at + 1}`, "music", song.title, song.how === "lyrics" ? `가사 ${pagesOf(song.lyrics ?? "").length}장` : SONG_STATES[song.how].name),
      )}
      <Group title={`말씀 ${week.slides.length}장`} />
      {week.slides.length === 0 && <p className="px-3 pb-1 text-soft">설교 자료가 아직 없습니다.</p>}
      {week.slides.map((slide, at) => (
        <Row key={at} week={week} spot={`slide-${at + 1}`} here={spot} name={slide.name} note={slide.video ? "영상" : cutText(pagesOf(slide.body).length)}>
          <span aria-hidden className="w-26 shrink-0">
            <Picture text={pagesOf(slide.body)[0] ?? ""} video={slide.video} font={week.font} />
          </span>
        </Row>
      ))}
      <Group title="마지막 단계" />
      {row("send", "send", "방송실 전달", week.state === "ready" ? "방송 준비 완료" : week.delivery ? "방송실과 비교 중" : week.confirmed ? "전달 전" : "확인 완료 뒤에 진행")}
      <div className="h-4 shrink-0" />
      {phone && <NextBar desk={desk} />}
    </nav>
  );
}

const cutText = (pages: number) => (pages > 1 ? `${pages}장으로 나뉨` : "");

const Group = ({ title }: { title: string }) => <h2 className="px-3 pt-4 pb-1 font-semibold text-soft">{title}</h2>;

function Row({
  week,
  spot,
  here,
  icon,
  name,
  note,
  children,
}: {
  week: Week;
  spot: Spot;
  here: Spot | null;
  icon?: IconName;
  name: string;
  note: string;
  children?: React.ReactNode;
}) {
  const waiting = waitingAt(week, spot);
  return (
    <a
      href={hrefTo(week.held_on, spot)}
      aria-current={spot === here ? "page" : undefined}
      className="press flex min-h-14 shrink-0 items-center gap-3 rounded-2xl px-3 py-1.5 leading-snug hover:bg-paper aria-[current]:bg-leaf-deep"
    >
      {icon && <Icon name={icon} className="size-5.5 text-button" />}
      {children}
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">{name}</span>
        {isUnsaved(week, spot) ? (
          <Mark icon="pencil">저장 전</Mark>
        ) : waiting > 0 ? (
          <Mark icon="triangle-alert">확인 {waiting}</Mark>
        ) : (
          note && <span className="block text-base text-soft">{note}</span>
        )}
      </span>
    </a>
  );
}

const Mark = ({ icon, children }: { icon: IconName; children: React.ReactNode }) => (
  <span className="mt-0.5 inline-flex items-center gap-1 rounded-full bg-sun px-2.5 text-base leading-7 font-semibold text-sun-ink">
    <Icon name={icon} className="size-4.5" />
    {children}
  </span>
);
