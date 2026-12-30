-- 보관 구역. 교회 밖에 열린 서버는 두 구역에 접근할 수 없다(app/zones.py).
create schema face;
create schema personal;

alter table face_templates set schema face;
alter table face.face_templates rename to templates;

-- 반과 담임. 아이 문서는 담당 반의 선생님과 관리자만 연다.
create table classes (
  id bigint generated always as identity primary key,
  name text not null unique check (name <> '')
);
create table class_teachers (
  class_id bigint not null references classes on delete cascade,
  teacher_id bigint not null references teachers on delete cascade,
  primary key (class_id, teacher_id)
);
alter table students add column class_id bigint references classes;

-- 아이 문서. 고칠 때마다 새 판본을 남기고, 번호가 가장 큰 판본이 현재 내용이다.
create table personal.child_revisions (
  student_id bigint not null references students on delete cascade,
  revision int not null check (revision > 0),
  body jsonb not null,
  change text not null,
  teacher_id bigint not null references teachers,
  saved_at timestamptz not null default now(),
  primary key (student_id, revision)
);

-- 태블릿 전용 웹앱의 등록 번호. 한 번 쓰면 지운다. 기기는 tablet 역할의 계정이다.
create table device_codes (
  teacher_id bigint primary key references teachers on delete cascade,
  code_hash bytea not null unique,
  expires_at timestamptz not null
);
alter table sessions add column seen_at timestamptz;
