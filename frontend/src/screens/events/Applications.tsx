import { type ReactNode, useState } from "react";
import { type Me, call, post } from "../../api";
import { matches } from "../../hangul";
import { Icon } from "../../icons";
import type { Meal } from "../../meals";
import { Private, PrivateInput } from "../../privacy";
import { Bar, Button, Loaded, Pill, Section, momentOf, monthDay, useAction, useLoad, useToast } from "../../ui";
import { classOf } from "../child/student";
import { Suggestions } from "../orders/OfferScreen";
import { dashed } from "../orders/OrderDialog";
import { ShareButtons } from "../orders/Share";
import { UnpaidCheck } from "../orders/Unpaid";
import { Chip, Money } from "../orders/order";
import { ApplicationDialog } from "./ApplicationDialog";
import type { Application, Signup } from "./event";

interface Listed {
  asks: Signup["asks"];
  meals: Meal[];
  counts: Record<"waiting" | "paid" | "received" | "offered" | "queued" | "cancelled" | "taken", number> & { capacity: number | null };
  applications: Application[];
}

/** swatch는 위쪽 막대에서 같은 상태를 나타내는 색. */
const VIEWS = {
  all: { name: "전체", swatch: "", has: (row: Application) => row.state !== "cancelled" },
  sure: { name: "확정", swatch: "bg-button", has: (row: Application) => row.state === "paid" || row.state === "received" },
  unpaid: { name: "입금 전", swatch: "bg-main", has: (row: Application) => row.state === "waiting" },
  offered: { name: "자리 안내", swatch: "bg-leaf-deep", has: (row: Application) => row.state === "offered" },
  queued: { name: "대기", swatch: "", has: (row: Application) => row.state === "queued" },
  health: { name: "알레르기와 약", swatch: "", has: (row: Application) => row.state !== "cancelled" && needsCare(row) },
  cancelled: { name: "취소", swatch: "", has: (row: Application) => row.state === "cancelled" },
};
type View = keyof typeof VIEWS;
const VIEW_NAMES = Object.keys(VIEWS) as View[];

const needsCare = ({ allergies, medicine }: Application) => !!allergies?.length || !!medicine;
/** 건강 정보를 물었지만 동의하지 않은 신청. 알레르기가 없는 아이와 구분한다. */
const isSilent = ({ state, health_agreed }: Application, asks: Signup["asks"]) => state !== "cancelled" && health_agreed === false && (asks.includes("allergies") || asks.includes("medicine"));

/** 신청 현황. 명단을 읽을 때마다 조회 기록이 남으므로 저절로 다시 읽지 않는다. */
export function Applications({ me, signup, refresh }: { me: Me; signup: Signup; refresh: () => Promise<void> }) {
  const path = `/events/${signup.id}/applications`;
  const [load, reload] = useLoad<Listed>(path);
  const { busy, run } = useAction();
  const toast = useToast();
  const { state, can_edit, share } = signup;
  const turn = (to: "open" | "close", undo = true) =>
    run(async () => {
      await post(`/events/${signup.id}/signup/${to}`);
      await refresh();
      toast({ text: to === "open" ? "신청을 다시 받습니다." : "신청을 마감했습니다.", undo: undo ? () => void turn(to === "open" ? "close" : "open", false) : undefined });
    });
  return (
    <>
      <div className="w-full max-w-208 flex-1 pb-2">
        <Loaded load={load} retry={reload}>
          {(listed) => (
            <>
              <Seats counts={listed.counts}>
                {can_edit && state === "open" && (
                  <Button tone="text" icon="lock" className="-ml-3" disabled={busy} onClick={() => turn("close")}>
                    신청 마감
                  </Button>
                )}
              </Seats>
              <Offered listed={listed} eventId={signup.id} can={can_edit} reload={reload} />
              {can_edit && (
                <Suggestions
                  orders={listed.applications.filter((row) => row.state !== "cancelled")}
                  note="연결하면 명단에 반이 함께 나옵니다."
                  onLink={async (numbers) => {
                    const found = new Map(listed.applications.map((row) => [row.number, row.suggestion]));
                    for (const number of numbers) await call("PUT", `/orders/applications/${number}/student`, { student_id: found.get(number)!.id });
                  }}
                  refresh={reload}
                />
              )}
              {can_edit && <UnpaidCheck orders={listed.applications} refresh={reload} />}
              <People listed={listed} signup={signup} reload={reload} />
            </>
          )}
        </Loaded>
      </div>
      {can_edit && state === "open" && (
        <Bar title={`${monthDay(signup.closes_on!)}까지 신청을 받습니다`} note="신청이 더 필요하면 단톡방에 링크를 다시 보내 주세요.">
          {share?.url && <ShareButtons share={share} admin={me.role === "admin"} />}
        </Bar>
      )}
      {can_edit && state === "closed" && (
        <Bar title="신청을 마감했습니다" note="마감일이 지났으면 신청 양식에서 마감일을 먼저 고칩니다.">
          <Button tone="plain" disabled={busy} onClick={() => turn("open")}>
            신청 재개
          </Button>
        </Bar>
      )}
    </>
  );
}

