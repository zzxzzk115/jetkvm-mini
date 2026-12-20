"""Exercise both sides of the EDU2 transfer and the C5 EAP path with stubbed ESP APIs."""
from pathlib import Path
import subprocess
import tempfile

component = Path(__file__).resolve().parents[1]
source = (component.parents[1] / "tools/eduroam/eduroam_c5.c").read_text()
handler = source[source.index("static eduroam_rx_t transfer;"):]
p4 = (component / "jetkvm_c5_wifi.c").read_text()
send = p4[p4.index("static esp_err_t c5_eduroam_enable(void)\n{"):p4.index("static esp_err_t c5_start_ble_provisioning(void)\n{")]
stubs = r"""
#include <assert.h>
#include <stdlib.h>
#include "wifi_eduroam.h"
typedef int esp_err_t;
enum { ESP_OK, ESP_ERR_INVALID_ARG, ESP_ERR_INVALID_STATE, ESP_ERR_NO_MEM,
       ESP_EAP_TYPE_PEAP, ESP_EAP_TYPE_TTLS, ESP_EAP_TTLS_PHASE2_PAP, ESP_EAP_TTLS_PHASE2_MSCHAPV2,
       ESP_EAP_TTLS_PHASE2_EAP };
static const char ca[] = "-----BEGIN CERTIFICATE-----\nabc\n-----END CERTIFICATE-----\n";
static int calls, fail, enabled, phase, failed, nframes;
static const unsigned char *ca_ptr;
static eduroam_profile_t s_eduroam;
static bool s_eduroam_active, s_eduroam_rejected;
#define xSemaphoreTake(a,b) ((void)0)
#define xSemaphoreGive(a) ((void)0)
typedef long long test_time_t;
#define time_t test_time_t
struct timeval { long long tv_sec; };
#define time(ptr) 0
static int step(void) {
    assert(!failed);
    failed = (++calls == fail);
    return failed ? -1 : 0;
}
static int settimeofday(const struct timeval *t, void *tz) {
    assert(t->tv_sec == 1800000000 && !tz); return step();
}
static int esp_wifi_sta_enterprise_disable(void) {
    enabled = 0;
    ca_ptr = NULL;
    return failed || calls >= 10 ? 0 : step();
}
static int esp_eap_client_set_ca_cert(const unsigned char *p, size_t len) {
    assert(len == sizeof(ca) && !memcmp(p, ca, len)); ca_ptr = p; return step();
}
static int esp_eap_client_set_domain_name(const char *s) {
    assert(!strcmp(s, "auth.campus.example")); return step();
}
static int esp_eap_client_set_disable_time_check(bool v) { assert(!v); return step(); }
static int esp_eap_client_set_eap_methods(int m) {
    assert(m == (phase == 1 ? ESP_EAP_TYPE_PEAP : ESP_EAP_TYPE_TTLS)); return step();
}
static int esp_eap_client_set_ttls_phase2_method(int m) {
    assert(phase != 1 && m == (phase == 2 ? ESP_EAP_TTLS_PHASE2_PAP :
           phase == 4 ? ESP_EAP_TTLS_PHASE2_EAP : ESP_EAP_TTLS_PHASE2_MSCHAPV2));
    return step();
}
static int esp_eap_client_set_identity(const unsigned char *s, size_t n) {
    assert(n == strlen("anon@campus.example") && !memcmp(s, "anon@campus.example", n)); return step();
}
static int esp_eap_client_set_username(const unsigned char *s, size_t n) {
    assert(n == 3 && !memcmp(s,"abc",n)); return step();
}
static int esp_eap_client_set_password(const unsigned char *s, size_t n) {
    assert(n == 6 && !memcmp(s,"sample",n)); return step();
}
static int esp_wifi_sta_enterprise_enable(void) { enabled = 1; return step(); }
"""
transport = r"""
static int esp_hosted_send_custom_data(uint32_t rpc, const uint8_t *in, size_t len) {
    assert(rpc == EDUROAM_RPC && len <= 200 && !enabled);
    uint8_t copy[200] = {0};
    memcpy(copy, in, len);
    ++nframes;
    int err = eduroam_configure(copy, len);
    for (unsigned i = 0; i < len; i++) assert(copy[i] == 0);
    return err;
}
"""
checks = r"""
int main(void) {
    s_eduroam = (eduroam_profile_t){.tag = EDUROAM_RPC, .timestamp = 1800000000, .ca_size = sizeof(ca),
        .server = "auth.campus.example", .outer = "anon@campus.example", .username = "abc", .password = "sample"};
    memcpy(s_eduroam.ca, ca, sizeof(ca));
    for (phase = 1; phase <= 4; phase++) {
        int steps = phase == 1 ? 10 : 11;
        s_eduroam.method = phase;
        for (fail = 0; fail <= steps; fail++) {
            calls = failed = enabled = nframes = 0;
            assert((c5_eduroam_enable() == ESP_OK) == (fail == 0));
            assert(s_eduroam_active && nframes == 4 && enabled == (fail == 0));
            assert(calls == (fail ? fail : steps));
            assert(!transfer.profile.password[0]);
            if (!fail) {
                assert(ca_ptr && !memcmp(ca_ptr, ca, sizeof(ca)));
                uint8_t off = 0;
                assert(eduroam_configure(&off, 1) == ESP_OK && !enabled && !ca_ptr);
            }
            assert(!transfer.received && !active);
        }
    }
    eduroam_rx_t rx = {0};
    eduroam_frame_t f = {.tag = EDUROAM_RPC, .total = eduroam_size(&s_eduroam)};
    memcpy(f.data, &s_eduroam, sizeof(f.data));
    assert(eduroam_feed(&rx, 3, (uint8_t *)&f, sizeof(f)));
    f.offset = sizeof(f.data);
    assert(!eduroam_feed(&rx, 4, (uint8_t *)&f, sizeof(f)) && !rx.received);
    assert(!eduroam_feed(&rx, 3, (uint8_t *)&f, sizeof(f)));
    f.offset = 0;
    assert(eduroam_feed(&rx, 3, (uint8_t *)&f, sizeof(f)));
    f.offset = sizeof(f.data) + 1;
    assert(!eduroam_feed(&rx, 3, (uint8_t *)&f, sizeof(f)));
    f.offset = 0;
    f.total = 65535;
    assert(!eduroam_feed(&rx, 3, (uint8_t *)&f, sizeof(f)));
    assert(!eduroam_feed(&rx, 3, (uint8_t *)&f, 8));
    return 0;
}
"""
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    assert "esp_hosted_send_custom_data" in send
    (path / "test.c").write_text(stubs + handler + transport + send + checks)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-I" + str(component / "include"), str(path / "test.c"),
                    "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
