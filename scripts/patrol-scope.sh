#!/usr/bin/env bash
# patrol-scope.sh — 生成巡查审计面：自给定基线以来的增量范围
#
# 用法:
#   bash scripts/patrol-scope.sh <since-ref|YYYY-MM-DD> [branch]
#
# 参数:
#   since-ref   上期巡查基线（commit/tag/branch），或日期 YYYY-MM-DD
#               （日期会解析为该日最后一次提交，日期当天含边界）
#   branch      巡查目标分支，默认 HEAD
#
# 输出四段：基线信息 / 新增提交 / 变更文件（含状态）/ 新增文件清单。
# 退出码：0 正常；2 参数错误；3 仓库无提交或基线解析失败。

set -euo pipefail

usage() { echo "用法: $0 <since-ref|YYYY-MM-DD> [branch]" >&2; exit 2; }

[[ $# -ge 1 && $# -le 2 && -n "$1" ]] || usage
SINCE="$1"
BRANCH="${2:-HEAD}"

command -v git >/dev/null 2>&1 || { echo "错误: 需要 git" >&2; exit 3; }

# 同名标签会被 Git 优先选中，不能把它当成用户指定的本地或远程跟踪分支。
# 保留 ~、^ 后缀供消歧，只比较实际匹配的完整 ref，不计入前缀下的其他分支。
check_ref_name() {
  local name="${1%%[~^]*}" refs ref head="" tag="" remote=""
  refs=$(git for-each-ref --format='%(refname)' -- \
     "refs/heads/$name" "refs/tags/$name" 2>/dev/null) || return 0
  while IFS= read -r ref; do
    case "$ref" in
      "refs/heads/$name") head=$ref ;;
      "refs/tags/$name") tag=$ref ;;
    esac
  done <<< "$refs"
  [[ -n "$head" || -n "$tag" ]] || return 0
  # Do exact remote lookups only when a local name can collide. Enumerating
  # the whole refs/remotes/origin prefix for shorthand "origin" is costly.
  if git show-ref --verify --quiet -- "refs/remotes/$name" 2>/dev/null; then
    remote="refs/remotes/$name"
  elif git show-ref --verify --quiet -- "refs/remotes/$name/HEAD" 2>/dev/null; then
    remote="refs/remotes/$name/HEAD"
  else
    [[ -n "$head" && -n "$tag" ]] || return 0
  fi

  # Git 对明确引用、伪引用和 refs/ 下更明确的名字有更高优先级。
  if git show-ref --verify --quiet -- "$name" 2>/dev/null ||
     git show-ref --verify --quiet -- "refs/$name" 2>/dev/null; then
    return 0
  fi
  # 完整对象 ID 不走分支/标签的简写解析。让 Git 确认输入正是该 ID。
  if [[ "$name" =~ ^([0-9a-fA-F]{40}|[0-9a-fA-F]{64})$ ]] &&
     [[ "$(git rev-parse --verify --end-of-options "$name" 2>/dev/null)" == "$(printf '%s' "$name" | tr 'A-F' 'a-f')" ]]; then
    return 0
  fi

  if [[ -z "$remote" ]]; then
    echo "错误: 分支和标签同名: $name。请明确使用 refs/heads/$1 或 refs/tags/$1" >&2
  else
    local suffix="${1:${#name}}" choices=""
    for ref in "$head" "$tag" "$remote"; do
      [[ -n "$ref" ]] || continue
      if [[ -n "$choices" ]]; then choices+=" 或 "; fi
      choices+="$ref$suffix"
    done
    echo "错误: 引用简写不唯一: $name。请明确使用 $choices" >&2
  fi
  exit 3
}

