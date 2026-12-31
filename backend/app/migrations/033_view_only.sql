-- 둘러보기만 하는 데모 계정. 저장하는 요청은 deps.py가 모두 막는다.
alter table teachers add column view_only boolean not null default false,
  add constraint view_only_is_plain check (not view_only or role = 'teacher');
