import type { Me, Person } from "../../api";
import { Bar, Button, Field, Loaded, Picker, Section, todayInKorea, useAttempt, useLoad } from "../../ui";
import { kidsPollFor } from "./KidsPoll";
import { Layout } from "./parts";
import { type Change, type Talk, cardsOf, useKept } from "./talk";
import { TextBox, Trouble } from "./writing";

interface Draft {
  title: string;
  owner_id: number | null;
  due_on: string;
  look_for: string;
}
const WEEK_MS = 7 * 86_400_000;
const nextWeek = () => new Date(Date.parse(todayInKorea()) + WEEK_MS).toISOString().slice(0, 10);

/** 5단계. 고른 아이디어를 가장 작게 해 볼 일로 바꾼다. */
export function Planning({ talk, me, change }: { talk: Talk; me: Me; change: Change }) {
  return (
    <PlanForm
      talk={talk}
      me={me}
      change={change}
      aside={kidsPollFor(talk, change)}
      first={{ title: "", owner_id: null, due_on: nextWeek(), look_for: "" }}
      top={
        <>
          <Decision talk={talk} />
          {talk.names && <p className="mt-3 text-soft">함께한 사람: {talk.names.people.join(", ")} 선생님</p>}
        </>
      }
    />
  );
}

/** 고른 아이디어와 이유. */
export function Decision({ talk }: { talk: Talk }) {
  const idea = talk.ideas.find((each) => each.id === talk.decision?.idea);
  if (!talk.decision || !idea) return null;
  return (
    <div className="rounded-3xl bg-paper p-5">
      <p className="font-semibold text-button">결정한 아이디어</p>
      {cardsOf(talk, idea).map((card) => (
        <p key={card.id} className="text-xl leading-snug font-bold">
          {card.text}
        </p>
      ))}
      <p className="mt-1.5">
        {talk.names && `${talk.names.decider} 선생님: `}
        {talk.decision.reason}
      </p>
      {talk.decision.against_votes && <p className="mt-1 text-soft">표를 가장 많이 받은 아이디어와 다른 결정입니다.</p>}
    </div>
  );
}

export function PlanForm({
  talk,
  me,
  change,
  first,
  top,
  aside,
  onClose,
}: {
  talk: Talk;
  me: Me;
  change: Change;
  first: Draft;
  top?: React.ReactNode;
  aside?: React.ReactNode;
  /** 이미 등록한 계획을 고칠 때만 있다. */
  onClose?: () => void;
}) {
  const [draft, setDraft] = useKept<Draft>(`${me.id}/${talk.id}/5/plan`, first);
  const [teachers, reload] = useLoad<Person[]>("/discussions/teachers");
  const { busy, problem, attempt } = useAttempt();
  const put = (next: Partial<Draft>) => setDraft({ ...draft, ...next });
  const missing =
    (!draft.title.trim() && "해 볼 일을 적어 주세요") ||
    (draft.owner_id === null && "맡을 사람을 선택해 주세요") ||
    (!draft.due_on && "날짜를 선택해 주세요") ||
    (!draft.look_for.trim() && "확인할 것을 적어 주세요");
  const save = () =>
    attempt(async () => {
      await change("PUT", "/plan", draft);
      setDraft(first);
      onClose?.();
    });
  return (
    <Layout
      aside={aside}
      dock={
        <Bar
          title={problem ? "저장하지 못했습니다" : missing || "준비가 끝났습니다"}
          note={
            <>
              {!missing && !problem && "맡은 선생님의 홈 화면에 할 일로 나옵니다."}
              <Trouble>{problem}</Trouble>
            </>
          }
        >
          {onClose && (
            <Button
              tone="plain"
              disabled={busy}
              onClick={() => {
                setDraft(first);
                onClose();
              }}
            >
              취소
            </Button>
          )}
          <Button disabled={busy || Boolean(missing)} onClick={save}>
            계획 등록
          </Button>
        </Bar>
      }
    >
      {top}
      <Section title="해 볼 일" icon="flag">
        <Loaded load={teachers} retry={reload}>
          {(everyone) => (
            <div className="max-w-160 space-y-4">
              <label className="block">
                <span className="font-semibold">가장 작게 해 볼 일</span>
                <TextBox
                  placeholder="예: 토요일에 두 반만 먼저 해 보기"
                  className="field mt-1"
                  value={draft.title}
                  onChange={(event) => put({ title: event.target.value })}
                />
              </label>
              <div className="grid grid-cols-2 gap-3 phone:grid-cols-1">
                <Picker
                  label="맡을 사람"
                  options={[...(draft.owner_id === null ? [{ value: 0, label: "선택해 주세요" }] : []), ...everyone.map(({ id, name }) => ({ value: id, label: `${name} 선생님` }))]}
                  value={draft.owner_id ?? 0}
                  onChange={(id) => put({ owner_id: id || null })}
                />
                <Field label="언제까지" type="date" min={todayInKorea()} value={draft.due_on} onChange={(event) => put({ due_on: event.target.value })} />
              </div>
              <label className="block">
                <span className="font-semibold">확인할 것</span>
                <TextBox
                  placeholder="예: 아이들이 서로 이름을 부르는지"
                  className="field mt-1"
                  value={draft.look_for}
                  onChange={(event) => put({ look_for: event.target.value })}
                />
                <span className="mt-1 block text-soft">무엇을 보면 잘됐는지 알 수 있을까요?</span>
              </label>
            </div>
          )}
        </Loaded>
      </Section>
    </Layout>
  );
}
