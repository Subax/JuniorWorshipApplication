#!/bin/bash
# 두 번 누르면 방송실 도우미를 시작한다. 로그인 항목에 넣으면 맥을 켤 때 자동으로 시작한다.
cd "$(dirname "$0")" && exec python3 helper.py run
