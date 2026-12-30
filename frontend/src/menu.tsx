import type { ReactNode } from "react";
import type { Church, Duties, Me } from "./api";
import type { IconName } from "./icons";
import { AlbumScreen } from "./screens/Album";
import { AttendanceScreen } from "./screens/Attendance";
import { AwardsScreen } from "./screens/Awards";
import { DiscussionsScreen } from "./screens/discussion/Discussions";
import { SeedsScreen } from "./screens/discussion/Seeds";
import { DriveScreen } from "./screens/drive/Drive";
import { EventsScreen } from "./screens/Events";
import { GalleryScreen, GroupScreen, isBy } from "./screens/Gallery";
import { HomeScreen } from "./screens/Home";
import { NewcomersScreen } from "./screens/Newcomers";
import { ReviewScreen } from "./screens/Review";
import { TalentsScreen } from "./screens/Talents";
import { UploadScreen } from "./screens/Upload";
import { WorshipScreen } from "./screens/Worship";
import { CaptionsScreen } from "./screens/captions/Captions";
import { CareScreen } from "./screens/care/Care";
import { ChildrenScreen } from "./screens/child/Children";
import { CoverScreen } from "./screens/cover/Cover";
import { LessonScreen } from "./screens/lesson/Lesson";
import { OrdersScreen } from "./screens/orders/Orders";
import { Phones } from "./screens/orders/Phones";
import { SafetyScreen } from "./screens/safety/Safety";
import { Ai } from "./screens/settings/Ai";
import { AlertTexts } from "./screens/settings/Alerts";
import { ArchivedStudents } from "./screens/settings/Archived";
import { AwardRules } from "./screens/settings/AwardRules";
import { Backgrounds } from "./screens/settings/Backgrounds";
import { Backups } from "./screens/settings/Backups";
import { Bundle } from "./screens/settings/Bundle";
import { Changes } from "./screens/settings/Changes";
import { CaptionRules } from "./screens/settings/CaptionRules";
import { ChildFields } from "./screens/settings/ChildFields";
import { ChoiceLists } from "./screens/settings/ChoiceLists";
import { ClassesScreen } from "./screens/settings/Classes";
import { Colors } from "./screens/settings/Colors";
import { Connections } from "./screens/settings/Connections";
import { FaceRules } from "./screens/settings/FaceRules";
import { Features } from "./screens/settings/Features";
import { MySettingsScreen } from "./screens/settings/Mine";
import { Mottos } from "./screens/settings/Mottos";
import { Names } from "./screens/settings/Names";
import { OrderAccount } from "./screens/settings/OrderAccount";
import { Perspectives } from "./screens/settings/Perspectives";
import { Preview } from "./screens/settings/Preview";
import { Promotion } from "./screens/settings/Promotion";
import { RoleScreens } from "./screens/settings/RoleScreens";
import { Roster } from "./screens/settings/Roster";
import { RosterImport } from "./screens/settings/RosterImport";
import { SoundLink } from "./screens/settings/SoundLink";
import { StudioAi } from "./screens/settings/StudioAi";
import { Studios } from "./screens/settings/Studios";
import { TabletsScreen } from "./screens/settings/Tablets";
import { TalentRules } from "./screens/settings/TalentRules";
import { Teachers } from "./screens/settings/Teachers";
import { TextbookEditor } from "./screens/settings/TextbookEditor";
import { Updates } from "./screens/settings/Updates";
import { WorshipRules } from "./screens/settings/WorshipRules";
import { SoundScreen } from "./screens/sound/Sound";
import { WeeklyScreen } from "./screens/weekly/Weekly";
import type { Key } from "./screens/settings/drafts";
import { WikiScreen } from "./screens/wiki/Wiki";

/** 화면을 그릴 때 필요한 것. rest는 주소에서 화면 이름 뒤에 붙은 값이다. */
export interface Visit {
  church: Church;
  me: Me;
  rest: string[];
  /** 같은 메뉴의 다른 화면으로 가는 탭. */
  tabs: ReactNode;
  onLogout: () => void;
  onReviewed: (left: number) => void;
  /** 교회의 이름, 색, 배경을 다시 읽는다. */
  onChurch: () => Promise<void>;
}

