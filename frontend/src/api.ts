export type By = "date" | "year" | "grade" | "person" | "uploader" | "activity";

export interface Theme {
  main: string;
  ink: string;
  button: string;
  paper: string;
}
export type Place = "tablet" | "login" | "home";
/** veil은 글자가 잘 보이도록 사진 위에 바탕색을 덮는 농도. */
export interface Backdrop {
  url: string;
  veil: number;
}
export interface Church {
  name: string;
  ministry: string;
  theme: Theme;
  motto: string | null;
  face_login: boolean;
  kakao_login: boolean;
  grades: number[];
  logo: string | null;
  backgrounds: Record<Place, Backdrop | null>;
  /** 관리자가 켠 기능. */
  modules: string[];
}
export type Duties = "pastor" | "homeroom" | "events" | "broadcast";
export type TextSize = "normal" | "large" | "larger";
export type FirstStep = "profile" | "text_size" | "practice";
/** 선생님마다 저장하는 화면 설정과 첫 안내의 진행. */
export interface MyScreen {
  text_size: TextSize;
  steps: FirstStep[];
  classes: string[];
  next_step: FirstStep | null;
}
export interface Me {
  id: number;
  name: string;
  role: "admin" | "teacher" | "tablet";
  /** 학생용으로 등록한 기기. 돌아갈 선생님 화면이 없다. */
  dedicated: boolean;
  /** 관리자가 정해 준 비밀번호를 아직 바꾸지 않았다. 바꾸기 전에는 다른 주소가 열리지 않는다. */
  password_temporary: boolean;
  /** 둘러보기만 하는 데모 계정. 저장하는 요청은 서버가 모두 거절한다. */
  view_only: boolean;
  roles: Duties[];
  /** 이 선생님에게 닫힌 화면. 관리자가 역할마다 숨긴 화면과 역할이 없어 열 수 없는 화면이다. 이름은 메뉴의 주소와 같다. */
  closed: string[];
}
/** null은 아직 입력하지 않은 상태. 결석과 다르다. */
export type AttendanceState = "on_time" | "late" | "absent" | null;
export interface Attendee {
  id: number;
  name: string;
  grade: number;
  state: AttendanceState;
  attitude: number | null;
  class_name: string | null;
  /** 내가 담임인 반의 아이. */
  mine: boolean;
}
export interface Wallet {
  id: number;
  name: string;
  grade: number;
  balance: number;
  waiting: number;
}
export interface TalentBatch {
  id: number;
  target: string;
  reason: string;
  teacher: string;
  amount: number;
  students: number;
  cancelled: boolean;
}
export type TalentTarget = { kind: "everyone" } | { kind: "grade"; grade: number } | { kind: "student"; student_id: number };
export interface WaitingTalents {
  balance: number;
  gifts: { id: number; amount: number; reason: string }[];
}
export interface Group {
  key: string;
  label: string;
  count: number;
  cover: number;
  latest: string;
}
export interface Photo {
  id: number;
  width: number;
  height: number;
  folder_name: string;
  held_on: string;
  activity: string | null;
}
export interface Person {
  id: number;
  name: string;
}
export interface TabletStudent extends Person {
  pictures: boolean;
}
export interface PhotoDetail {
  id: number;
  file_name: string;
  drive_link: string | null;
  taken_at: string | null;
  uploaded_at: string;
  unknown_faces: number;
  folder_name: string;
  uploader: string;
  people: Person[];
}
export interface Question {
  photo_id: number;
  student_id: number;
  name: string;
  box: [number, number, number, number];
  width: number;
  height: number;
}
export interface UploadInfo {
  connected: boolean;
  sunday: string;
  folders: { folder_name: string; drive_link: string }[];
  issues: { name: string; reason: string; drive_link: string | null }[];
  sync: { finished_at: string | null; error: string | null };
  counts: { waiting: number; failed: number };
}
/** 빠진 방향이 있음, 등록한 지 오래됨, 사진 확인에서 자주 틀림. */
export type FaceAgain = "poses" | "old" | "wrong";
export interface Student {
  id: number;
  name: string;
  grade: number;
  photo_consent: string | null;
  face_consent: string | null;
  faces: number;
  /** 얼굴 재촬영을 권하는 까닭. 비어 있으면 상태가 좋다. */
  face_again: FaceAgain[];
  pictures: boolean;
  class_id: number | null;
  class_name: string | null;
  /** 내가 담임이거나 오늘 대타로 맡은 반의 아이. */
  mine: boolean;
}
export interface ClassRoom {
  id: number;
  name: string;
  teachers: Person[];
  students: number;
}
export interface TeacherAccount {
  id: number;
  login_id: string;
  name: string;
  role: "admin" | "teacher" | "tablet";
  /** 숫자만. */
  phone: string | null;
  serves_from: string | null;
  /** 이날이 지나면 사용이 중지된다. */
  serves_until: string | null;
  google_email: string | null;
  /** 기도와 광고 순서에 포함하는지. */
  serves: boolean;
  active: boolean;
  view_only: boolean;
  roles: Duties[];
  classes: string[];
}

