import { useState } from "react";
import { type Newcomer, type Person, call, post } from "../api";
import { Button, Loaded, Notice, koreanDate, useAction, useLoad, useToast } from "../ui";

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
          <Notice emoji="🌱" title="환영 과정 중인 새 친구가 없습니다.">
            <a href="#/students" className="font-semibold underline">
              새 친구 등록하기
            </a>
          </Notice>
        ) : (
          <ul className="mx-auto max-w-2xl space-y-4">
            {newcomers.map((friend) => (
              <Journey key={friend.id} friend={friend} mates={mates.filter((m) => m.id !== friend.id)} reload={reload} />
            ))}
          </ul>
        )
      }
    </Loaded>
  );
}

function Journey({ friend, mates, reload }: { friend: Newcomer; mates: Welcome["mates"]; reload: () => void }) {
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
      reload();
      toast({
        text: `${week}주차 환영 시간을 시작합니다.`,
        undo: () =>
          void run(async () => {
            await call("DELETE", `${path}/weeks/${week}`);
            setGreeting(null);
            reload();
          }),
      });
    });

  return (
    <li className="rounded-3xl bg-white p-5">
      <h2 className="text-xl font-bold">{friend.name}</h2>
      <p className="text-sm text-soft">{koreanDate(friend.since)} 등록</p>
      <ol className="my-4 flex gap-2" aria-label={`${friend.weeks.length}주 중 ${friend.done}주 완료`}>
        {friend.weeks.map((week, index) => (
          <li
            key={week.title}
            className={`flex-1 rounded-full py-1 text-center text-sm font-semibold ${index < friend.done ? "bg-main" : "bg-paper text-soft"}`}
          >
            {index + 1}주
          </li>
        ))}
      </ol>
      {shown && (
        <div className="mb-4 rounded-2xl bg-main p-5">
          <p className="text-2xl font-extrabold">🎉 {shown.title}</p>
          <p className="mt-1">{shown.guide}</p>
        </div>
      )}
      {friend.done > 0 && (
        <a
          href={`#/textbook/${friend.done}`}
          className="mb-4 flex min-h-12 items-center justify-center rounded-xl border border-line px-5 font-semibold"
        >
          📖 {friend.done}주차 교재 열기
        </a>
      )}
      {next ? (
        <>
          <p className="font-bold">
            다음은 {friend.done + 1}주차: {next.title}
          </p>
          <p className="mb-4 text-soft">{next.guide}</p>
          <Button disabled={busy} onClick={() => start(friend.done + 1)}>
            확인하고 시작하기
          </Button>
        </>
      ) : (
        <>
          <p className="mb-2 font-bold">🤝 함께할 메이트를 골라 주세요</p>
          <ul className="flex flex-wrap gap-2">
            {mates.map((mate) => (
              <li key={mate.id}>
                <Button
                  tone="plain"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await post(`${path}/mate`, { mate_id: mate.id });
                      toast({ text: `${friend.name}의 메이트는 ${mate.name}입니다.` });
                      reload();
                    })
                  }
                >
                  {mate.name}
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
