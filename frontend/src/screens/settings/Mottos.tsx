import { useState } from "react";
import { call } from "../../api";
import { Button, Field, Loaded, Section, todayInKorea, useAction, useLoad, useToast } from "../../ui";

export function MottosScreen() {
  const [load, reload] = useLoad<{ year: number; text: string }[]>("/mottos");
  const [year, setYear] = useState(() => `${Number(todayInKorea().slice(0, 4)) + 1}`);
  const [text, setText] = useState("");
  const toast = useToast();
  const { busy, run } = useAction();
  return (
    <div className="mx-auto w-full max-w-160">
      <Section title="연도별 표어" icon="flag">
        <Loaded load={load} retry={reload}>
          {(mottos) =>
            mottos.length === 0 ? (
              <p className="text-soft">등록된 표어가 없습니다.</p>
            ) : (
              <ul className="divide-y divide-line border-t border-line">
                {mottos.map((motto) => (
                  <li key={motto.year} className="flex min-h-14 items-center gap-4 py-2">
                    <b className="tabular-nums">{motto.year}년</b> {motto.text}
                  </li>
                ))}
              </ul>
            )
          }
        </Loaded>
      </Section>
      <Section title="표어 등록">
        <form
          className="card space-y-4 p-6 phone:p-5"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await call("PUT", `/mottos/${year}`, { text });
              await reload();
              toast({ text: `${year}년 표어를 저장했습니다.` });
              setText("");
            });
          }}
        >
          <Field label="연도" type="number" min={2026} max={2100} required value={year} onChange={(e) => setYear(e.target.value)} />
          <Field
            label="표어"
            hint="해당 연도가 되면 시상식 배경이 자동으로 바뀝니다."
            required
            maxLength={60}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <Button type="submit" icon="check" disabled={busy}>
            저장
          </Button>
        </form>
      </Section>
    </div>
  );
}
