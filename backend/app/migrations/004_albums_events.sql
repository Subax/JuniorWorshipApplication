-- 이름을 모르거나 동의하지 않은 얼굴의 위치. 특징값은 저장하지 않고 흐림 처리에만 사용한다.
alter table photos add column unknown_boxes jsonb not null default '[]';
update photos set scanned_with = null;

create table albums (
  id bigint generated always as identity primary key,
  student_id bigint not null references photo_consents on delete cascade,
  token_hash bytea not null unique,
  pin_hash text not null,
  failures int not null default 0,
  created_by bigint not null references teachers,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null
);
create table album_photos (
  album_id bigint not null references albums on delete cascade,
  photo_id bigint not null references photos on delete cascade,
  primary key (album_id, photo_id)
);
create table album_sessions (
  token_hash bytea primary key,
  album_id bigint not null references albums on delete cascade,
  expires_at timestamptz not null
);

create table events (
  id bigint generated always as identity primary key,
  name text not null,
  held_on date not null,
  folder_id text not null unique,
  folder_link text
);
create table event_tasks (
  id bigint generated always as identity primary key,
  event_id bigint not null references events on delete cascade,
  title text not null,
  owner_id bigint references teachers,
  due_on date not null,
  done boolean not null default false
);
create index on event_tasks (event_id);

create table mottos (
  year int primary key,
  text text not null check (text <> '')
);
