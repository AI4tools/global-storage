#!/bin/bash
# 发布前隐私闸门：仓库里（含将要提交的文件）不许出现本机绝对路径、用户名、内网 IP、私有仓库 owner。
# 用法: bash tests/privacy_gate.sh
# 退出码 0 = 干净，1 = 有命中（此时不要 push）。
cd "$(dirname "$0")/.." || exit 1

# 检查范围：仓库根就是当前目录时用 git ls-files（精确等于要发布的内容），
# 否则（未 init / 只是被更大的仓库包住的子目录）退回全目录扫，剥掉数据与产物。
# 注意：只用 `git rev-parse --git-dir` 判断会误判——子目录也会找到上层 .git，
# 于是 git ls-files 返回空，闸门「通过」但什么都没查（fail-open）。
TOP="$(git rev-parse --show-toplevel 2>/dev/null || true)"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ -n "$TOP" ] && [ "$(cd "$TOP" && pwd)" = "$HERE" ]; then
  mapfile -t FILES < <(git ls-files)
else
  mapfile -t FILES < <(find . -type f \
    -not -path './.git/*' -not -path './data/*' -not -path './dist/*' \
    -not -path './build/*' -not -path './vendor/*' -not -path './logs/*' \
    -not -path '*/__pycache__/*' -printf '%P\n')
fi

if [ "${#FILES[@]}" -eq 0 ]; then
  echo "PRIVACY GATE FAIL  没扫到任何文件（路径判定出错？）—— 宁可不放行"
  exit 1
fi

PATTERNS=(
  '[A-Za-z]:[\\/]Project[\\/]'          # F:/Project、D:\Project
  '/f/Project'                          # MSYS 路径
  '[A-Za-z]:[\\/]Users[\\/]'            # C:/Users/<name>
  '/c/Users/'
  'frostnova'                           # 本人账号名（大小写见 -i）
  '霜印繁星喵'
  '(^|[^0-9])(192\.168|10\.[0-9]{1,3}|172\.(1[6-9]|2[0-9]|3[01]))\.[0-9]{1,3}\.[0-9]{1,3}'
  '3500531428'
)

# 这些文件本身就在描述/拦截这些模式，不算泄露
ALLOW=(
  'README.md'
  'docs/数据脱敏与发布.md'
  'tools/sanitize_export.py'
  'tests/privacy_gate.sh'
)

hits=0
for pat in "${PATTERNS[@]}"; do
  for f in "${FILES[@]}"; do
    [ -f "$f" ] || continue
    case "$f" in data/*|dist/*|build/*|vendor/*|logs/*|*.pyc) continue ;; esac
    skip=0
    for a in "${ALLOW[@]}"; do [ "$f" = "$a" ] && skip=1; done
    [ "$skip" = "1" ] && continue
    if grep -IiqE -- "$pat" "$f" 2>/dev/null; then
      printf 'HIT  %-44s %s\n' "$f" "$pat"
      grep -IinE -- "$pat" "$f" 2>/dev/null | head -2 | sed 's/^/       /'
      hits=$((hits+1))
    fi
  done
done

echo
if [ "$hits" -eq 0 ]; then
  echo "PRIVACY GATE PASS  检查 $((${#FILES[@]})) 个文件，0 命中"
  exit 0
fi
echo "PRIVACY GATE FAIL  $hits 处命中 —— 用 python tools/sanitize_export.py --scrub . --apply 脱敏后再提交"
exit 1
