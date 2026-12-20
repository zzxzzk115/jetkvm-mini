"""Exercise the firmware's actual inactive-slot and commit logic with simulated flash."""

from pathlib import Path
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / "eduroam_update.c").read_text()
defs = source[source.index("#define SLOT_SIZE"):source.index("static psa_status_t verify")]
logic = source[source.index("static bool open_slot"):source.index("static esp_err_t reply")]
stub = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include <string.h>
#define EDUROAM_BASE_SEQ 2026121900U
#define ESP_PARTITION_TYPE_DATA 1
#define ESP_PARTITION_MMAP_DATA 0
#define ESP_OK 0
#define PSA_SUCCESS 0
#define PSA_ERROR_INVALID_SIGNATURE (-1)
#define PSA_ALG_SHA_256 1
typedef int psa_status_t;
typedef int esp_partition_mmap_handle_t;
typedef struct { uint8_t bytes[0x98000]; size_t size; bool readonly; } esp_partition_t;
static uint8_t eduroam_base_digest[32];
"""
flash = r"""
static esp_partition_t flash[2];
static int fault;
static const esp_partition_t *esp_partition_find_first(int type, int subtype, const char *name) {
    assert(type == 1 && subtype == 0x41);
    return &flash[!strcmp(name, "edu_b")];
}
static int esp_partition_mmap(const esp_partition_t *p, size_t off, size_t n, int area,
                              const void **data, int *map) {
    assert(off + n <= SLOT_SIZE && !area);
    *data = p->bytes + off;
    *map = 1;
    return 0;
}
static void esp_partition_munmap(int map) {assert(map == 1);}
static int esp_partition_erase_range(const esp_partition_t *p, size_t off, size_t n) {
    assert(off == 0 && !(n % 4096) && n <= SLOT_SIZE);
    memset((void*)p->bytes, 0xff, n);
    return fault == 1;
}
static int esp_partition_write(const esp_partition_t *p, size_t off, const void *data, size_t n) {
    assert(off + n <= SLOT_SIZE);
    if ((fault == 2 && off) || (fault == 4 && !off)) {
        memcpy((void*)(p->bytes+off), data, n/2);
        return -1;
    }
    memcpy((void*)(p->bytes+off), data, n);
    if (fault == 3 && off) ((esp_partition_t*)p)->bytes[off+1] ^= 1;
    return 0;
}
static int esp_partition_read(const esp_partition_t *p, size_t off, void *out, size_t n) {
    memcpy(out, p->bytes+off, n); return 0;
}
static bool jetkvm_access_lock_epoch(uint32_t epoch) {return epoch == 1;}
static void jetkvm_access_unlock(void) {}
static int psa_hash_compare(int a, const void *body, size_t n, const void *digest, size_t len) {
    assert(a==1 && n==32 && len==32);
    return memcmp(body, digest, len) ? -1 : 0;
}
static psa_status_t verify(const catalog_header_t *h, const uint8_t *bytes) {
    if (h->signature[63] != 42) return PSA_ERROR_INVALID_SIGNATURE;
    return psa_hash_compare(1,bytes,h->length,h->hash,sizeof(h->hash));
}
"""
test = r"""
static int boot(void) {
    slot_t s[2] = {0};
    assert(open_slot(&s[0],"edu_a") && open_slot(&s[1],"edu_b"));
    int found = newest(s);
    return found < 0 ? 0 : (int)s[found].header.revision;
}
int main(void) {
    atomic_flag_clear(&busy);
    for (int i=0; i<2; i++) flash[i].size=SLOT_SIZE;
    assert(boot()==0);
    catalog_header_t h = {.magic="JKC5",.seq=EDUROAM_BASE_SEQ,.revision=1,.length=32};
    h.signature[63]=42;
    assert(format_ok(&h,32) && !format_ok(&h,31));
    assert(commit(&flash[0],&h,h.hash,1) && boot()==1);
    h.revision=2; h.hash[0]=2;
    assert(!commit(&flash[1],&h,h.hash,0) && boot()==1);
    for(fault=1;fault<=4;fault++) {
        assert(!commit(&flash[1],&h,h.hash,1));
        assert(boot()==1);
    }
    fault=0;
    assert(commit(&flash[1],&h,h.hash,1) && boot()==2);
    h.revision=3; h.hash[0]=3;
    assert(commit(&flash[0],&h,h.hash,1) && boot()==3);
    flash[0].bytes[145]^=1;
    assert(boot()==2);
    flash[1].bytes[143]^=1;
    assert(boot()==0);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path / "test.c").write_text(stub + defs + flash + logic + test)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", str(path / "test.c"),
                    "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
print("eduroam update slot faults and fallback: PASS")
