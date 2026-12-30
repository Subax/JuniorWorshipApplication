import { useState } from "react";
import { post } from "../../api";
import { PrivateInput } from "../../privacy";
import { Button, Choices, Field, LinkButton, todayInKorea, useAction } from "../../ui";

export function AddStudent({ grades, onAdded }: { grades: number[]; onAdded: (id: number) => Promise<void> }) {
  const [name, setName] = useState("");
  const [grade, setGrade] = useState(grades[0]!);
  const [signedOn, setSignedOn] = useState("");
  const [newcomer, setNewcomer] = useState(false);
  const { busy, run } = useAction();
  return (
    <form
      className="space-y-5"
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const { id } = await post<{ id: number }>("/students", { name, grade, consent_signed_on: signedOn, newcomer });
          await onAdded(id);
        });
      }}
    >
      <label className="block">
        <span className="font-semibold">이름</span>
        <PrivateInput className="field mt-1" required maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <Choices label="학년" options={grades.map((value) => ({ value, label: `${value}` }))} value={grade} onChange={setGrade} />
      <Field
        label="등록 동의서 서명 날짜"
        hint="보호자가 서명한 종이 동의서를 받은 뒤 등록합니다."
        type="date"
        required
        max={todayInKorea()}
        value={signedOn}
        onChange={(e) => setSignedOn(e.target.value)}
      />
      <label className="flex min-h-12 items-center gap-3 font-semibold">
        <input type="checkbox" className="size-6 accent-button" checked={newcomer} onChange={(e) => setNewcomer(e.target.checked)} />
        새 친구 (4주 환영 과정 시작)
      </label>
      <div className="flex gap-2">
        <Button type="submit" icon="user-round-plus" disabled={busy}>
          학생 등록
        </Button>
        <LinkButton href="#/children">취소</LinkButton>
      </div>
    </form>
  );
}