# 十六进制简写也可能与合法 ref 同名。Git 会优先解析 ref 并仅警告，
# 巡查报告不能把上一轮的短提交 ID 悄悄当成另一个提交。只核对可能
# 解析为提交的对象；同目标、完整对象 ID 和明确 ref 保持原有语义。
check_hex_object_ref_collision() {
  local name="${1%%[~^]*}" ref selected candidates id commit suffix
  [[ "$name" =~ ^[0-9a-fA-F]{4,64}$ ]] || return 0
  # 多个 ref 同名时，默认的歧义警告会让 symbolic-full-name 返回空；
  # 此处只取 Git 实际选择的高优先级 ref，不修改用户配置。
  ref=$(git -c core.warnAmbiguousRefs=false rev-parse --symbolic-full-name --verify --end-of-options "$name" 2>/dev/null) || return 0
  [[ -n "$ref" ]] || return 0
  if [[ "$name" =~ ^([0-9a-fA-F]{40}|[0-9a-fA-F]{64})$ ]] &&
     [[ "$(git rev-parse --verify --end-of-options "$name" 2>/dev/null)" == "$(printf '%s' "$name" | tr 'A-F' 'a-f')" ]]; then
    return 0
  fi
  selected=$(GIT_NO_LAZY_FETCH=1 git rev-parse --verify --end-of-options "${name}^{commit}" 2>/dev/null) || selected=""
  candidates=$(GIT_NO_LAZY_FETCH=1 git rev-parse --disambiguate="$name" 2>/dev/null) || return 0
  while IFS= read -r id; do
    [[ -n "$id" ]] || continue
    commit=$(GIT_NO_LAZY_FETCH=1 git rev-parse --verify --end-of-options "${id}^{commit}" 2>/dev/null) || continue
    [[ "$commit" != "$selected" ]] || continue
    suffix="${1:${#name}}"
    echo "错误: 引用与对象 ID 简写不唯一: $name。请明确使用 $ref$suffix 或完整对象 ID（如 $id$suffix）。" >&2
    exit 3
  done <<< "$candidates"
}

check_ref_name "$BRANCH"
check_hex_object_ref_collision "$BRANCH"
TARGET=$(git rev-parse --verify --end-of-options "${BRANCH}^{commit}" 2>/dev/null) || { echo "错误: 分支/引用不存在: $BRANCH" >&2; exit 3; }

