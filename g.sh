#!/bin/bash

# 커밋 메시지가 없으면 현재 날짜 사용
if [ -z "$1" ]; then
    COMMIT_MSG="$(date '+%Y-%m-%d %H:%M:%S')"
else
    COMMIT_MSG="$1"
fi

echo "======================================"
echo "Git Add"
echo "======================================"
git add -A

echo
echo "======================================"
echo "Git Commit"
echo "======================================"
git commit -m "$COMMIT_MSG"

# commit할 것이 없으면 종료
if [ $? -ne 0 ]; then
    echo
    echo "❌ 커밋할 변경사항이 없습니다."
    exit 1
fi

echo
echo "======================================"
echo "Git Push"
echo "======================================"
git push

echo
echo "✅ 완료!"