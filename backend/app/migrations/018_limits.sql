-- 신청 화면의 요청 횟수. 접속 주소는 비밀 값으로 만든 해시로만 남기고 하루 뒤 지운다. unlogged이므로 백업에 들어가지 않는다.
create unlogged table intake.request_counts (
  who bytea not null,
  at timestamptz not null default now()
);
create index on intake.request_counts (who, at);
create index on intake.request_counts (at);
-- 외부 역할은 표를 읽거나 쓰지 못하고, 요청해도 되는지만 이 함수로 묻는다.
create function intake.count_request(asked bytea, most int, minutes int) returns boolean
  language plpgsql security definer set search_path = pg_catalog, pg_temp as $$
begin
  perform pg_advisory_xact_lock(7318, hashtext(asked::text));
  if (select count(*) from intake.request_counts where who = asked and at > now() - make_interval(mins => minutes)) >= most then
    return false;
  end if;
  insert into intake.request_counts (who) values (asked);
  return true;
end $$;

-- 선생님이 취소한 신청의 자리를 비워 두는 때. 그 전에 복구하면 원래 순서와 자리로 돌아간다.
alter table orders add column undo_until timestamptz;
-- 금액보다 적게 입금했지만 선생님이 이유를 적고 확정한 신청.
alter table orders add column short_reason text check (short_reason <> ''), add column short_by bigint references teachers,
  add column short_at timestamptz, add check ((short_reason is null) = (short_at is null));
update orders o set short_reason = '일부 입금을 구분하기 전에 확정한 신청', short_at = now()
  from offers f where f.id = o.offer_id
    and (select sum(d.amount) from personal.deposits d where d.order_number = o.number) < o.quantity * f.price;

-- 입금 합계가 금액보다 적으면 확정하지 않는다. partly_paid인 신청은 보호자가 직접 바꾸거나 취소할 수 없다.
create or replace view order_status as
  select o.number, o.receipt_hash, o.offer_id, o.queued_at, o.offered_until,
         case when o.paid_amount > 0 or o.cancelled then o.quantity else coalesce(nullif(q.quantity, 0), o.quantity) end as quantity,
         coalesce(m.meals, o.meals) as meals,
         case when o.paid_amount > 0 and (o.short or o.paid_amount >= o.quantity * f.price) then 'paid'
              when o.cancelled or (q.quantity = 0 and o.paid_amount = 0) then 'cancelled' when o.seat = 'queued' then 'queued'
              when o.seat = 'offered' and not exists (select from intake.order_changes c where c.number = o.number and c.accept)
                then 'offered'
              when f.price = 0 then 'received' else 'waiting' end as state,
         o.paid_amount > 0 and not o.short and o.paid_amount < o.quantity * f.price as partly_paid
  from (
    select n.number, n.receipt_hash, n.offer_id, n.quantity, n.cancelled_at is not null as cancelled, n.seat, n.queued_at,
           n.offered_until, n.meals, n.short_at is not null as short,
           coalesce((select sum(d.amount) from personal.deposits d where d.order_number = n.number), 0) as paid_amount
      from orders n
    union all
    select number, receipt_hash, offer_id, quantity, false, seat, case when seat = 'queued' then received_at end, null, meals, false, 0
      from intake.orders
  ) o
  join offers f on f.id = o.offer_id
  left join lateral (
    select quantity from intake.order_changes c where c.number = o.number and c.quantity is not null order by c.id desc limit 1
  ) q on true
  left join lateral (
    select meals from intake.order_changes c where c.number = o.number and c.meals is not null order by c.id desc limit 1
  ) m on true;

-- 한 번호로 신청 한 건(회차나 행사)에 살아 있는 신청은 여섯 건까지. 외부 역할은 더 받을 수 있는지만 안다.
create function intake.may_order(wanted_offer bigint, wanted_phone text) returns boolean
  language sql stable security definer set search_path = pg_catalog, pg_temp as $$
  select count(*) < 6 from (
    select number from intake.orders where offer_id = wanted_offer and phone = wanted_phone
    union all
    select number from public.orders join personal.order_people using (number) where offer_id = wanted_offer and phone = wanted_phone
  ) mine join public.order_status s using (number) where s.state <> 'cancelled'
$$;
revoke execute on all functions in schema intake from public;

-- 드라이브를 연결하지 않아도 행사를 등록한다. 폴더는 나중에 만든다.
alter table events alter column folder_id drop not null;
-- 한 방과 한 조의 최대 인원.
alter table event_forms add column room_size int check (room_size > 0), add column team_size int check (team_size > 0);
