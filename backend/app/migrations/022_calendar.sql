-- 행사 캘린더의 일정. 신청과 할 일이 있는 행사(events)보다 가벼운 한 줄이고, 행사 준비를 시작하면 행사 한 건과 이어진다.
create table plan_imports (
  id bigint generated always as identity primary key,
  year int not null,
  title text not null,
  how text not null check (how in ('table', 'excel', 'scan', 'file')),
  -- 결과 화면에 다시 보여 줄 것: 이미 있던 수, 등록하지 않은 줄과 이유, 매달 반복되는 줄, 연도에 대한 안내.
  notes jsonb not null,
  teacher_id bigint references teachers on delete set null,
  created_at timestamptz not null default now(),
  undone_at timestamptz
);
create table plans (
  id bigint generated always as identity primary key,
  title text not null check (title <> ''),
  kind text not null check (kind in ('season', 'program', 'event', 'staff')),
  starts_on date not null,
  ends_on date not null check (ends_on >= starts_on),
  -- 거짓이면 달만 정해진 일정. 날짜는 그 달의 1일로 둔다.
  dated boolean not null default true check (dated or (starts_on = ends_on and extract(day from starts_on) = 1)),
  tentative boolean not null default false,
  note text not null default '',
  -- 사람이 원본과 비교해 볼 점. 수정하거나 확인하면 비운다.
  checks text[] not null default '{}',
  event_id bigint unique references events on delete set null,
  import_id bigint references plan_imports,
  -- 표에서 등록한 그대로의 모습. 지금과 다르면 사람이 고친 일정이다.
  original jsonb,
  -- 사람이 지운 일정. 같은 표를 다시 넣어도 되살리지 않는다.
  removed_at timestamptz,
  -- '전체 등록 취소'로 없어진 일정. 없던 것으로 본다.
  undone boolean not null default false
);
create index on plans (import_id);

-- 달력에 보이는 전부. 행사와 이어진 일정은 행사의 이름과 날짜로 한 번만 나온다.
create view calendar_items as
  select p.id, p.event_id, coalesce(e.name, p.title) as title, p.kind, coalesce(e.held_on, p.starts_on) as starts_on,
         coalesce(e.ends_on, e.held_on, p.ends_on) as ends_on, p.dated or e.id is not null as dated, p.tentative and e.id is null as tentative,
         p.note, p.checks
  from plans p left join events e on e.id = p.event_id where p.removed_at is null and not p.undone
  union all
  select null, e.id, e.name, 'event', e.held_on, coalesce(e.ends_on, e.held_on), true, false, '', '{}'
  from events e where not exists (select from plans p where p.event_id = e.id and p.removed_at is null and not p.undone);
