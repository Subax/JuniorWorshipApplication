import { useState } from "react";
import { type Person, isAway, post } from "../api";
import { Icon } from "../icons";
import { Private, PrivateInput } from "../privacy";
import { Bar, Button, LinkButton, Loaded, Notice, Problem, Section, useAttempt, useLoad } from "../ui";
import { useIdle } from "./LeaveDialog";
import { KIDS_HOME, TeacherPage, Unlock, goHome, useUnlocked } from "./TeacherLock";

interface Friend extends Person {
  /** 완료한 주차 수. */
  done: number;
}
interface Completed {
  friend: Friend;
  completer: string;
}
/** 결과를 읽을 시간. 지나면 다음 아이를 위해 아이들 화면으로 돌아간다. */
const RESULT_MS = 10_000;
/** 목록에 없는 선생님을 고른 값. 번호는 1부터 시작한다. */
const UNLISTED = 0;

/** 태블릿 교재의 마지막 쪽에서 여는 완료 기록. taught는 방금 마친 교재의 주차, back은 그 마지막 쪽. */
export function CompleteTablet({ taught, back, dedicated }: { taught: number; back: string; dedicated: boolean }) {
  const { open, unlock } = useUnlocked();
  /** 앞 주차의 기록이 빠진 친구는 그 주차부터 남긴다. */
  const [week, setWeek] = useState(taught);
  const [friendId, setFriendId] = useState<number | null>(null);
  const [completed, setCompleted] = useState<Completed | null>(null);
  const turnTo = (next: number) => {
    setWeek(next);
    setCompleted(null);
  };
  return (
    <TeacherPage title={`${week}주차 완료 기록`} back={completed ? KIDS_HOME : { href: back, name: "교재" }} scrollKey={`${week}/${completed !== null}`}>
      {completed ? (
        <Result week={week} {...completed} next={week < taught ? week + 1 : undefined} onNext={turnTo} />
      ) : open ? (
        <Record
          week={week}
          friendId={friendId}
          onFriend={setFriendId}
          onEarlier={(friend) => {
            setFriendId(friend.id);
            turnTo(friend.done + 1);
          }}
          onDone={setCompleted}
        />
      ) : (
        <Unlock opens="완료 기록" dedicated={dedicated} onOpen={unlock} />
      )}
    </TeacherPage>
  );
}

interface RecordProps {
  week: number;
  friendId: number | null;
  onFriend: (id: number) => void;
  onEarlier: (friend: Friend) => void;
  onDone: (completed: Completed) => void;
}

