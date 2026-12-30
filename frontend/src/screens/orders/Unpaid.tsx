import { useState } from "react";
import { post } from "../../api";
import { Private } from "../../privacy";
import { Actions, Button, Dialog, Pill, momentOf, useAction, useToast } from "../../ui";
import { dashed } from "./OrderDialog";
import type { Order, Sign } from "./order";

type Row = Pick<Order, "number" | "child_name" | "grade" | "phone" | "ordered_at" | "signs">;

const SIGNS: Record<Sign, string> = { same_phone: "같은 번호로 여러 건", together: "짧은 시간에 몰림", late: "입금 기한 지남" };
const KEYS = Object.keys(SIGNS) as Sign[];

/** 입금이 없는 신청 중 한꺼번에 살펴볼 것. 장난 신청인지는 사람이 판단하고, 앱이 저절로 취소하지 않는다. */
export function UnpaidCheck({ orders, refresh }: { orders: Row[]; refresh: () => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const toast = useToast();
  const { run } = useAction();
  // 취소하면 이 상자가 사라질 수 있으므로, 실행 취소는 창 밖의 알림에 둔다.
  const cancel = async (numbers: number[]) => {
    const { cancelled } = await post<{ cancelled: number[] }>("/orders/applications/cancel", { numbers });
    await refresh();
    setOpen(false);
    const kept = numbers.length - cancelled.length;
    toast({
      text: `신청 ${cancelled.length}건을 취소했습니다.${kept > 0 ? ` ${kept}건은 그사이 입금되거나 취소되어 그대로 두었습니다.` : ""}`,
      undo: cancelled.length > 0 ? () => void run(() => restore(cancelled)) : undefined,
    });
  };
  const restore = async (numbers: number[]) => {
    const { notes } = await post<{ notes: string[] }>("/orders/applications/restore", { numbers });
    await refresh();
    toast({ text: notes.length === 0 ? `신청 ${numbers.length}건을 복구했습니다.` : `${numbers.length}건 중 ${notes.length}건은 원래 자리로 복구하지 못했습니다. ${notes[0]}` });
  };
  const found = orders.filter((order) => order.signs.length > 0);
  if (found.length === 0) return null;
  return (
    <div className="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper p-4">
      <p className="min-w-52 flex-1 leading-snug">
        <b className="block font-semibold">입금이 없는 신청 {found.length}건을 살펴봐 주세요</b>
        <span className="text-soft">{KEYS.map((key) => [key, found.filter(({ signs }) => signs.includes(key)).length] as const).filter(([, count]) => count > 0).map(([key, count]) => `${SIGNS[key]} ${count}건`).join(", ")}</span>
      </p>
      <Button tone="plain" icon="list-checks" onClick={() => setOpen(true)}>
        신청 확인
      </Button>
      {open && (
        <Dialog title="입금이 없는 신청" wide onClose={() => setOpen(false)}>
          <Choose found={found} onCancel={cancel} onClose={() => setOpen(false)} />
        </Dialog>
      )}
    </div>
  );
}

function Choose({ found, onCancel, onClose }: { found: Row[]; onCancel: (numbers: number[]) => Promise<void>; onClose: () => void }) {
  const kinds = KEYS.filter((key) => found.some(({ signs }) => signs.includes(key)));
  const [picked, setKind] = useState(kinds[0]!);
  const kind = kinds.includes(picked) ? picked : kinds[0]!;
  const [chosen, setChosen] = useState<number[]>([]);
  const { busy, run } = useAction();
  const shown = found.filter(({ signs }) => signs.includes(kind));
  const every = shown.every(({ number }) => chosen.includes(number));
  return (
    <>
      <p className="leading-snug">링크를 공유한 직후에는 실제 가정의 신청도 몰릴 수 있습니다. 모르는 이름이면 전화로 확인한 뒤 취소해 주세요.</p>
      {kinds.length > 1 && (
        <div role="group" aria-label="살펴볼 이유" className="mt-4 flex flex-wrap gap-2">
          {kinds.map((key) => (
            <Pill
              key={key}
              pressed={kind === key}
              onClick={() => {
                setKind(key);
                setChosen([]);
              }}
            >
              {SIGNS[key]}
            </Pill>
          ))}
        </div>
      )}
      <div className="mt-3 flex items-center justify-between gap-3">
        <h3 className="font-semibold">
          {SIGNS[kind]} {shown.length}건
        </h3>
        <Button tone="text" className="-mr-3" onClick={() => setChosen(every ? [] : shown.map(({ number }) => number))}>
          {every ? "모두 선택 해제" : "모두 선택"}
        </Button>
      </div>
      <ul className="max-h-[42dvh] divide-y divide-line overflow-y-auto border-y border-line">
        {shown.map((order) => (
          <li key={order.number}>
            <label className="flex min-h-14 items-center gap-3 px-1 py-2 leading-snug hover:bg-paper">
              <input
                type="checkbox"
                className="size-6 shrink-0 accent-button"
                checked={chosen.includes(order.number)}
                onChange={(event) => setChosen((now) => (event.target.checked ? [...now, order.number] : now.filter((number) => number !== order.number)))}
              />
              <span className="min-w-0 flex-1">
                <b className="font-semibold">{order.child_name ? <Private>{order.child_name}</Private> : "삭제한 이름"}</b>{" "}
                <span className="text-soft">
                  {order.grade !== null && `${order.grade}학년, `}신청 {order.number}번
                </span>
                <span className="block text-soft">
                  {momentOf(order.ordered_at)}
                  {order.phone && (
                    <>
                      , <span className="whitespace-nowrap"><Private>{dashed(order.phone)}</Private></span>
                    </>
                  )}
                </span>
              </span>
            </label>
          </li>
        ))}
      </ul>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
        <Button tone="danger" disabled={busy || chosen.length === 0} onClick={() => run(() => onCancel(chosen))}>
          {chosen.length > 0 ? `${chosen.length}건 취소` : "신청 취소"}
        </Button>
      </Actions>
    </>
  );
}