/** 설정 묶음 하나를 나눈 화면. */
export interface Part {
  /** 묶음의 주소 뒤에 붙는 마디. 첫 화면은 비워 둔다. */
  route: string;
  name: string;
  words?: string;
  /** 관리자가 켠 교회에서만 보이는 기능. 여러 개이면 하나만 켜도 보인다. */
  module?: string | string[];
  /** 적용을 눌러야 저장되는 설정. */
  keys?: Key[];
  /** 오른쪽의 미리보기. */
  aside?: (visit: Visit) => ReactNode;
  render: (visit: Visit) => ReactNode;
}

export interface Page {
  /** 주소의 첫 마디. "#/children"의 children. */
  route: string;
  name: string;
  icon: IconName;
  /** 홈의 입력칸에서 함께 찾는 말. */
  words?: string;
  admin?: true;
  /** 이 역할의 선생님과 관리자에게만 보인다. */
  roles?: Duties[];
  /** 관리자가 켠 교회에서만 보이는 기능. 여러 개이면 하나만 켜도 보인다. */
  module?: string | string[];
  /** 뒤에 번호가 있어야 열리는 화면. 메뉴와 검색에 나오지 않는다. 값은 이 화면이 딸린 화면의 주소이고, 그 화면과 함께 숨는다. */
  inner?: string;
  /** 칸이 여러 개여서 위쪽 줄까지 직접 그리는 화면. */
  whole?: true;
  /** 설정 목록에서 이름 아래에 적는 설명. */
  note?: string;
  /** 설정 묶음에만 있다. 이때는 render 대신 parts의 화면을 그린다. */
  parts?: [Part, ...Part[]];
  render?: (visit: Visit) => ReactNode;
}

export interface Menu {
  name: string;
  icon: IconName;
  /** 사이드바 위쪽의 업무 메뉴와 아래쪽의 기기 메뉴. */
  place: "work" | "device";
  /** 휴대폰 아래 메뉴에도 나온다. 나머지는 '전체'에서 연다. */
  thumb?: true;
  pages: [Page, ...Page[]];
}

