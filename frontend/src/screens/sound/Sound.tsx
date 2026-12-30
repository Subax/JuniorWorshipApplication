import { useRef } from "react";
import { Icon } from "../../icons";
import { LinkButton, Loaded, Section, momentOf, useLoad, usePolling } from "../../ui";
import { Levels } from "./Levels";
import { Scenes } from "./Scenes";
import { Setup } from "./Setup";
import type { SoundInfo } from "./sound";

const BUSY_MS = 2_000;
const CALM_MS = 15_000;

/** 첫 화면은 예배 중에 쓰는 것만, setup은 미리 준비하는 것만 보여 준다. */
export function SoundScreen({ part, admin }: { part?: string; admin: boolean }) {
  const [load, reload] = useLoad<SoundInfo>("/sound");
  const last = useRef<SoundInfo | null>(null);
  if (load.state === "ready") last.current = load.data;
  usePolling(reload, last.current?.service ? BUSY_MS : CALM_MS);
  // 예배 중에 서버와 끊겨도 마지막 화면을 남기고, 콘솔에서 직접 조절하도록 안내한다.
  const lost = load.state === "failed" && last.current !== null;
  return (
    <div className="mx-auto flex w-full max-w-204 flex-1 flex-col">
      <Loaded load={lost ? { state: "ready", data: last.current! } : load} retry={reload}>
        {(sound) =>
          part === "setup" ? (
            <Setup sound={sound} reload={reload} />
          ) : (
            <>
              {lost && (
                <p role="alert" className="mb-4 flex items-start gap-3 rounded-2xl bg-sun p-4 leading-snug font-semibold text-sun-ink">
                  <Icon name="wifi-off" className="size-5.5" />
                  서버와 연결이 끊겼습니다. 콘솔의 볼륨은 지금 그대로입니다. 콘솔에서 직접 조절해 주세요.
                </p>
              )}
              <Console sound={sound} admin={admin} />
              <Scenes sound={sound} lost={lost} reload={reload} />
              <Levels sound={sound} lost={lost} reload={reload} />
            </>
          )
        }
      </Loaded>
    </div>
  );
}

function Console({ sound: { console: found, backup, scenes, can_edit }, admin }: { sound: SoundInfo; admin: boolean }) {
  const todo = scenes.length === 0 ? "음향 장면 등록" : backup === null ? "콘솔 설정 백업 기록" : null;
  return (
    <>
      <Section
        title="음향 콘솔"
        icon="audio-lines"
        action={
          <LinkButton tone="text" href="#/sound/setup">
            준비와 안내
          </LinkButton>
        }
      >
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-y border-line py-3 leading-snug">
          <span className="flex min-w-52 flex-1 items-center gap-2">
            <Icon name={found?.connected ? "circle-check" : "circle-dashed"} className={`size-5 ${found?.connected ? "text-button" : "text-soft"}`} />
            <span>
              <b className="font-semibold">{!found ? "연결한 콘솔 없음" : found.connected ? `${found.console ?? "콘솔"} 연결됨` : "콘솔 연결 끊김"}</b>
              <span className="block text-soft">
                {!found
                  ? "장면 표시는 콘솔 없이도 쓸 수 있습니다."
                  : found.connected
                    ? "볼륨은 승인한 것만 바뀝니다."
                    : (found.problem ?? `마지막 접속 ${momentOf(found.seen_at)}`)}
              </span>
            </span>
          </span>
          {(!found || found.notice) && <Unchecked />}
          {!found && admin && <LinkButton href="#/connections/sound">연결 방법</LinkButton>}
        </div>
      </Section>
      {todo && (
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-sun py-3 pr-3 pl-4 leading-snug text-sun-ink">
          <Icon name="triangle-alert" className="size-5.5" />
          <p className="min-w-48 flex-1">
            <b className="block font-semibold">{todo}이 필요합니다</b>
            {scenes.length === 0 ? "예배 순서마다 쓸 콘솔 장면의 이름을 적습니다." : "백업 기록이 없으면 볼륨 조절을 승인할 수 없습니다."}
          </p>
          {can_edit && (
            <LinkButton href="#/sound/setup" icon="arrow-right">
              이동
            </LinkButton>
          )}
        </div>
      )}
    </>
  );
}

export const Unchecked = () => (
  <span className="inline-flex items-center gap-1.5 rounded-full bg-sun px-3 text-base leading-8 font-medium text-sun-ink">
    <Icon name="triangle-alert" className="size-4.5" />
    실제 콘솔로 확인하지 않음
  </span>
);
