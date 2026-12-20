// SPDX-License-Identifier: MIT
#ifdef JETKVM_EDUROAM_CATALOG
#include <stdatomic.h>
#include <stddef.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_partition.h"
#include "esp_timer.h"
#include "jetkvm_access.h"
#include "psa/crypto.h"
#include "eduroam_catalog.h"
#include "eduroam_update.h"

#define SLOT_SIZE 0x98000U
typedef struct {
    uint8_t magic[4];
    uint32_t seq, revision, length;
    uint8_t base[32], hash[32], signature[64];
} catalog_header_t;
_Static_assert(sizeof(catalog_header_t) == 144, "JKC5 wire header");
typedef struct {
    const esp_partition_t *part;
    const uint8_t *bytes;
    esp_partition_mmap_handle_t map;
    catalog_header_t header;
    bool valid;
} slot_t;

static atomic_flag busy = ATOMIC_FLAG_INIT;

static uint64_t version(const catalog_header_t *h)
{
    return ((uint64_t)h->seq << 32) | h->revision;
}

static bool format_ok(const catalog_header_t *h, size_t available)
{
    return !memcmp(h->magic, "JKC5", 4) && h->seq >= EDUROAM_BASE_SEQ &&
           h->revision && h->length >= 18 && h->length <= available &&
           !memcmp(h->base, eduroam_base_digest, sizeof(h->base));
}

static psa_status_t verify(const catalog_header_t *h, const uint8_t *payload)
{
    psa_key_attributes_t attrs = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&attrs, PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&attrs, 256);
    psa_set_key_usage_flags(&attrs, PSA_KEY_USAGE_VERIFY_MESSAGE);
    psa_set_key_algorithm(&attrs, PSA_ALG_ECDSA(PSA_ALG_SHA_256));
    psa_key_id_t key = 0;
    psa_status_t result = psa_import_key(&attrs, eduroam_publisher, sizeof(eduroam_publisher), &key);
    psa_reset_key_attributes(&attrs);
    if (result != PSA_SUCCESS) return result;
    result = psa_verify_message(key, PSA_ALG_ECDSA(PSA_ALG_SHA_256), (const uint8_t *)h,
                                offsetof(catalog_header_t, signature), h->signature, sizeof(h->signature));
    psa_destroy_key(key);
    if (result != PSA_SUCCESS) return result;
    return psa_hash_compare(PSA_ALG_SHA_256, payload, h->length, h->hash, sizeof(h->hash));
}

static bool open_slot(slot_t *s, const char *name)
{
    s->part = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, 0x41, name);
    if (!s->part || s->part->readonly || s->part->size != SLOT_SIZE) return false;
    const void *data = NULL;
    if (esp_partition_mmap(s->part, 0, SLOT_SIZE, ESP_PARTITION_MMAP_DATA, &data, &s->map) != ESP_OK)
        return false;
    s->bytes = data;
    memcpy(&s->header, data, sizeof(s->header));
    if (!format_ok(&s->header, SLOT_SIZE - sizeof(s->header))) return true;
    psa_status_t result = verify(&s->header, s->bytes + sizeof(s->header));
    s->valid = result == PSA_SUCCESS;
    return s->valid || result == PSA_ERROR_INVALID_SIGNATURE;
}

static int newest(const slot_t slots[2])
{
    if (!slots[0].valid) return slots[1].valid ? 1 : -1;
    return slots[1].valid && version(&slots[1].header) > version(&slots[0].header) ? 1 : 0;
}

static bool commit(const esp_partition_t *part, const catalog_header_t *h,
                   const uint8_t *body, uint32_t epoch)
{
    size_t erase = (sizeof(*h) + h->length + 4095U) & ~4095U;
    if (esp_partition_erase_range(part, 0, erase) != ESP_OK ||
        esp_partition_write(part, sizeof(*h), body, h->length) != ESP_OK) return false;
    const void *check = NULL;
    esp_partition_mmap_handle_t mapping;
    if (esp_partition_mmap(part, sizeof(*h), h->length, ESP_PARTITION_MMAP_DATA,
                           &check, &mapping) != ESP_OK) return false;
    bool valid = psa_hash_compare(PSA_ALG_SHA_256, check, h->length, h->hash, sizeof(h->hash)) == PSA_SUCCESS;
    esp_partition_munmap(mapping);
    if (!valid || !jetkvm_access_lock_epoch(epoch)) return false;
    /* The signed header is the commit marker. Do not touch the active slot. */
    catalog_header_t written;
    valid = esp_partition_write(part, 0, h, sizeof(*h)) == ESP_OK &&
            esp_partition_read(part, 0, &written, sizeof(written)) == ESP_OK &&
            !memcmp(&written, h, sizeof(written));
    jetkvm_access_unlock();
    return valid;
}

