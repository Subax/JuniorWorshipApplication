import { ApiError, get } from "../../api";
import { Icon } from "../../icons";
import { Bar, Button, LinkButton, momentOf, useAction, useAttempt, useToast } from "../../ui";
import { Trouble } from "../discussion/writing";
import { CHECKS, type Check, type Spot, type StudioState, type Week, checksAt, hrefTo, isUnsaved, nameOf, nextSpot, spotsOf, waitingAt, weekPath } from "./week";

/** 가운데 칸들이 함께 쓰는 것. save는 서버에 저장하고 한 주를 다시 읽는다. */
export interface Desk {
  week: Week;
  /** 휴대폰의 목록에서는 고른 자리가 없다. */
  spot: Spot | null;
  save: (method: "POST" | "PUT" | "DELETE", path: string, body?: unknown) => Promise<Week>;
  reload: () => Promise<void>;
}

/** 글과 곡 연결을 고친다. revision은 고치기 전에 본 판으로, 그사이 다른 사람이 고친 내용을 덮어쓰지 않게 한다. */
export async function putSeen({ week, save }: Desk, path: string, body: object, revision: number): Promise<Week> {
  try {
    return await save("PUT", path, { ...body, revision });
  } catch (error) {
    // 이름이 들어 있을 때처럼 다른 까닭으로 거절되면 서버의 말을 그대로 보여 준다.
    if (error instanceof ApiError && error.status === 409 && (await get<Week>(weekPath(week.held_on))).revision !== revision)
      throw new ApiError(409, "그사이 다른 선생님이 자막을 바꿨습니다. 바뀐 내용을 다시 읽었으니 확인한 뒤 다시 시도해 주세요.");
    throw error;
  }
}

/** 방송실 맥의 연결 상태 한 줄. */
export const StudioLine = ({ studio: { connected, online, seen_at } }: { studio: StudioState }) => (
  <p className="flex items-start gap-2 leading-snug text-soft">
    <Icon name={online ? "circle-check" : "circle-dashed"} className={`mt-0.5 size-5 ${online ? "text-button" : ""}`} />
    {!connected
      ? "연결한 방송실 맥이 없어 글 파일로 진행합니다. 자동으로 전달하려면 관리자 선생님이 설정의 '기능과 연결'에 있는 '방송실 맥'에서 연결합니다."
      : online
        ? "방송실 맥이 연결되어 있습니다."
        : `방송실 맥이 지금은 꺼져 있습니다.${seen_at ? ` 마지막 접속은 ${momentOf(seen_at)}입니다.` : ""}`}
  </p>
);

/** 저장한 뒤의 안내. 상태가 바뀌었으면 함께 알린다. */
export function savedText(before: Week, after: Week): string {
  if (before.confirmed) return "저장했습니다. '확인 중'으로 바뀌었으니 다시 '확인 완료'를 눌러 주세요.";
  return before.state !== after.state ? "저장했습니다. 상태가 '확인 중'으로 바뀌었습니다." : "저장했습니다.";
}

