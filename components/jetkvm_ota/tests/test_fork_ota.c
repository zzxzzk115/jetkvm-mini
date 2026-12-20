#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#include "fork_ota.h"
#include "host_hash.h"
#include "jetkvm_ota.h"
#include "jetkvm_ota_signature.h"

static size_t read_file(const char *path, void *data, size_t capacity)
{
    FILE *file = fopen(path, "rb");
    assert(file);
    size_t n = fread(data, 1, capacity, file);
    assert(n && feof(file));
    fclose(file);
    return n;
}

static int get_key(void *ctx, const char *url, uint8_t *data, size_t capacity, size_t *size)
{
    (void)ctx;
    assert(!strcmp(url, MINI_W_FEED MINI_W_ROOT ".asc"));
    *size = read_file("fork-release.asc", data, capacity);
    return 200;
}

static void test_feed(void)
{
    char url[JETKVM_OTA_URL_CAPACITY];
    assert(jetkvm_ota_build_releases_url(url, sizeof(url), "", "device", "", true,
                                         true, NULL, NULL));
    assert(!strcmp(url, MINI_W_FEED "latest.json"));
    const char *bad[] = {"../", "v1", "1.2.3-eduroam.0", "1.0.0-eduroam.07", "0.5.0-eduroam.6?x"};
    for (size_t i = 0; i < sizeof(bad) / sizeof(*bad); i++) {
        assert(!jetkvm_ota_build_releases_url(url, sizeof(url), "", "", "", false,
                                              true, "", bad[i]));
    }
    const char *v = "0.5.0-eduroam.9";
    assert(jetkvm_ota_build_releases_url(url, sizeof(url), "", "", "", false, true, "", v));
    assert(mini_w_manifest_matches(url, v));
    assert(!mini_w_manifest_matches(url, "0.5.0-eduroam.8"));
    assert(jetkvm_ota_update_available(v, "0.5.0-eduroam.10", ""));
    assert(!jetkvm_ota_update_available(v, "0.5.0-eduroam.8", ""));
    assert(!jetkvm_ota_signature_bypass(v, true, true));
    assert(!jetkvm_ota_signature_bypass(v, false, true));
    assert(!jetkvm_ota_signature_bypass(v, true, false));
    assert(!jetkvm_ota_signature_bypass(v, false, false));
}

int main(void)
{
    test_feed();
    char json[2048] = {0};
    size_t n = read_file("manifest.json", json, sizeof(json));
    jetkvm_ota_metadata_t m;
    assert(!jetkvm_ota_parse_metadata("{}", 2, &m));
    char *url = strstr(json, MINI_W_FEED);
    assert(url);
    *url = 'x';
    assert(!jetkvm_ota_parse_metadata(json, n, &m));
    *url = 'h';
    assert(jetkvm_ota_parse_metadata(json, n, &m));

    jetkvm_ota_release_keys_t keys = {0};
    const char *servers[] = {MINI_W_FEED "%s.asc"};
    uint8_t scratch[JETKVM_OTA_KEY_TEXT_MAX];
    char error[JETKVM_OTA_SIGNATURE_ERROR_MAX];
    uint32_t now = (uint32_t)time(NULL);
    assert(!jetkvm_ota_release_keys(&keys, MINI_W_ROOT, servers, 1, get_key, NULL,
                                    &host_hash_ops, 1, now, scratch, error));
    uint8_t sig[JETKVM_OTA_SIGNATURE_MAX];
    size_t length = read_file("jetkvm-mini.bin.sig", sig, sizeof(sig));
    jetkvm_ota_image_check_t check;
    assert(!jetkvm_ota_image_check_begin(&check, &host_hash_ops, sig, length,
                                          keys.keys, keys.count, error));
    FILE *file = fopen("jetkvm-mini.bin", "rb");
    assert(file);
    size_t total = 0;
    while ((n = fread(scratch, 1, sizeof(scratch), file))) {
        assert(jetkvm_ota_image_check_update(&check, scratch, n));
        total += n;
    }
    assert(total == m.system_size && feof(file));
    fclose(file);
    const char *reason = jetkvm_ota_image_check_end(&check, m.system_hash, now, error);
    if (reason) {
        fprintf(stderr, "%s\n", reason);
        return 1;
    }
    assert(host_hashes_open == 0);
    puts("Mini W manifest, version policy, SHA256 and OpenPGP signature OK");
    return 0;
}
