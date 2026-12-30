import { useState } from "react";
import { type Church, call } from "../api";
import { Icon, type IconName } from "../icons";
import { Actions, Button, Dialog, Loaded, Problem, monthDay, shortDate, useAttempt, useLoad, usePolling, useToast } from "../ui";
import { MyEvent } from "./MyEvent";
import { STEPS } from "./OrderForm";
import { Quantity } from "./Quantity";
import { won } from "./fields";
import { CancelButton, DepositCard, KeepAddress, type Order } from "./order";
import { Sheet } from "./parts";

const LOOK_MS = 15_000;
/** 교회나 앱이 확인하면 화면이 바뀌는 상태. */
const MOVING = ["waiting", "queued", "offered"];

/** 본인 신청. 은행 앱에 다녀와도 같은 주소에서 계좌와 입금 확인을 다시 본다. */
export function MyOrder({ church, receipt }: { church: Church; receipt: string }) {
  const path = `/my-order/${encodeURIComponent(receipt)}`;
  const [load, reload] = useLoad<Order>(path);
  usePolling(() => load.state === "ready" && MOVING.includes(load.data.state) && reload(), LOOK_MS);
  return (
    <Loaded load={load} retry={reload}>
      {(order) =>
        order.event ? (
          <MyEvent church={church} receipt={receipt} path={path} order={order} event={order.event} reload={reload} />
        ) : order.state === "waiting" ? (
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
  const toast = useToast();
  const change = async (quantity: number) => {
    await call("PUT", path, { quantity });
    await reload();
  };
  return (
    <Sheet
      church={church}
      name={order.offer}
      step={[STEPS, STEPS]}
      title="아래 계좌로 보내 주세요"
      note={`신청 ${order.number}번을 접수했습니다. ${shortDate(order.closes_on)}까지 입금해 주세요.`}
      action={<KeepAddress order={order} />}
    >
      <DepositCard order={order} receipt={receipt} />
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
            <CancelButton receipt={receipt} path={path} reload={reload}>
              취소한 신청은 되돌릴 수 없습니다. 이미 입금하셨다면 취소하지 마시고 담당 선생님께 알려 주세요.
            </CancelButton>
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
    </Sheet>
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
