import { useEffect, useState } from "react";
import { type Church, get, post } from "../api";
import { Icon } from "../icons";
import { Button, koreanDate, messageOf } from "../ui";

interface Album {
  name: string;
  expires_at: string;
  photos: { id: number; held_on: string; activity: string | null }[];
}

const photoUrl = (id: number, size: "thumb" | "view") => `/api/album/photos/${id}/${size}.jpg`;

/** 보호자용 화면. 로그인 없이 링크와 비밀번호 네 자리로 연다. */
export function FamilyScreen({ church, token }: { church: Church; token: string }) {
  const [album, setAlbum] = useState<Album | null>(null);
  const [pin, setPin] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    const close = (e: KeyboardEvent) => e.key === "Escape" && setOpen(null);
    addEventListener("keydown", close);
    return () => removeEventListener("keydown", close);
  }, []);

  const enter = async (code: string) => {
    setPin(code);
    setProblem(null);
    if (code.length < 4) return;
    try {
      await post(`/album/${encodeURIComponent(token)}/open`, { pin: code });
      setAlbum(await get<Album>("/album"));
    } catch (error) {
      setProblem(messageOf(error));
      setPin("");
    }
  };

  if (!album)
    return (
      <main className="flex min-h-dvh flex-col justify-center light px-5 py-10">
        <div className="card mx-auto w-full max-w-sm p-7 text-center">
          <p className="font-semibold text-soft">
            {church.name} {church.ministry}
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">우리 아이 앨범</h1>
          <label className="mt-6 block font-semibold">
            비밀번호 네 자리
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={4}
              value={pin}
              onChange={(e) => void enter(e.target.value.replace(/\D/g, ""))}
              className="field mt-2 min-h-16 text-center text-4xl font-bold tracking-[0.5em] tabular-nums"
            />
          </label>
          {problem && (
            <p role="alert" className="mt-3 font-semibold text-danger">
              {problem}
            </p>
          )}
        </div>
      </main>
    );

  return (
    <main className="mx-auto min-h-dvh max-w-4xl px-4 py-8">
      <h1 className="text-3xl font-bold tracking-tight">{album.name}의 앨범</h1>
      <p className="mt-1 mb-6 text-soft">
        {koreanDate(album.expires_at.slice(0, 10))}까지 볼 수 있습니다. 다른 친구들을 위해 사진을 공개된 곳에 올리지 말아 주세요.
      </p>
      {album.photos.length === 0 && <p>지금 볼 수 있는 사진이 없습니다.</p>}
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {album.photos.map((photo) => (
          <li key={photo.id}>
            <button type="button" className="block w-full text-left" onClick={() => setOpen(photo.id)}>
              <img
                src={photoUrl(photo.id, "thumb")}
                alt={`${album.name} 활동 사진`}
                loading="lazy"
                className="aspect-square w-full rounded-2xl bg-line object-cover"
              />
              <span className="mt-1 block font-semibold">{photo.activity ?? "주일예배"}</span>
              <span className="block text-soft">{koreanDate(photo.held_on)}</span>
            </button>
          </li>
        ))}
      </ul>
      {open !== null && (
        <div role="dialog" aria-label="사진 크게 보기" className="fixed inset-0 z-50 flex flex-col bg-white">
          <img src={photoUrl(open, "view")} alt="" className="min-h-0 flex-1 bg-ink object-contain" />
          <div className="flex gap-3 p-4">
            <Button tone="plain" icon="arrow-left" autoFocus className="flex-1" onClick={() => setOpen(null)}>
              사진 목록
            </Button>
            <a
              href={photoUrl(open, "view")}
              download={`${church.ministry} ${open}.jpg`}
              className="press flex min-h-11.5 flex-1 items-center justify-center gap-2 rounded-xl bg-button font-semibold text-white"
            >
              <Icon name="download" className="size-4.5" />
              사진 저장
            </a>
          </div>
        </div>
      )}
    </main>
  );
}
