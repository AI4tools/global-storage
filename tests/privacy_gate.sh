#!/bin/bash
# 发布前隐私闸门：仓库里（含将要提交的文件）不许出现本机绝对路径、用户名、内网 IP、私有仓库 owner。
# 用法: bash tests/privacy_gate.sh
# 退出码 0 = 干净，1 = 有命中（此时不要 push）。
# 兼容性：只用 bash 3.2 + POSIX 工具（macOS 默认 bash、BSD find/grep 都能跑）。
cd "$(dirname "$0")/.." || exit 1

ALLOW_LIST="README.md docs/数据脱敏与发布.md tools/sanitize_export.py tests/privacy_gate.sh"

is_allowed() {
  for a in $ALLOW_LIST; do [ "$1" = "$a" ] && return 0; done
  return 1
}

# 收集要检查的文件：仓库根就是当前目录时用 git ls-files（精确等于发布内容），
# 否则（未 init，或只是被更大仓库包住的子目录）退回 find。
# 只用 `git rev-parse --git-dir` 判断会误判：子目录也会命中上层 .git，
# 于是 git ls-files 返回空、闸门「通过」但什么都没查（fail-open）。
TOP="$(git rev-parse --show-toplevel 2>/dev/null || true)"
HERE="$(pwd)"
if [ -n "$TOP" ] && [ "$(cd "$TOP" 2>/dev/null && pwd)" = "$HERE" ]; then
  LIST_CMD="git ls-files"
else
  LIST_CMD="find . -type f"
fi

PATTERNS="[A-Za-z]:[\\/]Project[\\/]
/f/Project
[A-Za-z]:[\\/]Users[\\/]
/c/Users/
frostnova
霜印繁星喵
3500531428"

# shell 脚本必须是 100755：Windows 上重写文件会丢可执行位，clone 到 Linux 直接 Permission denied
if [ -n "$TOP" ] && [ "$(cd "$TOP" 2>/dev/null && pwd)" = "$HERE" ]; then
  mode_bad=0
  for shf in build.sh tests/acceptance.sh tests/privacy_gate.sh; do
    m="$(git ls-files -s "$shf" | cut -d" " -f1)"
    [ "$m" = "100755" ] || { echo "MODE $shf = ${m:-<untracked>}（应为 100755）"; mode_bad=1; }
  done
  if [ "$mode_bad" = "1" ]; then
    echo "PRIVACY GATE FAIL  脚本可执行位丢了：git update-index --chmod=+x <file>"
    exit 1
  fi
fi

checked=0
hits=0
while IFS= read -r f; do
  [ -n "$f" ] || continue
  f="${f#./}"
  [ -f "$f" ] || continue
  case "$f" in
    data/*|dist/*|build/*|vendor/*|logs/*|*.pyc|*.exe|*.o|*.png|*.ico) continue ;;
  esac
  is_allowed "$f" && continue
  checked=$((checked+1))
  # 内网 IP 带边界，避免误伤版本号
  hit=0
  while IFS= read -r pat; do
    [ -n "$pat" ] || continue
    if grep -iqE -- "$pat" "$f" 2>/dev/null; then
      hit=1
      printf 'HIT  %-44s %s\n' "$f" "$pat"
      grep -inE -- "$pat" "$f" 2>/dev/null | head -2 | sed 's/^/       /'
    fi
  done <<EOF
$PATTERNS
((^|[^0-9])(192\\.168|10\\.[0-9]{1,3}|172\\.(1[6-9]|2[0-9]|3[01]))\\.[0-9]{1,3}\\.[0-9]{1,3})
EOF
  [ "$hit" = "1" ] && hits=$((hits+1))
done < <($LIST_CMD)

echo
if [ "$checked" -eq 0 ]; then
  echo "PRIVACY GATE FAIL  没扫到任何文件（路径判定出错？）—— 宁可不放行"
  exit 1
fi
if [ "$hits" -eq 0 ]; then
  echo "PRIVACY GATE PASS  检查 $checked 个文件，0 命中"
  exit 0
fi
echo "PRIVACY GATE FAIL  $hits 个文件命中 —— 先跑 python tools/sanitize_export.py --scrub . --apply"
exit 1
