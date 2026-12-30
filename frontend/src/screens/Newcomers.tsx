import { useState } from "react";
import { type Newcomer, type Person, call, post } from "../api";
import { Private } from "../privacy";
import { Button, LinkButton, Loaded, Notice, plainDate, useAction, useLoad, useToast } from "../ui";

interface Welcome {
  newcomers: Newcomer[];
  mates: (Person & { mates: number })[];
}

export function NewcomersScreen() {
  const [load, reload] = useLoad<Welcome>("/newcomers");
  return (
    <Loaded load={load} retry={reload}>
      {({ newcomers, mates }) =>
        newcomers.length === 0 ? (
          <Notice icon="sprout" title="환영 과정 중인 새 친구가 없습니다.">
            <LinkButton href="#/children/new" icon="plus">
              새 친구 등록
            </LinkButton>
          </Notice>
        ) : (
          <ul className="mx-auto w-full max-w-160 space-y-5">
            {newcomers.map((friend) => (
              <Journey key={friend.id} friend={friend} mates={mates.filter((m) => m.id !== friend.id)} reload={reload} />
            ))}
          </ul>
        )
      }
    </Loaded>
  );
}

function Journey({ friend, mates, reload }: { friend: Newcomer; mates: Welcome["mates"]; reload: () => Promise<void> }) {
  const [greeting, setGreeting] = useState<number | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const next = friend.weeks[friend.done];
  const path = `/newcomers/${friend.id}`;
  const shown = greeting === null ? undefined : friend.weeks[greeting - 1];

  const start = (week: number) =>
    run(async () => {
      await post(`${path}/weeks/${week}`);
      setGreeting(week);
      await reload();
      toast({
        text: `${week}주차 환영 시간을 시작합니다.`,
        undo: () =>
          void run(async () => {
            await call("DELETE", `${path}/weeks/${week}`);
            setGreeting(null);
            await reload();
          }),
      });
    });

  return (
    <li className="card p-6 phone:p-5">
      <h2 className="text-xl font-bold">
        <Private>{friend.name}</Private>
      </h2>
      <p className="text-soft">{plainDate(friend.since)} 등록</p>
      <ol className="my-4 flex gap-2" aria-label={`${friend.weeks.length}주 중 ${friend.done}주 완료`}>
        {friend.weeks.map((week, index) => (
          <li
            key={week.title}
            className={`flex-1 rounded-full py-1 text-center font-semibold ${index < friend.done ? "bg-leaf-deep" : "text-soft inset-ring inset-ring-rim"}`}
          >
            {index + 1}주
          </li>
        ))}
      </ol>
      {shown && (
        <div className="mb-4 rounded-2xl bg-leaf p-5">
          <p className="text-2xl font-bold tracking-tight">{shown.title}</p>
          <p className="mt-1">{shown.guide}</p>
        </div>
      )}
      {friend.done > 0 && (
        <LinkButton href={`#/textbook/${friend.done}`} icon="book-open" className="mb-4 w-full">
          {friend.done}주차 교재
        </LinkButton>
      )}
      {next ? (
        <>
          <p className="font-bold">
            다음은 {friend.done + 1}주차: {next.title}
          </p>
          <p className="mb-4 text-soft">{next.guide}</p>
          <Button tone="plain" icon="play" disabled={busy} onClick={() => start(friend.done + 1)}>
            {friend.done + 1}주차 시작
          </Button>
        </>
      ) : (
        <>
          <p className="mb-2 font-bold">함께할 메이트를 골라 주세요</p>
          <ul className="flex flex-wrap gap-2">
            {mates.map((mate) => (
              <li key={mate.id}>
                <Button
                  tone="plain"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await post(`${path}/mate`, { mate_id: mate.id });
                      toast({
                        text: (
                          <>
                            <Private>{friend.name}</Private>의 메이트는 <Private>{mate.name}</Private>입니다.
                          </>
                        ),
                      });
                      await reload();
                    })
                  }
                >
                  <Private>{mate.name}</Private>
                </Button>
              </li>
            ))}
          </ul>
          {mates.length === 0 && <p className="text-soft">등록된 6학년 학생이 없습니다.</p>}
        </>
      )}
    </li>
  );
}
