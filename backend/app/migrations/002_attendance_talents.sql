create table attendance (
  student_id bigint not null references students on delete cascade,
  held_on date not null,
  late boolean not null,
  arrived_at timestamptz,
  primary key (student_id, held_on)
);
create index on attendance (held_on);

-- 교사가 한 번 누른 지급 또는 차감. 되돌리기의 단위.
create table talent_batches (
  id bigint generated always as identity primary key,
  target text not null,
  reason text not null,
  created_by bigint not null references teachers,
  created_at timestamptz not null default now(),
  cancelled_at timestamptz
);

create table talent_entries (
  id bigint generated always as identity primary key,
  batch_id bigint not null references talent_batches,
  student_id bigint not null references students on delete cascade,
  amount int not null check (amount <> 0),
  -- 지급은 학생이 태블릿에서 받아야 잔액이 된다. 차감은 바로 반영된다.
  claimed_at timestamptz,
  check (amount > 0 or claimed_at is not null)
);
create index on talent_entries (student_id);
create index on talent_entries (batch_id);

create view talent_wallets as
  select s.id as student_id,
         coalesce(sum(e.amount) filter (where e.claimed_at is not null), 0)::int as balance,
         coalesce(sum(e.amount) filter (where e.claimed_at is null), 0)::int as waiting
  from students s
  left join (
    select e.* from talent_entries e join talent_batches b on b.id = e.batch_id where b.cancelled_at is null
  ) e on e.student_id = s.id
  group by s.id;
