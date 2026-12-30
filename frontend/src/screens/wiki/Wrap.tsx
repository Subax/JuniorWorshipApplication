import { useState } from "react";
import { post } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { Bar, Button, LinkButton, Loaded, useAttempt, useLoad } from "../../ui";
import { AiWait } from "../AiWait";
import { Trouble } from "../discussion/writing";
import { Steps } from "./Steps";
import { withDays } from "./parts";
import { type AiStatus, type Contents, type Draft, SOURCE_ICONS, type SourceKind, WIKI } from "./data";

interface Materials {
  event: { id: number; name: string };
  materials: {
    key: string;
    kind: SourceKind;
    title: string;
    text: string;
    /** 처음부터 고른 자료. */
    on: boolean;
    /** 고를 수 없는 이유. */
    problem: string | null;
  }[];
  note: string | null;
}
const RECORD = "record";

/** 끝난 행사의 자료를 골라 초안을 만든다. */
export function WrapScreen({ eventId }: { eventId: string }) {
  const [load, reload] = useLoad<Materials>(`/wiki/events/${eventId}/materials`);
  const [ai] = useLoad<AiStatus>("/ai/status");
  const [wiki] = useLoad<Contents>("/wiki");
  const waiting = wiki.state === "ready" ? wiki.data.drafts.find((each) => each.event_id === Number(eventId)) : undefined;
  return (
    <Stage title="행사 정리" back={WIKI} scrollKey={eventId}>
      <Loaded load={load} retry={reload}>
        {(found) => <Pick found={found} ai={ai.state === "ready" ? ai.data : null} waiting={waiting?.id} />}
      </Loaded>
    </Stage>
  );
}

interface PickProps {
  found: Materials;
  ai: AiStatus | null;
  /** 저장하지 않은 초안. 있으면 새로 만들 수 없다. */
  waiting?: number;
}

function Pick({ found: { event, materials, note }, ai, waiting }: PickProps) {
  const [picked, setPicked] = useState(() => materials.filter((each) => each.on && !each.problem).map((each) => each.key));
  const { busy, problem, attempt } = useAttempt();
  const start = (byHand: boolean) =>
    attempt(async () => {
      const draft = await post<Draft>(`/wiki/events/${event.id}/draft`, { materials: picked, by_hand: byHand });
      location.hash = `${WIKI}/drafts/${draft.id}`;
    });
  const [title, words] = busy
    ? ["초안을 만들고 있습니다", <AiWait key="wait" />]
    : ai?.on
      ? [`자료 ${picked.length}가지를 골랐습니다`, "숫자는 앱 기록에서 넣고 글만 AI가 씁니다. 아이 이름은 가리고 보냅니다."]
      : [`자료 ${picked.length}가지를 골랐습니다`, ai ? `${ai.reason ?? ""} 지금은 직접 작성할 수 있습니다.` : ""];
  return (
    <div className="mx-auto flex w-full max-w-208 flex-1 flex-col">
      <Steps now={0} />
      <h2 className="text-[1.75rem] leading-snug font-bold tracking-tight phone:text-[1.4375rem]">{event.name}</h2>
      <p className="mt-1 mb-4 text-soft">위키에 정리할 때 읽을 자료를 고릅니다. 고른 자료가 문장의 근거로 남습니다.</p>
      <ul className="mb-4 divide-y divide-line border-y border-line">
        {materials.map((each) => (
          <li key={each.key}>
            <label className="flex min-h-15 items-start gap-3 py-3 leading-snug">
              <input
                type="checkbox"
                className="mt-0.5 size-6 shrink-0 accent-button"
                checked={picked.includes(each.key)}
                disabled={busy || each.key === RECORD || each.problem !== null}
                onChange={() => setPicked(picked.includes(each.key) ? picked.filter((key) => key !== each.key) : [...picked, each.key])}
              />
              <Icon name={SOURCE_ICONS[each.kind]} className="mt-1 size-5 text-button" />
              <span className="min-w-0 flex-1">
                <b className="font-semibold">{each.title}</b>
                {each.key === RECORD && <span className="ml-2 text-soft">항상 들어갑니다</span>}
                {each.text && <span className="block whitespace-pre-line text-soft">{withDays(each.text)}</span>}
                {each.problem && <span className="block text-soft">선택할 수 없습니다. {each.problem}.</span>}
              </span>
            </label>
          </li>
        ))}
      </ul>
      {note && <p className="mb-4 text-soft">{note}</p>}
      {waiting ? (
        <Bar title="저장하지 않은 초안이 있습니다" note="초안을 저장하거나 삭제하면 다시 정리할 수 있습니다.">
          <LinkButton tone="solid" href={`${WIKI}/drafts/${waiting}`}>
            초안 확인
          </LinkButton>
        </Bar>
      ) : (
        <Bar title={title!} note={problem ? <Trouble>{problem}</Trouble> : words}>
          <Button tone={ai?.on ? "plain" : "solid"} disabled={busy} onClick={() => start(true)}>
            직접 작성
          </Button>
          {ai?.on && (
            <Button icon="sparkles" disabled={busy} onClick={() => start(false)}>
              AI 초안
            </Button>
          )}
        </Bar>
      )}
    </div>
  );
}
