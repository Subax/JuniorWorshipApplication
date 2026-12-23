create table teachers (
  id bigint generated always as identity primary key,
  login_id text not null unique,
  name text not null,
  password_hash text not null,
  role text not null check (role in ('admin', 'teacher', 'tablet')),
  google_email text unique check (google_email = lower(google_email)),
  active boolean not null default true
);

create table sessions (
  token_hash bytea primary key,
  teacher_id bigint not null references teachers on delete cascade,
  expires_at timestamptz not null
);

create table login_failures (
  login_id text not null,
  failed_at timestamptz not null default now()
);
create index on login_failures (login_id, failed_at);

create table access_log (
  id bigint generated always as identity primary key,
  teacher_id bigint references teachers,
  action text not null,
  target text not null default '',
  at timestamptz not null default now()
);

create table students (
  id bigint generated always as identity primary key,
  name text not null check (name <> ''),
  -- 1학년이던 해. 학년은 연도에서 계산하므로 새해에 진급 작업이 필요 없다.
  first_grade_year int not null,
  -- 보호자가 등록 동의서에 서명한 날. 동의서 없이는 등록할 수 없다.
  consent_signed_on date not null,
  created_at timestamptz not null default now()
);

-- 행이 있으면 동의한 상태. 철회하면 행을 삭제하고 이력은 access_log에 남긴다.
create table photo_consents (
  student_id bigint primary key references students on delete cascade,
  signed_on date not null
);

create table face_templates (
  id bigint generated always as identity primary key,
  student_id bigint not null references photo_consents on delete cascade,
  model text not null,
  embedding bytea not null,
  expires_on date not null
);

create table activities (
  id bigint generated always as identity primary key,
  held_on date not null,
  name text,
  folder_name text not null unique,
  drive_link text,
  check (name is not null or extract(isodow from held_on) = 7)
);

create table uploaders (
  id bigint generated always as identity primary key,
  identity text not null unique,
  email text,
  display_name text not null
);

create table photos (
  id bigint generated always as identity primary key,
  drive_id text not null unique,
  activity_id bigint not null references activities,
  uploader_id bigint not null references uploaders,
  file_name text not null,
  drive_link text,
  uploaded_at timestamptz not null,
  taken_at timestamptz,
  state text not null default 'new' check (state in ('new', 'ready', 'failed')),
  attempts int not null default 0,
  width int,
  height int,
  scanned_with text,
  unknown_faces int not null default 0,
  missing_since timestamptz
);
create index on photos (activity_id);
create index on photos (uploader_id);

create table photo_people (
  photo_id bigint not null references photos on delete cascade,
  student_id bigint not null references photo_consents on delete cascade,
  status text not null check (status in ('auto', 'ask', 'confirmed', 'rejected')),
  score real,
  box real[] check (array_length(box, 1) = 4),
  primary key (photo_id, student_id)
);
create index on photo_people (student_id);

create view shown_photos as
  select * from photos where state = 'ready' and missing_since is null;

create view tagged_people as
  select * from photo_people where status in ('auto', 'confirmed');

create table drive_issues (
  drive_id text primary key,
  name text not null,
  reason text not null,
  drive_link text
);

create table sync_status (
  only_row boolean primary key default true check (only_row),
  finished_at timestamptz,
  error text
);
insert into sync_status default values;
