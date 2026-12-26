import type { ReactNode } from "react";
import { type Church, type Me, post } from "../api";
import { useAction } from "../ui";

const CARD = "press flex min-h-32 w-full items-center gap-5 rounded-3xl bg-white p-6 text-left disabled:opacity-60";

/** 로그인하면 처음 만나는 메인 화면. 학생이 쓰는 화면을 열면 이 기기에서 교사 기능이 잠긴다. */
export function HomeScreen({ church, me, onStudentScreen }: { church: Church; me: Me; onStudentScreen: (path: string) => void }) {
  const { busy, run } = useAction();
  const handOver = (path: string) =>
    run(async () => {
      await post("/student-screen");
      onStudentScreen(path);
    });

  return (
    <main className="flex min-h-dvh flex-col justify-center bg-main px-5 py-10">
      <div className="mx-auto w-full max-w-xl space-y-4">
        <p className="font-semibold">
          {church.name} {church.ministry}
        </p>
        <h1 className="pb-2 text-3xl font-extrabold">{me.name} 선생님, 어떤 화면을 열까요?</h1>
        <a href="#/today" className={CARD}>
          <Label emoji="🧑‍🏫" title="선생님 화면">
            출석, 달란트, 사진, 학생 관리
          </Label>
        </a>
        <button type="button" disabled={busy} onClick={() => handOver("#/")} className={CARD}>
          <Label emoji="🙋" title="학생용 화면">
            왔어요, 달란트 받기
          </Label>
        </button>
        <button type="button" disabled={busy} onClick={() => handOver("#/textbook")} className={CARD}>
          <Label emoji="🌱" title="새 친구 교재">
            4주 과정 함께 보기
          </Label>
        </button>
        <p className="pt-2 font-semibold">
          🔒 학생용 화면과 교재를 열면 이 기기의 선생님 화면이 잠깁니다. 돌아올 때 아이디와 비밀번호를 입력합니다.
        </p>
      </div>
    </main>
  );
}

const Label = ({ emoji, title, children }: { emoji: string; title: string; children: ReactNode }) => (
  <>
    <span aria-hidden className="text-5xl">
      {emoji}
    </span>
    <span>
      <span className="block text-2xl font-extrabold">{title}</span>
      <span className="block text-soft">{children}</span>
    </span>
  </>
);
