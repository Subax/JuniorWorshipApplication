import { useEffect, useState } from "react";
import { type Me, type Person, call, get, post } from "../../api";
import { Bar, Button, Choices, Loaded, Picker, Pill, Section, useAttempt, useLoad } from "../../ui";
import { type Change, MODES, type Mode, type Seed, type Talk, useKept } from "./talk";
import { TextBox, Trouble } from "./writing";

const MOST_LIMITS = 3;
const SEEDS_SHOWN = 3;
const TYPING_MS = 500;

interface Draft {
  question: string;
  limits: string[];
  mode: Mode;
  decider_id: number | null;
  /** null이면 모든 선생님. */
  people: number[] | null;
}
const BLANK: Draft = { question: "", limits: [""], mode: "meeting", decider_id: null, people: null };

const bodyOf = (draft: Draft) => ({
  ...draft,
  limits: draft.limits.filter((limit) => limit.trim()),
  people: draft.people ?? [],
});

/** 새 토론. 바로 시작하거나 질문만 저장해 두었다가 모임 때 시작한다. */
export function NewQuestion({ me, onAdded }: { me: Me; onAdded: (talk: Talk, warning: string | null) => void }) {
  const [draft, setDraft] = useKept<Draft>(`${me.id}/new`, BLANK);
  const add = async (start: boolean) => {
    const talk = await post<Talk>("/discussions", bodyOf(draft));
    setDraft(BLANK);
    // 이름일 수 있는 낱말이 있으면 고칠 기회를 주려고 시작하지 않는다.
    if (start && !talk.warning) await call("POST", `/discussions/${talk.id}/next`).catch(() => undefined);
    onAdded(talk, talk.warning);
  };
  return <Form draft={draft} onDraft={setDraft} onSave={() => add(false)} onStart={() => add(true)} />;
}

/** 아직 시작하지 않은 토론의 질문 수정. */
export function EditQuestion({ talk, me, change }: { talk: Talk; me: Me; change: Change }) {
  const [teachers, reload] = useLoad<Person[]>("/discussions/teachers");
  return (
    <Loaded load={teachers} retry={reload}>
      {(everyone) => <EditForm talk={talk} me={me} everyone={everyone.length} change={change} />}
    </Loaded>
  );
}

function EditForm({ talk, me, everyone, change }: { talk: Talk; me: Me; everyone: number; change: Change }) {
  const { decider_id, people } = talk.draft!;
  const saved: Draft = {
    question: talk.question,
    limits: talk.limits.length > 0 ? talk.limits : [""],
    mode: talk.mode,
    decider_id,
    people: people.length >= everyone ? null : people,
  };
  const [draft, setDraft] = useKept<Draft>(`${me.id}/${talk.id}/question`, saved);
  const save = () => change("PUT", "", bodyOf(draft));
  return (
    <Form
      draft={draft}
      onDraft={setDraft}
      onSave={async () => void (await save())}
      onStart={async () => {
        const { warning } = await save();
        if (!warning) await change("POST", "/next");
      }}
    />
  );
}

