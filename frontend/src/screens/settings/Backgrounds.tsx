import { type ReactNode, useState } from "react";
import { type Place, post } from "../../api";
import { pictureUrl } from "../../church";
import { Icon } from "../../icons";
import { Actions, Button, Choices, Dialog, Field, Section, plainDate, useAction } from "../../ui";
import { type Background, useDraft, useLook } from "./drafts";
import { PLACES } from "./Preview";

/** 앱에 들어 있는 그림. 처음 고를 때 사진으로 바꿔 서버에 올린다. */
const READY = [
  { file: "spring", name: "봄 꽃길" },
  { file: "sea", name: "여름 바다" },
  { file: "fall", name: "가을 들판" },
  { file: "snow", name: "눈 온 아침" },
  { file: "xmas", name: "성탄절 밤" },
  { file: "camp", name: "캠프 밤하늘" },
];
const readyUrl = (file: string) => `/backgrounds/${file}.svg`;
/** 이번에 앱을 연 뒤 올린 그림의 번호. 같은 그림을 두 번 올리지 않는다. */
const uploaded = new Map<string, string>();
const SAVED_IDS = "ready-backgrounds";
/** 전에 올린 그림을 다시 알아보기 위해 이 기기에 적어 둔 번호. 없으면 '등록한 사진'으로 보인다. */
const readyIds = (): Record<string, string> => JSON.parse(localStorage.getItem(SAVED_IDS) ?? "{}");

async function upload(photo: Blob): Promise<string> {
  const body = new FormData();
  body.append("photo", photo, "background");
  return (await post<{ id: string }>("/settings/pictures?kind=background", body)).id;
}

async function uploadReady(file: string): Promise<string> {
  const known = uploaded.get(file);
  if (known) return known;
  const image = new Image(1800, 1260);
  image.src = readyUrl(file);
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = image.width;
  canvas.height = image.height;
  canvas.getContext("2d")!.drawImage(image, 0, 0, canvas.width, canvas.height);
  const photo = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", 0.92));
  const id = await upload(photo!);
  uploaded.set(file, id);
  localStorage.setItem(SAVED_IDS, JSON.stringify({ ...readyIds(), [file]: id }));
  return id;
}

/** 자리마다 한 줄이 되도록 나눈다. 한 자리의 배경을 바꿔도 다른 자리는 그대로 남는다. */
const split = (items: Background[]) => items.flatMap((item) => item.places.map((place) => ({ ...item, places: [place] })));
const isUsual = (item: Background) => item.starts_on === null && item.ends_on === null;