export const MENUS: Menu[] = [
  {
    name: "홈",
    icon: "house",
    place: "work",
    thumb: true,
    pages: [{ route: "", name: "홈", icon: "house", words: "확인이 필요한 일", render: ({ church, me }) => <HomeScreen church={church} me={me} /> }],
  },
  {
    name: "아이들",
    icon: "smile",
    place: "work",
    thumb: true,
    pages: [
      {
        route: "children",
        name: "아이 문서",
        icon: "file-text",
        words: "학생 명단 기록 심방 상담 알레르기 연락처 동의 얼굴",
        whole: true,
        render: ({ church, me, rest, tabs }) => <ChildrenScreen church={church} me={me} open={rest[0]} tabs={tabs} />,
      },
      { route: "attendance", name: "출석 체크", icon: "clipboard-check", words: "지각 결석 예배 태도", render: ({ rest: [day] }) => <AttendanceScreen key={day} given={day} /> },
      { route: "care", name: "결석 돌봄", icon: "heart-handshake", module: "care", words: "연속 결석 안부 문구 생일 전화 문자", render: () => <CareScreen /> },
      {
        route: "safety",
        name: "안전 카드",
        icon: "shield-plus",
        module: "safety",
        words: "알레르기 비상 연락처 보호자 전화번호 데려갈 사람 사고 기록 응급 다침",
        whole: true,
        render: ({ rest, tabs }) => <SafetyScreen open={rest[0]} tabs={tabs} />,
      },
      { route: "talents", name: "달란트", icon: "gem", words: "달란트 지급 달란트 시장 사용", render: ({ church }) => <TalentsScreen church={church} /> },
      { route: "newcomers", name: "새 친구", icon: "sprout", words: "환영 과정 교재 메이트", render: () => <NewcomersScreen /> },
      { route: "awards", name: "시상식", icon: "award", words: "개근상 수상자", render: ({ church, me }) => <AwardsScreen church={church} me={me} /> },
    ],
  },
  {
    name: "예배",
    icon: "church",
    place: "work",
    thumb: true,
    pages: [
      {
        route: "captions",
        name: "주일 준비",
        icon: "captions",
        module: "captions",
        roles: ["pastor", "homeroom", "events", "broadcast"],
        words: "자막 원고 설교 송리스트 찬양 가사 방송실",
        whole: true,
        render: ({ me, rest, tabs }) => <CaptionsScreen me={me} rest={rest} tabs={tabs} />,
      },
      { route: "worship", name: "기도와 광고 순서", icon: "calendar-days", words: "예배 편성 교체", render: ({ church, me }) => <WorshipScreen church={church} me={me} /> },
      { route: "cover", name: "일정과 대타", icon: "calendar-sync", module: "roster", words: "못 오는 날 결석 휴가 대신 교체 담임", render: ({ me }) => <CoverScreen me={me} /> },
      {
        route: "sound",
        name: "음향",
        icon: "audio-lines",
        module: "sound",
        roles: ["pastor", "homeroom", "events", "broadcast"],
        words: "콘솔 장면 볼륨 마이크 소리 자동 믹스 백업",
        render: ({ me, rest }) => <SoundScreen part={rest[0]} admin={me.role === "admin"} />,
      },
      {
        route: "lesson",
        name: "공과 나눔지",
        icon: "book-open",
        module: "lesson",
        words: "소그룹 나눔 질문 설교 인쇄 학년",
        whole: true,
        render: ({ me, rest, tabs }) => <LessonScreen me={me} open={rest[0]} tabs={tabs} />,
      },
    ],
  },
  {
    name: "행사",
    icon: "tent",
    place: "work",
    pages: [
      {
        route: "events",
        name: "행사 준비",
        icon: "tent",
        words: "할 일 담당자 문서 캠프 수련회 신청 식사 인원 식수 방 배정 공지 영수증 결산 후기 인원 확인 캘린더 달력 일정표 연간 계획",
        whole: true,
        render: ({ church, me, rest }) => <EventsScreen church={church} me={me} rest={rest} />,
      },
    ],
  },
  {
    name: "신청과 입금",
    icon: "wallet",
    place: "work",
    pages: [
      {
        route: "orders",
        name: "신청 목록",
        icon: "wallet",
        roles: ["events", "pastor"],
        module: ["orders", "events"],
        words: "신청과 입금 QT책 큐티 단톡방 계좌 입금 확인 거래 내역 보낼 편지함",
        whole: true,
        render: ({ church, me, rest }) => <OrdersScreen books={church.modules.includes("orders")} me={me} at={rest[0]} inside={rest[1]} />,
      },
    ],
  },
  {
    name: "토론",
    icon: "lightbulb",
    place: "work",
    pages: [
      {
        route: "discussions",
        name: "토론 목록",
        icon: "lightbulb",
        module: "discussion",
        words: "회의 안건 의견 아이디어 투표 해 본 결과 돌아보기 생각 모으기",
        whole: true,
        render: ({ me, rest, tabs }) => <DiscussionsScreen me={me} open={rest[0]} tabs={tabs} />,
      },
      { route: "seeds", name: "아이디어 보관함", icon: "sprout", module: "discussion", words: "씨앗 지난 토론 카드", render: () => <SeedsScreen /> },
    ],
  },
  {
    name: "문서",
    icon: "library",
    place: "work",
    pages: [
      {
        route: "wiki",
        name: "주니어 위키",
        icon: "library",
        module: "wiki",
        words: "문서 지난 행사 정리 배운 점 준비물 장소 업체 질문",
        whole: true,
        render: ({ me, rest, tabs }) => <WikiScreen me={me} rest={rest} tabs={tabs} />,
      },
      {
        route: "drive",
        name: "구글 드라이브",
        icon: "folder",
        module: "drive",
        words: "문서 파일 폴더 결산 양식 PDF 표",
        whole: true,
        render: ({ me, rest, tabs }) => <DriveScreen me={me} place={rest[0]} open={rest[1]} tabs={tabs} />,
      },
      { route: "weekly", name: "주간 요약", icon: "chart-column", module: "weekly", roles: ["pastor"], words: "보고서 출석 수 새 친구 인쇄", render: () => <WeeklyScreen /> },
    ],
  },
  {
    name: "사진",
    icon: "images",
    place: "work",
    thumb: true,
    pages: [
      {
        route: "photos",
        name: "사진첩",
        icon: "images",
        words: "갤러리 날짜 학년 아이별 인물 활동",
        render: ({ rest: [by = "date", key] }) => {
          const view = isBy(by) ? by : "date";
          return key === undefined ? <GalleryScreen by={view} /> : <GroupScreen key={`${view}/${key}`} by={view} groupKey={key} />;
        },
      },
      { route: "upload", name: "사진 등록", icon: "upload", words: "올리기 드라이브 특별활동", render: () => <UploadScreen /> },
      { route: "review", name: "사진 확인", icon: "scan-face", words: "얼굴 이름", render: ({ onReviewed }) => <ReviewScreen onCount={onReviewed} /> },
      {
        route: "album",
        name: "보호자 앨범",
        icon: "images",
        inner: "photos",
        render: ({ rest }) => <AlbumScreen key={rest[0]} studentId={Number(rest[0])} />,
      },
    ],
  },
  {
    name: "설정",
    icon: "settings-2",
    place: "device",
    pages: [
      {
        route: "church",
        name: "교회와 화면",
        icon: "palette",
        admin: true,
        note: "이름, 배경, 색, 표어",
        parts: [
          { route: "", name: "배경 사진", keys: ["backgrounds"], words: "태블릿 로그인 홈 화면 기간", aside: () => <Preview />, render: () => <Backgrounds /> },
          { route: "colors", name: "대표 색", keys: ["theme"], words: "테마 버튼 색상", aside: () => <Preview />, render: () => <Colors /> },
          { route: "names", name: "이름과 로고", keys: ["church"], words: "교회 이름 부서", aside: () => <Preview />, render: () => <Names /> },
          { route: "mottos", name: "표어", keys: ["mottos"], words: "연도", render: () => <Mottos /> },
        ],
      },
      {
        route: "roster",
        name: "학생 명단",
        icon: "users-round",
        admin: true,
        note: "추가, 엑셀, 새 학년",
        parts: [
          { route: "", name: "명단", words: "학생 추가 수정 반 이동 합치기 병합 중복", render: ({ church }) => <Roster grades={church.grades} /> },
          { route: "import", name: "엑셀 등록", words: "파일 한 번에 추가", render: ({ church }) => <RosterImport grades={church.grades} /> },
          { route: "promotion", name: "새 학년 진급", words: "졸업 반 편성", render: () => <Promotion /> },
          { route: "archived", name: "보관한 학생", words: "졸업 영구 삭제 복구", render: () => <ArchivedStudents /> },
        ],
      },
      {
        route: "teachers",
        name: "선생님과 권한",
        icon: "user-round-cog",
        admin: true,
        note: "역할, 비밀번호, 태블릿",
        parts: [
          { route: "", name: "선생님", words: "계정 아이디 추가 전화번호 사역 기간 시작일 종료일 비밀번호 초기화 역할 권한 관리자 사용 중지", render: ({ me }) => <Teachers me={me} /> },
          {
            route: "screens",
            name: "역할별 화면",
            keys: ["screens"],
            words: "메뉴 숨김 보임 담임 교역자 행사 담당 방송반 역할 없음 미리 보기 관리자만 잠금",
            render: ({ church }) => <RoleScreens church={church} />,
          },
          { route: "tablets", name: "태블릿", words: "기기 등록 번호 연결 해제 공용 비밀번호 돌아오기 잠금", render: () => <TabletsScreen /> },
        ],
      },
      {
        route: "rules",
        name: "운영 기준",
        icon: "sliders-horizontal",
        admin: true,
        note: "예배 시각, 반, 달란트",
        parts: [
          { route: "", name: "예배와 출석", keys: ["worship", "grades", "absence"], words: "예배 시각 지각 학년 결석 알림", render: ({ church }) => <WorshipRules care={church.modules.includes("care")} /> },
          { route: "classes", name: "반과 담임", words: "반 추가 담당", render: () => <ClassesScreen /> },
          { route: "talents", name: "달란트", keys: ["talents"], words: "지급 기준 개수", render: () => <TalentRules /> },
          { route: "awards", name: "시상", keys: ["awards"], words: "개근상 시상 종류", render: () => <AwardRules /> },
          { route: "faces", name: "얼굴 인식", keys: ["faces"], words: "사진 태블릿 기준", render: () => <FaceRules /> },
          { route: "orders", name: "신청과 입금 계좌", module: ["orders", "events"], keys: ["orders"], words: "QT책 은행 계좌번호 예금주 보관 기한 자동 발송", render: () => <OrderAccount /> },
          { route: "captions", name: "예배 자막", keys: ["captions"], module: "captions", words: "긴 글 예배 길이 템플릿 견본 글꼴", render: () => <CaptionRules /> },
        ],
      },
      {
        route: "texts",
        name: "문구와 교재",
        icon: "message-square-text",
        admin: true,
        note: "알림, 교재, 관점 카드",
        parts: [
          { route: "", name: "알림 문구", keys: ["alerts"], words: "카톡 알림톡 발송 시각 직접 만든 알림 추가 공지 예약", render: () => <AlertTexts /> },
          { route: "fields", name: "아이 문서 양식", words: "칸 추가 항목", render: () => <ChildFields /> },
          { route: "choices", name: "선택 목록", keys: ["choices"], words: "기록 종류 영수증 분류 추가 삭제", render: () => <ChoiceLists /> },
          { route: "textbook", name: "새 친구 교재", keys: ["textbook"], words: "환영 과정 퀴즈", render: () => <TextbookEditor /> },
          { route: "perspectives", name: "토론 관점 카드", keys: ["perspectives"], words: "질문 토론", render: () => <Perspectives /> },
        ],
      },
      {
        route: "connections",
        name: "기능과 연결",
        icon: "plug",
        admin: true,
        note: "AI, 카카오 연결",
        parts: [
          { route: "", name: "연결", words: "연결 키 열쇠 제미나이 AI 카카오 솔라피 구글 드라이브", render: () => <Connections /> },
          { route: "features", name: "기능", keys: ["modules"], words: "모듈 켜기 끄기", render: () => <Features /> },
          { route: "ai", name: "AI 설정", keys: ["ai"], words: "제미나이 구글 요금 한도 모델 보내는 자료", render: () => <Ai /> },
          { route: "bank", name: "입금 알림", module: ["orders", "events"], words: "휴대폰 단축어 은행 입금 QT책", render: ({ me }) => <Phones me={me} /> },
          { route: "studio", name: "방송실 맥", module: "captions", words: "자막 도우미 등록 번호 ProPresenter AI 도구", render: () => (<><Studios /><StudioAi /></>) },
          { route: "sound", name: "음향 연결", module: "sound", words: "콘솔 Mixing Station 도우미 볼륨 방송실 맥", render: ({ church }) => <SoundLink captions={church.modules.includes("captions")} /> },
        ],
      },
      {
        route: "updates",
        name: "업데이트와 백업",
        icon: "refresh-cw",
        admin: true,
        note: "새 버전, 복원",
        parts: [
          { route: "", name: "업데이트", words: "새 버전 설치 예약", render: () => <Updates /> },
          { route: "backups", name: "백업과 복원", words: "저장 공간 되돌리기", render: () => <Backups /> },
          { route: "bundle", name: "설정 옮기기", words: "설정 묶음 파일 내보내기 가져오기 다른 교회", render: () => <Bundle /> },
        ],
      },
      {
        route: "changes",
        name: "변경 기록",
        icon: "history",
        admin: true,
        note: "누가 언제 바꿨는지",
        parts: [{ route: "", name: "변경 기록", words: "이전 설정 복구 되돌리기", render: () => <Changes /> }],
      },
      {
        route: "settings",
        name: "내 설정",
        icon: "user-round",
        note: "글자 크기, 알림",
        parts: [
          {
            route: "",
            name: "내 설정",
            words: "글자 크기 카톡 알림 카카오 비밀번호 로그아웃 안내 다시 보기",
            render: ({ church, me, rest, onLogout }) => <MySettingsScreen church={church} me={me} kakaoResult={rest[0]} onLogout={onLogout} />,
          },
        ],
      },
    ],
  },
];