# git --before 会自动归一化不存在的日期（如 2 月 30 日），导致漏报提交。
valid_date() {
  local year month day last
  year=$((10#${1:0:4}))
  month=$((10#${1:5:2}))
  day=$((10#${1:8:2}))
  case "$month" in
    2)
      last=28
      if (( year % 400 == 0 || (year % 4 == 0 && year % 100 != 0) )); then
        last=29
      fi
      ;;
    4|6|9|11) last=30 ;;
    1|3|5|7|8|10|12) last=31 ;;
    *) return 1 ;;
  esac
  (( year > 0 && day >= 1 && day <= last ))
}

if [[ "$SINCE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  valid_date "$SINCE" || { echo "错误: 无效日期: $SINCE" >&2; exit 2; }
  # 本地 23:59:59 可能因夏令时重复或不存在。按巡查时区比较提交时间的日历日期。
  cutoff=${SINCE//-/}
  # 对 Git 可准确解析的年份，先跳过 UTC 日末 24 小时以后的提交，避免把长历史
  # 全部传给 Bash。这里只设宽松上界，实际基线由下面的本地日期决定。
  limit=
  if (( 10#$cutoff >= 19700101 && 10#$cutoff < 21000101 )); then
    utc=$(TZ=UTC git rev-parse --before="$SINCE 23:59:59") || exit 3
    limit="--min-age=$((${utc#*=} + 86400))"
  fi
  BASE=""
  while read -r day commit; do
    if (( 10#$day <= 10#$cutoff )); then
      BASE=$commit
      break
    fi
  done < <(git rev-list --no-commit-header --format='%cd %H' --date=format-local:%Y%m%d \
                        ${limit:+"$limit"} "$TARGET" --)
  if [ -z "${BASE:-}" ]; then
    echo "错误: $BRANCH 上找不到 $SINCE 之前的提交" >&2
    exit 3
  fi
else
  check_ref_name "$SINCE"
  check_hex_object_ref_collision "$SINCE"
  BASE=$(git rev-parse --verify --end-of-options "${SINCE}^{commit}" 2>/dev/null) || { echo "错误: 基线引用不存在: $SINCE" >&2; exit 3; }
fi

# 排序文件只影响显示顺序。仅在其所在目录可检查且文件确实缺失时回退。
default_order=false
if IFS= read -r -d '' order_file < <(git config --null --path --get diff.orderFile) &&
   [[ -n "$order_file" && "$order_file" != *'\'* ]]; then
  # Git 使用工作树根目录；无工作树时相对调用目录。
  order_root=$(
    (git rev-parse --show-toplevel 2>/dev/null || printf '.\n') && printf .
  ) || exit 3
  order_root=${order_root%$'\n.'}
  order_parent=.
  if [[ "$order_file" == */* ]]; then
    order_parent=${order_file%/*}
    order_parent=${order_parent:-/}
  fi
  if (cd -- "$order_root" && [[ -d "$order_parent" && -r "$order_parent" && -x "$order_parent" &&
      ! -e "$order_file" && ! -L "$order_file" ]]); then
    default_order=true
    echo "提示: Git 的 diff.orderFile 文件不存在，按默认文件顺序生成报告。" >&2
  fi
fi

report_git() {
  if [[ "$default_order" == true ]]; then
    git -c diff.orderFile=/dev/null "$@"
  else
    git "$@"
  fi
}

BASE_SHORT=$(git rev-parse --short "$BASE")
# 按报告格式只读取日期/提交摘要，不触发 log.showSignature 的签名验证输出。
BASE_DATE=$(report_git show -s --no-show-signature --format=%ci "$BASE")
SHALLOW=$(git rev-parse --is-shallow-repository)

# 清单和计数统一比较整个仓库，不受 diff.relative 和 diff.renames 偏好影响。
scope_diff() {
  # 只比较两次提交中的子模块指针，不能因本地忽略设置而漏报。
  report_git diff --no-relative --find-renames --ignore-submodules=none "$@" "$BASE" "$TARGET" --
}

echo "=== 基线 ==="
echo "基线: $BASE_SHORT ($BASE_DATE)"
echo "目标: $BRANCH ($(git rev-parse --short "$TARGET"))"
if [[ "$SHALLOW" == true && "$BASE" != "$TARGET" ]]; then
  echo "提示: 浅仓库只列出和统计本地可见的提交，结果可能与完整历史不同。文件清单仍按上述两个快照比较。"
fi
echo

echo "=== 新增提交（自基线以来） ==="
# 报告供文本/Markdown 使用；提交摘要统一 UTF-8，并禁止 Git 颜色转义。
report_git log --encoding=UTF-8 --no-color --no-show-signature --oneline "$BASE..$TARGET" --
echo

echo "=== 变更文件（A=新增 M=修改 D=删除） ==="
scope_diff --name-status
echo

echo "=== 新增文件清单（优先审计面） ==="
scope_diff --name-only --diff-filter=A | sed 's/^/  /'
echo

NEW_COUNT=$(scope_diff --name-status --diff-filter=A | wc -l | tr -d ' ')
ALL_COUNT=$(scope_diff --name-only | wc -l | tr -d ' ')
COMMIT_COUNT=$(git rev-list --count "$BASE..$TARGET" --)
echo "=== 汇总: 提交 $COMMIT_COUNT 笔 · 变更 $ALL_COUNT 文件 · 其中新增 $NEW_COUNT ==="

# 仅补充已生成的报告。不改动两个引用或原有清单，也不把祖先检查失败当作分叉。
if [[ "$SHALLOW" == false && "$BASE" != "$TARGET" ]]; then
  if ancestry_output=$(GIT_NO_LAZY_FETCH=1 git merge-base --is-ancestor "$BASE" "$TARGET" 2>&1); then
    :
  elif [[ $? == 1 && -z "$ancestry_output" ]]; then
    (printf '%s\n' "提示: 基线不是目标的祖先。提交清单仅列出目标可达、基线不可达的提交；文件清单比较两个快照的净差异。" >&2) || :
  fi
fi
