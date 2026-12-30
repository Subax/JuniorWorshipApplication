import { post } from "../../api";
import { pictureUrl } from "../../church";
import { Emblem, Icon } from "../../icons";
import { Button, Field, Section, useAction } from "../../ui";
import { useDraft } from "./drafts";

export function Names() {
  const [church, change] = useDraft("church");
  const { busy, run } = useAction();
  const upload = (photo: File) =>
    run(async () => {
      const body = new FormData();
      body.append("photo", photo, "logo");
      const { id } = await post<{ id: string }>("/settings/pictures?kind=logo", body);
      change({ ...church, logo: id });
    });
  return (
    <div className="w-full max-w-160">
      <Section title="이름" icon="church">
        <div className="space-y-4">
          <Field
            label="교회 이름"
            hint="로그인 화면과 보호자 앨범에 나옵니다."
            maxLength={40}
            value={church.name}
            onChange={(event) => change({ ...church, name: event.target.value })}
          />
          <Field
            label="부서 이름"
            hint="메뉴 위쪽과 태블릿 첫 화면에 나옵니다."
            maxLength={40}
            value={church.ministry}
            onChange={(event) => change({ ...church, ministry: event.target.value })}
          />
        </div>
      </Section>
      <Section title="로고" icon="images">
        <div className="flex flex-wrap items-center gap-4">
          <span className="grid size-24 place-items-center rounded-2xl border border-line">
            <Emblem logo={church.logo && pictureUrl(church.logo)} className="size-16" />
          </span>
          <div className="flex flex-wrap gap-2">
            <label className="press inline-flex min-h-11.5 items-center gap-2 rounded-xl px-4.5 font-semibold inset-ring inset-ring-rim hover:bg-paper has-focus-visible:outline-3">
              <Icon name="upload" className="size-4.5" />
              로고 등록
              <input
                type="file"
                accept="image/*"
                className="sr-only"
                disabled={busy}
                onChange={(event) => {
                  const [photo] = event.target.files ?? [];
                  event.target.value = "";
                  if (photo) void upload(photo);
                }}
              />
            </label>
            {church.logo && (
              <Button tone="text" icon="trash-2" onClick={() => change({ ...church, logo: null })}>
                로고 삭제
              </Button>
            )}
          </div>
        </div>
        <p className="mt-3 text-soft">바탕이 투명한 정사각형 그림이 가장 잘 어울립니다. 로고가 없으면 새싹 그림이 나옵니다.</p>
      </Section>
    </div>
  );
}
