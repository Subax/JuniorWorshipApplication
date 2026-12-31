import { useState } from "react";
import { call, post } from "../../api";
import { CodeDialog } from "../../newlogin";
import { useWaiting } from "../../waiting";
import { Button, Confirm, Loaded, Section, momentOf, useLoad, useToast } from "../../ui";

export interface MyDevices {
  /** 처음 로그인하는 기기에서 확인 번호를 묻는지. 교회 안에서만 여는 앱은 묻지 않는다. */
  asks: boolean;
  devices: { id: number; name: string; seen_at: string; here: boolean; logged_in: boolean }[];
}
/** 내가 로그인한 기기. 잃어버린 기기를 여기에서 끊는다. */
export function MyDevicesSection({ onLogout }: { onLogout: () => void }) {
  const [load, reload] = useLoad<MyDevices>("/me/devices");
  const [coding, setCoding] = useState(false);
  const [leaving, setLeaving] = useState<MyDevices["devices"][number] | "all" | null>(null);
  const { kept, forget } = useWaiting();
  const toast = useToast();
  return (
    <Section title="내 기기" icon="smartphone">
      <Loaded load={load} retry={reload}>
        {({ asks, devices }) => (
          <>
            <ul className="divide-y divide-line border-y border-line">
              {devices.map((device) => (
                <li key={device.id} className="flex min-h-15 flex-wrap items-center gap-x-3 gap-y-1 py-2">
                  <span className="min-w-48 flex-1 leading-snug">
                    <b className="font-semibold">{device.name}</b>
                    <span className="block text-soft">
                      {device.here ? "지금 쓰는 기기" : `마지막 사용 ${momentOf(device.seen_at)}${device.logged_in ? "" : ", 로그아웃함"}`}
                    </span>
                  </span>
                  {!device.here && (
                    <Button tone="plain" onClick={() => setLeaving(device)}>
                      {device.logged_in ? "로그아웃" : "목록에서 삭제"}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
            <div className="mt-3 flex flex-wrap gap-2">
              {asks && (
                <Button tone="plain" icon="key-round" onClick={() => setCoding(true)}>
                  새 기기 확인 번호
                </Button>
              )}
              <Button tone="danger" icon="power" onClick={() => setLeaving("all")}>
                모든 기기 로그아웃
              </Button>
            </div>
            {coding && <CodeDialog onClose={() => setCoding(false)} />}
            {leaving === "all" ? (
              <Confirm
                title="모든 기기 로그아웃"
                action="모두 로그아웃"
                onClose={() => setLeaving(null)}
                onConfirm={async () => {
                  await post("/me/logout-everywhere");
                  forget();
                  onLogout();
                }}
              >
                <p>이 기기를 포함한 모든 기기에서 로그아웃합니다.</p>
                <p className="mt-2">
                  {asks ? "이 기기는 비밀번호로 다시 로그인하고, 다른 기기는 확인 번호도 다시 필요합니다." : "다시 쓰려면 비밀번호를 입력해야 합니다."}
                </p>
                {kept.length > 0 && <p className="mt-2 font-semibold">이 기기에 보관한 출석과 태도 {kept.length}건은 저장되지 않고 지워집니다.</p>}
              </Confirm>
            ) : (
              leaving && (
                <Confirm
                  title={`${leaving.name} ${leaving.logged_in ? "로그아웃" : "삭제"}`}
                  action={leaving.logged_in ? "로그아웃" : "삭제"}
                  onClose={() => setLeaving(null)}
                  onConfirm={async () => {
                    await call("DELETE", `/me/devices/${leaving.id}`);
                    await reload();
                    setLeaving(null);
                    toast({ text: leaving.logged_in ? "그 기기에서 로그아웃했습니다." : "목록에서 삭제했습니다." });
                  }}
                >
                  <p>
                    {asks ? "그 기기에서 다시 로그인하려면 비밀번호와 확인 번호가 필요합니다." : "그 기기에서 다시 쓰려면 비밀번호를 입력해야 합니다."}
                  </p>
                  {asks && leaving.logged_in && <p className="mt-2">내가 쓰는 기기가 아니면 비밀번호도 바꿔 주세요.</p>}
                </Confirm>
              )
            )}
          </>
        )}
      </Loaded>
    </Section>
  );
}
