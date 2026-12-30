import { type ReactNode, useId, useState } from "react";
import { type Newcomer, type Person, type WeekRecord, call, isAway, post } from "../api";
import { Icon } from "../icons";
import { Private, useHidden } from "../privacy";
import { Avatar } from "../Stage";
import { Button, Confirm, LinkButton, Loaded, Notice, plainDate, useAction, useLoad, useToast } from "../ui";
import { letterOf } from "./child/student";

interface Welcome {
  newcomers: Newcomer[];
  /** 메이트까지 연결한 친구. 기록만 남아 있다. */
  finished: Newcomer[];
  mates: (Person & { mates: number })[];
}

export function NewcomersScreen() {
  const [load, reload] = useLoad<Welcome>("/newcomers");
  return (
    <Loaded load={load} retry={reload}>
      {(welcome) => <Friends {...welcome} reload={reload} />}
    </Loaded>
  );
}

/** 시작하고 아직 완료하지 않은 주차. */
const startedWeek = ({ records }: Newcomer) => records.find((record) => !record.completed_at);

function Friends({ newcomers, finished, mates, reload }: Welcome & { reload: () => Promise<void> }) {
  /** 한 명만 펼친다. 처음에는 수업을 시작한 친구가 펼쳐져 있다. */
  const [open, setOpen] = useState(() => (newcomers.find(startedWeek) ?? newcomers[0])?.id ?? null);
  const cards = (friends: Newcomer[]) =>
    friends.map((friend) => (
      <FriendCard key={friend.id} friend={friend} open={friend.id === open} onOpen={(next) => setOpen(next ? friend.id : null)}>
        <Journey friend={friend} mates={mates.filter((mate) => mate.id !== friend.id)} reload={reload} />
      </FriendCard>
    ));
  return (
    <div className="mx-auto flex w-full max-w-160 flex-1 flex-col">
      {newcomers.length === 0 ? (
        <Notice icon="sprout" title="환영 과정 중인 새 친구가 없습니다.">
          <LinkButton href="#/children/new" icon="plus">
            새 친구 등록
          </LinkButton>
        </Notice>
      ) : (
        <ul className="space-y-3">{cards(newcomers)}</ul>
      )}
      {finished.length > 0 && (
        <details className="group mt-6 rounded-3xl bg-paper px-4">
          <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 px-1 font-semibold">
            <span className="flex-1">과정을 마친 친구 {finished.length}명</span>
            <Icon name="chevron-right" className="size-5.5 text-edge transition-transform group-open:rotate-90" />
          </summary>
          <ul className="space-y-3 pb-4">{cards(finished)}</ul>
        </details>
      )}
    </div>
  );
}

function FriendCard({ friend, open, onOpen, children }: { friend: Newcomer; open: boolean; onOpen: (open: boolean) => void; children: ReactNode }) {
  const hidden = useHidden();
  const body = useId();
  const { done, weeks, mate } = friend;
  return (
    <li className="card overflow-hidden">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={body}
        className="flex min-h-18 w-full items-center gap-3 px-5 py-3 text-left leading-snug hover:bg-paper phone:px-4"
        onClick={() => onOpen(!open)}
      >
        <Avatar id={friend.id} letter={hidden ? "" : letterOf(friend.name)} />
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-0.5">
          <span className="min-w-36 flex-1">
            <b className="block text-lg font-semibold">
              <Private>{friend.name}</Private>
            </b>
            <span className="block text-base text-soft">{plainDate(friend.since)} 등록</span>
          </span>
          <span className="font-medium">
            {mate ? (
              <>
                메이트 <Private>{mate}</Private>
              </>
            ) : done === weeks.length ? (
              "메이트 연결 전"
            ) : (
              `${done + 1}주차 ${startedWeek(friend) ? "진행 중" : "시작 전"}`
            )}
          </span>
        </span>
        <Icon name="chevron-right" className={`size-5.5 text-edge transition-transform ${open ? "rotate-90" : ""}`} />
      </button>
      {open && (
        <div id={body} className="border-t border-line px-5 pb-5 phone:px-4">
          {children}
        </div>
      )}
    </li>
  );
}