/** 이름을 바꾸기 전의 주소. 즐겨찾기로 들어와도 같은 화면이 열린다. */
export const OLD_ROUTES: Record<string, string[]> = {
  today: [""],
  students: ["children"],
  classes: ["rules", "classes"],
  tablets: ["teachers", "tablets"],
  accounts: ["teachers"],
  motto: ["church", "mottos"],
};

const turnedOn = ({ module = [] }: { module?: string | string[] }, church: Church) =>
  module.length === 0 || [module].flat().some((name) => church.modules.includes(name));

const opens = (page: Page, me: Me, church: Church) =>
  (!page.admin || me.role === "admin") &&
  (!page.roles || me.role === "admin" || page.roles.some((role) => me.roles.includes(role))) &&
  !me.closed.includes(page.inner ?? page.route) &&
  turnedOn(page, church);

export const pagesFor = (menu: Menu, me: Me, church: Church) => menu.pages.filter((page) => !page.inner && opens(page, me, church));

/** 꺼진 기능의 설정은 나오지 않는다. */
export const partsFor = (page: Page, church: Church) => (page.parts ?? []).filter((part) => turnedOn(part, church));

/** 이 선생님이 볼 화면이 하나도 없는 메뉴는 나오지 않는다. */
export const menusFor = (me: Me, church: Church) => MENUS.filter((menu) => pagesFor(menu, me, church).length > 0);

