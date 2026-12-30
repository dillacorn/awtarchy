#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
VALIDATOR="${ROOT_DIR}/tests/release-tools/validate-stable-release-notes.py"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf -- "$TMP_DIR"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

run_validator() {
  python3 "$VALIDATOR" \
    --version v4.8.6 \
    --title "Awtarchy v4.8.6 Yazi" \
    --notes "$1" \
    --previous "$2"
}

cat >"${TMP_DIR}/previous.md" <<'EOF'
# Awtarchy v3.5.5 Quickshell

Previous stable release.

## Getting started

Legacy duplicated installation directions lived here.

## Existing Awtarchy users

Legacy duplicated update directions lived here.

## Validation

- Previous validation evidence.

## Post-release updates

_Placeholder for possible tested post-release patches to v3.5.5._
EOF

cat >"${TMP_DIR}/valid.md" <<'EOF'
New stable release with release-specific changes and canonical documentation links.

## Install and update

- New installation: [INSTALL.md](https://github.com/dillacorn/awtarchy/blob/main/INSTALL.md)
- Existing Awtarchy users: [UPDATING.md](https://github.com/dillacorn/awtarchy/blob/main/UPDATING.md) or run `awtarchy update`.

## Changes

- New release-specific behavior.

EOF

[[ -f "$VALIDATOR" ]] || fail "stable release notes validator is missing"
run_validator "${TMP_DIR}/valid.md" "${TMP_DIR}/previous.md" >/dev/null \
  || fail "canonical-guide stable release notes were rejected"

python3 "$VALIDATOR" --version v4.8.6 --title "Awtarchy v4.8.6: Yazi" \
  --notes "${TMP_DIR}/valid.md" --previous "${TMP_DIR}/previous.md" >/dev/null \
  || fail "valid colon-separated release metadata title was rejected"

if python3 "$VALIDATOR" --version v4.8.6 \
    --notes "${TMP_DIR}/valid.md" --previous "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "title-free stable release without metadata title was accepted"
fi

if python3 "$VALIDATOR" --version v4.8.6 --title "Awtarchy v4.8.5: Yazi" \
    --notes "${TMP_DIR}/valid.md" --previous "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "incorrect version in release metadata title was accepted"
fi

for repeated_title in '# Awtarchy v4.8.6 Yazi' '## Awtarchy v4.8.6 Yazi' 'Awtarchy v4.8.6 Yazi'; do
  { printf '%s\n\n' "$repeated_title"; cat "${TMP_DIR}/valid.md"; } >"${TMP_DIR}/duplicate-title.md"
  if run_validator "${TMP_DIR}/duplicate-title.md" "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
    fail "duplicate release title in body was accepted: $repeated_title"
  fi
done

sed '1,2d' "${TMP_DIR}/valid.md" >"${TMP_DIR}/missing-overview.md"
if run_validator "${TMP_DIR}/missing-overview.md" "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "release without a direct overview was accepted"
fi

# Previously published H1-style bodies can still be verified unchanged.
{ printf '# Awtarchy v3.5.6: Yazi\n\n'; cat "${TMP_DIR}/valid.md"; } >"${TMP_DIR}/historical-title.md"
python3 "$VALIDATOR" --version v3.5.6 --title "Awtarchy v3.5.6: Yazi" \
  --notes "${TMP_DIR}/historical-title.md" --previous "${TMP_DIR}/previous.md" >/dev/null \
  || fail "historical release body with matching title was rejected"
python3 "$VALIDATOR" --version v3.5.6 \
  --notes "${TMP_DIR}/historical-title.md" --previous "${TMP_DIR}/previous.md" >/dev/null \
  || fail "historical release heading without --title was rejected"
if python3 "$VALIDATOR" --version v3.5.6 --title "Awtarchy v3.5.6: Quickshell" \
    --notes "${TMP_DIR}/historical-title.md" --previous "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "historical body title mismatch was accepted"
fi

sed '/INSTALL\.md/d' "${TMP_DIR}/valid.md" >"${TMP_DIR}/missing-install-link.md"
if run_validator "${TMP_DIR}/missing-install-link.md" "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "release without canonical INSTALL.md link was accepted"
fi

sed '/UPDATING\.md/d' "${TMP_DIR}/valid.md" >"${TMP_DIR}/missing-update-link.md"
if run_validator "${TMP_DIR}/missing-update-link.md" "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "release without canonical UPDATING.md link was accepted"
fi

sed 's#blob/main/INSTALL\.md#blob/v3.5.5/INSTALL.md#' \
  "${TMP_DIR}/valid.md" >"${TMP_DIR}/stale-install-link.md"
if run_validator "${TMP_DIR}/stale-install-link.md" "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "release with non-canonical INSTALL.md link was accepted"
fi

cp "${TMP_DIR}/valid.md" "${TMP_DIR}/post-release-section.md"
cat >>"${TMP_DIR}/post-release-section.md" <<'EOF'

## Post-release updates

_Retired placeholder._
EOF
if run_validator "${TMP_DIR}/post-release-section.md" "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "release with retired Post-release updates section was accepted"
fi

# New notes intentionally omit Validation even when the previous release had it.
run_validator "${TMP_DIR}/valid.md" "${TMP_DIR}/previous.md" >/dev/null \
  || fail "user-facing notes without Validation were rejected"

cp "${TMP_DIR}/valid.md" "${TMP_DIR}/legacy-validation.md"
printf '\n## Validation\n\n- Historical validation evidence.\n' >>"${TMP_DIR}/legacy-validation.md"
run_validator "${TMP_DIR}/legacy-validation.md" "${TMP_DIR}/previous.md" >/dev/null \
  || fail "historical notes with Validation were rejected"

cp "${TMP_DIR}/valid.md" "${TMP_DIR}/empty-validation.md"
printf '\n## Validation\n\n' >>"${TMP_DIR}/empty-validation.md"
if run_validator "${TMP_DIR}/empty-validation.md" "${TMP_DIR}/previous.md" >/dev/null 2>&1; then
  fail "empty historical Validation section was accepted"
fi

# Preserve the historical v4.4.0 stable-release contract as a regression fixture.
python3 "$VALIDATOR" \
  --version v4.4.0 \
  --title "Awtarchy v4.4.0: Umbriel Flyouts and Compositor Integration" \
  --notes "$ROOT_DIR/tests/fixtures/release-notes/v4.4.0.md" \
  --previous "$ROOT_DIR/tests/fixtures/release-notes/v4.3.9.md" >/dev/null \
  || fail "v4.4.0 release notes do not satisfy the stable-release contract"

printf '%s\n' 'PASS: new release notes omit duplicate titles; historical notes, versioned metadata and canonical guide links are validated'
