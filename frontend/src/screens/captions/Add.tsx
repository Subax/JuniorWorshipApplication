import { useState } from "react";
import { ApiError, post } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { Bar, Button, Choices, LinkButton, Picker, monthDay, shortDate, useAttempt, useToast } from "../../ui";
import { Trouble, Warning } from "../discussion/writing";
import { KINDS, type Kind, type Week, comingSundays, hrefTo } from "./week";

const MOST = 20_000;
const SUNDAYS = 6;
const AUTO = "";

/** 카톡으로 받은 글을 그대로 붙여 넣는다. 종류와 날짜는 앱이 읽고, 틀리면 등록한 뒤에 고친다. */
export function AddScreen({ day }: { day?: string }) {
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState<Kind | typeof AUTO>(AUTO);
  const [heldOn, setHeldOn] = useState(day ?? AUTO);
  const [added, setAdded] = useState<Week | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  // 글이나 파일을 바꾸면 앞의 실패 안내를 지운다.
  const [tried, setTried] = useState<File | string>();
  const given = file ?? text;
  const { busy, problem: failure, attempt } = useAttempt();
  const toast = useToast();
  const problem = tried === given ? failure : null;

  /** wrong은 종류나 날짜가 틀려서 이번 등록으로 바꿀 원고가 든 주일. */
  const send = (asKind = kind, on = heldOn, wrong?: Week) =>
    attempt(async () => {
      setTried(given);
      const body = new FormData();
      if (file) body.append("file", file);
      else body.append("text", text);
      if (asKind) body.append("kind", asKind);
      if (on) body.append("held_on", on);
      if (wrong) body.append("instead_of", String(wrong.manuscripts[0]!.id));
      const week = await post<Week>("/captions/manuscripts", body).catch((error: unknown) => {
        throw error instanceof ApiError && error.message.includes("종류를 선택해 주세요")
          ? new ApiError(error.status, "송리스트인지 설교 자료인지 알 수 없습니다. 아래에서 글의 종류를 선택해 주세요.")
          : error;
      });
      setAdded(week);
      setWarning(week.warning);
      if (wrong && wrong.held_on !== week.held_on)
        toast({ text: `${monthDay(wrong.held_on)} 주일은 이 글을 등록하기 전으로 되돌렸습니다.${wrong.reopened ? " 확인 완료는 다시 눌러 주세요." : ""}` });
    });

  const back = day ? hrefTo(day) : "#/captions";
  if (added)
    return (
      <Stage title="원고 등록" back={back} scrollKey="added">
        <Warning text={warning} onClose={() => setWarning(null)} />
        <Added
          key={added.manuscripts[0]!.id}
          week={added}
          guessed={!(kind && heldOn)}
          busy={busy}
          problem={problem}
          onAgain={async (asKind, on) => {
            setKind(asKind);
            setHeldOn(on);
            await send(asKind, on, added);
          }}
          onMore={() => {
            setAdded(null);
            setText("");
            setFile(null);
            setKind(AUTO);
            setHeldOn(added.held_on);
          }}
        />
      </Stage>
    );

  const sundays = comingSundays(SUNDAYS);
  const days = day && !sundays.some(({ value }) => value === day) ? [{ value: day, label: shortDate(day) }, ...sundays] : sundays;
  return (
    <Stage title="원고 등록" back={back} scrollKey="add">
      <div className="max-w-208 space-y-5">
        <div>
          <label htmlFor="manuscript" className="text-xl font-bold tracking-tight">
            카톡으로 받은 글을 그대로 붙여 넣어 주세요
          </label>
          <p className="mb-2 text-soft">송리스트와 설교 자료를 한 가지씩 등록합니다. 인사말이 섞여 있어도 됩니다.</p>
          {file ? (
            <div className="flex min-h-18 items-center gap-3 rounded-2xl bg-leaf py-2 pr-2 pl-5">
              <Icon name="file-text" className="size-6 text-button" />
              <b className="min-w-0 flex-1 font-semibold">{file.name}</b>
              <Button tone="plain" onClick={() => setFile(null)}>
                파일 취소
              </Button>
            </div>
          ) : (
            <textarea
              id="manuscript"
              className="field min-h-72 leading-relaxed"
              maxLength={MOST}
              placeholder={"자료 1.\n영상 / 전달 예정\n\n자료 2.\n여기에 자막으로 나올 글"}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          )}
          {!file && !text.trim() && (
            <label className="press mt-2 inline-flex min-h-11.5 items-center gap-2 rounded-xl px-4.5 font-semibold inset-ring inset-ring-rim hover:bg-paper has-focus-visible:outline-3">
              <Icon name="upload" className="size-4.5" />
              글 파일(txt) 선택
              <input type="file" accept=".txt,text/plain" className="sr-only" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
            </label>
          )}
        </div>
        <Choices<Kind | typeof AUTO>
          label="글의 종류"
          options={[
            { value: AUTO, label: "자동" },
            { value: "songs", label: KINDS.songs },
            { value: "sermon", label: KINDS.sermon },
          ]}
          value={kind}
          onChange={setKind}
        />
        <div className="max-w-96">
          <Picker label="예배 날짜" options={[{ value: AUTO, label: `글에 적힌 날짜 (없으면 ${monthDay(sundays[0]!.value)})` }, ...days]} value={heldOn} onChange={setHeldOn} />
        </div>
      </div>
      <div className="h-6 shrink-0" />
      <Bar title="원고를 등록하면 자막 초안이 만들어집니다" note={problem ? <Trouble>{problem}</Trouble> : "등록한 원고는 보관하고, 다시 등록하면 새 글로 바뀝니다."}>
        <Button icon="plus" disabled={busy || !(file || text.trim())} onClick={() => send()}>
          {busy ? "등록하는 중" : "원고 등록"}
        </Button>
      </Bar>
    </Stage>
  );
}