/** 주소에 맞는 메뉴와 화면. 열 수 없는 화면이면 그 메뉴의 첫 화면으로 간다. */
export function placeOf(route: string, me: Me, church: Church): { menu: Menu; page: Page } {
  const menu = MENUS.find((each) => each.pages.some((page) => page.route === route && opens(page, me, church)));
  const page = menu?.pages.find((each) => each.route === route);
  if (menu && page) return { menu, page };
  const near = menusFor(me, church).find((each) => each.pages.some((one) => one.route === route)) ?? MENUS[0]!;
  return { menu: near, page: pagesFor(near, me, church)[0]! };
}

/** 설정 묶음에서 이 교회가 쓰는 화면만 남긴다. */
export const partsOf = (page: Page, church: Church) => (page.parts ?? []).filter((part) => turnedOn(part, church));

export const hrefOf = (page: Page, part?: Part) => `#/${page.route}${part?.route ? `/${part.route}` : ""}`;

/** 메뉴에서 그 화면을 찾는 말. 화면이 하나뿐인 메뉴는 이름만 적는다. */
export function placeText(route: string): string {
  const menu = MENUS.find(({ pages }) => pages.some((page) => page.route === route))!;
  const page = menu.pages.find((each) => each.route === route)!;
  return menu.pages.length > 1 ? `'${menu.name}' 메뉴의 '${page.name}'` : `'${menu.name}' 메뉴`;
}

/** 화면이 준비된 기능. 관리자가 켤 수 있다. */
export const READY_MODULES = [...new Set(MENUS.flatMap((menu) => menu.pages.flatMap((page) => page.module ?? [])))];
