import { type ReactNode, useState } from "react";
import { createPortal, flushSync } from "react-dom";
import { type Me, call, get, post } from "../../api";
import { matches } from "../../hangul";
import { Icon } from "../../icons";
import { Private, PrivateInput, useNameFor } from "../../privacy";
import { Actions, Bar, Button, Confirm, Dialog, LinkButton, Loaded, Pill, Problem, Section, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { classOf } from "../child/student";
import { Fields, bodyOf, draftOf } from "./OfferForm";
import { OrderDialog } from "./OrderDialog";
import { ShareButtons } from "./Share";
import { UnpaidCheck } from "./Unpaid";
import { Chip, Money, OFFER_STATES, type Offer, type Order, editsOrders, untilText, useFollow, won } from "./order";

/** 신청받는 일 하나. pulse는 목록에서 센 인원과 입금 수로, 바뀌면 명단을 다시 읽는다. */
export function OfferScreen({ id, me, pulse, onChanged }: { id: string; me: Me; pulse: string; onChanged: () => Promise<void> }) {
  const [load, reload] = useLoad<Offer>(`/orders/offers/${id}`);
  useFollow(pulse, reload);
  const refresh = async () => {
    await Promise.all([reload(), onChanged()]);
  };
  return (
    <Loaded load={load} retry={reload}>
      {(offer) => <Detail offer={offer} me={me} refresh={refresh} onRemoved={onChanged} />}
    </Loaded>
  );
}

function Detail({ offer, me, refresh, onRemoved }: { offer: Offer; me: Me; refresh: () => Promise<void>; onRemoved: () => Promise<void> }) {
  const [dialog, setDialog] = useState<"edit" | "remove" | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const can = editsOrders(me);
  const { state, summary } = offer;
  const turn = (to: "open" | "close") =>
    run(async () => {
      await post(`/orders/offers/${offer.id}/${to}`);
      await refresh();
      toast({
        text: to === "open" ? "신청을 받기 시작했습니다. 링크를 단톡방에 공유해 주세요." : "신청을 마감했습니다.",
        undo: state === "draft" ? undefined : () => void turn(to === "open" ? "close" : "open"),
      });
    });
  const [paper, setPaper] = useState<HandoutRow[] | null>(null);
  const print = () =>
    run(async () => {
      const rows = await get<HandoutRow[]>(`/orders/offers/${offer.id}/handout`);
      addEventListener("afterprint", () => setPaper(null), { once: true });
      flushSync(() => setPaper(rows));
      window.print();
    });
  /** 나눠 줄 명단을 뽑는 두 가지 방법. */
  const handout = (tone: "plain" | "solid") => (
    <>
      <Button tone="plain" icon="printer" disabled={busy} onClick={print}>
        명단 인쇄
      </Button>
      <LinkButton tone={tone} icon="file-spreadsheet" href={`/api/orders/offers/${offer.id}/handout.xlsx`}>
        명단 엑셀
      </LinkButton>
    </>
  );
  return (
    <>
      <div className="w-full max-w-208 pb-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2 className="text-[1.625rem] leading-tight font-bold tracking-tight">{offer.name}</h2>
          <Chip tone={state === "open" ? "leaf" : "plain"}>{OFFER_STATES[state]}</Chip>
        </div>
        <p className="mt-1 text-soft">
          한 권 {won(offer.price)}, {untilText(offer)}
        </p>
        {offer.note && <p className="mt-1 whitespace-pre-line text-soft">보호자 안내: {offer.note}</p>}
        {offer.forgotten_at && <p className="mt-1 text-soft">보관 기한이 지나 신청자의 이름과 연락처를 삭제했습니다.</p>}
        {can && !offer.forgotten_at && (
          <div className="mt-2 -ml-3 flex flex-wrap gap-1">
            <Button tone="text" icon="pencil" onClick={() => setDialog("edit")}>
              내용 수정
            </Button>
            {state === "draft" && (
              <Button tone="text" icon="trash-2" className="text-danger" onClick={() => setDialog("remove")}>
                삭제
              </Button>
            )}
            {state === "open" && (
              <Button tone="text" icon="lock" disabled={busy} onClick={() => turn("close")}>
                신청 마감
              </Button>
            )}
          </div>
        )}
        {state === "draft" ? (
          <p className="mt-5 border-y border-line py-5">아직 보호자에게 보이지 않습니다. 내용이 맞으면 신청을 받기 시작해 주세요.</p>
        ) : (
          <>
            <Progress summary={summary} open={state === "open"} />
            {can && !offer.forgotten_at && (
              <Suggestions
                orders={offer.orders}
                note="연결하면 반별로 나눠 줄 권수가 나옵니다."
                onLink={() => post(`/orders/offers/${offer.id}/students`)}
                refresh={refresh}
              />
            )}
            {can && !offer.forgotten_at && <UnpaidCheck orders={offer.orders} refresh={refresh} />}
            <Orders offer={offer} can={can} refresh={refresh} handout={state === "open" && summary.orders > 0 ? handout("plain") : null} />
            {summary.orders > 0 && <Totals summary={summary} />}
          </>
        )}
      </div>
      {can && state === "draft" && (
        <Bar title="내용을 확인하셨나요?" note="받기 시작하면 단톡방에 보낼 링크가 만들어집니다.">
          <Button icon="play" disabled={busy} onClick={() => turn("open")}>
            신청 시작
          </Button>
        </Bar>
      )}
      {can && offer.share && (
        <Bar
          title={offer.share.url ? "보호자가 여는 신청 링크" : "링크를 아직 공유할 수 없습니다"}
          note={offer.share.url ? "신청부터 입금 안내까지 이 링크 하나로 끝납니다." : "교회 밖에서 여는 주소가 정해지지 않았습니다. 앱을 설치한 분께 문의해 주세요."}
        >
          {offer.share.url && <ShareButtons share={offer.share} admin={me.role === "admin"} />}
        </Bar>
      )}
      {state === "closed" && !offer.forgotten_at && (
        <Bar title={`모두 ${summary.quantity}권`} note={summary.orders > 0 && `책 전달 ${summary.handed}명, 남은 인원 ${summary.orders - summary.handed}명`}>
          {can && (
            <Button tone="plain" disabled={busy} onClick={() => turn("open")}>
              신청 재개
            </Button>
          )}
          {summary.orders > 0 && handout("solid")}
        </Bar>
      )}
      {paper && <Paper name={offer.name} rows={paper} />}
      {dialog === "edit" && (
        <Dialog title="신청 내용 수정" onClose={() => setDialog(null)}>
          <Edit
            offer={offer}
            onClose={() => setDialog(null)}
            onSaved={async () => {
              await refresh();
              setDialog(null);
              toast({ text: "신청 내용을 수정했습니다." });
            }}
          />
        </Dialog>
      )}
      {dialog === "remove" && (
        <Confirm
          title="이 신청을 삭제할까요?"
          action="삭제"
          onClose={() => setDialog(null)}
          onConfirm={async () => {
            await call("DELETE", `/orders/offers/${offer.id}`);
            location.hash = "#/orders";
            await onRemoved();
            toast({ text: "신청을 삭제했습니다." });
          }}
        >
          <p>적어 둔 이름, 가격, 안내가 사라집니다. 아직 받은 신청은 없습니다.</p>
        </Confirm>
      )}
    </>
  );
}

function Edit({ offer, onSaved, onClose }: { offer: Offer; onSaved: () => Promise<void>; onClose: () => void }) {
  const [draft, setDraft] = useState(draftOf(offer));
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      onSubmit={submit(async () => {
        await call("PUT", `/orders/offers/${offer.id}`, bodyOf(draft));
        await onSaved();
      })}
    >
      <Fields draft={draft} onChange={setDraft} priceFixed={offer.orders.length > 0} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          저장
        </Button>
      </Actions>
    </form>
  );
}

