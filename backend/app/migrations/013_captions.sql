-- 예배 자막 준비. 한 주(주일 날짜)가 한 묶음이다.
create table worship_weeks (
  held_on date primary key check (extract(isodow from held_on) = 7),
  -- 내용이 바뀔 때마다 1씩 커진다. 확인 완료와 전달은 이 번호에만 유효하므로, 고치면 저절로 다시 확인을 받는다.
  revision int not null default 1,
  -- 사람이 고치거나 확인하기 시작했는지.
  touched boolean not null default false,
  confirmed_revision int,
  confirmed_by bigint references teachers,
  confirmed_at timestamptz,
  -- 방송실의 자막이 같다고 확인한 판. verified_by가 비어 있으면 방송실 도우미가 검사한 것이다.
  verified_revision int,
  verified_by bigint references teachers,
  verified_at timestamptz
);

-- 목사님께 드리는 원고 링크. 해제하면 행을 지운다.
create table manuscript_links (
  id bigint generated always as identity primary key,
  name text not null check (name <> ''),
  token_hash bytea not null unique,
  created_by bigint not null references teachers,
  created_at timestamptz not null default now()
);
-- 외부 접수함. 교회 밖에 열린 서버는 넣기만 하고, 업무 서버가 옮긴 뒤 비운다.
-- 그 서버는 링크를 읽을 수 없으므로, 없는 링크는 외래 키가 거절한다.
create table manuscript_inbox (
  id bigint generated always as identity primary key,
  token_hash bytea not null references manuscript_links (token_hash) on delete cascade,
  held_on date,
  kind text check (kind in ('songs', 'sermon')),
  text text not null check (length(text) between 1 and 20000),
  received_at timestamptz not null default now()
);

-- 원고 판본. 고치지 않고 쌓기만 한다.
create table manuscripts (
  id bigint generated always as identity primary key,
  held_on date not null references worship_weeks,
  kind text not null check (kind in ('songs', 'sermon')),
  text text not null check (text <> ''),
  sender text not null,
  received_at timestamptz not null default now()
);
create index on manuscripts (held_on, kind, id);

-- 설교 자료 한 개. body의 < > 구절은 빨간 글씨이고, 빈 줄을 넣으면 두 장으로 나뉜다.
create table caption_slides (
  id bigint generated always as identity primary key,
  held_on date not null references worship_weeks,
  place int not null,
  name text not null,
  source text not null,
  body text not null,
  note text not null default '',
  video boolean not null default false,
  unsure text[] not null default '{}',
  unique (held_on, place)
);

create table worship_songs (
  id bigint generated always as identity primary key,
  held_on date not null references worship_weeks,
  place int not null,
  title text not null check (title <> ''),
  marks text[] not null default '{}',
  note text not null default '',
  unsure text[] not null default '{}',
  -- 셋 중 하나로 정해진다: 보관함의 곡, 방송반이 직접 확인한 곡, 받은 가사로 새로 만드는 곡.
  library_uuid text,
  by_hand boolean not null default false,
  lyrics text,
  unique (held_on, place),
  check (num_nonnulls(library_uuid, lyrics) + by_hand::int <= 1)
);

-- 사람이 확인한 곳. key는 내용으로 만들기 때문에 내용이 바뀌면 다시 확인한다.
create table caption_checks (
  held_on date not null references worship_weeks,
  key text not null,
  done_by bigint not null references teachers,
  done_at timestamptz not null default now(),
  primary key (held_on, key)
);

-- 확인 완료한 글 파일. 내용이 바뀌면 새 이름(2판)을 써서 방송실의 이전 파일을 덮어쓰지 않는다.
create table caption_files (
  held_on date not null references worship_weeks,
  base text not null,
  edition int not null,
  body text not null,
  primary key (held_on, base, edition)
);

-- 방송실 도우미. 등록 번호로 한 번 연결한다.
create table studios (
  id bigint generated always as identity primary key,
  name text not null check (name <> ''),
  code_hash bytea,
  code_expires_at timestamptz,
  token_hash bytea unique,
  seen_at timestamptz,
  propresenter text,
  problem text,
  playlist jsonb,
  library_at timestamptz
);
-- ProPresenter 보관함의 제목. 도우미가 통째로 새로 보낸다.
create table studio_library (
  uuid text primary key,
  title text not null,
  library text not null
);

create table deliveries (
  held_on date not null references worship_weeks,
  revision int not null,
  -- 비어 있으면 도우미(전용 MCP 도구)가 요청한 것이다.
  requested_by bigint references teachers,
  requested_at timestamptz not null default now(),
  checked_at timestamptz,
  -- 파일마다 비교한 결과.
  result jsonb,
  playlist text,
  playlist_problem text,
  finished_at timestamptz,
  primary key (held_on, revision)
);
