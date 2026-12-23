#!/bin/sh
# Run from a reviewed driver. Never bind a developer checkout or pass tokens.
set -eu
umask 077
unset GITHUB_PAT GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT
# Strip any project-specific PAT before invoking tools.
for pat_name in $(/usr/bin/awk 'BEGIN {for (k in ENVIRON) if (k ~ /^[a-zA-Z_][a-zA-Z0-9_]*_PAT$/) print k}'); do
    unset "$pat_name"
done
export GIT_NO_REPLACE_OBJECTS=1 GIT_ALLOW_PROTOCOL=file
: "${TOOLKIT_EXPECT_COMMIT:?informe o SHA completo revisado}"
: "${OFFLINE_CACHE_DIR:?prepare a base Trivy}"
: "${PYTHON_SECURITY_TOOL_DIR:?prepare os analisadores}"
sha=$(git rev-parse --verify --end-of-options "$TOOLKIT_EXPECT_COMMIT^{commit}")
test "$sha" = "$TOOLKIT_EXPECT_COMMIT"
test "$(git rev-parse HEAD)" = "$sha"
test "$(git ls-tree -r --name-only "$sha" -- .github/workflows .github/actions)" = ""
work=$(mktemp -d lab/.tmp/revision.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
# Only the proposed commit, its tree and its blobs, without ancestry or local files.
git ls-tree -rt "$sha" > "$work/tree"
if grep -Ev '^(100644 blob|100755 blob|040000 tree) ' "$work/tree"; then exit 1; fi
git rev-parse "$sha" "$sha^{tree}" > "$work/objects"
cut -d ' ' -f3 "$work/tree" | cut -f1 >> "$work/objects"
git pack-objects --stdout < "$work/objects" > "$work/commit.pack"
docker run --rm --init -i --cap-drop ALL --security-opt no-new-privileges \
    --security-opt "seccomp=$PWD/lab/.tmp/seccomp.json" --user 1000:1000 \
    --mount "type=bind,src=$PYTHON_SECURITY_TOOL_DIR,dst=/opt/security,readonly" \
    --mount "type=bind,src=$OFFLINE_CACHE_DIR,dst=/opt/database,readonly" \
    --mount "type=bind,src=$PWD/lab/.tmp/codex.tgz,dst=/opt/codex.tgz,readonly" \
    -e PYTHON_SECURITY_TOOL_DIR=/opt/security -e OFFLINE_CACHE_DIR=/opt/database \
    -e TOOLKIT_CODEX_ARCHIVE=/opt/codex.tgz -e TOOLKIT_EXPECT_COMMIT -e LAB_PROXY \
    agent-code-toolkit-lab:checks sh -ec '
        git init -q --template= /home/dev/candidate
        cd /home/dev/candidate
        git index-pack --stdin >/dev/null
        echo "$TOOLKIT_EXPECT_COMMIT" > .git/shallow
        git checkout -q --detach "$TOOLKIT_EXPECT_COMMIT"
        test "$(git rev-parse HEAD)" = "$TOOLKIT_EXPECT_COMMIT"
        uv sync --locked --python /usr/bin/python3 --project packages/mcp-python-security
        sh scripts/check-python-security.sh --offline-ci --expect-commit "$TOOLKIT_EXPECT_COMMIT"
        for stage in --native-policy --suite --packages --installation; do
            sh scripts/check-candidate.sh "$stage"
        done
        python3 -B -m unittest discover -s lab
        node --test lab/external.test.mjs
        git diff --exit-code --quiet HEAD
        test "$(git rev-parse HEAD)" = "$TOOLKIT_EXPECT_COMMIT"
    ' < "$work/commit.pack"
test "$(git rev-parse HEAD)" = "$sha"
printf '[LOG] Revisão Ubuntu aprovada %s. Próximo passo: confira o deployment e o SHA do PR.\n' "$sha"
