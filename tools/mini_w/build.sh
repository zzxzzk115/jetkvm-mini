#!/usr/bin/env bash
set -euo pipefail
build="$PWD/build-release-wifi"
mkdir -p "$build"
idf_build() {
    docker run --rm -v "$PWD:$PWD" -w "$PWD" -e HOME=/tmp \
        -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*' \
        espressif/idf:v6.0.2 idf.py -B "$build" -DSDKCONFIG="$build/sdkconfig" \
        -DJETKVM_BOARD_VARIANT=wifi -DPROJECT_VER="$VERSION" \
        -DJETKVM_WIFI_SETUP_LOG_CODE=0 -DJETKVM_MOCK_CLOUD_JWKS_URL= reconfigure build
}
if ! idf_build 2>&1 | tee "$RUNNER_TEMP/build.log"; then
    grep -qi 'run the build again' "$RUNNER_TEMP/build.log" || exit 1
    idf_build
fi
python3 tools/mini_w/package.py "$build" release "$VERSION"
bash components/jetkvm_ota/tests/run_host_test.sh
python3 components/jetkvm_c5_wifi/tests/test_eduroam_eap.py
python3 components/web_app/tests/test_eduroam_slots.py
