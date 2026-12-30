import { type ReactNode, useState } from "react";
import { type Student, call, post } from "../../api";
import { matches } from "../../hangul";
import { Icon } from "../../icons";
import { Private, PrivateInput } from "../../privacy";
import { Actions, Button, Dialog, momentOf, useAction, useLoad, useToast } from "../../ui";
import { classOf } from "../child/student";
import { Money, type Order, won } from "./order";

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
      await post(`/orders/applications/${order.number}/${to}`);
      await refresh();
      toast({
        text: to === "cancel" ? "신청을 취소했습니다. 책 수량에서 빠집니다." : "신청을 복구했습니다.",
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
          {order.paid_amount > 0 && <span className="ml-2">{won(order.paid_amount)}</span>}
        </Line>
        {order.phone && <PhoneOf phone={order.phone} />}
        {order.child_name && <StudentOf order={order} />}
      </dl>
      {can && order.child_name && <StudentLink order={order} refresh={refresh} />}
      <Actions>
        {can && order.state === "waiting" && (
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
      {can && order.state === "paid" && <p className="mt-3 text-soft">{RELEASE_FIRST}</p>}
    </>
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