function Progress({ summary: { orders, quantity, paid_orders, waiting_amount }, open }: { summary: Offer["summary"]; open: boolean }) {
  if (orders === 0) return <p className="mt-5 border-y border-line py-5">{open ? "아직 들어온 신청이 없습니다. 신청이 들어오면 이 화면에 저절로 나옵니다." : "들어온 신청이 없습니다."}</p>;
  return (
    <section className="mt-5 mb-6">
      <h3 className="text-xl leading-snug font-bold tracking-tight">
        {orders}명 중 <em className="text-button not-italic">{paid_orders}명</em>의 입금을 확인했습니다
      </h3>
      <div aria-hidden className="mt-3 h-3 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full bg-main" style={{ width: `${(paid_orders / orders) * 100}%` }} />
      </div>
      <p className="mt-2 text-soft">
        모두 {quantity}권
        {orders > paid_orders && `, 입금 전 ${orders - paid_orders}명 ${won(waiting_amount)}`}
      </p>
    </section>
  );
}

/** 이름과 학년이 같은 학생을 찾아 두었다가 한 번에 연결한다. 행사의 신청도 함께 쓴다. */
export function Suggestions({
  orders,
  note,
  onLink,
  refresh,
}: {
  orders: Pick<Order, "number" | "child_name" | "suggestion">[];
  /** 연결하면 좋은 점. */
  note: string;
  onLink: (numbers: number[]) => Promise<unknown>;
  refresh: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const toast = useToast();
  const { busy, run } = useAction();
  const found = orders.filter((order) => order.suggestion);
  if (found.length === 0) return null;
  const link = () =>
    run(async () => {
      await onLink(found.map(({ number }) => number));
      await refresh();
      setOpen(false);
      toast({
        text: `신청 ${found.length}건을 학생 명단과 연결했습니다.`,
        undo: () =>
          void run(async () => {
            for (const { number } of found) await call("PUT", `/orders/applications/${number}/student`, { student_id: null });
            await refresh();
          }),
      });
    });
  return (
    <div className="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper p-4">
      <p className="min-w-52 flex-1 leading-snug">
        <b className="block font-semibold">학생 명단에 같은 아이가 {found.length}명 있습니다</b>
        <span className="text-soft">{note}</span>
      </p>
      <Button tone="plain" icon="users-round" onClick={() => setOpen(true)}>
        학생 확인
      </Button>
      {open && (
        <Dialog title="학생 명단과 연결" onClose={() => setOpen(false)}>
          <p>신청서의 이름, 학년과 같은 학생입니다.</p>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {found.map(({ number, child_name, suggestion }) => (
              <li key={number} className="flex min-h-13 flex-wrap items-center gap-x-3 py-2 leading-snug">
                <b className="font-semibold">
                  <Private>{child_name}</Private>
                </b>
                <span className="text-soft">{classOf(suggestion!)}</span>
              </li>
            ))}
          </ul>
          <Actions>
            <Button tone="plain" onClick={() => setOpen(false)}>
              취소
            </Button>
            <Button disabled={busy} onClick={link}>
              {found.length}명 연결
            </Button>
          </Actions>
        </Dialog>
      )}
    </div>
  );
}

const VIEWS = {
  all: { name: "전체", has: (order: Order) => order.state !== "cancelled" },
  unpaid: { name: "입금 전", has: (order: Order) => order.state === "waiting" },
  waiting: { name: "책 전달 전", has: (order: Order) => order.state !== "cancelled" && !order.handed_at },
  cancelled: { name: "취소", has: (order: Order) => order.state === "cancelled" },
};
type View = keyof typeof VIEWS;

function Orders({ offer, can, refresh, handout }: { offer: Offer; can: boolean; refresh: () => Promise<void>; handout: ReactNode }) {
  const [view, setView] = useState<View>("all");
  const [text, setText] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const { busy, run } = useAction();
  const toast = useToast();
  const nameFor = useNameFor();
  if (offer.orders.length === 0) return null;
  const shown = offer.orders.filter((order) => VIEWS[view].has(order) && matches(order.child_name ?? "", text));
  const opened = offer.orders.find((order) => order.number === open);
  const hand = (order: Order, handed: boolean) =>
    run(async () => {
      await call("PUT", `/orders/applications/${order.number}/handed`, { handed });
      await refresh();
      toast({
        text: (
          <>
            <Private>{order.child_name ?? `${order.number}번`}</Private> {handed ? "책 전달을 기록했습니다." : "책 전달을 지웠습니다."}
          </>
        ),
        undo: () => void hand(order, !handed),
      });
    });
  return (
    <Section title="신청 명단" action={handout && <span className="flex flex-wrap gap-2">{handout}</span>}>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div role="group" aria-label="보기" className="flex flex-wrap gap-2">
          {(Object.keys(VIEWS) as View[]).map((key) => {
            const count = offer.orders.filter(VIEWS[key].has).length;
            return (
              (count > 0 || key === "all") && (
                <Pill key={key} pressed={view === key} onClick={() => setView(key)}>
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
        {shown.map((order) => (
          <li key={order.number} className="flex items-center gap-1">
            <button
              type="button"
              className="flex min-h-16 min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1 rounded-xl px-2 py-2 text-left leading-snug hover:bg-paper"
              onClick={() => setOpen(order.number)}
            >
              <span className="w-9 shrink-0 text-soft tabular-nums phone:hidden">{order.number}</span>
              <span className="min-w-36 flex-1">
                <b className="block text-lg leading-snug font-semibold">{order.child_name ? <Private>{order.child_name}</Private> : "삭제한 이름"}</b>
                <span className="text-soft">{order.grade === null ? `신청 ${order.number}번` : classOf({ grade: order.grade, class_name: order.class_name })}</span>
              </span>
              <span className="min-w-24 tabular-nums">
                {order.quantity}권 <span className="text-soft">{won(order.amount)}</span>
              </span>
              <span className="min-w-32">
                <Money order={order} />
              </span>
            </button>
            {order.state === "cancelled" ? null : can ? (
              <label className="flex min-h-14 shrink-0 items-center gap-2 rounded-xl px-2.5 font-medium hover:bg-paper">
                <input
                  type="checkbox"
                  aria-label={`${nameFor(order.child_name ?? `${order.number}번`)} 책 전달`}
                  className="size-6 accent-button"
                  checked={order.handed_at !== null}
                  disabled={busy}
                  onChange={(event) => void hand(order, event.target.checked)}
                />
                전달
              </label>
            ) : (
              <span className="flex w-22 shrink-0 items-center gap-1.5 text-soft">
                {order.handed_at && (
                  <>
                    <Icon name="check" className="size-4.5 text-button" />
                    전달
                  </>
                )}
              </span>
            )}
          </li>
        ))}
      </ul>
      {opened && <OrderDialog order={opened} can={can} refresh={refresh} onClose={() => setOpen(null)} />}
    </Section>
  );
}

const Totals = ({ summary }: { summary: Offer["summary"] }) => (
  <Section title="나눠 줄 권수">
    <div className="grid grid-cols-2 gap-x-8 gap-y-5 phone:grid-cols-1">
      <Counts name="학년별" rows={summary.by_grade.map(({ grade, quantity }) => [`${grade}학년`, quantity])} />
      <Counts name="반별" rows={summary.by_class.map(({ class_name, quantity }) => [class_name, quantity])} />
    </div>
  </Section>
);

/** 나눠 줄 명단의 한 줄. 서버가 학년, 반, 이름의 순서로 보내며 엑셀과 내용이 같다. */
interface HandoutRow {
  grade: number | null;
  class_name: string;
  child_name: string;
  number: number;
  quantity: number;
  paid: string;
  handed: string;
}

/** 인쇄하는 동안에만 있는 명단. 책을 준 아이는 빈칸에 손으로 표시한다. */
const Paper = ({ name, rows }: { name: string; rows: HandoutRow[] }) =>
  createPortal(
    <article className="paper text-[12pt] leading-normal">
      <h1 className="text-[20pt] font-bold">{name} 나눠 줄 명단</h1>
      <p>
        {rows.length}명, 모두 {rows.reduce((sum, { quantity }) => sum + quantity, 0)}권
      </p>
      <table className="mt-4 w-full border-collapse [&_td]:border-b [&_td]:border-line [&_td]:py-2 [&_td]:pr-3 [&_th]:border-b [&_th]:border-ink [&_th]:py-1 [&_th]:pr-3 [&_th]:text-left">
        <thead>
          <tr>
            {["학년", "반", "이름", "번호", "권수", "입금", "전달"].map((title) => (
              <th key={title}>{title}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.number} className="break-inside-avoid">
              <td>{row.grade}</td>
              <td>{row.class_name}</td>
              <td className="font-bold">{row.child_name}</td>
              <td>{row.number}</td>
              <td>{row.quantity}권</td>
              <td>{row.paid}</td>
              <td>{row.handed || <i className="block size-5 rounded border border-ink" />}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </article>,
    document.body,
  );

const Counts = ({ name, rows }: { name: string; rows: [string, number][] }) => rows.length > 0 && (
  <div>
    <h3 className="font-semibold">{name}</h3>
    <dl className="mt-1 divide-y divide-line border-y border-line">
      {rows.map(([label, quantity]) => (
        <div key={label} className="flex justify-between py-2">
          <dt>{label}</dt>
          <dd className="font-semibold tabular-nums">{quantity}권</dd>
        </div>
      ))}
    </dl>
  </div>
);
