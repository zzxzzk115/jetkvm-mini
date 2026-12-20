"""Check WebRTC eduroam requests with the actual network list and mocked network operations."""
from pathlib import Path
import subprocess
import tempfile

component = Path(__file__).resolve().parents[1]
src = (component / "jetkvm_c5_wifi.c").read_text()
handler = src[src.index("const char *jetkvm_c5_wifi_save_eduroam("):
              src.index("const char *jetkvm_c5_wifi_save_network(")]
control = (component.parent / "control_protocol/include/jetkvm_control.h").read_text()
end = control.index("} jetkvm_eduroam_request_t;") + len("} jetkvm_eduroam_request_t;")
request = control[control.rindex("typedef struct {", 0, end):end]
stub = r"""
#include <assert.h>
#include <stdlib.h>
#include "wifi_eduroam.h"
#include "wifi_network_list.h"
#define JETKVM_WIFI_SETUP_LOG_CODE 0
#define ESP_OK 0
#define C5_NOTIFY_CONNECT_NOW 1
#define xSemaphoreTake(a,b) ((void)0)
#define xSemaphoreGive(a) ((void)0)
#define portENTER_CRITICAL(a) ((void)0)
#define portEXIT_CRITICAL(a) ((void)0)
static struct { bool applying; } s_wifi_settings;
static bool s_c5_wifi_ready = true, s_menu_setup, s_provisioned_save_waiting, s_provisioning_active;
static bool s_ap_active, s_ap_wanted, s_eduroam_after_ap, s_eduroam_join_pending;
static bool fail_store;
static int stores, stop_ap, connects;
static wifi_network_list_t s_networks;
static int c5_eduroam_store_locked(const eduroam_profile_t *p) {
    assert(eduroam_valid(p) && !strcmp(p->password, "sample"));
    if (fail_store) return 1;
    stores++;
    s_eduroam_join_pending = true;
    return 0;
}
static void c5_auth_failure_set(const uint8_t *ssid, size_t len, bool failed) {
    assert(eduroam_ssid(ssid, len) && !failed);
}
static const char *c5_begin_connect_locked(const wifi_saved_network_t *n) {
    assert(!s_ap_active && n->eduroam && !n->password_len); return NULL;
}
static const char *jetkvm_c5_wifi_set_access_point(bool on, bool display) {
    assert(!on && !display && s_eduroam_after_ap); stop_ap++; return NULL;
}
static void c5_conn_notify(int bits) {assert(bits == C5_NOTIFY_CONNECT_NOW); connects++;}
"""
checks = r"""
int main(void) {
    wifi_network_list_init(&s_networks);
    jetkvm_eduroam_request_t p = {.username = "test@campus.example", .password = "sample",
        .outer = "anon@campus.example", .server = "auth.campus.example", .timestamp = 1800000000,
        .method = EDU_PEAP_MSCHAPV2, .ca = "-----BEGIN CERTIFICATE-----\nabc\n-----END CERTIFICATE-----\n"};
    s_ap_wanted = s_ap_active = true;
    assert(!jetkvm_c5_wifi_save_eduroam(&p));
    assert(stop_ap == 1 && s_eduroam_after_ap && !connects && !s_eduroam_join_pending);
    s_ap_wanted = s_ap_active = s_eduroam_after_ap = false;
    assert(!jetkvm_c5_wifi_save_eduroam(&p));
    assert(!s_eduroam_join_pending && connects == 1 && stores == 2 && s_networks.count == 1);
    s_wifi_settings.applying = true;
    assert(jetkvm_c5_wifi_save_eduroam(&p));
    s_wifi_settings.applying = false;
    fail_store = true;
    assert(jetkvm_c5_wifi_save_eduroam(&p));
    fail_store = false;
    p.server = "*.example";
    assert(jetkvm_c5_wifi_save_eduroam(&p));
    p.server = "auth.campus.example";
    p.ca = "";
    assert(jetkvm_c5_wifi_save_eduroam(&p));
    assert(stores == 2 && connects == 1 && stop_ap == 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    (path / "test.c").write_text(stub + request + "\n" + handler + checks)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-I" + str(component / "include"), str(path / "test.c"),
                    str(component / "wifi_network_list.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
