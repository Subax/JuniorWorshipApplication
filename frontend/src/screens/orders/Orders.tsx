import type { Me } from "../../api";
import { Icon } from "../../icons";
import { LinkTabs, Stage } from "../../Stage";
import { Bar, LinkButton, Loaded, Section, useLoad, usePolling } from "../../ui";
import { DepositFile } from "./DepositFile";
import { Deposits } from "./Deposits";
import { type ExpiredOffer, Expired } from "./Expired";
import { Letters } from "./Letters";
import { NewOffer, NoAccount } from "./OfferForm";
import { OfferScreen } from "./OfferScreen";
import { Phones } from "./Phones";
import { Chip, type OfferRow, type Overview, editsOrders, untilText, won } from "./order";

const LOOK_MS = 20_000;
const TITLE = "신청과 입금";

/** 신청받는 일, 입금, 안내. 주소의 둘째 마디로 화면을 고른다. 책 신청을 쓰지 않는 교회는 행사의 입금만 보므로 입금 확인이 첫 화면이다. */
export function OrdersScreen({ books, me, at = books ? "" : "deposits", inside }: { books: boolean; me: Me; at?: string; inside?: string }) {
  const [load, reload] = useLoad<Overview>("/orders/offers");
  usePolling(reload, LOOK_MS);
  const admin = me.role === "admin";
  const can = editsOrders(me);
  const count = load.state === "ready" ? load.data : null;
  const tab = (route: string, name: string, badge = 0) => ({
    href: `#/orders${route && `/${route}`}`,
    name,
    current: at === route,
    badge: badge > 0 && (
      <span className="min-w-6.5 rounded-full bg-sun px-1.5 text-center text-base leading-6.5 font-semibold text-sun-ink">
        <span className="sr-only">확인할 것 </span>
        {badge}
      </span>
    ),
  });
  const tabs = (
    <LinkTabs
      label={`${TITLE} 화면`}
      tabs={[...(books ? [tab("", "신청 목록")] : []), tab("deposits", "입금 확인", count?.deposits_open), tab("letters", "보낼 편지함", count?.letters_stopped)]}
    />
  );
  const key = `${at}/${inside ?? ""}`;
  if (at === "deposits" && inside === "file" && can)
    return (
      <Stage title="거래 내역 등록" back="#/orders/deposits" scrollKey={key}>
        <DepositFile onAdded={reload} />
      </Stage>
    );
  if (at === "phones" || (at === "expired" && admin))
    return (
      <Stage title={at === "phones" ? "입금 알림 휴대폰" : "신청자 정보 삭제"} back="#/orders" scrollKey={key}>
        {at === "phones" ? <Phones me={me} /> : <Expired />}
      </Stage>
    );
  if (at === "new" && can)
    return (
      <Stage title="새 신청" back="#/orders" scrollKey={key}>
        <Loaded load={load} retry={reload}>
          {(overview) => <NewOffer overview={overview} admin={admin} onAdded={reload} />}
        </Loaded>
      </Stage>
    );
  if (/^\d+$/.test(at)) {
    const row = count?.offers.find((offer) => `${offer.id}` === at);
    return (
      <Stage title={TITLE} back="#/orders" scrollKey={key}>
        <OfferScreen key={at} id={at} me={me} pulse={row ? `${row.orders}/${row.quantity}/${row.paid}/${row.state}` : ""} onChanged={reload} />
      </Stage>
    );
  }
  return (
    <Stage title={TITLE} tabs={tabs} scrollKey={key}>
      {at === "deposits" ? (
        <>
          {/* 신청 목록이 없는 교회에서는 이곳에서 알린다. */}
          {!books && admin && (
            <ul className="mb-5 w-full max-w-208 empty:hidden">
              <Old />
            </ul>
          )}
          <Deposits me={me} waiting={count?.deposits_open ?? 0} onChanged={reload} />
        </>
      ) : at === "letters" ? (
        <Letters can={can} admin={admin} off={count?.letters_off ?? null} onChanged={reload} />
      ) : (
        <Loaded load={load} retry={reload}>
          {(overview) => <List overview={overview} can={can} admin={admin} />}
        </Loaded>
      )}
    </Stage>
  );
}