/** 주차마다 누가 언제 완료했는지와, 지금 할 주차의 버튼. */
function Journey({ friend, mates, reload }: { friend: Newcomer; mates: Welcome["mates"]; reload: () => Promise<void> }) {
  const [cancelling, setCancelling] = useState<WeekRecord | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const { done, weeks, records, mate } = friend;
  const path = `/newcomers/${friend.id}`;
  const started = startedWeek(friend);
  const now = done + 1;

  /** 거절되어도 다시 읽는다. 다른 선생님이나 태블릿에서 먼저 남긴 기록이 바로 보인다. 연결이 단절된 것이면 보던 화면을 그대로 둔다. */
  const saved = (answer: Promise<unknown>) =>
    answer.then(reload, async (error: unknown) => {
      if (!isAway(error)) await reload();
      throw error;
    });
  const change = (work: () => Promise<unknown>, text: ReactNode, undo?: () => Promise<unknown>) =>
    run(async () => {
      await saved(work());
      toast({ text, undo: undo && (() => void run(() => saved(undo()))) });
    });
  const start = () => post(`${path}/weeks/${now}`);
  const stop = () => call("DELETE", `${path}/weeks/${now}`);
  const reopen = (week: number) => call("DELETE", `${path}/weeks/${week}/complete`);
  const complete = () =>
    change(
      () => post(`${path}/weeks/${now}/complete`),
      `${now}주차를 완료했습니다.`,
      // 시작을 누르지 않고 완료했으면 시작 전으로 돌아간다.
      () => (started ? reopen(now) : reopen(now).then(stop)),
    );

  return (
    <>
      <ol className="divide-y divide-line">
        {weeks.map(({ title, guide }, index) => {
          const week = index + 1;
          const record = records.find((each) => each.week === week);
          const heading = (
            <h3 className="flex-1 text-lg leading-snug font-semibold">
              {week}주차. {title}
            </h3>
          );
          if (record?.completed_at)
            return (
              <li key={week} className="flex gap-3 py-4">
                <Icon name="circle-check" className="mt-0.5 size-6 text-button" />
                <div className="min-w-0 flex-1">
                  {heading}
                  <Completion record={record} />
                  {week === done && !started && !mate && (
                    <Button tone="text" icon="undo-2" className="mt-1 -ml-3" disabled={busy} onClick={() => setCancelling(record)}>
                      {week}주차 완료 취소
                    </Button>
                  )}
                </div>
              </li>
            );
          if (week !== now)
            return (
              <li key={week} className="flex gap-3 py-4 text-soft">
                <Icon name="circle-dashed" className="mt-0.5 size-6 text-edge" />
                {heading}
              </li>
            );
          return (
            <li key={week} className="py-4">
              <div className={started ? "rounded-2xl bg-leaf p-4" : ""}>
                <div className="flex gap-3">
                  <Icon name={started ? "play" : "circle-dashed"} className="mt-0.5 size-6 text-button" />
                  <div className="min-w-0 flex-1">
                    {heading}
                    <p className="mt-1">{guide}</p>
                    {started && <p className="mt-1 text-soft">{momentWithYear(started.started_at)} 시작</p>}
                  </div>
                </div>
                <div className="mt-4 flex flex-wrap gap-2 phone:*:flex-1">
                  <LinkButton href={`#/textbook/${week}`} icon="book-open">
                    {week}주차 교재
                  </LinkButton>
                  {started ? (
                    <Button icon="check" disabled={busy} onClick={complete}>
                      {week}주차 완료
                    </Button>
                  ) : (
                    <Button tone="plain" icon="play" disabled={busy} onClick={() => change(start, `${week}주차를 시작했습니다.`, stop)}>
                      {week}주차 시작
                    </Button>
                  )}
                  {started ? (
                    <Button tone="text" disabled={busy} onClick={() => change(stop, `${week}주차 시작을 취소했습니다.`, start)}>
                      시작 취소
                    </Button>
                  ) : (
                    <Button tone="text" icon="check" disabled={busy} onClick={complete}>
                      {week}주차 완료
                    </Button>
                  )}
                </div>
                <p className="mt-3 text-soft">완료를 누르면 지금 로그인한 선생님의 이름과 아이디가 남습니다.</p>
              </div>
            </li>
          );
        })}
      </ol>
      {done === weeks.length && !mate && (
        <div className="border-t border-line pt-4">
          <p className="mb-2 font-bold">함께할 메이트를 골라 주세요</p>
          <ul className="flex flex-wrap gap-2">
            {mates.map((each) => (
              <li key={each.id}>
                <Button
                  tone="plain"
                  disabled={busy}
                  onClick={() =>
                    change(
                      () => post(`${path}/mate`, { mate_id: each.id }),
                      <>
                        <Private>{friend.name}</Private>의 메이트는 <Private>{each.name}</Private>입니다.
                      </>,
                    )
                  }
                >
                  <Private>{each.name}</Private>
                </Button>
              </li>
            ))}
          </ul>
          {mates.length === 0 && <p className="text-soft">등록된 6학년 학생이 없습니다.</p>}
        </div>
      )}
      {cancelling && (
        <Confirm
          title={`${cancelling.week}주차 완료 취소`}
          action="기록 삭제"
          onClose={() => setCancelling(null)}
          onConfirm={async () => {
            await saved(reopen(cancelling.week));
            setCancelling(null);
            toast({ text: `${cancelling.week}주차 완료를 취소했습니다.` });
          }}
        >
          <p>'{cancelling.completer}' 이름으로 남은 완료 기록이 사라집니다. 다시 완료하면 그때의 이름과 시각이 새로 남습니다.</p>
        </Confirm>
      )}
    </>
  );
}

/** 과정을 마친 친구의 기록은 해가 바뀐 뒤에도 보므로 연도를 함께 적는다. */
const momentWithYear = (at: string) => new Date(at).toLocaleString("ko-KR", { dateStyle: "long", timeStyle: "short", timeZone: "Asia/Seoul" });

/** 등록한 태블릿의 아이디는 앱이 만든 긴 값이라 기기 이름만 보여 준다. */
const accountOf = ({ account, login_id }: WeekRecord) => (login_id?.startsWith("device-") ? account : `${login_id} (${account})`);

function Completion({ record }: { record: WeekRecord }) {
  const rows: [string, ReactNode][] = [
    [
      "완료한 선생님",
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <b className="font-semibold">{record.completer}</b>
        {record.on_tablet && (
          <span className="flex items-center gap-1.5 text-soft">
            <Icon name="tablet" className="size-4.5" />
            공용 태블릿에서 입력한 이름
          </span>
        )}
      </span>,
    ],
    ["접속한 아이디", accountOf(record)],
    ["완료 시각", momentWithYear(record.completed_at!)],
  ];
  return (
    <dl className="mt-1.5 space-y-0.5">
      {rows.map(([label, value]) => (
        <div key={label} className="flex flex-wrap items-baseline gap-x-3">
          <dt className="w-26 shrink-0 text-soft">{label}</dt>
          <dd className="min-w-40 flex-1">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
