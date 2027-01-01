#!/usr/bin/env bash
# Sign the app with the test key, in place of the key of the build.
#
# Usage: ci/sign.sh <app.apk> <new.apk>
# TEST_KEYSTORE_BASE64 and TEST_KEYSTORE_PASSWORD have the key, ANDROID_HOME the SDK.
set -euo pipefail

: "${TEST_KEYSTORE_BASE64:?is empty. Run ci/make-test-key.sh, it says what to do}"
: "${TEST_KEYSTORE_PASSWORD:?is empty. Run ci/make-test-key.sh, it says what to do}"
tools="$(printf '%s\n' "$ANDROID_HOME"/build-tools/* | sort -V | tail -n 1)"

umask 077
keystore="$(mktemp)"
trap 'rm -f "$keystore"' EXIT
base64 --decode <<<"$TEST_KEYSTORE_BASE64" >"$keystore"

"$tools/apksigner" sign --ks "$keystore" --ks-key-alias test \
  --ks-pass env:TEST_KEYSTORE_PASSWORD --v4-signing-enabled false --out "$2" "$1"
echo "$2 is signed by:"
"$tools/apksigner" verify --print-certs "$2" 2>/dev/null | grep -E 'DN|SHA-256'
