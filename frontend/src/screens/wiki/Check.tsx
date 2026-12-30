import { Stage } from "../../Stage";
import { Icon, type IconName } from "../../icons";
import { Loaded, Notice, plainDate, useLoad } from "../../ui";
import { PageLinks } from "./parts";
import { WIKI } from "./data";

type FindingKind = "alone" | "old" | "changed" | "double" | "conflict";
interface Report {
  /** 점검한 달의 첫날. */
  month: string;
  findings: { kind: FindingKind; pages: { id: number; title: string }[]; reason: string; by_ai: boolean }[];
  tried_on: string;
}

const HELP: Record<FindingKind, { icon: IconName; what: string }> = {
  alone: { icon: "unplug", what: "'페이지 수정'의 '이어진 페이지'에서 관련 있는 페이지를 연결해 주세요." },
  old: { icon: "history", what: "'페이지 수정'에서 가격이나 연락 방법을 확인해 주세요. 고칠 것이 없어도 저장하면 확인한 날짜가 남습니다." },
  changed: { icon: "database", what: "'페이지 수정'에서 요약 상자를 다시 채워 주세요." },
  double: { icon: "copy", what: "한 페이지로 모으고 나머지 페이지의 제목을 바꿔 주세요." },
  conflict: { icon: "scroll-text", what: "두 페이지를 읽고 맞지 않는 쪽을 고쳐 주세요." },
};

/** 한 달에 한 번 저절로 하는 위키 점검의 결과. */
export function CheckScreen() {
  const [load, reload] = useLoad<Report | null>("/wiki/check");
  return (
    <Stage title="위키 점검" back={WIKI} scrollKey="check">
      <Loaded load={load} retry={reload}>
        {(report) =>
          report === null ? (
            <Notice icon="clipboard-check" title="아직 점검한 기록이 없습니다.">
              <p className="-mt-2 max-w-md text-soft">한 달에 한 번 저절로 점검하고, 확인할 곳이 있으면 홈의 할 일로 알려 드립니다.</p>
            </Notice>
          ) : (
            <div className="mx-auto w-full max-w-208">
              <h2 className="text-[1.75rem] leading-snug font-bold tracking-tight phone:text-[1.4375rem]">
                {report.findings.length > 0 ? `확인할 곳이 ${report.findings.length}군데 있습니다` : "고칠 곳을 찾지 못했습니다"}
              </h2>
              <p className="mt-1 mb-4 text-soft">{plainDate(report.tried_on)}에 점검한 결과입니다. 고친 내용은 다음 달 점검에 반영됩니다.</p>
              <ul className="space-y-3">
                {report.findings.map((finding, index) => (
                  <li key={index} className="card p-5">
                    <div className="flex items-start gap-3 leading-snug">
                      <Icon name={HELP[finding.kind].icon} className="mt-0.5 size-6 text-button" />
                      <div className="min-w-0 flex-1">
                        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
                          {finding.reason}
                          {finding.by_ai && <span className="rounded-full px-2.5 text-base leading-7 font-medium whitespace-nowrap inset-ring inset-ring-rim">AI가 찾은 곳</span>}
                        </p>
                        <p className="text-soft">{HELP[finding.kind].what}</p>
                        <div className="mt-3">
                          <PageLinks pages={finding.pages} />
                        </div>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )
        }
      </Loaded>
    </Stage>
  );
}