/** 찬 자리와 빈자리. 색의 이름은 아래의 보기 버튼에 있다. */
function Seats({ counts, children }: { counts: Listed["counts"]; children: ReactNode }) {
  const { taken, capacity, queued } = counts;
  const all = Math.max(capacity ?? taken, taken);
  const parts = [
    { count: counts.paid + counts.received, color: "bg-button" },
    { count: counts.waiting, color: "bg-main" },
    { count: counts.offered, color: "bg-leaf-deep" },
  ];
  return (
    <section className="mb-6">
      <h2 className="text-[1.625rem] leading-tight font-bold tracking-tight">
        {capacity === null ? (
          <>
            <em className="text-button not-italic">{taken}명</em>이 신청했습니다
          </>
        ) : (
          <>
            자리 {capacity}개 중 <em className="text-button not-italic">{taken}개</em>가 찼습니다
          </>
        )}
      </h2>
      {all > 0 && (
        <div aria-hidden className="mt-3 flex h-3.5 gap-0.5 overflow-hidden rounded-full bg-line">
          {parts.map(({ count, color }) => count > 0 && <i key={color} className={color} style={{ width: `${(count / all) * 100}%` }} />)}
        </div>
      )}
      {capacity !== null && (
        <p className="mt-2 text-soft">
          {capacity > taken ? `남은 자리 ${capacity - taken}` : "빈자리 없음"}
          {queued > 0 && `, 대기 ${queued}명`}
        </p>
      )}
      {children}
    </section>
  );
}

