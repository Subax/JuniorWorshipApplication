import { useState } from "react";
import { type Me, call } from "../../api";
import { Actions, Button, Confirm, Dialog, Field, Problem, useAttempt, useToast } from "../../ui";
import { editsOrders } from "../orders/order";
import type { PlannedEvent } from "./event";

/** 행사의 이름과 날짜 변경, 삭제. 변경은 행사 담당, 삭제는 관리자만 할 수 있다. */
export function ManageEvent({ event, me, refresh }: { event: PlannedEvent; me: Me; refresh: () => Promise<void> }) {
  const [open, setOpen] = useState<"change" | "remove" | null>(null);
  const toast = useToast();
  if (!editsOrders(me)) return null;
  return (
    <div className="mt-1 -ml-3 flex flex-wrap gap-1">
      <Button tone="text" icon="pencil" onClick={() => setOpen("change")}>
        이름과 날짜 변경
      </Button>
      {me.role === "admin" && (
        <Button tone="text" icon="trash-2" className="text-danger" onClick={() => setOpen("remove")}>
          행사 삭제
        </Button>
      )}
      {open === "change" && (
        <Dialog title="행사 이름과 날짜 변경" onClose={() => setOpen(null)}>
          <Change
            event={event}
            onClose={() => setOpen(null)}
            onSaved={async () => {
              await refresh();
              setOpen(null);
              toast({ text: "행사의 이름과 날짜를 변경했습니다." });
            }}
          />
        </Dialog>
      )}
      {open === "remove" && (
        <Confirm
          title={`${event.name} 삭제`}
          action="행사 삭제"
          onClose={() => setOpen(null)}
          onConfirm={async () => {
            await call("DELETE", `/events/${event.id}`);
            location.hash = "#/events";
            await refresh();
            toast({ text: "행사를 삭제했습니다." });
          }}
        >
          <p>할 일, 신청 양식, 영수증, 후기가 함께 사라지고 되돌릴 수 없습니다. 구글 드라이브의 폴더와 문서는 그대로 남습니다.</p>
          <p className="mt-2 text-soft">신청 기록이 있는 행사는 삭제할 수 없습니다.</p>
        </Confirm>
      )}
    </div>
  );
}

function Change({ event, onSaved, onClose }: { event: PlannedEvent; onSaved: () => Promise<void>; onClose: () => void }) {
  const [name, setName] = useState(event.name);
  const [heldOn, setHeldOn] = useState(event.held_on);
  const { busy, problem, submit } = useAttempt();
  const moved = heldOn !== event.held_on;
  const changed = moved || name.trim() !== event.name;
  // 끝나는 날은 신청 양식을 저장했거나 캘린더의 여러 날 일정에서 시작한 행사에만 있다.
  const notes = [
    moved && (event.ends_on ? "끝나는 날, 식사 날짜, 식사 인원 마감, 남은 할 일도 같은 날수만큼 옮깁니다." : "남은 할 일의 마감일도 같은 날수만큼 옮깁니다."),
    moved && event.ends_on && "신청을 받는 행사이면 신청 마감일은 그대로 둡니다. 새 시작일보다 늦으면 시작일로 당깁니다.",
    event.ends_on && "승인한 공지가 있으면 승인이 해제됩니다. 바뀐 내용을 확인하고 다시 승인해 주세요.",
    moved && event.ends_on && "이미 신청한 보호자가 있으면 바뀐 날짜를 직접 알려 주세요.",
    event.folder_id && "드라이브 폴더의 이름은 바뀌지 않습니다.",
  ].filter(Boolean);
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await call("PUT", `/events/${event.id}`, { name: name.trim(), held_on: heldOn });
        await onSaved();
      })}
    >
      <Field label="행사 이름" required maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      <Field label="시작하는 날짜" type="date" required value={heldOn} onChange={(e) => setHeldOn(e.target.value)} />
      {changed && notes.length > 0 && (
        <ul className="list-disc space-y-1 rounded-2xl bg-paper py-4 pr-4 pl-9 leading-snug">
          {notes.map((note) => (
            <li key={`${note}`}>{note}</li>
          ))}
        </ul>
      )}
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy || !changed}>
          저장
        </Button>
      </Actions>
    </form>
  );
}
