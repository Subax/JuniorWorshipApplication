#!/bin/bash
# 새 기기 확인 번호를 이 맥에서 만든다: login-code.sh
# 관리자가 휴대폰을 잃어버려 다른 방법으로는 번호를 만들 수 없을 때 쓴다.
source "$(dirname "$0")/common.sh"
run_app python -m app.create_admin code
