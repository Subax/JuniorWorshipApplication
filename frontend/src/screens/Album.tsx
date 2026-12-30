import { useRef, useState } from "react";
import { call, post } from "../api";
import { Icon } from "../icons";
import { Private } from "../privacy";
import { Button, Loaded, Notice, Section, koreanDate, useAction, useLoad, useToast } from "../ui";

interface Choices {
  name: string;
  photos: { id: number; folder_name: string }[];
  albums: { id: number; created_at: string; expires_at: string; locked: boolean; photos: number }[];
  public_url: string;
}
interface Made {
  id: number;
  token: string;
  pin: string;
  expires_at: string;
}

export function AlbumScreen({ studentId }: { studentId: number }) {
  const path = `/students/${studentId}/album`;
  const [load, reload] = useLoad<Choices>(path);
  const [excluded, setExcluded] = useState<Set<number>>(new Set());
  const [made, setMade] = useState<Made | null>(null);
  const top = useRef<HTMLDivElement>(null);
  const toast = useToast();
  const { busy, run } = useAction();

  const toggle = (id: number) =>
    setExcluded((now) => {
      const next = new Set(now);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  return (
    <div ref={top} className="mx-auto w-full max-w-180">
      <a href={`#/photos/person/${studentId}`} className="press -ml-2 inline-flex min-h-11 items-center gap-1 rounded-xl px-2 font-semibold text-button">
        <Icon name="chevron-left" />
        사진
      </a>
      <Loaded load={load} retry={reload}>
        {(choices) => {
          const chosen = choices.photos.filter((photo) => !excluded.has(photo.id)).map((photo) => photo.id);
          return (
            <>
              <h2 className="mb-4 text-[1.75rem] font-bold tracking-tight">
                <Private>{choices.name}</Private> 보호자 앨범
              </h2>
              {made && <Ready made={made} name={choices.name} publicUrl={choices.public_url} />}
              {choices.photos.length === 0 ? (
                <Notice icon="images" title="공유할 수 있는 사진이 없습니다. 얼굴 분류가 끝난 사진만 표시됩니다." />
              ) : (
                <>
                  <p className="mb-3">
                    보호자에게 보이는 모습 그대로입니다. <b>흐려지지 않은 다른 얼굴이 있는 사진은 눌러서 빼 주세요.</b>
                  </p>
                  <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(12rem,45%),1fr))] gap-2.5">
                    {choices.photos.map((photo) => (
                      <li key={photo.id}>
                        <button
                          type="button"
                          aria-pressed={!excluded.has(photo.id)}
                          aria-label={`${photo.folder_name} 사진 ${photo.id}`}
                          onClick={() => toggle(photo.id)}
                          className="relative block w-full overflow-hidden rounded-2xl border-3 border-transparent aria-pressed:border-button"
                        >
                          <img
                            src={`/api${path}/${photo.id}.jpg`}
                            alt=""
                            loading="lazy"
                            className={`aspect-square w-full bg-line object-contain ${excluded.has(photo.id) ? "opacity-40" : ""}`}
                          />
                          <span className="absolute top-2 right-2 flex items-center gap-1 rounded-full bg-white px-3 py-1 font-semibold">
                            {!excluded.has(photo.id) && <Icon name="check" className="size-4.5" />}
                            {excluded.has(photo.id) ? "제외" : "포함"}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                  <Button
                    icon="link"
                    className="mt-5 w-full"
                    disabled={busy || chosen.length === 0}
                    onClick={() =>
                      run(async () => {
                        setMade(await post<Made>(path, { photo_ids: chosen }));
                        await reload();
                        top.current?.scrollIntoView();
                      })
                    }
                  >
                    사진 {chosen.length}장 링크 생성
                  </Button>
                </>
              )}
              {choices.albums.length > 0 && (
                <Section title="열려 있는 앨범">
                  <ul className="divide-y divide-line border-t border-line">
                    {choices.albums.map((album) => (
                      <li key={album.id} className="flex min-h-16 items-center justify-between gap-3">
                        <span>
                          <b>{album.photos}장</b>
                          <span className="block text-soft">
                            {album.locked ? "비밀번호 오류로 잠김" : `${koreanDate(album.expires_at.slice(0, 10))}까지`}
                          </span>
                        </span>
                        <Button
                          tone="danger"
                          disabled={busy}
                          onClick={() =>
                            run(async () => {
                              await call("DELETE", `/albums/${album.id}`);
                              if (made?.id === album.id) setMade(null);
                              await reload();
                              toast({ text: "공유를 종료했습니다." });
                            })
                          }
                        >
                          공유 종료
                        </Button>
                      </li>
                    ))}
                  </ul>
                </Section>
              )}
            </>
          );
        }}
      </Loaded>
    </div>
  );
}

function Ready({ made, name, publicUrl }: { made: Made; name: string; publicUrl: string }) {
  const toast = useToast();
  const link = `${publicUrl || location.origin}/#/family/${made.token}`;
  const copy = async (text: string) => {
    await navigator.clipboard.writeText(text);
    toast({ text: "복사했습니다." });
  };
  return (
    <div className="mb-8 rounded-3xl bg-leaf p-6 phone:p-5">
      <p className="text-xl font-bold tracking-tight">
        <Private>{name}</Private> 앨범이 준비되었습니다
      </p>
      <p className="mt-3 rounded-xl bg-white p-3 break-all">{link}</p>
      <p className="mt-3">
        비밀번호 <b className="text-2xl tabular-nums">{made.pin}</b>
      </p>
      <p className="mt-1">
        비밀번호는 지금만 보입니다. 링크와 비밀번호를 따로 보내 주세요. {koreanDate(made.expires_at.slice(0, 10))}까지 열립니다.
      </p>
      <div className="mt-4 flex flex-wrap gap-3">
        <Button tone="plain" icon="copy" onClick={() => void copy(link)}>
          링크 복사
        </Button>
        <Button tone="plain" icon="copy" onClick={() => void copy(made.pin)}>
          비밀번호 복사
        </Button>
      </div>
    </div>
  );
}
