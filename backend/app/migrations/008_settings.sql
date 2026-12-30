-- 화면에서 바꾼 설정. 행이 없는 항목은 설정 파일(church.toml)의 값을 쓴다.
create table church_settings (
  key text primary key,
  value jsonb not null
);
-- 변경 기록. before나 after가 비어 있으면 설정 파일의 값을 쓰던 때다.
create table setting_changes (
  id bigint generated always as identity primary key,
  key text not null,
  before jsonb,
  after jsonb,
  teacher_id bigint not null references teachers,
  changed_at timestamptz not null default now()
);
insert into church_settings
  select 'mottos', jsonb_build_object('years', jsonb_object_agg(year::text, text)) from mottos having count(*) > 0;
drop table mottos;

-- 로그인 전 화면과 보호자 앨범에서도 읽는 항목. 발신 번호 같은 나머지는 교회 안에서만 읽는다.
create view shown_settings as
  select key, value from church_settings
  where key in ('church', 'theme', 'mottos', 'grades', 'modules', 'backgrounds');

-- 로고와 배경 사진. 데이터베이스에 두어 백업, 복원, 설정 묶음에 함께 들어간다.
create table church_pictures (
  id text primary key,
  media_type text not null,
  body bytea not null,
  -- 가장 어두운 부분의 밝기(0~1). 글자가 보이도록 덮는 농도를 계산한다.
  shade real not null,
  saved_at timestamptz not null default now()
);

-- 외부 서비스의 열쇠. 암호화한 값만 저장한다.
create table connection_keys (
  name text primary key,
  sealed bytea not null,
  tail text not null,
  saved_at timestamptz not null default now()
);

-- 보관한 학생은 명단, 출석, 태블릿, 사진 분류에서 빠지고 기록은 남는다.
alter table students add column archived_on date;

-- 관리자 여부는 teachers.role에 있다. 아래 역할은 한 사람이 여러 개를 맡을 수 있다.
create table teacher_roles (
  teacher_id bigint not null references teachers on delete cascade,
  role text not null check (role in ('pastor', 'homeroom', 'events', 'broadcast')),
  primary key (teacher_id, role)
);
insert into teacher_roles select distinct teacher_id, 'homeroom' from class_teachers;

alter table teachers
  add column text_size text not null default 'normal' check (text_size in ('normal', 'large', 'larger')),
  -- 첫 로그인 안내에서 마친 단계.
  add column first_steps text[] not null default '{}' check (first_steps <@ array['profile', 'text_size', 'practice']);

-- 관리자가 추가한 아이 문서의 칸. 값은 문서의 custom에 번호로 저장하며, 칸은 지우지 않고 숨긴다.
create table child_fields (
  id bigint generated always as identity primary key,
  name text not null unique check (name <> ''),
  kind text not null check (kind in ('text', 'date', 'choice')),
  choices text[] not null default '{}',
  hidden boolean not null default false,
  check ((kind = 'choice') = (cardinality(choices) > 0))
);

-- 시상 종류는 설정에서 추가할 수 있다.
alter table awards drop constraint awards_kind_check;

-- 모듈이 등록하는 확인할 일. key가 같은 일은 한 번만 생긴다. 제목에 학생 정보를 쓰지 않는다.
create table todos (
  id bigint generated always as identity primary key,
  key text not null unique,
  kind text not null,
  title text not null,
  href text not null,
  role text check (role in ('admin', 'pastor', 'homeroom', 'events', 'broadcast')),
  teacher_id bigint references teachers on delete cascade,
  created_at timestamptz not null default now(),
  done_at timestamptz,
  done_by bigint references teachers,
  check ((role is null) <> (teacher_id is null))
);
create index on todos (created_at) where done_at is null;
