import { type Head, type Tracker } from "./tracker";
import { isAway } from "../api";
import { grab, wait } from "../camera";

/** 아이 기준의 방향. 위에서 아이의 왼쪽으로 45도씩 돈다. 서버의 capture.Side와 같다. */
export const AROUND = ["up", "up_left", "left", "down_left", "down", "down_right", "right", "up_right"] as const;
export type Around = (typeof AROUND)[number];
export type Side = "front" | Around;
export type Counts = Record<Side, number>;
export type Trouble =
  | "nobody" | "many" | "closer" | "back" | "center" | "ahead" | "tilt" | "dark" | "backlit" | "bright" | "moving" | "turned" | "covered" | "other";

export interface Reply {
  say: Trouble | "good" | "next" | "wait";
  have: Counts;
}
/** 화면에 그릴 지금 상태. */
export interface View {
  trouble: Trouble | null;
  /** 동그라미의 색. 0은 빨강, 0.5는 노랑, 1은 초록. */
  fit: number;
  turning: boolean;
  caught: Around[];
  /** 고개가 향하는 쪽. 위가 0이고 아이의 왼쪽으로 커진다. 정면 가까이에서는 없다. */
  heading: number | null;
  /** 한동안 새로 모인 방향이 없을 때 알려 줄 방향. */
  next: Around | null;
}

const FRAME_PX = 640;
const LOOK_MS = 40;
/** 정면을 이만큼 가만히 보면 촬영을 시작한다. */
const STILL_MS = 350;
const FRONT_GAP_MS = 150;
/** 정면보다 이만큼(도) 더 돌리면 그쪽을 본 것이다. 위를 보기가 가장 어려우므로 가장 작다. */
const SIDEWAYS = 13;
const UPWARD = 8;
const DOWNWARD = 10;
const TOO_FAR = 45;
/** 시작할 때의 크기. 서버의 기준(face_shots.FRAMED)보다 조금 엄격해서, 초록이면 서버도 받는다. */
const FRAMED = 0.32;
const CLOSE = 0.25;
const TOO_CLOSE = 0.7;
/** 한 바퀴로 볼 만큼 모였으면, 이만큼 기다려 보고 나머지 칸이 없어도 마친다. 겨우 채웠으면 빈 쪽을 알려 주며 더 기다린다. */
const SETTLE_MS = 1_200;
const LAST_CALL_MS = 5_000;
const STUCK_MS = 2_500;
/** 얼굴이 맞기를 기다리는 시간과 한 바퀴를 기다리는 시간. */
const SEEK_MS = 90_000;
const TURN_MS = 40_000;
/** 서버가 알려 준 문제를 보여 주는 시간. */
const TOLD_MS = 1_000;
const RETRIES = 5;

const YELLOW = new Set<Trouble>(["closer", "back", "center", "ahead", "tilt", "moving", "turned"]);

/** 촬영 한 번의 진행. '이어서 촬영'을 누르면 그대로 이어 쓴다. */
export class Round {
  readonly caught = new Set<Around>();
  have: Partial<Counts> = {};
  /** 이 아이가 정면을 볼 때의 각도. 기기를 낮게 들면 정면도 위를 보는 것으로 재어지므로 여기에서부터 잰다. */
  level: { turn: number; lift: number } | null = null;

  constructor(
    readonly need: Counts,
    readonly enough: number,
  ) {}

  reset() {
    this.caught.clear();
    this.have = {};
    this.level = null;
  }
}

const near = (head: Head, across: number, down: number) => Math.abs(head.x - 0.5) < across && Math.abs(head.y - 0.5) < down;

function troubleOf(head: Head | null, level: Round["level"]): Trouble | null {
  if (!head) return "nobody";
  if (head.crowded) return "many";
  if (head.width > TOO_CLOSE) return "back";
  if (head.width < (level ? CLOSE : FRAMED)) return "closer";
  if (!(level ? near(head, 0.25, 0.3) : near(head, 0.14, 0.14))) return "center";
  if (level) return Math.hypot(head.turn - level.turn, head.lift - level.lift) > TOO_FAR ? "turned" : null;
  if (Math.abs(head.tilt) > 20) return "tilt";
  return Math.abs(head.turn) > 10 || Math.abs(head.lift) > 25 ? "ahead" : null;
}

const fitOf = (trouble: Trouble | null, head: Head | null) =>
  trouble === null ? 1 : trouble === "closer" && head ? 0.3 + 0.5 * Math.min(1, head.width / FRAMED) : YELLOW.has(trouble) ? 0.5 : 0;

