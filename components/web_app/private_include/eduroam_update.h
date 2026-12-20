// SPDX-License-Identifier: MIT
#pragma once
#include "esp_http_server.h"

#define EDUROAM_UPDATE_URI "/device/eduroam-catalog"
esp_err_t eduroam_update_handler(httpd_req_t *req);
