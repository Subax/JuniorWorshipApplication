import { type ReactNode, useState } from "react";
import { type Student, call, post } from "../../api";
import { matches } from "../../hangul";
import { Icon } from "../../icons";
import { Private, PrivateInput } from "../../privacy";
import { Actions, Button, Dialog, Field, Problem, momentOf, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { classOf } from "../child/student";
import { Money, type Order, partlyPaid, won } from "./order";

const SHOWN = 6;
export const dashed = (phone: string) => `${phone.slice(0, 3)}-${phone.slice(3, -4)}-${phone.slice(-4)}`;

/** 신청 한 건: 연락처, 학생 연결, 취소와 복구. */
export function OrderDialog({ order, can, refresh, onClose }: { order: Order; can: boolean; refresh: () => Promise<void>; onClose: () => void }) {
  return (
    <Dialog title={`신청 ${order.number}번`} onClose={onClose}>
      <Body order={order} can={can} refresh={refresh} onClose={onClose} />
    </Dialog>
  );
}

function Body({ order, can, refresh, onClose }: Parameters<typeof OrderDialog>[0]) {
  const { busy, run } = useAction();
  const toast = useToast();
  const turn = (to: "cancel" | "restore", undo = true) =>
    run(async () => {
      const { note } = await post<{ note?: string | null }>(`/orders/applications/${order.number}/${to}`);
      await refresh();
      toast({
        text: to === "cancel" ? "신청을 취소했습니다. 책 수량에서 빠집니다." : (note ?? "신청을 복구했습니다."),
        undo: undo ? () => void turn(to === "cancel" ? "restore" : "cancel", false) : undefined,
      });
    });
  return (
    <>
      <dl className="divide-y divide-line border-y border-line">
        <Line name="아이">
          {order.child_name ? (
            <>
              <Private>{order.child_name}</Private> <span className="font-normal text-soft">{order.grade}학년</span>
            </>
          ) : (
            "보관 기한이 지나 삭제했습니다."
          )}
        </Line>
        <Line name="신청">
          {order.quantity}권, {won(order.amount)}
          <span className="block font-normal text-soft">{momentOf(order.ordered_at)}</span>
        </Line>
        <Line name="입금">
          <Money order={order} />
          {order.paid_amount > 0 && <span className="block font-normal text-soft">{won(order.paid_amount)} 입금</span>}
        </Line>
        {order.phone && <PhoneOf phone={order.phone} />}
        {order.child_name && <StudentOf order={order} />}
      </dl>
      {can && <ShortPaid order={order} refresh={refresh} />}
      {can && order.child_name && <StudentLink order={order} refresh={refresh} />}
      <Actions>
        {can && order.state === "waiting" && !partlyPaid(order) && (
          <Button tone="plain" disabled={busy} onClick={() => turn("cancel")}>
            신청 취소
          </Button>
        )}
        {can && order.state === "cancelled" && (
          <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => turn("restore")}>
            신청 복구
          </Button>
        )}
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
      </Actions>
      {can && order.state !== "cancelled" && order.paid_amount > 0 && <p className="mt-3 text-soft">{RELEASE_FIRST}</p>}
    </>
  );
}

/** 금액보다 적게 입금한 신청. 나머지가 들어오면 앱이 확정하고, 선생님은 이유를 적고 먼저 확정할 수 있다. */
export function ShortPaid({ order, refresh }: { order: Pick<Order, "number" | "state" | "amount" | "paid_amount" | "short_reason">; refresh: () => Promise<void> }) {
  const [writing, setWriting] = useState(false);
  const [reason, setReason] = useState("");
  const { busy, problem, attempt, submit } = useAttempt();
  const toast = useToast();
  const path = `/orders/applications/${order.number}/confirm`;
  const confirm = async (why: string) => {
    await post(path, { reason: why });
    await refresh();
  };
  const undo = async () => {
    await call("DELETE", path);
    await refresh();
  };
  if (order.short_reason !== null)
    return (
      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper p-4 leading-snug">
        <p className="min-w-52 flex-1">
          <b className="block font-semibold">부족한 금액을 확인하고 직접 확정했습니다</b>
          <span className="text-soft">이유: {order.short_reason}</span>
        </p>
        <Button
          tone="plain"
          icon="undo-2"
          disabled={busy}
          onClick={() =>
            void attempt(async () => {
              const why = order.short_reason!;
              await undo();
              toast({ text: "직접 확정을 취소했습니다.", undo: () => void attempt(() => confirm(why)) });
            })
          }
        >
          확정 취소
        </Button>
        <Problem>{problem}</Problem>
      </div>
    );
  if (!partlyPaid(order)) return null;
  return (
    <div className="mt-4 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
      <p>
        <b className="block font-semibold">
          {won(order.paid_amount)}만 입금되어 아직 확정하지 않았습니다
        </b>
        남은 {won(order.amount - order.paid_amount)}이 입금되면 확정하고 보호자에게 안내합니다.
      </p>
      {writing ? (
        <form
          className="mt-3 rounded-xl bg-white p-4 text-ink"
          onSubmit={submit(async () => {
            await confirm(reason);
            setWriting(false);
            toast({ text: "신청을 직접 확정했습니다.", undo: () => void attempt(undo) });
          })}
        >
          <Field
            label="직접 확정하는 이유"
            placeholder="예: 나머지는 현금으로 받음"
            hint="신청 화면에 기록으로 남습니다. 이름은 적지 않습니다."
            required
            autoFocus
            maxLength={100}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <Problem>{problem}</Problem>
          <Actions>
            <Button tone="plain" onClick={() => setWriting(false)}>
              취소
            </Button>
            <Button type="submit" disabled={busy || !reason.trim()}>
              확정
            </Button>
          </Actions>
        </form>
      ) : (
        <Button tone="plain" icon="check" className="mt-3" onClick={() => setWriting(true)}>
          직접 확정
        </Button>
      )}
    </div>
  );
}

