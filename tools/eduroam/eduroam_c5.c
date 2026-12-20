#include <sys/time.h>
#include "esp_eap_client.h"
#include "esp_wifi.h"
#include "wifi_eduroam.h"

#if !CONFIG_ESP_WIFI_ENTERPRISE_SUPPORT || !CONFIG_ESP_WIFI_MBEDTLS_TLS_CLIENT || \
    !CONFIG_MBEDTLS_HAVE_TIME_DATE || !CONFIG_ESP_HOSTED_ENABLE_PEER_DATA_TRANSFER
#error "eduroam requires ESP-Hosted peer data, EAP and mbedTLS certificate validation"
#endif

/* ESP-IDF borrows the CA pointer until enterprise mode is disabled. */
static eduroam_rx_t transfer;
static bool active;

static esp_err_t eduroam_reset(void)
{
    esp_err_t err = esp_wifi_sta_enterprise_disable();
    if (err == ESP_OK) {
        active = false;
        eduroam_wipe(&transfer, sizeof(transfer));
    }
    return err;
}

esp_err_t eduroam_configure(uint8_t *data, size_t len)
{
    if (len == 1 && data[0] == 0) return eduroam_reset();
    if (active || !eduroam_feed(&transfer, 0, data, len)) {
        eduroam_wipe(data, len);
        return ESP_ERR_INVALID_ARG;
    }
    eduroam_wipe(data, len);
    if (transfer.received != transfer.total) return ESP_OK;
    eduroam_profile_t *p = &transfer.profile;
    struct timeval now = {.tv_sec = p->timestamp};
    esp_err_t err = ESP_ERR_INVALID_ARG;
    if (time(NULL) >= now.tv_sec || settimeofday(&now, NULL) == 0)
        err = esp_wifi_sta_enterprise_disable();
    if (err == ESP_OK) err = esp_eap_client_set_ca_cert((const unsigned char *)p->ca, p->ca_size);
    if (err == ESP_OK) err = esp_eap_client_set_domain_name(p->server);
    if (err == ESP_OK) err = esp_eap_client_set_disable_time_check(false);
    if (err == ESP_OK) err = esp_eap_client_set_eap_methods(
        p->method == EDU_PEAP_MSCHAPV2 ? ESP_EAP_TYPE_PEAP : ESP_EAP_TYPE_TTLS);
    if (err == ESP_OK && p->method != EDU_PEAP_MSCHAPV2) {
        int inner = ESP_EAP_TTLS_PHASE2_MSCHAPV2;
        if (p->method == EDU_TTLS_PAP) inner = ESP_EAP_TTLS_PHASE2_PAP;
        if (p->method == EDU_TTLS_EAP_MSCHAPV2) inner = ESP_EAP_TTLS_PHASE2_EAP;
        err = esp_eap_client_set_ttls_phase2_method(inner);
    }
    if (err == ESP_OK) err = esp_eap_client_set_identity((const unsigned char *)p->outer, strlen(p->outer));
    if (err == ESP_OK) err = esp_eap_client_set_username((const unsigned char *)p->username, strlen(p->username));
    if (err == ESP_OK) err = esp_eap_client_set_password((const unsigned char *)p->password, strlen(p->password));
    eduroam_wipe(p->password, sizeof(p->password));
    if (err == ESP_OK) err = esp_wifi_sta_enterprise_enable();
    active = true;
    if (err != ESP_OK) (void)eduroam_reset();
    return err;
}
