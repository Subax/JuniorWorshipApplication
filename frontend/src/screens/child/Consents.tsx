import { useState } from "react";
import { type Me, type Student, call, post } from "../../api";
import { PICTURES_NEEDED, PicturePad } from "../../pictures";
import { useNameFor } from "../../privacy";
import { Icon } from "../../icons";
import { Button, Confirm, Field, LinkButton, Section, plainDate, todayInKorea, useAction, useToast } from "../../ui";

const CONSENTS = [
  {
    kind: "photo",
    label: "활동 사진 분류와 보호자 공유",
    signedOn: (s: Student) => s.photo_consent,
    lost: "사진 분류 기록과 보호자 앨범",
  },
  { kind: "face", label: "태블릿 얼굴 인증", signedOn: (s: Student) => s.face_consent, lost: "얼굴 인증 등록" },
];

/** 동의서, 얼굴, 그림 비밀번호. 담임이 아닌 선생님도 모든 아이의 것을 관리한다. */
export function Consents({ student, me, onChanged }: { student: Student; me: Me; onChanged: () => Promise<void> }) {
  const toast = useToast();
  const { busy, run } = useAction();

  const register = (file: File) =>
    run(async () => {
      const body = new FormData();
      body.append("photo", file);
      await post(`/students/${student.id}/face`, body);
      await onChanged();
      toast({ text: "얼굴을 등록했습니다." });
    });

  return (
    <Section title="동의와 인증" icon="shield-check">
      <ul className="divide-y divide-line border-y border-line">
        {CONSENTS.map((consent) => (
          <ConsentRow key={consent.kind} student={student} me={me} consent={consent} onChanged={onChanged} />
        ))}
        {(student.photo_consent || student.face_consent) && (
          <li className="py-3">
            <b className="font-semibold">얼굴 등록</b>
            <span className="block text-base text-soft">
              {student.faces > 0 ? "등록 완료. " : ""}얼굴 사진은 저장하지 않고, 얼굴 특징만 암호화해서 보관합니다.
            </span>
            <div className="mt-2 flex flex-wrap gap-2">
              <label className="press inline-flex min-h-11.5 items-center gap-2 rounded-xl bg-white px-4.5 font-semibold inset-ring inset-ring-rim hover:bg-paper has-focus-visible:outline-3">
                <Icon name="scan-face" className="size-4.5" />
                {busy ? "얼굴을 확인하는 중" : student.faces > 0 ? "얼굴 사진 추가" : "얼굴 사진 등록"}
                <input
                  type="file"
                  accept="image/*"
                  className="sr-only"
                  disabled={busy}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (file) void register(file);
                  }}
                />
              </label>
              {student.faces > 0 && student.photo_consent && (
                <>
                  <LinkButton href={`#/photos/person/${student.id}`} icon="images">
                    사진 확인
                  </LinkButton>
                  <Button
                    tone="plain"
                    icon="refresh-cw"
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        await post("/faces/rescan");
                        toast({ text: "지난 사진에서 얼굴을 찾기 시작합니다." });
                      })
                    }
                  >
                    지난 사진 분류
                  </Button>
                </>
              )}
            </div>
          </li>
        )}
        <PictureRow student={student} onChanged={onChanged} />
      </ul>
    </Section>
  );
}

function PictureRow({ student, onChanged }: { student: Student; onChanged: () => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const toast = useToast();
  const { busy, run } = useAction();
  const save = (method: "PUT" | "DELETE", body: unknown, text: string) =>
    run(async () => {
      setPicked([]);
      await call(method, `/students/${student.id}/pictures`, body);
      setOpen(false);
      await onChanged();
      toast({ text });
    });
  return (
    <li className="py-3">
      <div className="flex items-center justify-between gap-3">
        <span>
          <b className="font-semibold">그림 비밀번호</b>
          <span className="block text-base text-soft">
            {student.pictures ? "등록 완료" : "등록하면 태블릿에서 이름을 누른 뒤 그림을 확인합니다."}
          </span>
        </span>
        <Button tone="plain" className="shrink-0" onClick={() => setOpen(!open)}>
          {open ? "취소" : student.pictures ? "변경" : "등록"}
        </Button>
      </div>
      {open && (
        <div className="mt-4 space-y-4">
          <p className="text-center font-semibold">학생이 직접 그림 3개를 순서대로 누릅니다.</p>
          <PicturePad
            disabled={busy}
            picked={picked}
            onPick={(pictures) => {
              setPicked(pictures);
              if (pictures.length === PICTURES_NEEDED) void save("PUT", { pictures }, "그림 비밀번호를 저장했습니다.");
            }}
          />
          {student.pictures && (
            <Button tone="plain" disabled={busy} onClick={() => save("DELETE", undefined, "그림 비밀번호를 삭제했습니다.")}>
              비밀번호 삭제
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

function ConsentRow({
  student,
  me,
  consent,
  onChanged,
}: {
  student: Student;
  me: Me;
  consent: (typeof CONSENTS)[number];
  onChanged: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(todayInKorea);
  const nameFor = useNameFor();
  const { busy, run } = useAction();
  const signedOn = consent.signedOn(student);
  const path = `/students/${student.id}/consents/${consent.kind}`;
  const save = async (method: "PUT" | "DELETE", body?: unknown) => {
    await call(method, path, body);
    setOpen(false);
    await onChanged();
  };

  return (
    <li className="py-3">
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-3">
          <Icon name={signedOn ? "circle-check" : "circle-dashed"} className={`size-5.5 ${signedOn ? "text-button" : "text-soft"}`} />
          <span>
            <b className="font-semibold">{consent.label}</b>
            <span className="block text-base text-soft">{signedOn ? `${plainDate(signedOn)} 동의` : "동의서 없음"}</span>
          </span>
        </span>
        {(!signedOn || me.role === "admin") && (
          <Button tone="plain" className="shrink-0" onClick={() => setOpen(!open)}>
            {signedOn ? "동의 철회" : "동의 기록"}
          </Button>
        )}
      </div>
      {open && !signedOn && (
        <form
          className="mt-3 space-y-3 rounded-2xl bg-paper p-4"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => save("PUT", { signed_on: date }));
          }}
        >
          <Field
            label="서명 날짜"
            hint="보호자가 서명한 종이 동의서를 받은 뒤 입력합니다."
            type="date"
            required
            max={todayInKorea()}
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
          <Button type="submit" tone="plain" icon="check" disabled={busy}>
            저장
          </Button>
        </form>
      )}
      {open && signedOn && (
        <Confirm title={`${consent.label} 동의 철회`} action="철회와 삭제" onConfirm={() => save("DELETE")} onClose={() => setOpen(false)}>
          <p>
            {nameFor(student.name)}의 {consent.lost}을 삭제합니다. 삭제한 뒤에는 복구가 불가능합니다.
          </p>
        </Confirm>
      )}
    </li>
  );
}
