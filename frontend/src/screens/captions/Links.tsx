import { useState } from "react";
import { call, post } from "../../api";
import { Stage } from "../../Stage";
import { Button, Confirm, Field, Loaded, Section, momentOf, useAttempt, useLoad, useToast } from "../../ui";
import { Trouble } from "../discussion/writing";

interface Link {
  id: number;
  name: string;
  created_at: string;
}

/** 목사님이 로그인 없이 원고를 보내는 주소. 만들 때 한 번만 보이고, 서버에도 원래 주소는 남지 않는다. */
export function LinksScreen() {
  const [load, reload] = useLoad<Link[]>("/captions/links");
  const [name, setName] = useState("");
  /** url은 교회 밖에서도 열리는 주소. 서버가 알려 주지 않으면 교회 안의 주소를 쓴다. */
  const [made, setMade] = useState<{ name: string; token: string; url?: string | null } | null>(null);
  const address = made && (made.url ?? `${location.origin}/#/manuscript/${made.token}`);
  const [closing, setClosing] = useState<Link | null>(null);
  const { busy, problem, submit } = useAttempt();
  const toast = useToast();
  return (
    <Stage title="목사님 원고 링크" back="#/captions" scrollKey="links">
      <div className="w-full max-w-160">
        <p className="mb-5">목사님이 로그인 없이 휴대폰에서 원고를 보내는 주소입니다. 이 주소로는 글을 보내기만 하고, 앱의 내용은 볼 수 없습니다.</p>
        {made && address && (
          <section aria-live="polite" className="mb-7 rounded-3xl bg-leaf p-6 phone:p-5">
            <h2 className="text-xl font-bold tracking-tight">{made.name} 원고 링크</h2>
            <p className="my-3 rounded-xl bg-white px-4 py-3 font-medium break-all">{address}</p>
            <p>지금 복사해서 카톡으로 보내 주세요. 이 화면을 떠나면 다시 볼 수 없습니다. 잃어버리면 해제하고 새로 만듭니다.</p>
            {!made.url && <p className="mt-2 font-semibold">이 주소는 교회 와이파이에 연결한 기기에서만 열립니다.</p>}
            <div className="mt-4 flex flex-wrap gap-2">
              <Button
                icon="copy"
                onClick={async () => {
                  await navigator.clipboard.writeText(address);
                  toast({ text: "링크를 복사했습니다." });
                }}
              >
                링크 복사
              </Button>
              <Button tone="plain" onClick={() => setMade(null)}>
                링크 숨김
              </Button>
            </div>
          </section>
        )}
        <Section title="링크 생성" icon="link">
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={submit(async () => {
              setMade({ name, ...(await post<{ token: string; url?: string | null }>("/captions/links", { name })) });
              setName("");
              await reload();
            })}
          >
            <div className="min-w-56 flex-1">
              <Field label="받는 분" placeholder="예: 설교 목사님" required maxLength={40} value={name} onChange={(event) => setName(event.target.value)} />
            </div>
            <Button type="submit" tone={made ? "plain" : "solid"} icon="plus" disabled={busy}>
              링크 생성
            </Button>
          </form>
          <Trouble>{problem}</Trouble>
        </Section>
        <Section title="사용 중인 링크">
          <Loaded load={load} retry={reload}>
            {(links) =>
              links.length === 0 ? (
                <p className="border-y border-line py-5 text-soft">아직 만든 링크가 없습니다.</p>
              ) : (
                <ul className="divide-y divide-line border-y border-line">
                  {links.map((link) => (
                    <li key={link.id} className="flex flex-wrap items-center gap-2 py-3 leading-snug">
                      <span className="min-w-48 flex-1">
                        <b className="font-semibold">{link.name}</b>
                        <span className="block text-soft">{momentOf(link.created_at)} 생성</span>
                      </span>
                      <Button tone="danger" icon="unplug" onClick={() => setClosing(link)}>
                        링크 해제
                      </Button>
                    </li>
                  ))}
                </ul>
              )
            }
          </Loaded>
        </Section>
      </div>
      {closing && (
        <Confirm
          title={`${closing.name} 링크 해제`}
          action="링크 해제"
          onClose={() => setClosing(null)}
          onConfirm={async () => {
            await call("DELETE", `/captions/links/${closing.id}`);
            await reload();
            setMade(null);
            setClosing(null);
            toast({ text: "링크를 해제했습니다." });
          }}
        >
          <p>이 주소로는 더 이상 원고를 보낼 수 없습니다. 이미 받은 원고는 그대로 남습니다. 해제한 링크는 다시 살릴 수 없습니다.</p>
        </Confirm>
      )}
    </Stage>
  );
}