export function Backgrounds() {
  const [{ items }, change] = useDraft("backgrounds");
  const [{ place }, setLook] = useLook();
  const [adding, setAdding] = useState(false);
  const all = split(items);
  const here = all.filter((item) => item.places.includes(place));
  const usual = here.find(isUsual)?.picture ?? null;
  const timed = here.filter((item) => !isUsual(item));
  const others = all.filter((item) => !item.places.includes(place));
  const known = [...new Set(all.map((item) => item.picture))];

  const put = (next: Background[], picture?: string | null) => {
    change({ items: [...others, ...next] });
    setLook({ place, picture });
  };
  return (
    <div className="w-full max-w-160">
      <Choices
        label="바꿀 화면"
        options={PLACES.map((each) => ({ value: each.place, label: each.name }))}
        value={place}
        onChange={(next: Place) => setLook({ place: next })}
      />
      <Section title="평소 배경">
        <Pictures
          value={usual}
          known={known}
          none
          onPick={(picture) => put([...timed, ...(picture ? [{ picture, places: [place], starts_on: null, ends_on: null }] : [])], picture)}
        />
        <p className="mt-4 text-soft">글자가 잘 보이도록 사진의 밝기를 저절로 맞춥니다. 태블릿은 누구나 보므로 아이 얼굴이 나온 사진은 넣지 않습니다.</p>
      </Section>
      <Section
        title="기간을 정한 배경"
        action={
          <Button tone="text" icon="plus" onClick={() => setAdding(true)}>
            기간 추가
          </Button>
        }
      >
        {timed.length === 0 ? (
          <p className="text-soft">성탄절이나 캠프처럼 정한 기간에만 다른 배경을 쓸 수 있습니다.</p>
        ) : (
          <ul className="divide-y divide-line border-t border-line">
            {timed.map((item) => (
              <li key={`${item.picture}-${item.starts_on}`} className="flex items-center gap-4 py-2.5">
                <img src={pictureUrl(item.picture)} alt="" className="aspect-[3/2] w-20 rounded-lg object-cover" />
                <span className="flex-1 leading-snug">
                  {item.starts_on && plainDate(item.starts_on)}부터 {item.ends_on && plainDate(item.ends_on)}까지
                </span>
                <Button tone="text" icon="trash-2" onClick={() => put(here.filter((other) => other !== item))}>
                  삭제
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Section>
      {adding && (
        <Dialog title="기간 배경 추가" wide onClose={() => setAdding(false)}>
          <AddTimed
            known={known}
            onClose={() => setAdding(false)}
            onAdd={(picture, starts_on, ends_on) => {
              put([...here, { picture, places: [place], starts_on, ends_on }], picture);
              setAdding(false);
            }}
          />
        </Dialog>
      )}
    </div>
  );
}

function AddTimed({
  known,
  onAdd,
  onClose,
}: {
  known: string[];
  onAdd: (picture: string, starts_on: string, ends_on: string) => void;
  onClose: () => void;
}) {
  const [picture, setPicture] = useState<string | null>(null);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (picture) onAdd(picture, start, end);
      }}
    >
      <Pictures value={picture} known={known} onPick={setPicture} />
      <div className="mt-5 grid grid-cols-2 gap-3 phone:grid-cols-1">
        <Field label="시작하는 날" type="date" required value={start} onChange={(event) => setStart(event.target.value)} />
        <Field label="끝나는 날" type="date" required min={start} value={end} onChange={(event) => setEnd(event.target.value)} />
      </div>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={!picture}>
          추가
        </Button>
      </Actions>
    </form>
  );
}

/** 고를 수 있는 그림과 사진. known은 이미 올려서 쓰고 있는 사진. */
function Pictures({
  value,
  known,
  none = false,
  onPick,
}: {
  value: string | null;
  known: string[];
  none?: boolean;
  onPick: (picture: string | null) => void;
}) {
  const [mine, setMine] = useState<string[]>([]);
  const { busy, run } = useAction();
  const ready = readyIds();
  const photos = [...new Set([...known, ...mine])].filter((id) => !Object.values(ready).includes(id));
  const add = (work: () => Promise<string>) => run(async () => onPick(await work()));
  return (
    <div aria-busy={busy} className="grid grid-cols-[repeat(auto-fill,minmax(7.5rem,1fr))] gap-x-3 gap-y-4">
      {none && (
        <Tile name="기본 배경" pressed={value === null} disabled={busy} onPick={() => onPick(null)}>
          <span className="block size-full light-kids [--scene:var(--scene-wide)]" />
        </Tile>
      )}
      {READY.map(({ file, name }) => (
        <Tile key={file} name={name} pressed={value !== null && ready[file] === value} disabled={busy} onPick={() => add(() => uploadReady(file))}>
          <img src={readyUrl(file)} alt="" className="size-full object-cover" />
        </Tile>
      ))}
      {photos.map((id) => (
        <Tile key={id} name="등록한 사진" pressed={value === id} disabled={busy} onPick={() => onPick(id)}>
          <img src={pictureUrl(id)} alt="" className="size-full object-cover" />
        </Tile>
      ))}
      <label className="press block text-center font-medium">
        <span className="mb-1.5 grid aspect-[3/2] place-items-center rounded-2xl border border-dashed border-edge bg-paper">
          <Icon name="upload" className="size-7 text-button" />
        </span>
        내 사진 등록
        <input
          type="file"
          accept="image/*"
          className="sr-only"
          disabled={busy}
          onChange={(event) => {
            const [photo] = event.target.files ?? [];
            event.target.value = "";
            if (photo)
              void add(async () => {
                const id = await upload(photo);
                setMine((now) => [...now, id]);
                return id;
              });
          }}
        />
      </label>
    </div>
  );
}

const Tile = ({
  name,
  pressed,
  disabled,
  onPick,
  children,
}: {
  name: string;
  pressed: boolean;
  disabled: boolean;
  onPick: () => void;
  children: ReactNode;
}) => (
  <button type="button" aria-pressed={pressed} disabled={disabled} className="group press font-medium aria-pressed:font-bold" onClick={onPick}>
    <span className="relative mb-1.5 block aspect-[3/2] overflow-hidden rounded-2xl shadow-[0_0_0_1px_var(--color-line)] group-aria-pressed:shadow-[0_0_0_2px_white,0_0_0_5px_var(--color-button)]">
      {children}
      {pressed && (
        <span className="absolute top-1.5 right-1.5 grid size-7 place-items-center rounded-full bg-button text-white">
          <Icon name="check" className="size-4.5" />
        </span>
      )}
    </span>
    {name}
  </button>
);
