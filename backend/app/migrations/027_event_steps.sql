-- 행사마다 고르는 준비 단계. 끈 단계만 적으므로 이전에 만든 행사는 모두 켜진 채로 이어진다. 끈 단계의 자료는 지우지 않고 숨긴다.
alter table events add column off_steps text[] not null default '{}'
    check (off_steps <@ array['signup', 'notices', 'meals', 'rooms', 'check', 'costs', 'review']),
  -- 신청한 아이가 있어야 하는 단계는 신청과 함께 꺼진다.
  add check (not 'signup' = any(off_steps) or off_steps @> array['notices', 'meals', 'rooms', 'check']);

-- 선생님이 직접 추가한 준비 단계.
create table event_steps (
  id bigint generated always as identity primary key,
  event_id bigint not null references events on delete cascade,
  name text not null check (name <> ''),
  owner_id bigint references teachers,
  due_on date,
  note text not null default '',
  done boolean not null default false,
  -- 바로 앞에 있는 기본 단계. 비어 있으면 맨 앞이고, 같은 자리에서는 position 순서이다.
  after text check (after in ('form', 'signup', 'notices', 'meals', 'rooms', 'check', 'costs', 'review')),
  position int not null
);
create index on event_steps (event_id);

-- 준비 단계와 함께 숨기는 할 일.
alter table event_tasks add column step text check (step = 'costs');
update event_tasks set step = 'costs' where title = '결산 정리';

-- 식수를 끈 행사에서는 보호자의 신청 화면에도 끼니가 나오지 않는다.
create or replace view shown_meals as
  select m.id, m.event_id, m.day, m.name, m.position from event_meals m join events e on e.id = m.event_id
  where not 'meals' = any(e.off_steps);
