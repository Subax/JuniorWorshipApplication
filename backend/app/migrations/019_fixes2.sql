-- 나눔지의 질문마다 AI가 처음 쓴 문장을 함께 남긴다. grades는 [{"grade": 1, "questions": [{"text": "...", "draft": null}]}].
-- 이전 질문은 누가 썼는지 알 수 없으므로 표시하지 않는다.
update lesson_sheets set grades = (
  select coalesce(jsonb_agg(g || jsonb_build_object('questions', (
    select coalesce(jsonb_agg(jsonb_build_object('text', q, 'draft', null) order by m), '[]') from jsonb_array_elements(g -> 'questions') with ordinality as each (q, m)
  )) order by n), '[]') from jsonb_array_elements(grades) with ordinality as each (g, n)
);

-- 태블릿의 인원 확인을 연 선생님과 닫히는 때. 만지는 동안에는 계속 늘어난다.
alter table sessions add column check_by bigint references teachers on delete set null, add column check_until timestamptz;

-- 연락 기록을 실행 취소할 때 함께 지울 아이 문서의 기록 번호.
alter table care_contacts add column record_id text;

-- 순서를 넘겨준 선생님. 대타 수락을 실행 취소하면 이 선생님에게 돌아간다.
alter table duties add column taken_from bigint references teachers;
