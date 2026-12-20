#!/usr/bin/env bash
set -euo pipefail
feed="$RUNNER_TEMP/ota-feed"
tag="mini-w-$VERSION"
git init --quiet -b ota-feed "$feed"
git -C "$feed" remote add origin "https://github.com/$GITHUB_REPOSITORY.git"
git -C "$feed" config credential.helper '!gh auth git-credential'
if [[ -n "$(git -C "$feed" ls-remote --heads origin ota-feed)" ]]; then
    git -C "$feed" fetch --no-tags --depth 1 origin ota-feed
    git -C "$feed" checkout -B ota-feed FETCH_HEAD
    previous=$(jq -er .systemVersion "$feed/latest.json")
    if [[ "$previous" == "$VERSION" ]] || ! printf '%s\n%s\n' "$previous" "$VERSION" | sort -VC; then
        echo "Refusing to replace $previous with $VERSION"
        exit 1
    fi
fi
mkdir "$feed/$VERSION"
cp release/{manifest.json,jetkvm-mini.bin,jetkvm-mini.bin.sig} "$feed/$VERSION/"
cp release/manifest.json "$feed/latest.json"
cp release/fork-release.asc "$feed/47C53CA04E6CDCC27ABC46D489133FBA242DB9F2.asc"
git -C "$feed" add -- "$VERSION" latest.json 47C53CA04E6CDCC27ABC46D489133FBA242DB9F2.asc
git -C "$feed" -c user.name='github-actions[bot]' \
    -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
    commit -m "Publish Mini W $VERSION"
(cd release && sha256sum *.bin *.sig *.zip *.asc manifest.json > SHA256SUMS)
gh release create "$tag" release/* --target "$GITHUB_SHA" --title "Mini W $VERSION" \
    --notes "Community testing build for Mini W only. Not hardware-tested. Back up before installing the USB zip from stock or older pre-OTA builds. Use Settings → General for subsequent updates. [Install and recovery](https://github.com/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/tools/eduroam/README.md)."
git -C "$feed" push origin HEAD:refs/heads/ota-feed
