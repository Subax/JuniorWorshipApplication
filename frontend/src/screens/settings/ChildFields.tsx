import { useState } from "react";
import { call, post } from "../../api";
import { Actions, Bar, Button, Choices, Dialog, Field, Loaded, Problem, Section, useAction, useAttempt, useLoad, useToast } from "../../ui";
import type { CustomField } from "../child/form";

const KINDS: { value: CustomField["kind"]; label: string }[] = [
  { value: "text", label: "글" },
  { value: "date", label: "날짜" },
  { value: "choice", label: "보기에서 선택" },
];

export function ChildFields() {
  const [load, reload] = useLoad<CustomField[]>("/child-fields");
  const [open, setOpen] = useState<CustomField | "new" | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const hide = (field: CustomField, hidden: boolean) =>
    run(async () => {
      await call("PUT", `/child-fields/${field.id}`, { name: field.name, choices: field.choices, hidden });
      await reload();
      toast({
        text: hidden ? `${field.name} 칸을 숨겼습니다. 적은 내용은 남아 있습니다.` : `${field.name} 칸이 다시 나옵니다.`,
        undo: () => void hide(field, !hidden),
      });
    });
  const rows = (fields: CustomField[]) => (
    <ul className="divide-y divide-line border-y border-line">
      {fields.map((field) => (
        <li key={field.id} className="flex flex-wrap items-center gap-2 py-2.5">
          <span className="min-w-48 flex-1 leading-snug">
            <b className="font-semibold">{field.name}</b>
            <span className="block text-soft">
              {KINDS.find((kind) => kind.value === field.kind)!.label}
              {field.kind === "choice" && `: ${field.choices.join(", ")}`}
            </span>
          </span>
          <Button tone="plain" icon="pencil" onClick={() => setOpen(field)}>
            수정
          </Button>
          <Button tone="text" icon={field.hidden ? "eye" : "eye-off"} disabled={busy} onClick={() => hide(field, !field.hidden)}>
            {field.hidden ? "다시 보이기" : "숨기기"}
          </Button>
        </li>
      ))}
    </ul>
  );
  return (
    <Loaded load={load} retry={reload}>
      {(fields) => {
        const shown = fields.filter((field) => !field.hidden);
        const hidden = fields.filter((field) => field.hidden);
        return (
          <>
            <div className="w-full max-w-184">
              <Section title="추가한 칸" icon="file-text">
                <p className="mb-3 text-soft">
                  생일, 보호자, 알레르기 같은 기본 칸은 이미 있습니다. 여기에서 추가한 칸은 모든 아이 문서의 '추가 정보'에 나옵니다. 꼭 필요한 칸만 추가합니다.
                </p>
                {shown.length > 0 ? rows(shown) : <p className="border-y border-line py-5 text-soft">추가한 칸이 없습니다.</p>}
              </Section>
              {hidden.length > 0 && <Section title="숨긴 칸">{rows(hidden)}</Section>}
            </div>
            <Bar title="아이 문서에 칸을 추가합니다" note="예: 좋아하는 간식, 형제 반, 여름캠프 참가">
              <Button icon="plus" onClick={() => setOpen("new")}>
                칸 추가
              </Button>
            </Bar>
            {open && (
              <Dialog title={open === "new" ? "칸 추가" : `${open.name} 수정`} onClose={() => setOpen(null)}>
                <EditField
                  field={open === "new" ? null : open}
                  onClose={() => setOpen(null)}
                  onSaved={async () => {
                    await reload();
                    setOpen(null);
                    toast({ text: "아이 문서 양식을 저장했습니다." });
                  }}
                />
              </Dialog>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

function EditField({ field, onSaved, onClose }: { field: CustomField | null; onSaved: () => Promise<void>; onClose: () => void }) {
  const [name, setName] = useState(field?.name ?? "");
  const [kind, setKind] = useState(field?.kind ?? "text");
  const [choices, setChoices] = useState(field?.choices.join(", ") ?? "");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        const body = { name, choices: kind === "choice" ? choices.split(",").map((each) => each.trim()).filter(Boolean) : [], hidden: field?.hidden ?? false };
        if (field) await call("PUT", `/child-fields/${field.id}`, body);
        else await post("/child-fields", { ...body, kind });
        await onSaved();
      })}
    >
      <Field label="칸 이름" required maxLength={20} autoComplete="off" value={name} onChange={(event) => setName(event.target.value)} />
      {/* 이미 적은 내용이 어긋나지 않도록 만든 뒤에는 종류를 바꾸지 않는다. */}
      {field ? null : <Choices label="적는 방법" options={KINDS} value={kind} onChange={setKind} />}
      {kind === "choice" && (
        <Field
          label="보기"
          hint="쉼표로 나누어 적습니다. 예: 참가, 불참, 미정"
          required
          autoComplete="off"
          value={choices}
          onChange={(event) => setChoices(event.target.value)}
        />
      )}
      <Problem>{problem}</Problem>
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
