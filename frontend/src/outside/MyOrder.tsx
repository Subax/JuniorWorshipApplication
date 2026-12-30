import { useState } from "react";
import { type Church, call } from "../api";
import { useCopy } from "../copy";
import { Icon, type IconName } from "../icons";
import { Actions, Button, Dialog, Loaded, Problem, monthDay, shortDate, useAttempt, useLoad, usePolling, useToast } from "../ui";
import { STEPS, won } from "./OrderForm";
import { Quantity } from "./Quantity";
import { dropOrder, keptOrders } from "./kept";
import { CopyRow, Next, Sheet } from "./parts";

interface Order {
  number: number;
  quantity: number;
  amount: number;
  state: "waiting" | "paid" | "cancelled";
  offer: string;
  price: number;
  closes_on: string;
  can_change: boolean;
  /** 입금 전에만 있다. */
  account: { bank: string; number: string; holder: string } | null;
}
const LOOK_MS = 15_000;

/** 본인 신청. 은행 앱에 다녀와도 같은 주소에서 계좌와 입금 확인을 다시 본다. */
export function MyOrder({ church, receipt }: { church: Church; receipt: string }) {
  const path = `/my-order/${encodeURIComponent(receipt)}`;
  const [load, reload] = useLoad<Order>(path);
  usePolling(() => load.state === "ready" && load.data.state === "waiting" && reload(), LOOK_MS);
  return (
    <Loaded load={load} retry={reload}>
      {(order) =>
        order.state === "waiting" ? (
          <Waiting church={church} receipt={receipt} path={path} order={order} reload={reload} />
        ) : order.state === "paid" ? (
          <Ended church={church} order={order} icon="circle-check" title="입금이 확인되었습니다">
            책이 준비되면 교회에서 전해 드립니다. 감사합니다.
          </Ended>
        ) : (
          <Ended church={church} order={order} icon="x" title="취소된 신청입니다">
            다시 신청하시려면 단톡방의 신청 링크를 열어 주세요.
          </Ended>
        )
      }
    </Loaded>
  );
}

function Ended({ church, order, icon, title, children }: { church: Church; order: Order; icon: IconName; title: string; children: string }) {
  return (
    <Sheet church={church} name={order.offer} title={title}>
      <p>{children}</p>
      <p className="mt-6 flex items-center gap-3 rounded-3xl bg-white p-5 leading-snug shadow-[0_0_0_1px_var(--color-line)]">
        <Icon name={icon} className="size-8 text-button" />
        <span>
          <b className="font-semibold">신청 {order.number}번</b>
          <span className="block text-soft">
            {order.quantity}권, {won(order.amount)}
          </span>
        </span>
      </p>
    </Sheet>
  );
}

