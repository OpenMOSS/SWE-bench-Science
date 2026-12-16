#!/bin/sh
set -eu
umask 077
cd /app/task___TASK_ID__
artifacts=/logs/artifacts
test -d "$artifacts" && test ! -L "$artifacts"
output="$artifacts/model.patch"
rm -f -- "$output"
test -z "$(find "$artifacts" -mindepth 1 -maxdepth 1 -print -quit)"
tmp=$(mktemp -d "$artifacts/.collect.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
test "$(id -u)" -eq 64000
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
# Read the frozen image tree even if the solver committed its edits.
base=__BASE_TREE__
# Include explicitly staged or committed additions, even under an upstream
# ignore rule. Re-read the worktree to retain later, uncommitted changes.
git -c core.fsmonitor=false diff --cached --name-only -z --no-renames \
    --no-ext-diff --no-textconv "$base" -- __EDITABLE_PATHS__ >"$tmp/paths"
export GIT_INDEX_FILE="$tmp/index"
git read-tree "$base"
# Refresh ordinary tracked and untracked edits in a scratch index. Git's
# ls-files --modified --others combination does not reliably report edits.
git -c core.fsmonitor=false -c core.hooksPath=/dev/null add -A -- __ROOTS__
# Some upstream projects ignore every new C source and header. Restore new
# source paths from the worktree, including work already staged or committed.
# The final diff still omits only the task's declared generated paths.
git -c core.fsmonitor=false ls-files -z --others --ignored --exclude-standard -- \
    'source/*.c' 'source/*.cpp' 'source/*.h' 'source/*.cc' 'source/*.hpp' \
    'source/*.cxx' 'source/*.hxx' 'source/*.pyx' 'source/*.pxd' 'source/*.pxi' \
    ':(exclude)**/build/**' ':(exclude)**/dist/**' ':(exclude)**/.eggs/**' \
    ':(exclude)**/.venv/**' ':(exclude)**/.tox/**' __EXCLUDES__ >>"$tmp/paths"
if test -s "$tmp/paths"; then
    git -c core.fsmonitor=false -c core.hooksPath=/dev/null update-index --add --remove -z --stdin <"$tmp/paths"
fi
git -c core.fsmonitor=false diff --cached --binary --no-ext-diff --no-textconv --no-renames "$base" -- __EDITABLE_PATHS__ >"$tmp/patch"
test "$(wc -c < "$tmp/patch")" -le 134217728
mv -- "$tmp/patch" "$output"