/** 지금 자리의 확인할 곳. 노란 칸은 아직, 흐린 줄은 확인한 곳이다. */
export function Checks({ desk: { week, spot, save } }: { desk: Desk }) {
  const toast = useToast();
  const { busy, run } = useAction();
  const path = (check: Check) => `/${week.held_on}/checks/${check.key}`;
  const mark = (check: Check, done: boolean) =>
    run(async () => {
      await save(done ? "PUT" : "DELETE", path(check));
      if (done) toast({ text: `${check.where}, ${CHECKS[check.kind].name}: 확인했습니다.`, undo: () => void mark(check, false) });
    });
  const checks = checksAt(week, spot!);
  if (checks.length === 0) return null;
  return (
    <ul aria-label="확인할 곳" className="space-y-2">
      {checks.map((check) => {
        const { name, accept } = CHECKS[check.kind];
        // 서버의 설명이 제목과 같은 말로 시작하면 한 번만 보여 준다.
        const why = check.reason.replace(`${name}. `, "");
        const reason = check.where === nameOf(week, spot!) ? why : `${check.where}: ${why}`;
        if (check.done)
          return (
            <li key={check.key} className="flex flex-wrap items-center gap-x-3 rounded-2xl bg-paper pr-1 pl-4 leading-snug">
              <Icon name="circle-check" className="size-5 text-button" />
              <p className="min-w-48 flex-1 py-2 text-soft">
                <b className="font-semibold">{name} 확인함.</b> {reason}
              </p>
              {week.can_edit && (
                <Button tone="text" disabled={busy} onClick={() => mark(check, false)}>
                  확인 취소
                </Button>
              )}
            </li>
          );
        return (
          <li key={check.key} className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl bg-sun py-3 pr-3 pl-4 leading-snug text-sun-ink">
            <Icon name="triangle-alert" className="size-6" />
            <p className="min-w-48 flex-1">
              <b className="block font-semibold">{name}</b>
              {reason}
            </p>
            {week.can_edit && (
              <span className="flex flex-wrap gap-2">
                {check.kind === "empty" && spot === "papers" && <LinkButton href={hrefTo(week.held_on, "add")}>원고 등록</LinkButton>}
                {accept && (
                  <Button tone="plain" icon="check" disabled={busy} onClick={() => mark(check, true)}>
                    {accept}
                  </Button>
                )}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** 저장하지 않은 글이 있을 때의 아래 줄. */
export const SaveBar = ({ week, busy, problem, onSave, onCancel }: { week: Week; busy: boolean; problem: string | null; onSave: () => void; onCancel: () => void }) => (
  <Bar
    title="아직 저장하지 않았습니다"
    note={problem ? <Trouble>{problem}</Trouble> : week.confirmed && "저장하면 '확인 중'으로 바뀌고, 확인 완료를 다시 받습니다."}
  >
    <Button tone="plain" disabled={busy} onClick={onCancel}>
      변경 취소
    </Button>
    <Button icon="check" disabled={busy} onClick={onSave}>
      저장
    </Button>
  </Bar>
);

/** 어느 자막을 보고 있어도 다음에 누를 버튼 하나가 여기에 있다. */
export function NextBar({ desk: { week, spot, save } }: { desk: Desk }) {
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  if (!week.can_edit)
    return <Bar title={week.state === "ready" ? "방송 준비 완료" : "아직 준비 중입니다"} note="교역자와 방송반만 수정할 수 있습니다." />;

  if (week.checks_left > 0) {
    const next = nextSpot(week, spot);
    const here = spot !== null && waitingAt(week, spot) > 0;
    return (
      <Bar title={`확인할 곳이 ${week.checks_left}군데 남았습니다`} note={problem ? <Trouble>{problem}</Trouble> : here && "이 화면의 노란 칸을 먼저 확인해 주세요."}>
        {next && (
          <LinkButton tone="solid" href={hrefTo(week.held_on, next)}>
            다음 확인할 곳
          </LinkButton>
        )}
      </Bar>
    );
  }
  const forgotten = spotsOf(week).find((each) => isUnsaved(week, each));
  if (forgotten && !week.confirmed)
    return (
      <Bar title="저장하지 않은 글이 있습니다" note={`${nameOf(week, forgotten)}의 글을 저장하거나 변경을 취소해 주세요.`}>
        <LinkButton tone="solid" href={hrefTo(week.held_on, forgotten)}>
          글 확인
        </LinkButton>
      </Bar>
    );
  if (!week.confirmed)
    return (
      <Bar title="모두 확인했습니다" note={problem ? <Trouble>{problem}</Trouble> : "확인 완료를 누르면 방송실에 전달할 자막이 정해집니다."}>
        <Button
          icon="check"
          disabled={busy}
          onClick={() =>
            attempt(async () => {
              await save("POST", `/${week.held_on}/confirm`, { revision: week.revision });
              toast({ text: "확인을 완료했습니다. 이제 방송실에 전달합니다." });
              location.hash = hrefTo(week.held_on, "send");
            })
          }
        >
          확인 완료
        </Button>
      </Bar>
    );
  if (week.state === "ready")
    return (
      <Bar title="방송 준비 완료" note="글을 고치면 다시 확인을 받습니다.">
        {spot !== "send" && <LinkButton href={hrefTo(week.held_on, "send")}>전달 내용</LinkButton>}
      </Bar>
    );
  return (
    <Bar title="확인 완료했습니다" note="방송실에 전달하는 일이 남았습니다.">
      <LinkButton tone="solid" icon="send" href={hrefTo(week.held_on, "send")}>
        방송실 전달
      </LinkButton>
    </Bar>
  );
}

/** 저장하기 전에 다른 선생님이 같은 글을 고쳤을 때. 두 글을 모두 보여 주고 고르게 한다. */
export const Clash = ({ theirs, onTheirs, onMine }: { theirs: string; onTheirs: () => void; onMine: () => void }) => (
  <div role="alert" className="rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
    <p className="flex items-start gap-2 font-semibold">
      <Icon name="triangle-alert" className="mt-0.5 size-5" />
      다른 선생님이 이 글을 먼저 고쳤습니다. 어느 글을 쓸지 골라 주세요.
    </p>
    <p className="mt-2 rounded-xl bg-white px-4 py-3 whitespace-pre-line text-ink">{theirs || "(빈 글)"}</p>
    <div className="mt-3 flex flex-wrap gap-2">
      <Button tone="plain" onClick={onTheirs}>
        먼저 고친 글 사용
      </Button>
      <Button tone="plain" onClick={onMine}>
        내 글 사용
      </Button>
    </div>
  </div>
);
