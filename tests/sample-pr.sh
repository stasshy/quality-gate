#!/usr/bin/env bash
# Create a small git repo with a "PR" (branch feat on top of origin/main) for tests/run_local.py.
# The base commit has old violations (must NOT be reported); the PR adds new ones (must be reported).
set -euo pipefail
dir="${1:?usage: sample-pr.sh DIR}"
rm -rf "$dir" && mkdir -p "$dir/app" && cd "$dir"
git init -q -b main
git config user.email ci@example.com && git config user.name ci

cat > app/legacy.py <<'EOF'
def old_function(a, b, c, d, e, f):
    try:
        print(a)
    except:
        pass
EOF
git add . && git commit -qm base
git update-ref refs/remotes/origin/main main

git checkout -qb feat
cat >> app/legacy.py <<'EOF'


def new_function(x):
    try:
        print(x)
    except:
        pass
    for i in x:
        if i:
            for j in i:
                if j:
                    while j:
                        return j
EOF
git commit -qam "PR change"