/** 앱이 읽은 종류와 날짜를 보여 주고, 틀렸으면 고쳐서 다시 등록한다. */
function Added({
  week,
  guessed,
  busy,
  problem,
  onAgain,
  onMore,
}: {
  week: Week;
  /** 종류나 날짜를 사람이 고르지 않았다. */
  guessed: boolean;
  busy: boolean;
  problem: string | null;
  onAgain: (kind: Kind, day: string) => Promise<void>;
  onMore: () => void;
}) {
  const [fixing, setFixing] = useState(false);
  const [{ kind }] = week.manuscripts as [Week["manuscripts"][number]];
  const [asKind, setAsKind] = useState<Kind>(kind);
  const [on, setOn] = useState(week.held_on);
  const sundays = comingSundays(SUNDAYS);
  const days = sundays.some(({ value }) => value === week.held_on) ? sundays : [{ value: week.held_on, label: shortDate(week.held_on) }, ...sundays];
  const replaced = week.manuscripts.filter((paper) => paper.kind === kind).length > 1;
  const missing = (["songs", "sermon"] as const).find((each) => !week.manuscripts.some((paper) => paper.kind === each));
  return (
    <>
      <div className="max-w-208">
        <div className="card p-6 phone:p-5">
          <p className="flex items-center gap-2 text-soft">
            <Icon name="circle-check" className="size-5.5 text-button" />
            등록했습니다
          </p>
          <p className="mt-1 text-[1.375rem] leading-snug font-bold tracking-tight">
            {monthDay(week.held_on)} 주일의 {KINDS[kind]}
          </p>
          <p className="mt-1">{kind === "songs" ? `찬양 ${week.songs.length}곡을 찾았습니다.` : `말씀 자막 ${week.slides.length}장을 만들었습니다.`}</p>
          {replaced && <p className="text-soft">전에 받은 {KINDS[kind]} 대신 이 글을 사용합니다. 전에 받은 글은 '받은 원고'에 있습니다.</p>}
          {missing && <p className="text-soft">{KINDS[missing]}는 아직 없습니다.</p>}
          {week.reopened && (
            <p className="mt-3 flex gap-2 rounded-2xl bg-sun p-3.5 leading-snug text-sun-ink">
              <Icon name="triangle-alert" className="size-5.5" />
              이미 확인 완료한 주일입니다. 글이 바뀌었으므로 확인 완료를 다시 눌러야 방송실에 전달됩니다.
            </p>
          )}
          {guessed && <p className="mt-3 font-semibold">종류와 날짜는 앱이 정했습니다. 맞는지 확인해 주세요.</p>}
          {fixing ? (
            <div className="mt-5 space-y-4 border-t border-line pt-4">
              <Choices label="글의 종류" options={(["songs", "sermon"] as const).map((value) => ({ value, label: KINDS[value] }))} value={asKind} onChange={setAsKind} />
              <Picker label="예배 날짜" options={days} value={on} onChange={setOn} />
              {on !== week.held_on && <p className="text-soft">{monthDay(week.held_on)} 주일은 이 글을 등록하기 전으로 되돌립니다.</p>}
              <Trouble>{problem}</Trouble>
              <div className="flex gap-2">
                <Button tone="plain" onClick={() => setFixing(false)}>
                  취소
                </Button>
                <Button tone="plain" disabled={busy || (asKind === kind && on === week.held_on)} onClick={() => onAgain(asKind, on)}>
                  다시 등록
                </Button>
              </div>
            </div>
          ) : (
            <Button tone="plain" className="mt-4" icon="pencil" onClick={() => setFixing(true)}>
              종류나 날짜 수정
            </Button>
          )}
        </div>
        <Button tone="plain" icon="plus" className="mt-4 mb-6" onClick={onMore}>
          {missing ? `${KINDS[missing]} 등록` : "다른 원고 등록"}
        </Button>
      </div>
      <Bar title={week.checks_left ? `확인할 곳이 ${week.checks_left}군데 있습니다` : "확인할 곳이 없습니다"} note="성경 구절이나 긴 글처럼 사람이 볼 곳입니다.">
        <LinkButton tone="solid" href={hrefTo(week.held_on)}>
          자막 확인
        </LinkButton>
      </Bar>
    </>
  );
}
