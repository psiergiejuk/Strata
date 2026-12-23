idf_component_register(
    SRCS "app_gen.c" "../../common/strata_esp32_idf.c"
    INCLUDE_DIRS "." "../../common"
    REQUIRES driver esp_adc esp_timer esp_wifi esp_event esp_netif nvs_flash log esp_system
)
target_compile_options(${COMPONENT_LIB} PRIVATE -std=c99 -Wall -Wextra -Os)