/** 입금이 연결된 신청은 바로 취소할 수 없다. */
export const RELEASE_FIRST = "취소하려면 '입금 확인'의 전체 내역에서 입금 연결을 먼저 해제합니다.";

export const PhoneOf = ({ phone }: { phone: string }) => (
  <Line name="보호자">
    <Private>
      <a href={`tel:${phone}`} className="-my-2 inline-flex min-h-11 items-center font-semibold text-button underline underline-offset-4">
        {dashed(phone)}
      </a>
    </Private>
  </Line>
);

/** 신청한 아이와 학생 명단의 연결. 책과 행사의 신청이 함께 쓴다. */
type Linked = Pick<Order, "number" | "student_id" | "student" | "class_name" | "suggestion">;

export const StudentOf = ({ order }: { order: Linked }) => (
  <Line name="학생 명단">
    {order.student ? (
      <>
        <Private>{order.student}</Private> <span className="font-normal text-soft">{order.class_name ?? "반 미정"}</span>
      </>
    ) : order.suggestion ? (
      <>
        <Private>{order.suggestion.name}</Private> <span className="font-normal text-soft">{classOf(order.suggestion)}, 연결 전</span>
      </>
    ) : (
      <span className="font-normal text-soft">연결한 학생 없음</span>
    )}
  </Line>
);

export function StudentLink({ order, refresh }: { order: Linked; refresh: () => Promise<void> }) {
  const [picking, setPicking] = useState(false);
  const { busy, run } = useAction();
  const toast = useToast();
  const link = (student_id: number | null, undo = true) =>
    run(async () => {
      await call("PUT", `/orders/applications/${order.number}/student`, { student_id });
      await refresh();
      setPicking(false);
      toast({
        text: student_id === null ? "학생 연결을 해제했습니다." : "학생과 연결했습니다.",
        undo: undo ? () => void link(order.student_id, false) : undefined,
      });
    });
  return (
    <>
      <div className="mt-4 flex flex-wrap gap-2">
        {order.student_id !== null ? (
          <Button tone="plain" icon="unplug" disabled={busy} onClick={() => link(null)}>
            학생 연결 해제
          </Button>
        ) : (
          <>
            {order.suggestion && (
              <Button tone="plain" icon="link" disabled={busy} onClick={() => link(order.suggestion!.id)}>
                이 학생과 연결
              </Button>
            )}
            <Button tone="plain" icon="search" aria-expanded={picking} onClick={() => setPicking(!picking)}>
              {order.suggestion ? "다른 학생 선택" : "학생 선택"}
            </Button>
          </>
        )}
      </div>
      {picking && <PickStudent busy={busy} onPick={(id) => link(id)} />}
    </>
  );
}

export const Line = ({ name, children }: { name: string; children: ReactNode }) => (
  <div className="flex min-h-13 items-center gap-4 py-2 leading-snug">
    <dt className="w-20 shrink-0 text-soft">{name}</dt>
    <dd className="min-w-0 flex-1 font-semibold">{children}</dd>
  </div>
);

function PickStudent({ busy, onPick }: { busy: boolean; onPick: (id: number) => void }) {
  const [load] = useLoad<Student[]>("/students");
  const [text, setText] = useState("");
  const found = load.state === "ready" && text.trim() ? load.data.filter((student) => matches(student.name, text)).slice(0, SHOWN) : [];
  return (
    <div className="mt-3">
      <PrivateInput aria-label="학생 이름 찾기" placeholder="학생 이름을 적어 주세요" autoFocus value={text} onChange={(event) => setText(event.target.value)} />
      <ul className="mt-1">
        {found.map((student) => (
          <li key={student.id}>
            <button type="button" disabled={busy} className="press flex min-h-12 w-full items-center gap-3 rounded-xl px-3 text-left hover:bg-leaf" onClick={() => onPick(student.id)}>
              <Icon name="user-round" className="size-5.5 text-button" />
              <b className="font-semibold">
                <Private>{student.name}</Private>
              </b>
              <span className="text-soft">{classOf(student)}</span>
            </button>
          </li>
        ))}
      </ul>
      {load.state === "ready" && text.trim() && found.length === 0 && <p className="px-3 py-2 text-soft">찾는 학생이 없습니다.</p>}
      {load.state === "failed" && <p className="px-3 py-2 text-danger">{load.message}</p>}
    </div>
  );
}
