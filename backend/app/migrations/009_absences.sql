-- 결석으로 표시한 학생. 출석도 결석도 없으면 아직 입력하지 않은 것이다.
create table absences (
  student_id bigint not null references students on delete cascade,
  held_on date not null,
  primary key (student_id, held_on)
);
