"""Prepare a separate ESP-Hosted 2.12.3 C5 build tree. Run once per fresh tree."""

from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
WIFI = HERE.parents[1] / "components/jetkvm_c5_wifi"


def prepare(source: Path, target: Path) -> None:
    adapter = source / "slave/main/esp_hosted_coprocessor_fw_ver.h"
    if not all(f"PROJECT_VERSION_{key}_1 {val}" in adapter.read_text()
               for key, val in (("MAJOR", 2), ("MINOR", 12), ("PATCH", 3))):
        raise ValueError("Expected ESP-Hosted-MCU 2.12.3")
    target.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source / "common", target / "common")
    slave = target / "slave"
    shutil.copytree(source / "slave", slave)
    main = slave / "main"
    shutil.copyfile(HERE / "eduroam_c5.c", main / "eduroam_c5.c")
    shutil.copyfile(WIFI / "include/wifi_eduroam.h", main / "wifi_eduroam.h")
    with (slave / "sdkconfig.defaults.esp32c5").open("a") as cfg:
        for key in ("ESP_WIFI_ENTERPRISE_SUPPORT", "ESP_WIFI_MBEDTLS_CRYPTO",
                    "ESP_WIFI_MBEDTLS_TLS_CLIENT", "MBEDTLS_HAVE_TIME",
                    "MBEDTLS_HAVE_TIME_DATE", "ESP_HOSTED_ENABLE_PEER_DATA_TRANSFER",
                    "ESP_SDIO_HOST_INTERFACE"):
            cfg.write(f"\nCONFIG_{key}=y")
        cfg.write("\n")
    control = main / "slave_control.c"
    src = control.read_text(encoding="utf8")
    anchor = "static esp_err_t handle_custom_rpc_request(uint32_t msg_id, uint8_t *req_data, uint32_t req_len)\n{"
    if src.count(anchor) != 1:
        raise ValueError("Expected 2.12.3 custom RPC handler")
    src = src.replace(anchor, '#include "wifi_eduroam.h"\n'
                      'extern esp_err_t eduroam_configure(uint8_t *, size_t);\n' + anchor +
                      '\n    if (msg_id == EDUROAM_RPC) return eduroam_configure(req_data, req_len);')
    control.write_text(src, encoding="utf8")
    cmake = main / "CMakeLists.txt"
    cmake.write_text(cmake.read_text(encoding="utf8").replace(
        "register_component()", 'list(APPEND COMPONENT_SRCS "eduroam_c5.c")\n'
        'register_component()'), encoding="utf8")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
