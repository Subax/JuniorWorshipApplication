import { useEffect } from "react";
import { type Question, imageUrl, tagPerson } from "../api";
import { Private } from "../privacy";
import { Button, Loaded, Notice, useAction, useLoad, useToast } from "../ui";

export function ReviewScreen({ onCount }: { onCount: (count: number) => void }) {
  const [load, reload] = useLoad<Question[]>("/review");
  const toast = useToast();
  const { busy, run } = useAction();

  useEffect(() => {
    if (load.state === "ready") onCount(load.data.length);
  }, [load, onCount]);

  const answer = (question: Question, present: boolean) =>
    run(async () => {
      await tagPerson(question.photo_id, question.student_id, present);
      await reload();
      toast({
        text: present ? (
          <>
            <Private>{question.name}</Private> 사진으로 저장했습니다.
          </>
        ) : (
          "다른 친구로 표시했습니다."
        ),
        undo: () => void run(async () => {
          await tagPerson(question.photo_id, question.student_id, null);
          await reload();
        }),
      });
    });

  return (
    <Loaded load={load} retry={reload}>
      {([question, ...rest]) =>
        question === undefined ? (
          <Notice icon="circle-check" title="확인할 사진이 없습니다." />
        ) : (
          <div className="mx-auto w-full max-w-md text-center">
            <FaceCrop question={question} />
            <h2 className="mt-5 text-2xl font-bold tracking-tight">
              <Private>{question.name}</Private> 친구가 맞습니까?
            </h2>
            <p className="mt-1 text-soft">남은 사진 {rest.length}장</p>
            <div className="mt-5 flex gap-3">
              <Button tone="plain" icon="x" className="min-h-14 flex-1 text-lg" disabled={busy} onClick={() => answer(question, false)}>
                다른 친구
              </Button>
              <Button icon="check" className="min-h-14 flex-1 text-lg" disabled={busy} onClick={() => answer(question, true)}>
                일치 확인
              </Button>
            </div>
          </div>
        )
      }
    </Loaded>
  );
}

/** 얼굴 주변을 정사각형으로 확대한다. 위치는 사진 크기에 대한 비율로 저장되어 있다. */
function FaceCrop({ question }: { question: Question }) {
  const { width, height, box } = question;
  const [x, y, w, h] = [box[0] * width, box[1] * height, box[2] * width, box[3] * height];
  const side = Math.min(Math.max(w, h) * 2, width, height);
  const left = Math.min(Math.max(x + w / 2 - side / 2, 0), width - side);
  const top = Math.min(Math.max(y + h / 2 - side / 2, 0), height - side);
  return (
    <div className="relative mx-auto aspect-square w-[min(100%,40dvh)] overflow-hidden rounded-3xl bg-line">
      <img
        src={imageUrl(question.photo_id, "view")}
        alt="확인할 얼굴"
        className="absolute max-w-none"
        style={{ width: `${(width / side) * 100}%`, left: `${(-left / side) * 100}%`, top: `${(-top / side) * 100}%` }}
      />
    </div>
  );
}