function Record({ week, friendId, onFriend, onEarlier, onDone }: RecordProps) {
  const [load, reload] = useLoad<{ friends: Friend[]; teachers: Person[] }>("/tablet/newcomers");
  const [teacherId, setTeacherId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const { busy, problem, attempt } = useAttempt();
  return (
    <Loaded load={load} retry={reload}>
      {({ friends, teachers }) => {
        if (friends.length === 0)
          return (
            <Notice icon="sprout" title="환영 과정 중인 새 친구가 없습니다.">
              <LinkButton href="#/">아이들 화면</LinkButton>
            </Notice>
          );
        const ready = friends.filter(({ done }) => done === week - 1);
        const others = friends.filter(({ done }) => done !== week - 1);
        const friend = ready.find(({ id }) => id === friendId);
        const unlisted = teacherId === UNLISTED;
        const completer = unlisted ? name.trim() : teachers.find(({ id }) => id === teacherId)?.name;
        const save = () =>
          friend &&
          completer &&
          attempt(async () => {
            try {
              onDone({ friend, ...(await post<{ completer: string }>(`/tablet/newcomers/${friend.id}/weeks/${week}`, unlisted ? { name: completer } : { teacher_id: teacherId })) });
            } catch (error) {
              if (!isAway(error)) await reload(); // 그사이 다른 기기에서 완료했으면 순서가 바뀌어 있다.
              throw error;
            }
          });
        return (
          <form
            className="mx-auto flex w-full max-w-208 flex-1 flex-col"
            onSubmit={(event) => {
              event.preventDefault();
              if (!busy) void save();
            }}
          >
            <Section title="함께한 새 친구" icon="sprout">
              {ready.length > 0 ? <Tiles label="함께한 새 친구" people={ready} picked={friendId} onPick={onFriend} /> : <p>{week}주차를 완료할 차례인 친구가 없습니다.</p>}
              {others.length > 0 && (
                <details open={ready.length === 0} className="group mt-4 rounded-2xl bg-paper px-4">
                  <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 font-semibold">
                    <span className="flex-1">
                      {week}주차 순서가 아닌 친구 {others.length}명
                    </span>
                    <Icon name="chevron-right" className="size-5.5 text-edge transition-transform group-open:rotate-90" />
                  </summary>
                  <ul className="divide-y divide-line border-t border-line">
                    {others.map((other) => (
                      <li key={other.id} className="flex min-h-16 flex-wrap items-center gap-x-4 gap-y-1 py-2 leading-snug">
                        <span className="min-w-52 flex-1">
                          <b className="block font-semibold">
                            <Private>{other.name}</Private>
                          </b>
                          <span className="text-soft">{other.done < week ? `${other.done + 1}주차의 완료 기록이 없습니다.` : `${other.done}주차까지 이미 완료했습니다.`}</span>
                        </span>
                        {other.done < week && (
                          <Button tone="plain" onClick={() => onEarlier(other)}>
                            {other.done + 1}주차 먼저 기록
                          </Button>
                        )}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </Section>
            {ready.length > 0 && (
              <>
                <Section title="완료한 선생님" icon="user-round">
                  <Tiles label="완료한 선생님" people={[...teachers, { id: UNLISTED, name: "목록에 없는 선생님" }]} picked={teacherId} onPick={setTeacherId} />
                  {unlisted && (
                    <label className="mt-4 block max-w-md">
                      <span className="font-semibold">선생님 이름</span>
                      <PrivateInput className="field mt-1 min-h-13 scroll-mb-44 text-lg" autoFocus maxLength={20} value={name} onChange={(event) => setName(event.target.value)} />
                    </label>
                  )}
                </Section>
                <div className="h-6 shrink-0" />
                <Bar
                  title={!friend ? "새 친구를 선택해 주세요." : completer ? "이렇게 기록합니다." : unlisted ? "선생님의 이름을 입력해 주세요." : "완료한 선생님을 선택해 주세요."}
                  note={
                    <div className="[&_p]:mt-0">
                      {friend && completer && (
                        <>
                          새 친구 <Private>{friend.name}</Private>, 선생님 {completer}
                        </>
                      )}
                      <Problem>{problem}</Problem>
                    </div>
                  }
                >
                  <Button type="submit" icon="check" disabled={busy || !friend || !completer}>
                    {week}주차 완료
                  </Button>
                </Bar>
              </>
            )}
          </form>
        );
      }}
    </Loaded>
  );
}

/** 이름을 크게 펼쳐 놓고 한 명을 고른다. */
function Tiles({ label, people, picked, onPick }: { label: string; people: Person[]; picked: number | null; onPick: (id: number) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="grid grid-cols-[repeat(auto-fill,minmax(12rem,1fr))] gap-2.5 phone:grid-cols-2">
      {people.map(({ id, name }) => (
        <label
          key={id}
          className="press flex min-h-18 items-center gap-3 rounded-2xl bg-white px-4 py-2 text-xl leading-tight font-semibold inset-ring inset-ring-rim has-checked:bg-leaf-deep has-checked:inset-ring-2 has-checked:inset-ring-button has-focus-visible:outline-3 phone:px-3 phone:text-lg"
        >
          <input type="radio" name={label} className="sr-only" checked={id === picked} onChange={() => onPick(id)} />
          <Icon name={id === picked ? "circle-check" : "circle-dashed"} className={`size-7 ${id === picked ? "text-button" : "text-edge"}`} />
          <span className="min-w-0">
            <Private>{name}</Private>
          </span>
        </label>
      ))}
    </div>
  );
}

function Result({ week, friend, completer, next, onNext }: Completed & { week: number; next?: number; onNext: (week: number) => void }) {
  useIdle(goHome, RESULT_MS);
  return (
    <div role="status" className="m-auto w-full max-w-md text-center">
      <Icon name="circle-check" className="mx-auto size-16 text-button" />
      <h2 className="mt-4 text-[1.75rem] leading-snug font-bold tracking-tight">
        <Private>{friend.name}</Private>의 {week}주차를 완료했습니다
      </h2>
      <p className="mt-2 text-xl">완료한 선생님: {completer}</p>
      <div className="mt-7 flex flex-wrap justify-center gap-2">
        {next && (
          <Button icon="arrow-right" onClick={() => onNext(next)}>
            {next}주차 이어서 기록
          </Button>
        )}
        <LinkButton href={KIDS_HOME.href} tone={next ? "plain" : "solid"}>
          {KIDS_HOME.name}
        </LinkButton>
      </div>
      <p className="mt-6 text-soft">잠시 뒤 아이들 화면으로 돌아갑니다. 잘못 남긴 기록은 업무 화면의 '새 친구'에서 취소할 수 있습니다.</p>
    </div>
  );
}
