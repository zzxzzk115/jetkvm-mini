#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define EDUROAM_SSID "eduroam"
#define EDUROAM_SSID_LEN (sizeof(EDUROAM_SSID) - 1U)
#define EDUROAM_RPC 0x32554445U
#define EDUROAM_CHUNK 192U
#define EDUROAM_CA_MAX 8192U
enum { EDU_PEAP_MSCHAPV2 = 1, EDU_TTLS_PAP, EDU_TTLS_MSCHAPV2, EDU_TTLS_EAP_MSCHAPV2 };

/* Little-endian wire and NVS format. Only ca_size bytes follow the header,
 * including the trailing NUL required by mbedTLS for PEM data. */
typedef struct {
    uint32_t tag, timestamp;
    uint16_t ca_size;
    uint8_t remember, method;
    char server[256], outer[128], username[128], password[129];
    char ca[EDUROAM_CA_MAX + 1U];
} eduroam_profile_t;
#define EDUROAM_HEADER offsetof(eduroam_profile_t, ca)
_Static_assert(EDUROAM_HEADER == 653, "EDU2 header");

typedef struct {
    uint32_t tag;
    uint16_t offset, total;
    uint8_t data[EDUROAM_CHUNK];
} eduroam_frame_t;
#define EDUROAM_PREFIX offsetof(eduroam_frame_t, data)
_Static_assert(EDUROAM_PREFIX == 8, "EDU2 frame");

typedef struct {
    eduroam_profile_t profile;
    uint16_t received, total;
    uint32_t session;
} eduroam_rx_t;

static inline void eduroam_wipe(void *memory, size_t size)
{
    volatile uint8_t *p = memory;
    while (size-- > 0) *p++ = 0;
}

static inline bool eduroam_ssid(const uint8_t *ssid, size_t length)
{
    return length == EDUROAM_SSID_LEN && !memcmp(ssid, EDUROAM_SSID, length);
}

static inline bool eduroam_hostname(const char *s)
{
    size_t label = 0;
    bool dot = false;
    for (size_t i = 0; s[i]; ++i) {
        char c = s[i];
        if (i >= 253) return false;
        if (c == '.') {
            if (!label || s[i-1] == '-') return false;
            label = 0;
            dot = true;
        } else {
            if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                  (c >= '0' && c <= '9') || (c == '-' && label))) return false;
            if (++label > 63) return false;
        }
    }
    return dot && label && s[strlen(s)-1] != '-';
}

static inline size_t eduroam_size(const eduroam_profile_t *p)
{
    return EDUROAM_HEADER + p->ca_size;
}

static inline bool eduroam_valid(const eduroam_profile_t *p)
{
    static const char prefix[] = "-----BEGIN CERTIFICATE-----\n";
    static const char suffix[] = "-----END CERTIFICATE-----\n";
    if (p->tag != EDUROAM_RPC || p->remember > 1 ||
        p->method < EDU_PEAP_MSCHAPV2 || p->method > EDU_TTLS_EAP_MSCHAPV2 ||
        p->timestamp < 1735689600U || p->timestamp >= 4102444800U ||
        p->server[sizeof(p->server)-1] || !eduroam_hostname(p->server) ||
        !p->username[0] || p->username[sizeof(p->username)-1] ||
        !p->password[0] || p->password[sizeof(p->password)-1] ||
        !p->outer[0] || p->outer[sizeof(p->outer)-1] ||
        p->ca_size > sizeof(p->ca) || p->ca_size < sizeof(prefix) + sizeof(suffix) ||
        memchr(p->ca, 0, p->ca_size) != p->ca + p->ca_size - 1 ||
        memcmp(p->ca, prefix, sizeof(prefix)-1) ||
        memcmp(p->ca + p->ca_size - sizeof(suffix), suffix, sizeof(suffix))) return false;
    const char *at = strchr(p->outer, '@');
    return at && eduroam_hostname(at + 1);
}

/* Only a complete, ordered transfer from one provisioning session can commit. */
static inline bool eduroam_feed(eduroam_rx_t *rx, uint32_t session,
                                const uint8_t *bytes, size_t len)
{
    eduroam_frame_t f;
    if (len <= EDUROAM_PREFIX || len > sizeof(f)) goto invalid;
    memcpy(&f, bytes, EDUROAM_PREFIX);
    size_t size = len - EDUROAM_PREFIX;
    if (f.tag != EDUROAM_RPC || f.total <= EDUROAM_HEADER ||
        f.total > EDUROAM_HEADER + sizeof(rx->profile.ca) || f.offset + size > f.total)
        goto invalid;
    if (f.offset == 0) {
        eduroam_wipe(rx, sizeof(*rx));
        rx->session = session;
        rx->total = f.total;
    }
    if (rx->session != session || rx->received != f.offset || rx->total != f.total)
        goto invalid;
    memcpy((uint8_t *)&rx->profile + f.offset, bytes + EDUROAM_PREFIX, size);
    rx->received += size;
    if (rx->received == rx->total &&
        (eduroam_size(&rx->profile) != rx->total || !eduroam_valid(&rx->profile)))
        goto invalid;
    return true;
invalid:
    eduroam_wipe(rx, sizeof(*rx));
    return false;
}