function Waiting({ church, receipt, path, order, reload }: { church: Church; receipt: string; path: string; order: Order; reload: () => Promise<void> }) {
  const [changing, setChanging] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const toast = useToast();
  const copy = useCopy();
  const depositName = keptOrders().find((each) => each.receipt === receipt)?.deposit_name;
  const change = async (quantity: number) => {
    await call("PUT", path, { quantity });
    await reload();
  };
  const keepAddress = async () => {
    const title = `${order.offer} 신청 ${order.number}번`;
    if (!navigator.share) return copy(location.href, "신청 확인 주소를");
    // 공유 창을 그냥 닫은 것은 실패가 아니다.
    await navigator.share({ title, url: location.href }).catch(() => undefined);
  };

  return (
    <Sheet
      church={church}
      name={order.offer}
      step={[STEPS, STEPS]}
      title="아래 계좌로 보내 주세요"
      note={`신청 ${order.number}번을 접수했습니다. ${shortDate(order.closes_on)}까지 입금해 주세요.`}
      action={
        <Next type="button" icon="link" onClick={keepAddress}>
          신청 확인 주소 저장
        </Next>
      }
    >
      <div className="divide-y divide-line overflow-hidden rounded-3xl bg-white shadow-[0_0_0_1px_var(--color-line),var(--shadow-lift)]">
        {order.account ? (
          <CopyRow label={`${order.account.bank}, 예금주 ${order.account.holder}`} value={order.account.number} what="계좌번호를" />
        ) : (
          <p className="p-5">입금 계좌는 담당 선생님께 문의해 주세요.</p>
        )}
        <CopyRow label="보낼 금액" value={won(order.amount)} copied={`${order.amount}`} what="금액을" />
        {depositName ? (
          <CopyRow strong label="입금자명 (뒤의 숫자는 신청 번호)" value={depositName} what="입금자명을" />
        ) : (
          <p className="bg-sun px-5 py-3.5 leading-snug">
            <span className="block text-base text-sun-ink">입금자명</span>
            <b className="text-xl font-bold">아이 이름 뒤에 {order.number}</b>
            <span className="block text-base text-sun-ink">예: 김노을 어린이는 노을{order.number}</span>
          </p>
        )}
      </div>
      <p className="mt-3 px-1 leading-snug">입금자명을 번호까지 그대로 적어야 누구의 입금인지 앱이 바로 확인합니다.</p>
      <section className="mt-6 rounded-3xl bg-white p-5 shadow-[0_0_0_1px_var(--color-line)]">
        <p className="flex items-center gap-3 leading-snug">
          <Icon name="clock" className="size-7 text-button" />
          <span>
            <b className="font-semibold">입금 확인 전</b>
            <span className="block text-base text-soft">확인되면 이 화면이 바뀝니다. 하루가 지나도 그대로이면 담당 선생님께 알려 주세요.</span>
          </span>
        </p>
        {order.can_change ? (
          <div className="mt-4 flex gap-2">
            <Button tone="plain" className="flex-1" onClick={() => setChanging(true)}>
              권수 변경
            </Button>
            <Button tone="plain" className="flex-1" onClick={() => setCancelling(true)}>
              신청 취소
            </Button>
          </div>
        ) : (
          <p className="mt-4 text-base text-soft">{monthDay(order.closes_on)}에 마감되어 변경과 취소는 담당 선생님께 문의해 주세요.</p>
        )}
      </section>
      <p className="mt-4 px-1 leading-snug text-soft">신청 확인 주소를 저장해 두면 나중에도 이 화면을 다시 열 수 있습니다.</p>
      {changing && (
        <Dialog title="권수 변경" onClose={() => setChanging(false)}>
          <ChangeQuantity
            order={order}
            onClose={() => setChanging(false)}
            onSave={async (quantity) => {
              await change(quantity);
              setChanging(false);
              toast({ text: `${quantity}권으로 변경했습니다.`, undo: () => void change(order.quantity) });
            }}
          />
        </Dialog>
      )}
      {cancelling && (
        <Dialog title="신청을 취소할까요?" onClose={() => setCancelling(false)}>
          <Cancel
            onClose={() => setCancelling(false)}
            onCancel={async () => {
              await call("DELETE", path);
              dropOrder(receipt);
              await reload();
            }}
          />
        </Dialog>
      )}
    </Sheet>
  );
}

/** '취소' 단추가 둘로 보이지 않도록 그만두는 쪽을 '신청 유지'로 적는다. */
function Cancel({ onCancel, onClose }: { onCancel: () => Promise<void>; onClose: () => void }) {
  const { busy, problem, attempt } = useAttempt();
  return (
    <>
      <p>취소한 신청은 되돌릴 수 없습니다. 이미 입금하셨다면 취소하지 마시고 담당 선생님께 알려 주세요.</p>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" autoFocus onClick={onClose}>
          신청 유지
        </Button>
        <Button tone="danger" disabled={busy} onClick={() => attempt(onCancel)}>
          신청 취소
        </Button>
      </Actions>
    </>
  );
}

function ChangeQuantity({ order, onSave, onClose }: { order: Order; onSave: (quantity: number) => Promise<void>; onClose: () => void }) {
  const [quantity, setQuantity] = useState(order.quantity);
  const { busy, problem, attempt } = useAttempt();
  return (
    <>
      <Quantity value={quantity} onChange={setQuantity} />
      <p className="mt-4 text-lg">
        보낼 금액은 <b className="font-bold">{won(quantity * order.price)}</b>입니다. 이미 입금하셨다면 변경하지 마시고 담당 선생님께 알려 주세요.
      </p>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
        <Button disabled={busy || quantity === order.quantity} onClick={() => attempt(() => onSave(quantity))}>
          변경
        </Button>
      </Actions>
    </>
  );
}
