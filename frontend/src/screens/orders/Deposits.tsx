import { useState } from "react";
import { ApiError, type Me, post } from "../../api";
import { matches } from "../../hangul";
import { Icon } from "../../icons";
import { Private, PrivateInput } from "../../privacy";
import { Actions, Bar, Button, Dialog, LinkButton, Loaded, Notice, Picker, Pill, momentOf, monthDay, useAction, useLoad, useToast } from "../../ui";
import { PhoneLine } from "./Phones";
import { Chip, type Offer, type Order, type OrderState, type Overview, editsOrders, partlyPaid, useFollow, won } from "./order";

interface Match {
  number: number;
  offer: string;
  child_name: string | null;
  grade: number | null;
  quantity: number;
  amount: number;
  /** 이미 연결된 입금의 합계. */
  paid_amount: number;
  state: OrderState;
}
/** 더 받아야 할 금액. */
const leftOf = (match: Match) => (partlyPaid(match) ? match.amount - match.paid_amount : match.amount);
export interface Deposit {
  id: number;
  paid_at: string;
  /** 거래 내역 파일에 날짜만 있으면 false. */
  has_time: boolean;
  amount: number;
  payer: string;
  /** 바로 앞에 이름과 금액이 같은 입금이 있다. */
  doubt: boolean;
  state: "open" | "auto" | "person" | "none";
  number: number | null;
  decided_by: string | null;
  order: Match | null;
  /** problems는 이 신청과 다른 점. 먼저 볼 후보가 앞에 있다. */
  candidates: (Match & { problems: string[] })[];
}
/** 처음에 보여 주는 후보의 수. 첫 후보보다 다른 점이 훨씬 많은 후보는 접어 둔다. */
const SHOWN = 2;
const TWICE = "같은 알림이 두 번 왔을 수 있음";

