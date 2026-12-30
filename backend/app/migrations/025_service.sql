-- 사역 시작일과 종료일. 첫 출석 주일은 사역 시작일로 함께 쓴다.
alter table teachers rename column first_sunday to serves_from;
alter table teachers add column serves_until date;
alter table teachers add check (serves_until >= serves_from);
