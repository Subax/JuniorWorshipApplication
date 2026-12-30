import { useCallback, useEffect, useState } from "react";
import { type By, type Group, type Photo, get, imageUrl } from "../api";
import { type IconName, Icon } from "../icons";
import { Private } from "../privacy";
import { Button, LinkButton, Loaded, Notice, koreanDate, useAction, useLoad } from "../ui";
import { Viewer } from "./Viewer";

const VIEWS: { by: By; icon: IconName; label: string }[] = [
  { by: "date", icon: "calendar-days", label: "날짜별" },
  { by: "year", icon: "history", label: "연도별" },
  { by: "grade", icon: "users-round", label: "학년별" },
  { by: "person", icon: "smile", label: "인물별" },
  { by: "uploader", icon: "user-round", label: "올린 사람별" },
  { by: "activity", icon: "tent", label: "활동별" },
];

export const isBy = (value: string): value is By => VIEWS.some((view) => view.by === value);

const groupUrl = (by: By, key: string) => `#/photos/${by}/${encodeURIComponent(key || "-")}`;

export function GalleryScreen({ by }: { by: By }) {
  const [load, reload] = useLoad<Group[]>(`/gallery?by=${by}`);
  return (
    <>
      <nav aria-label="보기 방식" className="flex flex-wrap gap-2 pb-5">
        {VIEWS.map((view) => (
          <a
            key={view.by}
            href={`#/photos/${view.by}`}
            aria-current={view.by === by ? "page" : undefined}
            className="press flex min-h-11 items-center gap-1.5 rounded-full px-4 font-medium whitespace-nowrap inset-ring inset-ring-rim aria-[current]:bg-leaf-deep aria-[current]:font-semibold aria-[current]:inset-ring-0"
          >
            <Icon name={view.icon} className="size-5" />
            {view.label}
          </a>
        ))}
      </nav>
      <Loaded load={load} retry={reload}>
        {(groups) =>
          groups.length === 0 ? (
            <Empty by={by} />
          ) : (
            <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(11rem,42%),1fr))] gap-x-4 gap-y-6">
              {groups.map((group) => (
                <li key={group.key}>
                  <a href={groupUrl(by, group.key)} className="block">
                    <img
                      src={imageUrl(group.cover, "thumb")}
                      alt=""
                      loading="lazy"
                      className="aspect-square w-full rounded-2xl bg-leaf object-cover"
                    />
                    <span className="mt-2 block text-lg leading-snug font-semibold">
                      {by === "person" ? <Private>{group.label}</Private> : group.label}
                    </span>
                    <span className="block text-soft">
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
      <Notice icon="scan-face" title="아직 얼굴로 분류된 사진이 없습니다. 아이 문서에서 얼굴을 등록하면 자동으로 모입니다.">
        <LinkButton href="#/children" icon="file-text">
          아이 문서
        </LinkButton>
      </Notice>
    );
  return (
    <Notice icon="images" title="아직 사진이 없습니다.">
      <LinkButton href="#/upload" icon="upload">
        사진 등록
      </LinkButton>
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
      <a href={`#/photos/${by}`} className="press -ml-2 flex min-h-11 items-center gap-1 self-start rounded-xl px-2 font-semibold text-button">
        <Icon name="chevron-left" />
        {view.label}
      </a>
      <h2 className="text-[1.75rem] font-bold tracking-tight">
        {by === "person" && group ? <Private>{group.label}</Private> : (group?.label ?? "사진")}
      </h2>
      <p className="mb-5 min-h-6 text-soft">{group && `${group.count}장`}</p>
      {by === "person" && group && (
        <LinkButton href={`#/album/${key}`} tone="solid" icon="link" className="mb-5 self-start">
          보호자 앨범
        </LinkButton>
      )}
      <Loaded load={load} retry={reload}>
        {(first) => {
          const photos = [...first, ...more];
          if (photos.length === 0) return <Notice icon="images" title="표시할 사진이 없습니다." />;
          return (
            <>
              {byFolder(photos).map(([folder, items]) => (
                <section key={folder} className="mb-6">
                  {by !== "date" && (
                    <h3 className="mb-2 font-semibold">
                      {folder} <span className="font-normal text-soft">{koreanDate(items[0]!.photo.held_on)}</span>
                    </h3>
                  )}
                  <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(8rem,30%),1fr))] gap-1.5">
                    {items.map(({ photo, index }) => (
                      <li key={photo.id}>
                        <button type="button" className="block w-full" onClick={() => setOpen(index)}>
                          <img
                            src={imageUrl(photo.id, "thumb")}
                            alt={`${folder} 사진 ${index + 1}`}
                            loading="lazy"
                            className="aspect-square w-full rounded-xl bg-leaf object-cover"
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
                  사진 더보기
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

