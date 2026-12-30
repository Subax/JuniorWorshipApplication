import { useEffect, useRef, useState } from "react";
import { type Me, call, isAway } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { Loading } from "../../loading";
import { Button, Confirm, Failed, Notice, messageOf, useAction, useToast } from "../../ui";
import { EditQuestion } from "./Question";
import { Planning } from "./Planning";
import { TalkRecord } from "./Record";
import { Replying } from "./Replying";
import { Voting } from "./Voting";
import { WritingStage } from "./WritingStage";
import { Clock, Steps } from "./parts";
import { ASK, type Change, PLAN, REPLY, STAGE_NAMES, type Talk, VOTE, WRITE, useTalk } from "./talk";
import { Leftovers, Warning } from "./writing";

const HOME = "#/discussions";

/** 토론 한 건. 단계마다 할 일 하나만 보여 준다. 다른 사람이 진행하면 화면이 자동으로 바뀐다. */
export function TalkScreen({
  id,
  me,
  warning,
  onWarning,
}: {
  id: string;
  me: Me;
  warning: string | null;
  onWarning: (text: string | null) => void;
}) {
  const { talk, trouble, read, change: send } = useTalk(id);
  const change: Change = async (...request) => {
    const next = await send(...request);
    onWarning(next.warning);
    return next;
  };
  useStageToast(talk);
  useEffect(() => () => onWarning(null), [onWarning]);

  if (!talk || (trouble && !isAway(trouble)))
    return (
      <Stage title="토론" back={HOME}>
        {trouble ? <Failed message={messageOf(trouble)} away={isAway(trouble)} retry={read} /> : <Loading />}
      </Stage>
    );
  const inside = { talk, me, change };
  return (
    <Stage title="토론" back={HOME} extra={me.role === "admin" && <Remove id={id} />} scrollKey={`${id}/${talk.stage}/${talk.finished}`}>
      {trouble !== null && (
        <p role="status" className="mb-4 flex max-w-208 items-center gap-2 rounded-2xl bg-sun px-4 py-3 leading-snug font-medium text-sun-ink">
          <Icon name="unplug" className="size-5" />
          연결이 끊겼습니다. 적은 글은 남아 있고, 연결되면 자동으로 이어집니다.
        </p>
      )}
      <Steps talk={talk} />
      <Heading talk={talk} change={change} />
      <Warning text={warning} onClose={() => onWarning(null)} />
      <Leftovers of={`${me.id}/${talk.id}`} stage={talk.stage} saved={talk.cards.map((card) => card.text)} />
      {talk.stage === ASK && (talk.draft ? <EditQuestion {...inside} /> : <Notice icon="clock" title="아직 시작하지 않은 토론입니다. 시작하면 이 화면이 자동으로 바뀝니다." />)}
      {talk.stage === WRITE && <WritingStage {...inside} />}
      {talk.stage === REPLY && <Replying {...inside} />}
      {talk.stage === VOTE && <Voting {...inside} />}
      {talk.stage === PLAN && (talk.finished ? <TalkRecord {...inside} /> : <Planning {...inside} />)}
    </Stage>
  );
}

/** 잘못 만든 토론을 관리자가 지운다. 되돌릴 수 없으므로 확인을 받는다. */
function Remove({ id }: { id: string }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button tone="text" icon="trash-2" className="font-normal text-soft" onClick={() => setAsking(true)}>
        삭제
      </Button>
      {asking && (
        <Confirm
          title="이 토론을 삭제할까요?"
          action="토론 삭제"
          onClose={() => setAsking(false)}
          onConfirm={async () => {
            await call("DELETE", `/discussions/${id}`);
            location.hash = HOME;
          }}
        >
          <p>카드, 의견, 결정, 해 본 결과가 모두 지워집니다. 되돌릴 수 없습니다.</p>
        </Confirm>
      )}
    </>
  );
}

/** 단계가 넘어가면 화면이 통째로 바뀌므로 이유를 알려 준다. */
function useStageToast(talk: Talk | null) {
  const toast = useToast();
  const before = useRef<number | null>(null);
  const stage = talk?.stage ?? null;
  useEffect(() => {
    if (before.current !== null && stage !== null && stage > before.current) toast({ text: `'${STAGE_NAMES[stage - 1]}' 단계로 넘어갔습니다.` });
    before.current = stage;
  }, [stage, toast]);
}

function Heading({ talk, change }: { talk: Talk; change: Change }) {
  const editing = talk.stage === ASK && talk.draft !== null;
  if (editing) return null;
  return (
    <header className="mb-5 flex max-w-208 flex-wrap items-start gap-x-6 gap-y-3">
      <div className="min-w-64 flex-1">
        <h2 className="text-[1.75rem] leading-snug font-bold tracking-tight phone:text-[1.4375rem]">{talk.question}</h2>
        {talk.limits.length > 0 && <p className="mt-1 text-soft">조건: {talk.limits.join(", ")}</p>}
      </div>
      {talk.stage > ASK && !talk.finished && (
        <div className="flex flex-wrap items-center gap-2">
          <Clock talk={talk} />
          {talk.leads && <Lead talk={talk} change={change} />}
        </div>
      )}
    </header>
  );
}

/** 진행하는 사람에게만 보이는 버튼. */
function Lead({ talk, change }: { talk: Talk; change: Change }) {
  const [asking, setAsking] = useState(false);
  const { busy, run } = useAction();
  const toast = useToast();
  const more = talk.mode === "meeting" ? "1분" : "하루";
  return (
    <>
      <Button
        tone="plain"
        icon="plus"
        disabled={busy}
        onClick={() =>
          run(async () => {
            await change("POST", "/extend");
            toast({ text: `시간을 ${more} 늘렸습니다.` });
          })
        }
      >
        시간 연장
      </Button>
      {talk.stage < VOTE && (
        <>
          <Button tone="plain" disabled={!talk.can_go_on} aria-describedby="go-on" onClick={() => setAsking(true)}>
            다음 단계
          </Button>
          <p id="go-on" className="w-full leading-snug text-soft">
            {talk.stage === WRITE
              ? "모두 완료하거나 시간이 끝나면 자동으로 넘어갑니다."
              : talk.can_go_on
                ? "이제 다음 단계로 넘어갈 수 있습니다."
                : "모든 카드에 의견이 달리거나 시간이 끝나면 넘어갈 수 있습니다."}
          </p>
        </>
      )}
      {asking && (
        <Confirm
          title="다음 단계로 넘어갈까요?"
          action="다음 단계"
          onClose={() => setAsking(false)}
          onConfirm={async () => {
            await change("POST", "/next");
            setAsking(false);
          }}
        >
          <p>아직 의견을 쓰는 선생님이 있을 수 있습니다. 넘어간 뒤에는 이 단계로 돌아올 수 없습니다.</p>
        </Confirm>
      )}
    </>
  );
}
