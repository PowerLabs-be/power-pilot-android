#!/usr/bin/env bash
# Make the key that signs the test app, and say how to give it to GitHub.
#
# Usage: ci/make-test-key.sh [folder]    a new folder, ~/power-pilot-android-test-key
#                                        by default
#
# An update only installs when it has the same key. With another key you first have to
# remove the app from the phone. Never use this key for an app in the store.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd -P)"
folder="${1:-$HOME/power-pilot-android-test-key}"
if [[ -e "$folder" ]]; then
  echo "$folder is there already. Use that key, or choose another folder." >&2
  exit 1
fi

umask 077
mkdir -p "$folder"
folder="$(cd "$folder" && pwd -P)"
if [[ "$folder/" == "$repo/"* ]]; then
  rmdir "$folder"
  echo "Choose a folder outside $repo, a key never goes into Git." >&2
  exit 1
fi

openssl rand -hex 24 >"$folder/password.txt"
keytool -genkeypair -keystore "$folder/test.p12" -storetype PKCS12 \
  -storepass:file "$folder/password.txt" -alias test -keyalg RSA -keysize 4096 \
  -validity 10000 -dname "CN=Power Pilot Test, O=Power Labs, C=BE" 2>/dev/null

github="--repo PowerLabs-be/power-pilot-android --env test"
cat <<END
The key is in $folder

Keep a copy of the two files in the password manager of the company. Then give them to
GitHub. The first two commands make a place that only main can use, the other two read a
file and show nothing:

  gh api --method PUT repos/PowerLabs-be/power-pilot-android/environments/test \\
    -F 'deployment_branch_policy[protected_branches]=false' \\
    -F 'deployment_branch_policy[custom_branch_policies]=true'
  gh api repos/PowerLabs-be/power-pilot-android/environments/test/deployment-branch-policies \\
    -f name=main
  base64 <"$folder/test.p12" | gh secret set TEST_KEYSTORE_BASE64 $github
  gh secret set TEST_KEYSTORE_PASSWORD $github <"$folder/password.txt"
END
