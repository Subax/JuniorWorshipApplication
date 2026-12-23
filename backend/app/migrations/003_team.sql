alter table teachers
  add column phone text check (phone ~ '^01[0-9]{8,9}$'),
  -- 알림톡 발송 업체에 이름과 번호를 전달하는 데 본인이 동의한 날.
  add column alert_consent_on date,
  add column first_sunday date,
  add column serves boolean not null default true,
  add check (alert_consent_on is null or phone is not null);

create table duties (
  held_on date not null check (extract(isodow from held_on) = 7),
  kind text not null check (kind in ('prayer', 'notice')),
  teacher_id bigint not null references teachers,
  swap_wanted boolean not null default false,
  primary key (held_on, kind)
);

create table manittos (
  teacher_id bigint primary key references teachers,
  manito_id bigint not null references teachers check (manito_id <> teacher_id),
  greeted_at timestamptz
);

-- 보낼 알림. key가 같은 알림은 한 번만 만들어진다.
create table alerts (
  id bigint generated always as identity primary key,
  key text not null unique,
  teacher_id bigint not null references teachers,
  template text not null,
  variables jsonb not null,
  due_at timestamptz not null,
  state text not null default 'waiting' check (state in ('waiting', 'sent', 'failed', 'skipped')),
  attempts int not null default 0,
  error text
);
create index on alerts (due_at) where state = 'waiting';

create table face_login_consents (
  student_id bigint primary key references students on delete cascade,
  signed_on date not null
);
alter table face_templates drop constraint face_templates_student_id_fkey;
alter table face_templates add foreign key (student_id) references students on delete cascade;

create table newcomers (
  student_id bigint primary key references students on delete cascade,
  since date not null,
  mate_id bigint references students on delete set null check (mate_id <> student_id)
);
create table welcome_weeks (
  student_id bigint not null references newcomers on delete cascade,
  week int not null,
  teacher_id bigint not null references teachers,
  started_at timestamptz not null default now(),
  primary key (student_id, week)
);

create table attitudes (
  student_id bigint not null references students on delete cascade,
  held_on date not null,
  score int not null check (score between 1 and 3),
  teacher_id bigint not null references teachers,
  primary key (student_id, held_on)
);
create table awards (
  month date not null check (extract(day from month) = 1),
  kind text not null check (kind in ('perfect', 'on_time', 'attitude')),
  student_id bigint not null references students on delete cascade,
  primary key (month, kind, student_id)
);