/** 정면에서 벗어난 쪽과 정도. reach가 1이면 그쪽을 본 것이다. */
function aim(head: Head, level: { turn: number; lift: number }) {
  const lift = head.lift - level.lift;
  const [across, up] = [(head.turn - level.turn) / SIDEWAYS, lift / (lift > 0 ? UPWARD : DOWNWARD)];
  const heading = (Math.atan2(across, up) * 180) / Math.PI;
  return { heading, reach: Math.hypot(across, up), side: AROUND[(Math.round(heading / 45) + 8) % 8]! };
}

/**
 * 정면을 맞추면 시작하고, 고개를 돌리는 대로 여덟 방향을 모은다. 방향의 순서는 상관없다.
 * 각도는 기기에서 바로 재고, 방향마다 한 장면만 서버로 보낸다. 다 모였으면 true, 얼굴을 찾지 못했으면 false.
 */
export async function goRound(
  video: HTMLVideoElement,
  tracker: Tracker,
  round: Round,
  send: (side: Side, photo: Blob) => Promise<Reply>,
  show: (view: View) => void,
  onProgress: () => void,
  isLive: () => boolean,
): Promise<boolean> {
  const queue: { side: Side; photo: Promise<Blob> }[] = [];
  const from: { told?: { trouble: Trouble; until: number }; failed?: { error: unknown } } = {};
  let over = false;
  const has = (side: Side) => (round.have[side] ?? 0) >= round.need[side];
  const working = () => isLive() && !over;

  const deliver = async () => {
    let failures = 0;
    while (working()) {
      const first = queue[0];
      if (!first) {
        await wait(20);
        continue;
      }
      const began = Date.now();
      let reply: Reply;
      try {
        reply = await send(first.side, await first.photo);
        failures = 0;
      } catch (error) {
        if (!isAway(error) || ++failures >= RETRIES) throw error;
        await wait(1_000);
        continue;
      }
      if (reply.say === "wait") {
        await wait(120);
        continue;
      }
      queue.shift();
      round.have = reply.have;
      if (reply.say === "other") {
        round.reset();
        queue.length = 0;
      } else if (first.side !== "front" && !has(first.side)) round.caught.delete(first.side);
      if (reply.say !== "good" && reply.say !== "next") from.told = { trouble: reply.say, until: Date.now() + TOLD_MS };
      // 서버는 너무 자주 보낸 장면을 건너뛴다.
      await wait(110 - (Date.now() - began));
    }
  };
  const delivery = deliver().catch((error: unknown) => {
    from.failed = { error };
  });

  let until = Date.now() + (round.level ? TURN_MS : SEEK_MS);
  let stillSince = 0;
  let frontAt = 0;
  let newest = Date.now();
  let seen: Head[] = [];
  try {
    while (working()) {
      const now = Date.now();
      if (from.failed) throw from.failed.error;
      const head = tracker.look(video);
      const own = troubleOf(head, round.level);
      let heading: number | null = null;

      if (!round.level) {
        if (own || !head) {
          stillSince = 0;
          seen = [];
        } else {
          stillSince ||= now;
          seen.push(head);
          const waiting = queue.filter((one) => one.side === "front").length;
          if (now - stillSince >= STILL_MS && now - frontAt >= FRONT_GAP_MS && (round.have.front ?? 0) + waiting < round.need.front) {
            frontAt = now;
            queue.push({ side: "front", photo: grab(video, FRAME_PX, true) });
          }
          if (has("front")) {
            const mean = (pick: (one: Head) => number) => seen.reduce((sum, one) => sum + pick(one), 0) / seen.length;
            round.level = { turn: mean((one) => one.turn), lift: mean((one) => one.lift) };
            until = now + TURN_MS;
            newest = now;
            onProgress();
          }
        }
      } else if (head && !own) {
        const toward = aim(head, round.level);
        if (toward.reach > 0.4) heading = toward.heading;
        if (toward.reach >= 1 && !round.caught.has(toward.side)) {
          round.caught.add(toward.side);
          queue.push({ side: toward.side, photo: grab(video, FRAME_PX, true) });
          newest = now;
          onProgress();
        }
      }

      const sure = AROUND.filter(has).length;
      if (round.level && queue.length === 0 && (sure === AROUND.length || (sure >= round.enough && now - newest > (sure > round.enough ? SETTLE_MS : LAST_CALL_MS)))) return true;
      if (now > until) return round.level !== null;

      const trouble = from.told && from.told.until > now ? from.told.trouble : own;
      const stuck = round.level !== null && now - newest > STUCK_MS;
      show({
        trouble,
        fit: fitOf(trouble, head),
        turning: round.level !== null,
        caught: [...round.caught],
        heading,
        next: stuck ? (AROUND.find((side) => !round.caught.has(side)) ?? null) : null,
      });
      await wait(LOOK_MS - (Date.now() - now));
      // 계산이 오래 걸리는 기기에서도 화면을 그릴 틈을 준다.
      await new Promise(requestAnimationFrame);
    }
    return false;
  } finally {
    over = true;
    await delivery;
  }
}