function Form({
  draft,
  onDraft,
  onSave,
  onStart,
}: {
  draft: Draft;
  onDraft: (draft: Draft) => void;
  onSave: () => Promise<void>;
  onStart: () => Promise<void>;
}) {
  const [teachers] = useLoad<Person[]>("/discussions/teachers");
  const everyone = teachers.state === "ready" ? teachers.data : [];
  const { busy, problem, attempt } = useAttempt();
  const put = (next: Partial<Draft>) => onDraft({ ...draft, ...next });
  const asked = draft.question.trim() !== "";
  const chosen = draft.people === null || draft.people.length > 0;
  const ready = asked && draft.decider_id !== null && chosen;
  const missing = !asked ? "질문을 적어 주세요" : draft.decider_id === null ? "결정할 사람을 선택해 주세요" : "함께할 사람을 선택해 주세요";
  return (
    <>
      <div className="max-w-160 pb-2">
        <Section title="질문" icon="lightbulb">
          <TextBox
            aria-label="질문"
            rows={2}
            autoFocus
            placeholder="예: 달란트시장 줄을 어떻게 줄일까요?"
            className="field min-h-20 text-lg"
            value={draft.question}
            onChange={(event) => put({ question: event.target.value })}
          />
          <p className="mt-1 text-soft">한 문장으로 하나만 묻습니다. 아이 이름은 적지 않습니다.</p>
          <Seeds question={draft.question} />
        </Section>
        <Section title="바꿀 수 없는 조건">
          <p className="mb-2 text-soft">날짜, 장소, 예산처럼 정해진 것만 적습니다. 없으면 비워 둡니다.</p>
          <ul className="space-y-2">
            {draft.limits.map((limit, at) => (
              <li key={at}>
                <input
                  aria-label={`조건 ${at + 1}`}
                  placeholder={["예: 저녁 8시 전에 마침", "예: 실내에서 진행", "예: 예산 30만 원"][at]}
                  maxLength={200}
                  className="field"
                  value={limit}
                  onChange={(event) => put({ limits: draft.limits.map((each, index) => (index === at ? event.target.value : each)) })}
                />
              </li>
            ))}
          </ul>
          {draft.limits.length < MOST_LIMITS && (
            <Button tone="text" icon="plus" className="mt-1" onClick={() => put({ limits: [...draft.limits, ""] })}>
              조건 추가
            </Button>
          )}
        </Section>
        <div className="mt-7">
          <Choices label="진행 방법" options={MODES} value={draft.mode} onChange={(mode) => put({ mode })} />
          <p className="mt-1 text-soft">{MODES.find((mode) => mode.value === draft.mode)!.note}</p>
        </div>
        <div className="mt-7 max-w-80">
          <Picker
            label="결정할 사람"
            options={[...(draft.decider_id === null ? [{ value: 0, label: "선택해 주세요" }] : []), ...everyone.map(({ id, name }) => ({ value: id, label: `${name} 선생님` }))]}
            value={draft.decider_id ?? 0}
            onChange={(id) => put({ decider_id: id || null })}
          />
        </div>
        <p className="mt-1 text-soft">투표를 참고해서 마지막에 하나를 고르는 사람입니다.</p>
        <div className="mt-7">
          <Choices
            label="함께할 사람"
            options={[
              { value: "all", label: "모든 선생님" },
              { value: "some", label: "직접 선택" },
            ]}
            value={draft.people === null ? "all" : "some"}
            onChange={(who) => put({ people: who === "all" ? null : [] })}
          />
          {draft.people !== null && (
            <>
              <div role="group" aria-label="선생님" className="mt-3 flex flex-wrap gap-2">
                {everyone.map(({ id, name }) => {
                  const on = draft.people!.includes(id);
                  return (
                    <Pill key={id} pressed={on} onClick={() => put({ people: on ? draft.people!.filter((each) => each !== id) : [...draft.people!, id] })}>
                      {name}
                    </Pill>
                  );
                })}
              </div>
              <p className="mt-2 text-soft">토론을 연 사람과 결정할 사람은 자동으로 포함됩니다.</p>
            </>
          )}
        </div>
      </div>
      <Bar
        title={problem ? "저장하지 못했습니다" : ready ? "준비가 끝났습니다" : missing}
        note={
          <>
            {ready && !problem && "시작한 뒤에는 질문을 고칠 수 없습니다."}
            <Trouble>{problem}</Trouble>
          </>
        }
      >
        <Button tone="plain" disabled={busy || !asked || !chosen} onClick={() => attempt(onSave)}>
          저장
        </Button>
        <Button disabled={busy || !ready} onClick={() => attempt(onStart)}>
          토론 시작
        </Button>
      </Bar>
    </>
  );
}

/** 지난 토론에서 뽑히지 않은 비슷한 생각. 같은 이야기를 처음부터 하지 않게 돕는다. */
function Seeds({ question }: { question: string }) {
  const [seeds, setSeeds] = useState<Seed[]>([]);
  const text = question.trim();
  useEffect(() => {
    if (text.length < 2) return setSeeds([]);
    let live = true;
    const timer = setTimeout(
      () =>
        get<Seed[]>(`/discussions/seeds?like=${encodeURIComponent(text)}`).then(
          (found) => live && setSeeds(found.slice(0, SEEDS_SHOWN)),
          () => undefined,
        ),
      TYPING_MS,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [text]);
  if (seeds.length === 0) return null;
  return (
    <section aria-label="지난 토론의 비슷한 생각" className="rise mt-3 rounded-2xl bg-paper px-4 py-3">
      <h3 className="font-semibold">지난 토론에서 남은 비슷한 생각</h3>
      <ul className="mt-1 divide-y divide-line">
        {seeds.map((seed) => (
          <li key={seed.id} className="py-2 leading-snug">
            {seed.text}
            <span className="block text-soft">{seed.question}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