function List({ overview, can, admin }: { overview: Overview; can: boolean; admin: boolean }) {
  const { offers, account_ready, deposits_open, letters_stopped, letters_off } = overview;
  const of = (state: OfferRow["state"]) => offers.filter((offer) => offer.state === state);
  return (
    <>
      <div className="w-full max-w-208 pb-2">
        {(deposits_open > 0 || letters_stopped > 0 || letters_off || admin) && (
          <ul className="mb-7 space-y-2 empty:hidden">
            {deposits_open > 0 && <Look href="#/orders/deposits" text={`확인이 필요한 입금이 ${deposits_open}건 있습니다`} />}
            {letters_stopped > 0 && <Look href="#/orders/letters" text={`보내지 못한 안내가 ${letters_stopped}건 있습니다`} />}
            {letters_off && <Look href="#/orders/letters" text={letters_off} />}
            {admin && <Old />}
          </ul>
        )}
        {can && !account_ready && <NoAccount admin={admin} />}
        {offers.length === 0 && (
          <p className="border-y border-line py-6 text-soft">아직 받은 신청이 없습니다. QT책의 이름, 가격, 마감일을 적으면 보호자에게 보낼 링크가 만들어집니다.</p>
        )}
        <Rows title="받는 중" rows={of("open")} />
        <Rows title="받기 전" rows={of("draft")} />
        <Rows title="마감" rows={of("closed")} />
      </div>
      {can && (
        <Bar title="새로 신청받을 책이 있나요?" note="지난 호의 가격과 안내를 불러올 수 있습니다.">
          <LinkButton tone="solid" icon="plus" href="#/orders/new">
            새 신청
          </LinkButton>
        </Bar>
      )}
    </>
  );
}

const Look = ({ href, text }: { href: string; text: string }) => (
  <li>
    <a href={href} className="press flex min-h-14 items-center gap-3 rounded-2xl bg-sun px-4 py-2 leading-snug font-semibold text-sun-ink">
      <Icon name="triangle-alert" />
      <span className="flex-1">{text}</span>
      <Icon name="chevron-right" />
    </a>
  </li>
);

/** 보관 기한이 지난 신청자 정보. 관리자만 지울 수 있다. */
function Old() {
  const [load] = useLoad<ExpiredOffer[]>("/orders/expired");
  if (load.state !== "ready" || load.data.length === 0) return null;
  return <Look href="#/orders/expired" text={`보관 기한이 지난 신청자 정보가 ${load.data.length}건 있습니다`} />;
}

const Rows = ({ title, rows }: { title: string; rows: OfferRow[] }) =>
  rows.length > 0 && (
    <Section title={title}>
      <ul className="divide-y divide-line border-y border-line">
        {rows.map((row) => (
          <li key={row.id}>
            <a href={`#/orders/${row.id}`} className="flex min-h-18 items-center gap-3 rounded-xl px-2 py-3 leading-snug hover:bg-paper">
              <span className="min-w-0 flex-1">
                <span className="block text-lg leading-snug font-semibold">{row.name}</span>
                <span className="mt-0.5 block text-soft">
                  {won(row.price)}, {untilText(row)}
                  {row.state !== "draft" && `, ${row.orders}명 ${row.quantity}권`}
                </span>
              </span>
              {row.orders > 0 && (
                <Chip tone={row.paid === row.orders ? "leaf" : "plain"} icon={row.paid === row.orders ? "circle-check" : undefined}>
                  입금 {row.paid}/{row.orders}
                </Chip>
              )}
              <Icon name="chevron-right" className="size-5.5 text-edge" />
            </a>
          </li>
        ))}
      </ul>
    </Section>
  );
