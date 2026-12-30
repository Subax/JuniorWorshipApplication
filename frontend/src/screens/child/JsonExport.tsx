import { useEffect, useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { Loading } from "../../loading";
import { Actions, Button, Dialog, Notice, messageOf } from "../../ui";

/** 여는 순간 서버에 내보내기 기록이 남는다. */
export function JsonExport({ path, onClose }: { path: string; onClose: () => void }) {
  const [sent, setSent] = useState<{ id: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    post<{ id: string }>(`${path}/exports`, { format: "json" }).then(setSent, (error: unknown) => setProblem(messageOf(error)));
  }, [path]);
  const text = JSON.stringify(sent, null, 2);
  const download = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    link.download = `${sent!.id}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
    onClose();
  };
  return (
    <Dialog title="다른 앱용 파일(JSON) 미리보기" wide onClose={onClose}>
      <p className="mb-3 flex items-center gap-3 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
        <Icon name="triangle-alert" className="size-5.5" />
        아이 정보가 들어 있습니다. 교회 밖으로 보내지 마세요.
      </p>
      {problem ? (
        <Notice icon="triangle-alert" title={problem} />
      ) : sent ? (
        <pre tabIndex={0} className="max-h-[46dvh] overflow-auto rounded-2xl bg-ink p-5 font-mono text-base whitespace-pre-wrap text-leaf">
          {text}
        </pre>
      ) : (
        <Loading />
      )}
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button icon="download" disabled={!sent} onClick={download}>
          파일 저장
        </Button>
      </Actions>
    </Dialog>
  );
}
