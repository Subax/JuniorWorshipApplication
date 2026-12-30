#!/bin/bash
# 두 번 누르면 음향 도우미를 시작한다. 먼저 python3 sound.py connect 로 콘솔 주소를 등록한다.
cd "$(dirname "$0")" && exec python3 sound.py run
