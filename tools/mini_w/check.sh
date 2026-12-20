#!/usr/bin/env bash
set -euo pipefail
ota=components/jetkvm_ota
os=components/jetkvm_os_services
mono="$os/third_party/monocypher"
cc -std=c11 -D_POSIX_C_SOURCE=200809L -DJETKVM_FORK_OTA=1 -O2 \
    -I"$ota/include" -I"$ota/tests/compat" -Icomponents/control_protocol/include \
    -I"$os/include" -I"$os" -I"$os/tests" -I"$mono" -I/usr/include/cjson \
    "$ota"/jetkvm_ota_{core,semver,signature}.c "$ota/tests/test_fork_ota.c" \
    "$os/os_services_pgp.c" "$os/tests/host_hash.c" \
    "$mono"/monocypher{,-ed25519}.c -lcrypto -lcjson -o "$RUNNER_TEMP/verify"
(cd release && "$RUNNER_TEMP/verify")
