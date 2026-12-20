#pragma once

#include <stdbool.h>

#define MINI_W_FEED "https://raw.githubusercontent.com/zzxzzk115/jetkvm-mini/ota-feed/"
#define MINI_W_ROOT "47C53CA04E6CDCC27ABC46D489133FBA242DB9F2"

bool mini_w_manifest_matches(const char *url, const char *version);
