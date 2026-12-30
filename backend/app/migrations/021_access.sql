-- 접속과 열람 기록을 별도 구역으로 옮긴다. 앱의 역할은 아래 함수로 적기만 하고 읽지 못한다(app/zones.py).
create schema audit;
alter table access_log set schema audit;
-- children은 열람한 아이의 번호, address는 접속한 기기의 주소.
alter table audit.access_log add column children bigint[] not null default '{}', add column address text;
update audit.access_log set children = string_to_array(split_part(target, ':', 1), ',')::bigint[]
  where target ~ '^[0-9]+(,[0-9]+)*(:.*)?$'
    and (action like '아이 문서%' and action not like '아이 문서 칸%' or action like '안전 카드%' or action like '사고 기록%' or action = '학생 사진 조회');
create index on audit.access_log (teacher_id, at);

create function audit.refuse() returns trigger language plpgsql as $$
begin
  raise exception '접속과 열람 기록은 고치거나 지울 수 없습니다.';
end $$;
create trigger keep before update or delete or truncate on audit.access_log for each statement execute function audit.refuse();

-- once이면 1분 안의 같은 열람은 하나로 모은다. 보호자(who가 없음)의 접속 주소는 남기지 않는다.
create function audit.record(who bigint, what text, about text, whom bigint[], once boolean) returns void
  language plpgsql security definer set search_path = pg_catalog, pg_temp as $$
declare
  here text := case when who is not null then nullif(current_setting('jw.address', true), '') end;
begin
  if once and exists (
    select from audit.access_log where teacher_id is not distinct from who and at > now() - interval '1 minute'
      and action = what and target = about and children = whom and address is not distinct from here
  ) then
    return;
  end if;
  insert into audit.access_log (teacher_id, action, target, children, address) values (who, what, about, whom, here);
end $$;
-- 중복 학생을 병합할 때 철회한 동의가 되살아나지 않게 한다. 앱이 이 기록에서 알 수 있는 것은 이 시각뿐이다.
create function audit.withdrawn_at(consent text, student bigint) returns timestamptz
  language sql stable security definer set search_path = pg_catalog, pg_temp as $$
  select max(at) from audit.access_log where action = '동의 철회 ' || consent and target = student::text
$$;
revoke execute on all functions in schema audit from public;

-- 태블릿 화면에서 선생님 화면으로 돌아올 때 쓰는 공용 비밀번호. pin_hash가 비어 있으면 관리자가 사용을 중지한 것이다.
create table tablet_pin (
  only_row boolean primary key default true check (only_row),
  pin_hash text,
  set_at timestamptz not null default now()
);
-- 틀린 횟수. device는 그 화면을 연 로그인의 해시이다.
create table tablet_pin_failures (
  id bigint generated always as identity primary key,
  device bytea not null,
  failed_at timestamptz not null default now()
);
create index on tablet_pin_failures (failed_at);

-- AI의 기본 모델이 바뀌었다. 옛 기본값으로 저장된 설정만 한 번 바꾼다. 나중에 직접 고른 3.8 Flash는 그대로 둔다.
update church_settings set value = value || '{"model": "gemini-3.5-flash"}' where key = 'ai' and value->>'model' = 'gemini-3.8-flash';