/** 자리 안내를 받고 아직 답하지 않은 가정. 전화로 답하면 선생님이 대신 누른다. */
function Offered({ listed, eventId, can, reload }: { listed: Listed; eventId: number; can: boolean; reload: () => Promise<void> }) {
  const { busy, run } = useAction();
  const toast = useToast();
  const rows = listed.applications.filter(({ state }) => state === "offered");
  if (rows.length === 0) return null;
  return (
    <Section title="답을 기다리는 가정" icon="clock">
      <ul className="mb-7 divide-y divide-line border-y border-line">
        {rows.map((row) => (
          <li key={row.number} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 leading-snug">
            <span className="min-w-52 flex-1">
              <b className="text-lg font-semibold">
                <Private>{row.child_name}</Private>
              </b>{" "}
              <span className="text-soft">{row.grade}학년</span>
              <span className="block text-soft">{momentOf(row.offered_until!)}까지 답이 없으면 다음 가정에 안내합니다</span>
              {row.told ? (
                <span className="block text-soft">알림톡으로 안내했습니다</span>
              ) : (
                <span className="mt-1.5 flex w-fit gap-2 rounded-xl bg-sun px-3.5 py-2 font-medium text-sun-ink">
                  <Icon name="triangle-alert" className="mt-0.5 size-5" />
                  알림톡을 보낸 기록이 없습니다. 전화로 알려 주세요.
                </span>
              )}
            </span>
            <span className="flex flex-wrap items-center gap-2">
              {row.phone && (
                <Private>
                  <a href={`tel:${row.phone}`} className="inline-flex min-h-11 items-center px-2 font-semibold text-button underline underline-offset-4">
                    {dashed(row.phone)}
                  </a>
                </Private>
              )}
              {can && (
                <Button
                  tone="plain"
                  icon="check"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await post(`/events/${eventId}/applications/${row.number}/accept`);
                      await reload();
                      toast({ text: "보호자를 대신해 자리를 수락했습니다." });
                    })
                  }
                >
                  자리 수락
                </Button>
              )}
            </span>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function People({ listed, signup, reload }: { listed: Listed; signup: Signup; reload: () => Promise<void> }) {
  const { applications, meals, counts, asks } = listed;
  const isIn = (key: View, row: Application) => VIEWS[key].has(row) || (key === "health" && isSilent(row, asks));
  const [view, setView] = useState<View>("all");
  const [text, setText] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const { busy, run } = useAction();
  if (applications.length === 0)
    return (
      <p className="flex flex-wrap items-center gap-3 border-y border-line py-5">
        <span className="min-w-52 flex-1">아직 들어온 신청이 없습니다.</span>
        <Again busy={busy} onClick={() => run(reload)} />
      </p>
    );
  const shown = applications.filter((row) => isIn(view, row) && matches(row.child_name ?? "", text)).sort((a, b) => (view === "queued" ? a.waiting_number! - b.waiting_number! : 0));
  const opened = applications.find(({ number }) => number === open);
  return (
    <Section title="신청 명단" action={<Again busy={busy} onClick={() => run(reload)} />}>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div role="group" aria-label="보기" className="flex flex-wrap gap-2">
          {VIEW_NAMES.map((key) => {
            const count = applications.filter((row) => isIn(key, row)).length;
            return (
              (count > 0 || key === "all") && (
                <Pill key={key} pressed={view === key} onClick={() => setView(key)}>
                  {VIEWS[key].swatch && <i aria-hidden className={`size-3 rounded-full ${VIEWS[key].swatch}`} />}
                  {VIEWS[key].name} <span className="tabular-nums">{count}</span>
                </Pill>
              )
            );
          })}
        </div>
        <div className="min-w-44 flex-1">
          <PrivateInput type="search" aria-label="이름 찾기" placeholder="이름 찾기" value={text} onChange={(event) => setText(event.target.value)} />
        </div>
      </div>
      {shown.length === 0 && <p className="border-y border-line py-5 text-soft">해당하는 신청이 없습니다.</p>}
      <ul className="divide-y divide-line border-y border-line empty:hidden">
        {shown.map((row) => (
          <li key={row.number}>
            <button
              type="button"
              className="flex min-h-16 w-full flex-wrap items-center gap-x-4 gap-y-1.5 rounded-xl px-2 py-2.5 text-left leading-snug hover:bg-paper"
              onClick={() => setOpen(row.number)}
            >
              <span className="w-9 shrink-0 text-soft tabular-nums phone:hidden">{row.number}</span>
              <span className="min-w-36 flex-1">
                <b className="block text-lg leading-snug font-semibold">{row.child_name ? <Private>{row.child_name}</Private> : "삭제한 이름"}</b>
                <span className="text-soft">{row.grade === null ? `신청 ${row.number}번` : row.class_name ? classOf({ grade: row.grade, class_name: row.class_name }) : `${row.grade}학년`}</span>
              </span>
              {view === "health" ? (
                <Care row={row} />
              ) : (
                <>
                  {meals.length > 0 && row.state !== "cancelled" && (
                    <span className="text-soft">{row.meals.length === meals.length ? "모든 끼니" : row.meals.length === 0 ? "끼니 없음" : `${row.meals.length}끼`}</span>
                  )}
                  {row.state !== "cancelled" && needsCare(row) && (
                    <Chip tone="sun" icon="shield-alert">
                      {[row.allergies?.length && "알레르기", row.medicine && "약"].filter(Boolean).join(", ")}
                    </Chip>
                  )}
                  {isSilent(row, asks) && (
                    <Chip tone="sun" icon="shield-alert">
                      건강 확인
                    </Chip>
                  )}
                </>
              )}
              <StateOf row={row} />
            </button>
          </li>
        ))}
      </ul>
      {view === "health" && <p className="mt-3 text-soft">건강 정보는 아이를 돌보는 데에만 씁니다. 화면을 단톡방에 옮기지 않습니다.</p>}
      {opened && <ApplicationDialog row={opened} meals={meals} signup={signup} hasQueue={counts.queued > 0} reload={reload} onClose={() => setOpen(null)} />}
    </Section>
  );
}

const Again = ({ busy, onClick }: { busy: boolean; onClick: () => void }) => (
  <Button tone="text" icon="refresh-cw" disabled={busy} onClick={onClick}>
    새로 고침
  </Button>
);

export const StateOf = ({ row }: { row: Application }): ReactNode =>
  row.state === "queued" ? <Chip tone="plain">대기 {row.waiting_number}번</Chip> : row.missed ? <Chip tone="plain">기한 지남</Chip> : <Money order={row} />;

/** 알레르기 음식과 약을 줄이지 않고 적는다. */
const Care = ({ row: { allergies, medicine } }: { row: Application }) => (
  <span className="min-w-52 flex-2 rounded-xl bg-sun px-3.5 py-2 text-sun-ink">
    <Private wide>
      {!!allergies?.length && (
        <span className="block">
          알레르기 <b className="font-semibold">{allergies.join(", ")}</b>
        </span>
      )}
      {medicine && (
        <span className="block">
          약 <b className="font-semibold">{medicine}</b>
        </span>
      )}
      {!allergies && !medicine && "동의하지 않아 받지 않았습니다. 보호자에게 직접 확인해 주세요."}
    </Private>
  </span>
);
