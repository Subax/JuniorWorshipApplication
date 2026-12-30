import { type ReactNode, useState } from "react";
import { Icon } from "../../icons";
import { Bar, Button, LinkButton, Loaded, Section, momentOf, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { Trouble } from "../discussion/writing";
import { type Desk, NextBar, StudioLine } from "./desk";
import { type Delivery, type FileResult, type Week, preparedText, weekPath } from "./week";

interface Export {
  files: { name: string; slides: number; text: string }[];
  import_settings: { delimiter: string; per_slide: number; template: string | null };
  /** 글 파일에는 색이 없어서 방송반이 직접 칠할 구절. */
  red: { slides: { name: string; words: string[] }[] };
  videos: string[];
}
/** 도우미가 30초마다 묻는다. 이만큼 답이 없으면 꺼져 있을 수 있다고 알린다. */
const SILENT_MS = 3 * 60_000;

/** 확인 완료한 자막을 방송실 맥에 넣는 일. 도우미가 있으면 검사 결과가, 없으면 방송실에서 할 일이 나온다. */
export function DeliveryPane({ desk }: { desk: Desk }) {
  const { week } = desk;
  if (!week.confirmed)
    return (
      <>
        <div className="max-w-150 pb-6">
          <h2 className="text-xl font-bold tracking-tight">방송실 전달</h2>
          <p className="mt-2 mb-3">자막을 모두 확인하고 '확인 완료'를 누르면, 방송실 맥에 넣는 순서가 여기에 나옵니다.</p>
          <StudioLine studio={week.studio} />
        </div>
        <NextBar desk={desk} />
      </>
    );
  return <Confirmed key={week.revision} desk={desk} />;
}

function Confirmed({ desk }: { desk: Desk }) {
  const { week } = desk;
  const [load, reload] = useLoad<Export>(`${weekPath(week.held_on)}/export`);
  const [byHand, setByHand] = useState(false);
  const { delivery } = week;
  const ready = week.state === "ready";
  // 도우미의 답을 받기 전에 사람이 직접 확인했으면 도우미의 결과는 보여 주지 않는다.
  const helped = delivery !== null && !byHand && !(ready && !delivery.result);
  return (
    <Loaded load={load} retry={reload}>
      {(info) => (
        <>
          <div className="max-w-150">
            <h2 className="text-xl font-bold tracking-tight">방송실 전달</h2>
            {ready && (
              <p className="mt-3 flex items-center gap-3 rounded-3xl bg-leaf p-5 text-[1.375rem] leading-snug font-bold tracking-tight">
                <Icon name="circle-check" className="size-8 text-button" />
                방송 준비 완료
              </p>
            )}
            {ready && !week.ready?.by && (info.red.slides.length > 0 || info.videos.length > 0) && (
              <p className="mt-3 flex gap-2.5 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
                <Icon name="triangle-alert" className="size-5.5" />
                <span>
                  <b className="block font-semibold">{leftByHand(info)} 방송실에서 직접 확인해 주세요</b>
                  앱은 글자만 비교합니다. 할 곳은 아래 '방송실에서 할 일'에 있습니다.
                </span>
              </p>
            )}
            <p className="mt-2 text-soft">
              {week.confirmed!.by} 선생님이 {momentOf(week.confirmed!.at)}에 자막을 확인했습니다.
              {week.ready && <span className="block">{preparedText(week.ready)}</span>}
            </p>
            {!ready && (
              <div className="mt-2">
                <StudioLine studio={week.studio} />
              </div>
            )}
            {helped && <Inspection desk={desk} delivery={delivery} />}
          </div>
          <Steps desk={desk} info={info} byHelper={helped} />
          {helped && !ready && (
            <div className="max-w-150 pb-6">
              <Button tone="text" onClick={() => setByHand(true)}>
                도우미 없이 진행
              </Button>
            </div>
          )}
          {(ready || helped) && (ready || !week.can_edit ? <NextBar desk={desk} /> : <Again desk={desk} />)}
        </>
      )}
    </Loaded>
  );
}

/** 도우미가 비교하지 못해 사람이 볼 것. */
const leftByHand = ({ red, videos }: Export) => (red.slides.length ? (videos.length ? "빨간 글씨와 영상은" : "빨간 글씨는") : "영상은");

const RESULTS: Record<FileResult["state"], string> = { same: "글자가 모두 같음", missing: "아직 가져오지 않음", different: "글자가 다름" };

/** 방송실 도우미가 다시 읽어 비교한 결과. */
function Inspection({ desk, delivery: { requested_at, checked_at, result, playlist, playlist_problem } }: { desk: Desk; delivery: Delivery }) {
  if (!checked_at || !result) {
    const late = Date.now() - Date.parse(requested_at) > SILENT_MS;
    return (
      <div role="status" className={`mt-4 flex items-start gap-3 rounded-2xl p-4 leading-snug ${late ? "bg-sun text-sun-ink" : "bg-leaf"}`}>
        <Icon name={late ? "triangle-alert" : "send"} className="size-6" />
        <p>
          <b className="block font-semibold">{late ? "방송실 맥이 아직 응답하지 않습니다" : "방송실 맥의 응답을 기다리고 있습니다"}</b>
          {late ? "방송실 맥과 도우미 프로그램이 켜져 있는지 확인해 주세요." : "글 파일을 보냈습니다. 보통 1분 안에 결과가 나옵니다."}
          <span className="block">주일 오전 9시부터 예배가 끝날 때까지는 전달을 멈춥니다.</span>
        </p>
      </div>
    );
  }
  return (
    <Section title="글자 비교 결과" icon="clipboard-check">
      <p className="mb-2 text-soft">{momentOf(checked_at)}에 방송실의 자막을 다시 읽었습니다.</p>
      <ul className="divide-y divide-line border-y border-line">
        {result.map((file) => (
          <li key={file.title} className="py-3 leading-snug">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="min-w-48 flex-1">
                <b className="font-semibold">{file.title}</b>
                <span className="block text-soft">{file.state === "missing" ? `${file.slides}장` : `앱 ${file.slides}장, 방송실 ${file.slides_found}장`}</span>
              </span>
              <span className={`inline-flex items-center gap-1.5 rounded-full px-3 text-base leading-8 font-medium ${file.state === "same" ? "bg-leaf" : "bg-sun text-sun-ink"}`}>
                <Icon name={file.state === "same" ? "circle-check" : "triangle-alert"} className="size-4.5" />
                {RESULTS[file.state]}
              </span>
            </div>
            {file.differences.map((each) => (
              <dl key={each.slide} className="mt-2 grid grid-cols-[4.5rem_minmax(0,1fr)] gap-x-3 gap-y-1 rounded-2xl bg-paper px-4 py-3">
                <dt className="col-span-2 font-semibold">{each.slide}번째 장</dt>
                <dt className="text-soft">앱</dt>
                <dd className="whitespace-pre-line">{each.expected ?? "없는 장"}</dd>
                <dt className="text-soft">방송실</dt>
                <dd className="whitespace-pre-line">{each.found ?? "없는 장"}</dd>
              </dl>
            ))}
          </li>
        ))}
      </ul>
      {result.some((file) => file.state === "different") && desk.week.can_edit && (
        <p className="mt-2">방송실에서 글을 고쳤으면 앱의 자막도 같게 고쳐 주세요. 앱의 글이 맞으면 글 파일을 다시 가져옵니다.</p>
      )}
      {playlist && (
        <p className="mt-2">
          재생 목록 '{playlist}'을(를) 만들었습니다.
          {/\(\d+\)$/.test(playlist) && <b className="block font-semibold">전에 만든 재생 목록과 고치기 전의 글은 ProPresenter에 남아 있습니다. 예배에는 이 목록만 사용해 주세요.</b>}
        </p>
      )}
      {playlist_problem && <p className="mt-2">재생 목록은 만들지 못했습니다. ProPresenter에서 직접 만들어 주세요.</p>}
    </Section>
  );
}

function Again({ desk: { week, save } }: { desk: Desk }) {
  const { busy, run } = useAction();
  const toast = useToast();
  return (
    <Bar title="방송실에서 글 파일을 가져와 주세요" note="모두 같으면 '방송 준비 완료'로 바뀝니다.">
      <Button
        tone="plain"
        icon="refresh-cw"
        disabled={busy}
        onClick={() =>
          run(async () => {
            await save("POST", `/${week.held_on}/send`);
            toast({ text: "다시 검사하도록 방송실 맥에 요청했습니다." });
          })
        }
      >
        다시 검사
      </Button>
    </Bar>
  );
}

interface Step {
  name: string;
  body: ReactNode;
}

const titleOf = (file: { name: string }) => file.name.replace(/\.txt$/, "");

/** 재생 목록의 제목. 고친 글은 새 판이 되어 파일 이름이 바뀌므로, 글이 같은 파일의 이름을 쓴다. */
function playlistOf({ songs, held_on }: Week, { files }: Export): string[] {
  const sermon = files.find(({ name }) => name.startsWith(`${held_on} 말씀`));
  return [
    ...songs.map(({ how, title, linked, slides }) => {
      const file = how === "lyrics" && files.find(({ text }) => text.trimEnd() === slides.join("\n\n").trimEnd());
      return file ? titleOf(file) : (linked?.title ?? title);
    }),
    ...(sermon ? [titleOf(sermon)] : []),
  ];
}

function stepsOf(week: Week, info: Export, byHelper: boolean): Step[] {
  const { delimiter, per_slide, template } = info.import_settings;
  return [
    {
      name: "글 파일 준비",
      body: byHelper ? (
        <p>
          방송실 맥의 '문서'에 있는 '주니어워십 자막' 폴더에 글 파일 {info.files.length}개를 도우미가 저장합니다.
          <span className="block text-soft">연결할 때 다른 폴더를 정했으면 그 폴더에 있습니다.</span>
        </p>
      ) : (
        <>
          <p>방송실 맥에서 이 화면을 열고 글 파일을 내려받습니다. 파일 이름은 바꾸지 않습니다.</p>
          <ul className="mt-2 space-y-2">
            {info.files.map((file, at) => (
              <li key={file.name} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <LinkButton icon="download" href={`/api${weekPath(week.held_on)}/files/${at}.txt`} className="max-w-full whitespace-normal!">
                  {file.name}
                </LinkButton>
                <span className="text-soft">{file.slides}장</span>
              </li>
            ))}
          </ul>
        </>
      ),
    },
    {
      name: "ProPresenter로 가져오기",
      body: (
        <>
          <p>ProPresenter에서 File, Import 순서로 눌러 글 파일을 선택합니다. 아래와 똑같이 고릅니다.</p>
          <dl className="mt-2 grid grid-cols-[7rem_minmax(0,1fr)] gap-y-1 rounded-2xl bg-paper px-4 py-3">
            <dt className="text-soft">구분 기준</dt>
            <dd className="font-semibold">{delimiter}</dd>
            <dt className="text-soft">한 장에</dt>
            <dd className="font-semibold">{per_slide}개</dd>
            <dt className="text-soft">템플릿</dt>
            <dd className="font-semibold">{template ?? "정해 둔 템플릿 없음"}</dd>
          </dl>
        </>
      ),
    },
    ...(info.red.slides.length
      ? [
          {
            name: "빨간 글씨 색칠",
            body: (
              <>
                <p>글 파일에는 색이 없습니다. 아래 말을 골라 빨간색으로 바꿉니다.</p>
                <ul className="mt-2 divide-y divide-line rounded-2xl bg-paper px-4">
                  {info.red.slides.map((slide, at) => (
                    <li key={at} className="flex gap-3 py-2.5">
                      <span className="w-16 shrink-0 text-soft">{slide.name}</span>
                      <span className="font-semibold text-danger">{slide.words.join(", ")}</span>
                    </li>
                  ))}
                </ul>
              </>
            ),
          },
        ]
      : []),
    ...(info.videos.length ? [{ name: "영상 넣기", body: <p>{info.videos.join(", ")} 자리에 받은 영상을 직접 넣습니다.</p> }] : []),
    {
      name: "재생 목록 순서",
      body: (
        <>
          <p>{byHelper ? "글자가 모두 같으면 도우미가 아래 순서로 재생 목록을 만듭니다." : "재생 목록에 아래 순서대로 넣습니다."}</p>
          <ol className="mt-2 divide-y divide-line rounded-2xl bg-paper px-4">
            {playlistOf(week, info).map((title, at) => (
              <li key={at} className="flex gap-3 py-2.5">
                <span className="w-5 text-right font-semibold text-button tabular-nums">{at + 1}</span>
                <span className="font-medium">{title}</span>
              </li>
            ))}
          </ol>
        </>
      ),
    },
    ...(byHelper ? [] : [{ name: "장수와 글자 비교", body: <p>{info.files.map((file) => `${titleOf(file)} ${file.slides}장`).join(", ")}이 맞는지, 글자가 같은지 넘겨 보며 확인합니다.</p> }]),
  ];
}

/** 방송실에서 하나씩 따라 하는 목록. 모두 표시해야 준비 완료를 누를 수 있다. */
function Steps({ desk, info, byHelper }: { desk: Desk; info: Export; byHelper: boolean }) {
  const { week, save } = desk;
  const [done, setDone] = useState<string[]>([]);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const steps = stepsOf(week, info, byHelper);
  const ticking = !byHelper && week.can_edit && week.state !== "ready";
  const left = steps.filter((step) => !done.includes(step.name)).length;
  return (
    <>
      <div className="mt-7 max-w-150 pb-6">
        <Section title="방송실에서 할 일" icon="list-checks">
          <ol className="divide-y divide-line border-y border-line">
            {steps.map(({ name, body }, at) => (
              <li key={name} className="py-4 leading-snug">
                {ticking ? (
                  <label className="flex min-h-11 items-center gap-3 text-lg font-semibold">
                    <input
                      type="checkbox"
                      className="size-6 shrink-0 accent-button"
                      checked={done.includes(name)}
                      onChange={(event) => setDone(event.target.checked ? [...done, name] : done.filter((other) => other !== name))}
                    />
                    {at + 1}. {name}
                  </label>
                ) : (
                  <h3 className="text-lg font-semibold">
                    {at + 1}. {name}
                  </h3>
                )}
                <div className={ticking ? "mt-1 pl-9 phone:pl-0" : "mt-1"}>{body}</div>
              </li>
            ))}
          </ol>
        </Section>
      </div>
      {!byHelper && !week.can_edit && <NextBar desk={desk} />}
      {ticking && (
        <Bar
          title={left ? `할 일이 ${left}개 남았습니다` : "모두 마쳤습니다"}
          note={problem ? <Trouble>{problem}</Trouble> : left ? "마친 일에 표시해 주세요." : "방송실 화면이 앱과 같으면 눌러 주세요."}
        >
          <Button
            icon="check"
            disabled={busy || left > 0}
            onClick={() =>
              attempt(async () => {
                await save("POST", `/${week.held_on}/ready`, { revision: week.revision });
                toast({ text: "방송 준비 완료로 바꾸었습니다." });
              })
            }
          >
            방송 준비 완료
          </Button>
        </Bar>
      )}
    </>
  );
}
