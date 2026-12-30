import { type ReactNode, useState } from "react";
import { call } from "../api";
import { useCopy } from "../copy";
import { Icon } from "../icons";
import type { Meal } from "../meals";
import { Actions, Button, Dialog, Problem, useAttempt } from "../ui";
import { won } from "./fields";
import { dropOrder, keptOrders } from "./kept";
import { CopyRow, Next } from "./parts";

export interface Order {
  number: number;
  quantity: number;
  amount: number;
  /** received, queued, offered는 행사 신청에만 있다: 입금 없는 확정, 대기, 자리 안내. */
  state: "waiting" | "paid" | "cancelled" | "received" | "queued" | "offered";
  offer: string;
  price: number;
  closes_on: string;
  can_change: boolean;
  /** 신청 금액보다 적게 입금되어 아직 확정되지 않았다. */
  partly_paid: boolean;
  /** 입금 전에만 있다. */
  account: { bank: string; number: string; holder: string } | null;
  /** 행사 신청에만 있다. */
  event: {
    starts_on: string;
    ends_on: string;
    place: string;
    gathering: string;
    supplies: string;
    waiting_number: number | null;
    /** 자리 안내에 답할 기한. */
    answer_by: string | null;
    meals: (Meal & { chosen: boolean })[];
    meals_lock_at: string | null;
    can_change_meals: boolean;
  } | null;
}

/** 은행 앱에 옮겨 적을 계좌, 금액, 입금자명. */
export function DepositCard({ order, receipt }: { order: Order; receipt: string }) {
  const depositName = keptOrders().find((each) => each.receipt === receipt)?.deposit_name;
  return (
    <>
      <div className="divide-y divide-line overflow-hidden rounded-3xl bg-white shadow-[0_0_0_1px_var(--color-line),var(--shadow-lift)]">
        {order.account ? (
          <CopyRow label={`${order.account.bank}, 예금주 ${order.account.holder}`} value={order.account.number} what="계좌번호를" />
        ) : (
          <p className="p-5">입금 계좌는 담당 선생님께 문의해 주세요.</p>
        )}
        {order.partly_paid ? (
          <p className="px-5 py-3.5 leading-snug">
            <span className="block text-base text-soft">보낼 금액</span>
            <b className="text-xl font-bold">신청 금액 {won(order.amount)}에서 이미 보내신 금액을 뺀 나머지</b>
          </p>
        ) : (
          <CopyRow label="보낼 금액" value={won(order.amount)} copied={`${order.amount}`} what="금액을" />
        )}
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
    </>
  );
}

/** 입금을 기다리는 신청의 제목과 설명. */
export const waitingTitle = ({ partly_paid }: Order) => (partly_paid ? "나머지 금액을 보내 주세요" : "아래 계좌로 보내 주세요");

/** 입금이 어디까지 확인되었는지. next는 확인된 뒤의 변화. */
export const DepositState = ({ order: { partly_paid }, next }: { order: Order; next: string }) => (
  <p className="flex items-center gap-3 leading-snug">
    <Icon name="clock" className="size-7 text-button" />
    <span>
      <b className="font-semibold">{partly_paid ? "입금의 일부만 확인되었습니다" : "입금 확인 전"}</b>
      <span className="block text-base text-soft">
        {partly_paid ? "나머지가 확인되면" : "확인되면"} {next} 하루가 지나도 그대로이면 담당 선생님께 알려 주세요.
      </span>
    </span>
  </p>
);

/** 이 화면을 나중에 다시 열 수 있게 주소를 남긴다. */
export function KeepAddress({ order }: { order: Order }) {
  const copy = useCopy();
  const keep = async () => {
    const title = `${order.offer} 신청 ${order.number}번`;
    if (!navigator.share) return copy(location.href, "신청 확인 주소를");
    // 공유 창을 그냥 닫은 것은 실패가 아니다.
    await navigator.share({ title, url: location.href }).catch(() => undefined);
  };
  return (
    <Next type="button" icon="link" onClick={keep}>
      신청 확인 주소 저장
    </Next>
  );
}

/** 취소는 되돌릴 수 없어 한 번 더 묻는다. children은 이 신청에만 필요한 설명. */
export function CancelButton({ receipt, path, reload, children }: { receipt: string; path: string; reload: () => Promise<void>; children: ReactNode }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button tone="plain" className="flex-1" onClick={() => setAsking(true)}>
        신청 취소
      </Button>
      {asking && (
        <Dialog title="신청을 취소할까요?" onClose={() => setAsking(false)}>
          <Cancel
            onClose={() => setAsking(false)}
            onCancel={async () => {
              await call("DELETE", path);
              dropOrder(receipt);
              await reload();
            }}
          >
            {children}
          </Cancel>
        </Dialog>
      )}
    </>
  );
}

/** '취소' 단추가 둘로 보이지 않도록 그만두는 쪽을 '신청 유지'로 적는다. */
function Cancel({ onCancel, onClose, children }: { onCancel: () => Promise<void>; onClose: () => void; children: ReactNode }) {
  const { busy, problem, attempt } = useAttempt();
  return (
    <>
      <p>{children}</p>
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
