import { useState } from "react";
import { type ClassRoom, type TeacherAccount, call, post } from "../../api";
import { Icon } from "../../icons";
import { Actions, Button, Confirm, Dialog, Field, Loaded, Section, useAction, useLoad, useToast } from "../../ui";

/** 담임은 자기 반 아이의 문서를 고칠 수 있다. */
export function ClassesScreen() {
  const [load, reload] = useLoad<ClassRoom[]>("/classes");
  const [editing, setEditing] = useState<ClassRoom | null>(null);
  const [removing, setRemoving] = useState<ClassRoom | null>(null);
  const [name, setName] = useState("");
  const toast = useToast();
  const { busy, run } = useAction();
  return (
    <div className="w-full max-w-180">
      <Section title="반과 담임" icon="users-round">
        <p className="mb-3 text-soft">아이 문서는 모든 선생님이 보고, 수정은 그 반의 담임과 교역자, 관리자만 할 수 있습니다.</p>
        <Loaded load={load} retry={reload}>
          {(classes) =>
            classes.length === 0 ? (
              <p className="border-t border-line py-5 text-soft">등록된 반이 없습니다.</p>
            ) : (
              <ul className="divide-y divide-line border-t border-line">
                {classes.map((room) => (
                  <li key={room.id} className="flex flex-wrap items-center gap-2 py-3">
                    <span className="min-w-48 flex-1 phone:basis-full">
                      <b className="text-lg">{room.name}</b> <span className="text-soft">{room.students}명</span>
                      <span className="block text-soft">
                        {room.teachers.length > 0 ? `담임 ${room.teachers.map((teacher) => teacher.name).join(", ")}` : "담임 없음"}
                      </span>
                    </span>
                    <Button tone="plain" icon="pencil" onClick={() => setEditing(room)}>
                      수정
                    </Button>
                    {room.students === 0 && (
                      <Button tone="danger" icon="trash-2" onClick={() => setRemoving(room)}>
                        삭제
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )
          }
        </Loaded>
      </Section>
      <Section title="반 추가">
        <form
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await post("/classes", { name });
              await reload();
              toast({ text: "반을 추가했습니다." });
              setName("");
            });
          }}
        >
          <div className="flex-1">
            <Field label="반 이름" placeholder="1학년 사랑반" required maxLength={20} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <Button type="submit" tone="plain" icon="plus" disabled={busy}>
            반 추가
          </Button>
        </form>
      </Section>
      {editing && (
        <Dialog title={`${editing.name} 수정`} onClose={() => setEditing(null)}>
          <EditClass
            room={editing}
            onClose={() => setEditing(null)}
            onSaved={async () => {
              await reload();
              setEditing(null);
              toast({ text: "반 정보를 저장했습니다." });
            }}
          />
        </Dialog>
      )}
      {removing && (
        <Confirm
          title={`${removing.name} 삭제`}
          action="삭제"
          onClose={() => setRemoving(null)}
          onConfirm={async () => {
            await call("DELETE", `/classes/${removing.id}`);
            await reload();
            setRemoving(null);
            toast({ text: "반을 삭제했습니다." });
          }}
        >
          <p>아이가 없는 반입니다. 반 이름과 담임 연결이 삭제됩니다.</p>
        </Confirm>
      )}
    </div>
  );
}

function EditClass({ room, onClose, onSaved }: { room: ClassRoom; onClose: () => void; onSaved: () => Promise<void> }) {
  const [load, reload] = useLoad<TeacherAccount[]>("/teachers");
  const [name, setName] = useState(room.name);
  const [chosen, setChosen] = useState(room.teachers.map((teacher) => teacher.id));
  const { busy, run } = useAction();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          await call("PUT", `/classes/${room.id}`, { name, teacher_ids: chosen });
          await onSaved();
        });
      }}
    >
      <Field label="반 이름" required maxLength={20} value={name} onChange={(e) => setName(e.target.value)} />
      <p className="mt-5 mb-1 font-semibold">담임</p>
      <Loaded load={load} retry={reload}>
        {(teachers) => (
          <ul className="flex flex-wrap gap-2">
            {teachers
              .filter((teacher) => teacher.role !== "tablet")
              .map(({ id, name: teacher }) => (
                <li key={id}>
                  <button
                    type="button"
                    aria-pressed={chosen.includes(id)}
                    className="press inline-flex min-h-11.5 items-center gap-1.5 rounded-full px-4.5 font-semibold inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:inset-ring-button"
                    onClick={() => setChosen(chosen.includes(id) ? chosen.filter((other) => other !== id) : [...chosen, id])}
                  >
                    {chosen.includes(id) && <Icon name="check" className="size-4.5" />}
                    {teacher}
                  </button>
                </li>
              ))}
          </ul>
        )}
      </Loaded>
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
