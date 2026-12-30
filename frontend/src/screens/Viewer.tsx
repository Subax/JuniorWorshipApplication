import { useEffect, useRef, useState } from "react";
import { type Photo, type PhotoDetail, type Student, imageUrl, tagPerson } from "../api";
import { matches } from "../hangul";
import { Icon } from "../icons";
import { Private, PrivateInput, useNameFor } from "../privacy";
import { Button, LinkButton, Loaded, ToastHost, koreanDate, useAction, useLoad, useToast } from "../ui";

export function Viewer({
  photos,
  index,
  onMove,
  onClose,
}: {
  photos: Photo[];
  index: number;
  onMove: (index: number) => void;
  onClose: () => void;
}) {
  const photo = photos[index]!;
  const dialog = useRef<HTMLDialogElement>(null);
  const touch = useRef(0);

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  const step = (by: number) => {
    if (photos[index + by]) onMove(index + by);
  };

  return (
    <dialog
      ref={dialog}
      aria-label="사진 크게 보기"
      onClose={onClose}
      onKeyDown={(e) => {
        if (e.target instanceof HTMLInputElement) return;
        if (e.key === "ArrowLeft") step(-1);
        if (e.key === "ArrowRight") step(1);
      }}
      className="m-0 h-dvh max-h-none w-full max-w-none overflow-y-auto bg-white text-ink"
    >
      <div className="sticky top-0 z-10 flex items-center justify-between bg-white px-4 py-2">
        <Button tone="text" icon="arrow-left" autoFocus onClick={() => dialog.current?.close()}>
          사진 목록
        </Button>
        <span className="font-semibold">
          {index + 1} / {photos.length}
        </span>
      </div>
      <div
        className="bg-ink"
        onTouchStart={(e) => (touch.current = e.touches[0]!.clientX)}
        onTouchEnd={(e) => {
          const moved = e.changedTouches[0]!.clientX - touch.current;
          if (Math.abs(moved) > 60) step(moved > 0 ? -1 : 1);
        }}
      >
        <img src={imageUrl(photo.id, "view")} alt="" className="mx-auto h-[58dvh] w-full object-contain" />
      </div>
      <div className="mx-auto max-w-2xl px-4 py-4">
        <div className="flex gap-3">
          <Button tone="plain" icon="chevron-left" className="flex-1" disabled={index === 0} onClick={() => step(-1)}>
            이전
          </Button>
          <Button tone="plain" className="flex-1" disabled={index === photos.length - 1} onClick={() => step(1)}>
            다음
            <Icon name="chevron-right" className="size-4.5" />
          </Button>
        </div>
        {/* 창이 화면을 덮으므로 알림도 창 안에 띄운다. */}
        <ToastHost>
          <Details key={photo.id} photo={photo} />
        </ToastHost>
      </div>
    </dialog>
  );
}

function Details({ photo }: { photo: Photo }) {
  const [load, reload] = useLoad<PhotoDetail>(`/photos/${photo.id}`);
  const [adding, setAdding] = useState(false);
  const nameFor = useNameFor();
  const toast = useToast();
  const { busy, run } = useAction();

  const change = (studentId: number, present: boolean) =>
    run(async () => {
      await tagPerson(photo.id, studentId, present);
      setAdding(false);
      await reload();
      toast({
        text: present ? "사진에 추가했습니다." : "이 사진에서 제외했습니다.",
        undo: () => void run(async () => {
          await tagPerson(photo.id, studentId, !present);
          await reload();
        }),
      });
    });

  return (
    <Loaded load={load} retry={reload}>
      {(detail) => (
        <>
          <h2 className="mt-5 text-xl font-bold">{detail.folder_name}</h2>
          <p className="text-soft">
            {koreanDate(photo.held_on)}, 올린 사람 {detail.uploader}
          </p>
          <h3 className="mt-5 mb-2 font-bold">사진 속 친구</h3>
          <ul className="flex flex-wrap gap-2">
            {detail.people.map((person) => (
              <li key={person.id} className="flex items-center rounded-full bg-leaf pl-4">
                <a href={`#/photos/person/${person.id}`} className="inline-flex min-h-11 items-center font-semibold">
                  <Private>{person.name}</Private>
                </a>
                <button
                  type="button"
                  aria-label={`${nameFor(person.name)} 제외`}
                  disabled={busy}
                  className="grid size-11 place-items-center rounded-full"
                  onClick={() => change(person.id, false)}
                >
                  <Icon name="x" className="size-5" />
                </button>
              </li>
            ))}
            <li>
              <Button tone="plain" icon="plus" className="rounded-full" aria-expanded={adding} onClick={() => setAdding(!adding)}>
                친구 추가
              </Button>
            </li>
          </ul>
          {detail.unknown_faces > 0 && (
            <p className="mt-2 text-soft">아직 이름을 모르는 얼굴이 {detail.unknown_faces}명 있습니다.</p>
          )}
          {adding && <PickStudent taken={detail.people.map((p) => p.id)} onPick={(id) => change(id, true)} />}
          {detail.drive_link && (
            <p className="mt-6">
              <LinkButton icon="external-link" href={detail.drive_link}>
                드라이브 원본
              </LinkButton>
            </p>
          )}
        </>
      )}
    </Loaded>
  );
}

function PickStudent({ taken, onPick }: { taken: number[]; onPick: (id: number) => void }) {
  const [load, reload] = useLoad<Student[]>("/students");
  const [text, setText] = useState("");
  return (
    <div className="card mt-3 p-4">
      <PrivateInput
        type="search"
        aria-label="아이 찾기"
        placeholder="이름이나 초성"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <Loaded load={load} retry={reload}>
        {(students) => (
          <ul className="mt-2 max-h-60 overflow-y-auto">
            {students
              .filter((s) => s.photo_consent && !taken.includes(s.id) && matches(s.name, text))
              .map((s) => (
                <li key={s.id}>
                  <button type="button" className="min-h-12 w-full rounded-xl px-2 text-left hover:bg-leaf" onClick={() => onPick(s.id)}>
                    <b>
                      <Private>{s.name}</Private>
                    </b> <span className="text-soft">{s.grade}학년</span>
                  </button>
                </li>
              ))}
          </ul>
        )}
      </Loaded>
      <p className="mt-1 text-soft">사진 분류에 동의한 아이만 표시됩니다.</p>
    </div>
  );
}