static esp_err_t reply(httpd_req_t *req, const char *status, const char *message)
{
    httpd_resp_set_status(req, status);
    httpd_resp_set_type(req, "text/plain");
    return httpd_resp_sendstr(req, message);
}

static bool receive(httpd_req_t *req, uint8_t *dest, size_t n, int64_t deadline)
{
    while (n) {
        if (esp_timer_get_time() > deadline) return false;
        int got = httpd_req_recv(req, (char *)dest, n > 8192 ? 8192 : n);
        if (got <= 0) return false;
        dest += got;
        n -= (size_t)got;
    }
    return true;
}

static esp_err_t install(httpd_req_t *req, slot_t *slots, int active)
{
    uint32_t epoch = jetkvm_access_request_epoch(req);
    catalog_header_t h;
    int64_t deadline = esp_timer_get_time() + 25000000;
    if (req->content_len <= sizeof(h) || req->content_len > SLOT_SIZE ||
        !receive(req, (uint8_t *)&h, sizeof(h), deadline) ||
        !format_ok(&h, req->content_len - sizeof(h)) || h.length != req->content_len - sizeof(h))
        return reply(req, "400 Bad Request", "format");
    uint8_t *body = heap_caps_malloc(h.length, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!body) return reply(req, "503 Service Unavailable", "memory");
    esp_err_t result;
    if (!receive(req, body, h.length, deadline) || memcmp(body, "\x1f\x8b\x08", 3) ||
        verify(&h, body) != PSA_SUCCESS) {
        result = reply(req, "400 Bad Request", "signature");
    } else if (active >= 0 && version(&h) <= version(&slots[active].header)) {
        bool equal = version(&h) == version(&slots[active].header);
        result = reply(req, equal ? "200 OK" : "409 Conflict", equal ? "current" : "older");
    } else if (!jetkvm_access_epoch_valid(epoch) ||
               !commit(slots[active == 0 ? 1 : 0].part, &h, body, epoch)) {
        result = reply(req, "500 Internal Server Error", "write");
    } else {
        result = reply(req, "200 OK", "updated");
    }
    free(body);
    return result;
}

esp_err_t eduroam_update_handler(httpd_req_t *req)
{
    const bool write = req->method == HTTP_POST;
    if (write && jetkvm_access_check_request(req, true) != ESP_OK)
        return jetkvm_access_rejection_result(req);
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_set_hdr(req, "X-Content-Type-Options", "nosniff");
    if (write) httpd_resp_set_hdr(req, "Connection", "close");
    if (atomic_flag_test_and_set(&busy)) {
        esp_err_t err = reply(req, "503 Service Unavailable", "busy");
        return write ? ESP_FAIL : err;
    }
    slot_t slots[2] = {0};
    esp_err_t err;
    if (!open_slot(&slots[0], "edu_a") || !open_slot(&slots[1], "edu_b")) {
        err = reply(req, "503 Service Unavailable", "storage");
    } else {
        int active = newest(slots);
        if (write) {
            err = install(req, slots, active);
        } else if (active < 0) {
            err = reply(req, "204 No Content", "");
        } else {
            httpd_resp_set_type(req, "application/json");
            httpd_resp_set_hdr(req, "Content-Encoding", "gzip");
            err = httpd_resp_send(req, (const char *)slots[active].bytes + sizeof(catalog_header_t),
                                  slots[active].header.length);
        }
    }
    for (int i = 0; i < 2; ++i) if (slots[i].bytes) esp_partition_munmap(slots[i].map);
    atomic_flag_clear(&busy);
    return write ? ESP_FAIL : err;
}
#endif
