import { useCallback, useEffect, useState } from "react";
import { type By, type Group, type Photo, get, imageUrl } from "../api";
import { Button, Loaded, Notice, koreanDate, useAction, useLoad } from "../ui";
import { Viewer } from "./Viewer";

const VIEWS: { by: By; emoji: string; label: string }[] = [
  { by: "date", emoji: "📅", label: "날짜별" },
  { by: "year", emoji: "🗓️", label: "연도별" },
  { by: "grade", emoji: "🎒", label: "학년별" },
  { by: "person", emoji: "🙂", label: "인물별" },
  { by: "uploader", emoji: "🙋", label: "올린 사람별" },
  { by: "activity", emoji: "🎪", label: "활동별" },
];

export const isBy = (value: string): value is By => VIEWS.some((view) => view.by === value);

const groupUrl = (by: By, key: string) => `#/photos/${by}/${encodeURIComponent(key || "-")}`;

export function GalleryScreen({ by, questions }: { by: By; questions: number }) {
  const [load, reload] = useLoad<Group[]>(`/gallery?by=${by}`);
  return (
    <>
      <div className="mb-5 flex gap-2">
        <a
          href="#/upload"
          className="flex min-h-14 flex-1 items-center justify-center rounded-xl bg-button font-semibold text-white"
        >
          ⬆️ 사진 올리기
        </a>
        {questions > 0 && (
          <a
            href="#/review"
            className="flex min-h-14 flex-1 items-center justify-center rounded-xl bg-warn font-semibold"
          >
            🔎 확인할 사진 {questions}
          </a>
        )}
      </div>
      <nav aria-label="보기 방식" className="grid grid-cols-3 gap-2 pb-5 md:grid-cols-6">
        {VIEWS.map((view) => (
          <a
            key={view.by}
            href={`#/photos/${view.by}`}
            aria-current={view.by === by ? "page" : undefined}
            className="flex min-h-12 items-center justify-center rounded-full border border-line bg-white px-2 text-sm font-semibold sm:text-base aria-[current]:border-main aria-[current]:bg-main"
          >
            {view.emoji} {view.label}
          </a>
        ))}
      </nav>
      <Loaded load={load} retry={reload}>
        {(groups) =>
          groups.length === 0 ? (
            <Empty by={by} />
          ) : (
            <ul className="grid grid-cols-2 gap-x-3 gap-y-5 sm:grid-cols-3 md:grid-cols-4">
              {groups.map((group) => (
                <li key={group.key}>
                  <a href={groupUrl(by, group.key)} className="block">
                    <img
                      src={imageUrl(group.cover, "thumb")}
                      alt=""
                      loading="lazy"
                      className="aspect-square w-full rounded-2xl bg-line object-cover"
                    />
                    <span className="mt-2 block text-lg leading-snug font-bold">{group.label}</span>
                    <span className="block text-sm text-soft">
                      {by === "date" && `${koreanDate(group.latest)} `}
                      {group.count}장
                    </span>
                  </a>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
    </>
  );
}

function Empty({ by }: { by: By }) {
  if (by === "person" || by === "grade")
    return (
      <Notice emoji="🙂" title="아직 얼굴로 분류된 사진이 없습니다. 학생의 얼굴을 등록하면 자동으로 모입니다.">
        <a href="#/students" className="font-semibold underline">
          학생 얼굴 등록하기
        </a>
      </Notice>
    );
  return (
    <Notice emoji="📷" title="아직 사진이 없습니다.">
      <a href="#/upload" className="font-semibold underline">
        첫 사진 올리기
      </a>
    </Notice>
  );
}

export function GroupScreen({ by, groupKey }: { by: By; groupKey: string }) {
  const key = groupKey === "-" ? "" : groupKey;
  const query = `/photos?by=${by}&key=${encodeURIComponent(key)}`;
  const [groups] = useLoad<Group[]>(`/gallery?by=${by}`);
  const [load, reload] = useLoad<Photo[]>(query);
  const [more, setMore] = useState<Photo[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  const { busy, run } = useAction();
  const group = groups.state === "ready" ? groups.data.find((g) => g.key === key) : undefined;
  const view = VIEWS.find((v) => v.by === by)!;
  const close = useCallback(() => setOpen(null), []);

  useEffect(() => setMore([]), [load]);

  return (
    <>
      <a href={`#/photos/${by}`} className="inline-flex min-h-12 items-center font-semibold">
        ← {view.label}
      </a>
      <h1 className="text-2xl font-extrabold">{group?.label ?? "사진"}</h1>
      <p className="mb-5 text-soft">{group ? `${group.count}장` : " "}</p>
      {by === "person" && group && (
        <a
          href={`#/album/${key}`}
          className="mb-5 flex min-h-14 items-center justify-center rounded-xl bg-button font-semibold text-white"
        >
          👪 보호자에게 앨범 보내기
        </a>
      )}
      <Loaded load={load} retry={reload}>
        {(first) => {
          const photos = [...first, ...more];
          if (photos.length === 0) return <Notice emoji="📷" title="표시할 사진이 없습니다." />;
          return (
            <>
              {byFolder(photos).map(([folder, items]) => (
                <section key={folder} className="mb-6">
                  {by !== "date" && (
                    <h2 className="mb-2 font-bold">
                      {folder} <span className="font-normal text-soft">{koreanDate(items[0]!.photo.held_on)}</span>
                    </h2>
                  )}
                  <ul className="grid grid-cols-3 gap-1 sm:grid-cols-4 md:grid-cols-6">
                    {items.map(({ photo, index }) => (
                      <li key={photo.id}>
                        <button type="button" className="block w-full" onClick={() => setOpen(index)}>
                          <img
                            src={imageUrl(photo.id, "thumb")}
                            alt={`${folder} 사진 ${index + 1}`}
                            loading="lazy"
                            className="aspect-square w-full rounded-lg bg-line object-cover"
                          />
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
              {group && photos.length < group.count && (
                <Button
                  tone="plain"
                  className="w-full"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const next = await get<Photo[]>(`${query}&offset=${photos.length}`);
                      setMore((shown) => [...shown, ...next]);
                    })
                  }
                >
                  사진 더 보기
                </Button>
              )}
              {open !== null && photos[open] && <Viewer photos={photos} index={open} onMove={setOpen} onClose={close} />}
            </>
          );
        }}
      </Loaded>
    </>
  );
}

function byFolder(photos: Photo[]): [string, { photo: Photo; index: number }[]][] {
  const folders = new Map<string, { photo: Photo; index: number }[]>();
  photos.forEach((photo, index) => {
    const items = folders.get(photo.folder_name) ?? [];
    items.push({ photo, index });
    folders.set(photo.folder_name, items);
  });
  return [...folders];
}