export interface Duty {
  held_on: string;
  kind: "prayer" | "notice";
  teacher_id: number;
  teacher: string;
  swap_wanted: boolean;
}
export interface Today {
  sunday: string;
  duties: Duty[];
  swaps: Duty[];
  greetings: { id: number; name: string; serves_from: string }[];
  photo_questions: number;
  newcomers: number;
  backup_problem: string | null;
  todos: { id: number; kind: string; title: string; href: string }[];
}
export interface Newcomer {
  id: number;
  name: string;
  since: string;
  /** 완료한 주차 수. */
  done: number;
  weeks: { title: string; guide: string }[];
  records: WeekRecord[];
  /** 과정을 마치고 연결한 친구의 이름. */
  mate: string | null;
}
/** 시작했거나 완료한 주차. 완료하기 전에는 completed_at 뒤의 값이 비어 있다. */
export interface WeekRecord {
  week: number;
  started_at: string;
  completed_at: string | null;
  completer: string | null;
  /** 공용 태블릿에서 남겼다. completer는 로그인한 사람이 아니라 입력한 이름이다. */
  on_tablet: boolean;
  account: string | null;
  login_id: string | null;
}
export interface Item {
  emoji: string;
  text: string;
}
export type Page = { tip: string } & (
  | { kind: "read"; emoji: string; title: string; lines: { who: "teacher" | "friend" | "all"; text: string }[] }
  | { kind: "talk"; title: string; ideas: Item[] }
  | { kind: "flip"; title: string; cards: (Item & { back: string })[] }
  | { kind: "quiz"; question: string; choices: { text: string; why: string; correct: boolean }[] }
  | { kind: "mission"; title: string; spots: Item[] }
  | { kind: "profile"; title: string; picks: { label: string; options: Item[] }[] }
  | { kind: "video"; title: string; file: string }
  | { kind: "finish"; title: string }
);
export interface Week {
  title: string;
  guide: string;
  message: string;
  pages: Page[];
}
export interface Award {
  id: string;
  name: string;
  /** 후보를 모으는 방법. choice는 모든 학생 중에서 직접 고른다. */
  rule: "perfect" | "on_time" | "attitude" | "choice";
  used: boolean;
}
export interface Ballot {
  kinds: Award[];
  sundays: number;
  candidates: Record<string, Person[]>;
  winners: (Person & { kind: string })[];
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    /** 다른 사람이 먼저 고친 칸에 지금 저장된 값. 409에만 있다. */
    readonly current?: unknown,
  ) {
    super(message);
  }
}

/** 로그인이나 기기 연결이 끊긴 것을 알게 된 순간. */
export const SIGNED_OUT = "signed-out";

export async function call<T>(method: string, path: string, body?: unknown, ticket?: string): Promise<T> {
  const headers: Record<string, string> = ticket ? { "X-Ticket": ticket } : {};
  const init: RequestInit = { method, headers };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    headers["Content-Type"] = "application/json";
  }
  // 업데이트 도우미는 앱이 멈춘 동안에도 답하는 별도의 프로그램이라 주소가 다르다.
  const address = path.startsWith("/maintenance/") ? path : `/api${path}`;
  let response: Response;
  try {
    response = await fetch(address, init);
  } catch {
    throw new ApiError(0, "연결할 수 없습니다. 와이파이나 인터넷 연결을 확인해 주세요.");
  }
  if (response.ok) return (await response.json()) as T;
  if (response.status === 401) dispatchEvent(new Event(SIGNED_OUT));
  const problem = (await response.json().catch(() => null)) as { detail?: unknown; current?: unknown } | null;
  const detail = problem?.detail;
  const guess = response.status >= 500 ? "점검 중입니다. 잠시 후 다시 시도해 주세요." : "입력한 내용을 다시 확인해 주세요.";
  throw new ApiError(response.status, typeof detail === "string" ? detail : guess, problem?.current);
}

/** 답을 기다리는 읽기의 수. 앱을 처음 열 때 모두 끝난 뒤에 화면을 보여 준다(loading.tsx). */
export const reading = { count: 0 };
export const get = <T,>(path: string) => {
  reading.count += 1;
  return call<T>("GET", path).finally(() => {
    reading.count -= 1;
  });
};
export const post = <T,>(path: string, body?: unknown) => call<T>("POST", path, body);

/** 앱이 멈췄거나 점검 중이다. 잠시 뒤 자동으로 다시 연결될 수 있다. */
export const isAway = (error: unknown) => error instanceof ApiError && [0, 502, 503, 504].includes(error.status);

export const imageUrl = (id: number, size: "thumb" | "view") => `/api/photos/${id}/${size}.jpg`;

export const tagPerson = (photoId: number, studentId: number, present: boolean | null) =>
  post<PhotoDetail>(`/photos/${photoId}/people`, { student_id: studentId, present });
