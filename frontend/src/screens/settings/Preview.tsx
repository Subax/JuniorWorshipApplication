import { useEffect, useState } from "react";
import { type Place, get } from "../../api";
import { backdropStyle, pictureUrl, themeStyle } from "../../church";
import { Emblem, Icon, type IconName } from "../../icons";
import { Hills } from "../../kids";
import { todayInKorea } from "../../ui";
import { type Background, useDraft, useLook } from "./drafts";

export const PLACES: { place: Place; name: string }[] = [
  { place: "tablet", name: "학생 태블릿" },
  { place: "login", name: "로그인 화면" },
  { place: "home", name: "홈 화면" },
];

/** 오늘 보이는 배경. 서버와 같은 순서로, 기간을 정한 것 중 늦게 시작한 것이 먼저다. */
function pictureOf(items: Background[], place: Place): string | null {
  const today = todayInKorea();
  const open = items.filter(
    (item) => item.places.includes(place) && (item.starts_on ?? today) <= today && today <= (item.ends_on ?? today),
  );
  return open.reduce<Background | null>((best, item) => (!best || (item.starts_on ?? "") > (best.starts_on ?? "") ? item : best), null)?.picture ?? null;
}

/** 아직 적용하지 않은 배경, 색, 이름을 실제 화면의 모양으로 미리 보여 준다. */
export function Preview() {
  const [look, setLook] = useLook();
  const big = PLACES.find((each) => each.place === look.place)!;
  return (
    <section aria-label="미리보기" className="grid gap-3 tight:max-w-124 tight:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)] tight:items-start">
      <div>
        <h3 className="mb-2 flex items-center gap-2 font-semibold">
          <Icon name="eye" className="size-5.5 text-button" />
          {big.name} 미리보기
        </h3>
        <Mini place={look.place} picture={look.picture} />
      </div>
      <div className="grid grid-cols-2 gap-3 border-t border-line pt-4 tight:grid-cols-1 tight:gap-1 tight:border-0 tight:pt-0 phone:grid-cols-1">
        {PLACES.filter((each) => each !== big).map(({ place, name }) => (
          <button key={place} type="button" className="press rounded-xl p-1 text-base hover:bg-leaf" onClick={() => setLook({ place })}>
            <Mini place={place} />
            {name}
          </button>
        ))}
      </div>
    </section>
  );
}

/** 사진을 덮는 농도는 글자색에 맞춰 서버가 계산한다. */
function useVeil(picture: string | null) {
  const [veil, setVeil] = useState(0);
  useEffect(() => {
    if (picture) get<{ veil: number }>(`/settings/pictures/${picture}/veil`).then((found) => setVeil(found.veil), () => undefined);
  }, [picture]);
  return veil;
}

/** 실제 화면을 그대로 줄인 그림. 글자까지 함께 줄도록 모든 크기를 칸의 너비에서 계산한다. */
function Mini({ place, picture }: { place: Place; picture?: string | null }) {
  const [theme] = useDraft("theme");
  const [church] = useDraft("church");
  const [{ items }] = useDraft("backgrounds");
  const shown = picture === undefined ? pictureOf(items, place) : picture;
  const veil = useVeil(shown);
  const logo = church.logo && pictureUrl(church.logo);
  const back = shown ? backdropStyle({ url: pictureUrl(shown), veil }) : undefined;
  const Scene = { tablet: TabletScene, login: LoginScene, home: HomeScene }[place];
  return (
    <div
      role="img"
      aria-label={`${PLACES.find((each) => each.place === place)!.name} 미리보기`}
      className="@container overflow-hidden rounded-xl text-ink shadow-[0_0_0_1px_var(--color-rim),var(--shadow-lift)]"
      style={themeStyle(theme)}
    >
      <div
        className={`relative isolate aspect-[3/2] text-[length:calc(100cqw/50)] leading-tight ${back ? "" : place === "tablet" ? "light-kids" : "light"}`}
        style={back}
      >
        <Scene ministry={church.ministry} name={church.name} logo={logo} plain={!back} />
      </div>
    </div>
  );
}

interface SceneProps {
  ministry: string;
  name: string;
  logo: string | null;
  plain: boolean;
}

const TabletScene = ({ ministry, logo, plain }: SceneProps) => (
  <>
    {plain && <Hills className="h-[30%]" />}
    <p className="flex items-center gap-[0.6em] p-[1.6em] text-[1.3em] font-bold">
      {logo && <Emblem logo={logo} className="size-[2em]" />}
      {ministry}
    </p>
    <p className="mt-[1em] text-center text-[2.6em] font-bold">안녕! 무엇을 할까요?</p>
    <div className="mt-[2em] flex justify-center gap-[1.4em]">
      {[
        ["👋", "출석 체크"],
        ["🎁", "달란트 적립"],
      ].map(([emoji, label]) => (
        <div key={label} className="w-[15em] rounded-[1.6em] bg-white py-[1.4em] text-center">
          <div className="text-[3.4em]">{emoji}</div>
          <div className="mt-[0.4em] text-[1.4em] font-bold">{label}</div>
        </div>
      ))}
    </div>
  </>
);

const LoginScene = ({ ministry, name, logo }: SceneProps) => (
  <div className="absolute inset-0 grid place-items-center">
    <div className="w-[20em] rounded-[1.4em] bg-white p-[1.8em]">
      <Emblem logo={logo} className="size-[2.6em]" />
      <p className="mt-[0.4em] text-soft">{name}</p>
      <p className="text-[1.8em] font-bold">{ministry}</p>
      <Bone className="mt-[1.2em] h-[2.6em]" />
      <Bone className="mt-[0.8em] h-[2.6em]" />
      <div className="mt-[1em] rounded-[0.7em] bg-button py-[0.7em] text-center font-semibold text-white">로그인</div>
    </div>
  </div>
);

const QUICK: IconName[] = ["clipboard-check", "pencil", "gem", "camera", "sprout", "tent"];

const HomeScene = ({ ministry, logo }: SceneProps) => (
  <div className="absolute inset-0 flex p-[1em]">
    <div className="w-[10em]">
      <p className="flex items-center gap-[0.4em] text-[1.1em] font-bold">
        <Emblem logo={logo} className="size-[1.8em]" />
        {ministry}
      </p>
      <div className="mt-[1em] rounded-[0.6em] bg-white p-[0.6em] font-semibold">홈</div>
      {["아이들", "예배", "행사", "사진"].map((menu) => (
        <p key={menu} className="p-[0.6em]">
          {menu}
        </p>
      ))}
    </div>
    <div className="flex-1 px-[2em] pt-[2em] text-center">
      <p className="text-[2em] font-bold">선생님, 안녕하세요</p>
      <div className="mt-[0.8em] flex items-center justify-between rounded-[1em] bg-white p-[0.7em] text-left text-soft">
        메뉴나 아이 이름
        <span className="rounded-[0.7em] bg-button px-[1em] py-[0.5em] text-white">이동</span>
      </div>
      <div className="mt-[0.8em] flex justify-around">
        {QUICK.map((icon) => (
          <Icon key={icon} name={icon} className="size-[1.8em] text-button" />
        ))}
      </div>
      <div className="mt-[1em] space-y-[0.7em] rounded-[1em] bg-white p-[1em]">
        <Bone className="h-[1.2em]" />
        <Bone className="h-[1.2em] w-2/3" />
      </div>
    </div>
  </div>
);

const Bone = ({ className }: { className: string }) => <div className={`rounded-[0.6em] border border-line bg-paper ${className}`} />;