const whenOf = ({ paid_at, has_time }: Deposit) =>
  has_time ? momentOf(paid_at) : monthDay(new Date(paid_at).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" }));

/** 사람이 볼 입금만 먼저 보여 준다. waiting은 목록에서 센 확인할 입금의 수. */
export function Deposits({ me, waiting, onChanged }: { me: Me; waiting: number; onChanged: () => Promise<void> }) {
  const [all, setAll] = useState(false);
  const [load, reload] = useLoad<Deposit[]>(`/orders/deposits${all ? "?everything=true" : ""}`);
  useFollow(waiting, reload);
  const can = editsOrders(me);
  const refresh = async () => {
    await Promise.all([reload(), onChanged()]);
  };
  return (
    <>
      <div className="flex w-full max-w-208 flex-1 flex-col pb-2">
        <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2">
          <div role="group" aria-label="보기" className="flex gap-2">
            <Pill pressed={!all} onClick={() => setAll(false)}>
              확인할 입금
            </Pill>
            <Pill pressed={all} onClick={() => setAll(true)}>
              전체 내역
            </Pill>
          </div>
          <PhoneLine admin={me.role === "admin"} />
        </div>
        <Loaded load={load} retry={reload}>
          {(deposits) =>
            deposits.length === 0 ? (
              <Notice icon={all ? "wallet" : "circle-check"} title={all ? "아직 기록한 입금이 없습니다." : "지금은 확인할 입금이 없습니다."}>
                <p className="-mt-2 max-w-md text-soft">신청 번호, 이름, 금액이 모두 맞는 입금은 앱이 자동으로 확인합니다.</p>
              </Notice>
            ) : all ? (
              <History deposits={deposits} can={can} refresh={refresh} />
            ) : (
              <ul className="space-y-4">
                {deposits.map((deposit) => (
                  <Question key={deposit.id} deposit={deposit} can={can} refresh={refresh} />
                ))}
              </ul>
            )
          }
        </Loaded>
      </div>
      {can && (
        <Bar title="은행에서 받은 거래 내역 파일" note="알림이 빠진 입금을 찾아 줍니다. 이미 기록한 입금은 다시 넣지 않습니다.">
          <LinkButton tone="solid" icon="file-spreadsheet" href="#/orders/deposits/file">
            거래 내역 등록
          </LinkButton>
        </Bar>
      )}
    </>
  );
}

/** 입금을 신청과 연결하거나 해제한다. 되돌릴 수 있으므로 다시 묻지 않는다. */
function useDeposit(deposit: Deposit, refresh: () => Promise<void>) {
  const toast = useToast();
  const { busy, run } = useAction();
  const path = `/orders/deposits/${deposit.id}`;
  const release = () => post(`${path}/release`);
  const attach = ({ number, state }: Pick<Match, "number" | "state">) => post<{ left: number }>(`${path}/link`, { number, again: state === "paid" });
  /** work가 글을 돌려주면 text 대신 알린다. */
  const act = (work: () => Promise<unknown>, text: string, undo: () => Promise<unknown>) =>
    run(async () => {
      const found = await work();
      await refresh();
      toast({
        text: typeof found === "string" ? found : text,
        undo: () =>
          void run(async () => {
            await undo();
            await refresh();
          }),
      });
    });
  return {
    busy,
    link: (match: Match) =>
      act(
        async () => {
          if (match.state === "cancelled") {
            const { note } = await post<{ note: string | null }>(`/orders/applications/${match.number}/restore`);
            if (note) {
              await refresh();
              throw new ApiError(409, `${note} 입금은 연결하지 않았습니다.`);
            }
          }
          const { left } = await attach(match);
          return left > 0 && `${match.number}번 신청에 일부 입금으로 연결했습니다. 남은 ${won(left)}이 들어오면 확정합니다.`;
        },
        `${match.number}번 신청의 입금으로 확인했습니다.`,
        async () => {
          await release();
          if (match.state === "cancelled") await post(`/orders/applications/${match.number}/cancel`);
        },
      ),
    dismiss: () => act(() => post(`${path}/none`), "신청과 관계없는 입금으로 기록했습니다.", release),
    release: () => act(release, "연결을 해제했습니다. '확인할 입금'에 다시 나옵니다.", () => (deposit.order ? attach(deposit.order) : post(`${path}/none`))),
  };
}

function Question({ deposit, can, refresh }: { deposit: Deposit; can: boolean; refresh: () => Promise<void> }) {
  const [more, setMore] = useState(false);
  const [picking, setPicking] = useState(false);
  const { busy, link, dismiss } = useDeposit(deposit, refresh);
  const { candidates } = deposit;
  const near = candidates.filter(({ problems }) => problems.length <= candidates[0]!.problems.length + 1).slice(0, SHOWN);
  return (
    <li className="card overflow-hidden">
      <div className="flex flex-wrap items-baseline gap-x-4 border-b border-line bg-paper px-5 py-3.5 leading-snug">
        <p className="min-w-40 flex-1">
          <span className="text-soft">입금자명</span>{" "}
          <b className="text-xl font-bold">
            <Private>{deposit.payer}</Private>
          </b>
        </p>
        <p className="text-xl font-bold tabular-nums">{won(deposit.amount)}</p>
        <p className="text-soft phone:w-full">{whenOf(deposit)}</p>
        {deposit.doubt && (
          <p className="mt-2 w-full">
            <Chip tone="sun" icon="triangle-alert">
              {TWICE}
            </Chip>
          </p>
        )}
      </div>
      <div className="p-4 phone:p-3">
        {candidates.length === 0 ? (
          <p className="px-1 py-1">이름이나 신청 번호가 비슷한 신청이 없습니다.</p>
        ) : (
          <ul className="space-y-3">
            {(more ? candidates : near).map((candidate) => (
              <Candidate key={candidate.number} candidate={candidate} deposit={deposit} action={can && { busy, onLink: () => link(candidate) }} />
            ))}
          </ul>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          {candidates.length > near.length && (
            <Button tone="text" aria-expanded={more} onClick={() => setMore(!more)}>
              {more ? "접기" : `다른 후보 ${candidates.length - near.length}건`}
            </Button>
          )}
          {can && (
            <>
              <Button tone="plain" icon="search" disabled={busy} onClick={() => setPicking(true)}>
                다른 신청 선택
              </Button>
              <Button tone="plain" icon="x" disabled={busy} onClick={dismiss}>
                신청 없음
              </Button>
            </>
          )}
        </div>
      </div>
      {picking && (
        <Dialog title="누구의 입금인가요?" onClose={() => setPicking(false)}>
          <PickOrder
            onPick={async (match) => {
              setPicking(false);
              await link(match);
            }}
          />
          <Actions>
            <Button tone="plain" onClick={() => setPicking(false)}>
              닫기
            </Button>
          </Actions>
        </Dialog>
      )}
    </li>
  );
}

/** 서버가 알려 준 다른 점을 번호, 이름, 금액의 자리에 나눠 놓는다. */
function Candidate({ candidate, deposit, action }: { candidate: Deposit["candidates"][number]; deposit: Deposit; action: false | { busy: boolean; onLink: () => void } }) {
  const about = (word: string) => candidate.problems.some((problem) => problem.startsWith(word));
  // 남은 금액은 금액 자리에 따로 나온다.
  const rest = candidate.problems.filter((problem) => problem !== TWICE && !/^(신청 번호|이름|금액)/.test(problem)).map((problem) => problem.replace(/ \(남은 금액.*/, ""));
  const gap = deposit.amount - leftOf(candidate);
  return (
    <li className="rounded-2xl p-4 inset-ring inset-ring-line">
      <p className="leading-snug">
        <b className="text-lg font-semibold">{candidate.child_name ? <Private>{candidate.child_name}</Private> : "삭제한 이름"}</b>{" "}
        <span className="text-soft">
          {candidate.grade !== null && `${candidate.grade}학년, `}
          {candidate.offer}
          {candidate.quantity > 1 && ` ${candidate.quantity}권`}
        </span>
      </p>
      <dl className="mt-3 grid grid-cols-3 gap-2 phone:grid-cols-1 phone:gap-1.5">
        <Fact name="신청 번호" value={`${candidate.number}번`} note={about("신청 번호가 없음") ? "입금에 없음" : undefined} differs={about("신청 번호")} />
        <Fact name="이름" value={about("이름이 없음") ? "입금에 없음" : about("이름") ? "다름" : "같음"} differs={about("이름")} />
        <Fact name={partlyPaid(candidate) ? "남은 금액" : "신청 금액"} value={won(leftOf(candidate))} note={gap === 0 ? undefined : `${won(Math.abs(gap))} ${gap < 0 ? "부족" : "많음"}`} differs={gap !== 0} />
      </dl>
      <div className="mt-3 flex flex-wrap items-center gap-2 empty:hidden">
        {rest.map((problem) => (
          <Chip key={problem} tone="sun" icon="triangle-alert">
            {problem}
          </Chip>
        ))}
        {action && (
          <Button tone="plain" icon="check" className="ml-auto text-button phone:w-full" disabled={action.busy} onClick={action.onLink}>
            {candidate.state === "paid" ? "추가 입금으로 연결" : candidate.state === "cancelled" ? "신청 복구 후 연결" : "이 신청과 연결"}
          </Button>
        )}
      </div>
    </li>
  );
}

const Fact = ({ name, value, note, differs }: { name: string; value: string; note?: string; differs: boolean }) => (
  <div className={`flex items-center gap-2.5 rounded-xl px-3.5 py-2 leading-snug ${differs ? "bg-sun text-sun-ink" : "bg-paper"}`}>
    <Icon name={differs ? "triangle-alert" : "check"} className={`size-5 ${differs ? "" : "text-button"}`} />
    <div className="min-w-0 phone:flex phone:flex-1 phone:justify-between phone:gap-3">
      <dt className="text-base">{name}</dt>
      <dd className="font-semibold tabular-nums phone:text-right">
        {value}
        {note && <span className="block">{note}</span>}
      </dd>
    </div>
  </div>
);

/** 신청을 받은 일 하나. 책과 행사는 명단을 읽는 주소가 다르다. */
interface Source {
  path: string;
  name: string;
}

/** 후보에 없는 신청을 직접 찾는다. 입금 전인 신청을 먼저 보여 준다. */
function PickOrder({ onPick }: { onPick: (match: Match) => void }) {
  const [books, reloadBooks] = useLoad<Overview>("/orders/offers");
  const [events, reloadEvents] = useLoad<{ events: { id: number; name: string; ends_on: string | null }[] }>("/events");
  return (
    <Loaded load={books} retry={reloadBooks}>
      {({ offers }) => (
        <Loaded load={events} retry={reloadEvents}>
          {(planner) => {
            const sources: Source[] = [
              ...offers.filter((offer) => offer.state !== "draft" && offer.orders > 0).map(({ id, name }) => ({ path: `/orders/offers/${id}`, name })),
              // 끝나는 날은 신청 양식을 저장한 행사에만 있다.
              ...planner.events.filter((event) => event.ends_on).map(({ id, name }) => ({ path: `/events/${id}/applications`, name })),
            ];
            return sources.length === 0 ? <p>아직 받은 신청이 없습니다.</p> : <PickIn sources={sources} onPick={onPick} />;
          }}
        </Loaded>
      )}
    </Loaded>
  );
}

function PickIn({ sources, onPick }: { sources: Source[]; onPick: (match: Match) => void }) {
  const [source, setSource] = useState(sources[0]!);
  const [text, setText] = useState("");
  const [load, reload] = useLoad<Pick<Offer, "orders"> | { applications: Omit<Order, "quantity" | "handed_at">[] }>(source.path);
  return (
    <>
      <div className="space-y-3">
        <Picker
          label="신청"
          options={sources.map(({ path, name }) => ({ value: path, label: name }))}
          value={source.path}
          onChange={(path) => setSource(sources.find((each) => each.path === path)!)}
        />
        <PrivateInput type="search" aria-label="아이 이름 찾기" placeholder="아이 이름 찾기" value={text} onChange={(event) => setText(event.target.value)} />
      </div>
      <Loaded load={load} retry={reload}>
        {(list) => {
          const orders = "orders" in list ? list.orders : list.applications.map((order) => ({ ...order, quantity: 1 }));
          const found = orders
            .filter((order) => (order.state === "waiting" || order.state === "paid") && matches(order.child_name ?? "", text))
            .sort((a, b) => Number(a.state === "paid") - Number(b.state === "paid"));
          return (
            <ul className="mt-2 divide-y divide-line">
              {found.length === 0 && <li className="py-4 text-soft">찾는 신청이 없습니다.{sources.length > 1 && " 위에서 다른 책이나 행사를 선택해 보세요."}</li>}
              {found.map((order) => (
                <li key={order.number}>
                  <button
                    type="button"
                    className="press flex min-h-14 w-full items-center gap-3 rounded-xl px-2 py-1.5 text-left leading-snug hover:bg-leaf"
                    onClick={() => onPick({ ...order, offer: source.name })}
                  >
                    <span className="min-w-0 flex-1">
                      <b className="font-semibold">{order.child_name ? <Private>{order.child_name}</Private> : "삭제한 이름"}</b>{" "}
                      <span className="text-soft">
                        {order.grade !== null && `${order.grade}학년, `}
                        {order.number}번
                      </span>
                    </span>
                    <span className="tabular-nums">{won(order.amount)}</span>
                    {partlyPaid(order) && <Chip tone="sun">{won(order.amount - order.paid_amount)} 남음</Chip>}
                    {order.state === "paid" && <Chip tone="sun">이미 입금</Chip>}
                  </button>
                </li>
              ))}
            </ul>
          );
        }}
      </Loaded>
    </>
  );
}

const STATES = { open: "확인 필요", auto: "자동 확인", person: "직접 확인", none: "신청 없음" };

const History = ({ deposits, can, refresh }: { deposits: Deposit[]; can: boolean; refresh: () => Promise<void> }) => (
  <ul className="divide-y divide-line border-y border-line">
    {deposits.map((deposit) => (
      <Past key={deposit.id} deposit={deposit} can={can} refresh={refresh} />
    ))}
  </ul>
);

function Past({ deposit, can, refresh }: { deposit: Deposit; can: boolean; refresh: () => Promise<void> }) {
  const { busy, release } = useDeposit(deposit, refresh);
  const { state, order } = deposit;
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 leading-snug">
      <span className="min-w-44 flex-1">
        <b className="font-semibold">{deposit.payer ? <Private>{deposit.payer}</Private> : "삭제한 이름"}</b> <span className="tabular-nums">{won(deposit.amount)}</span>
        <span className="block text-soft">{whenOf(deposit)}</span>
      </span>
      <span className="min-w-52 flex-1">
        <Chip tone={state === "open" ? "sun" : state === "none" ? "plain" : "leaf"}>{STATES[state]}</Chip>
        {deposit.decided_by && <span className="ml-2 text-soft">{deposit.decided_by} 선생님</span>}
        {order && (
          <span className="mt-1 block text-soft">
            {order.number}번 {order.child_name && <Private>{order.child_name}</Private>}, {order.offer}
            {partlyPaid(order) && `, 일부 입금 ${won(leftOf(order))} 남음`}
          </span>
        )}
      </span>
      {can && (
        <span className="min-w-25 text-right phone:w-full phone:empty:hidden phone:*:w-full">
          {state !== "open" && (
            <Button tone="plain" disabled={busy} onClick={release}>
              {order ? "연결 해제" : "다시 확인"}
            </Button>
          )}
        </span>
      )}
    </li>
  );
}
