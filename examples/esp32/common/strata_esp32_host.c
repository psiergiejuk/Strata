/*
 * strata_esp32_host.c — Desktop simulation harness for STRATA ESP32 firmware.
 * Compile generated C code with:
 *   gcc -std=c99 -Wall -Wextra -Werror -DSTRATA_ESP32_HOST \
 *       -Iexamples/esp32/common app_gen.c examples/esp32/common/strata_esp32_host.c -lm -o app_sim
 */
#include "strata_esp32.h"
#include <stdlib.h>

#define MOCK_MAX_GPIO 64
#define MOCK_MAX_NVS  32

static int64_t s_gpio_mode[MOCK_MAX_GPIO];
static int64_t s_gpio_val[MOCK_MAX_GPIO];
static int64_t s_pwm_duty[16];
static int64_t s_now_us = 0;
static int64_t s_wifi_up = 0;
static char    s_nvs_keys[MOCK_MAX_NVS][32];
static int64_t s_nvs_vals[MOCK_MAX_NVS];
static int     s_nvs_cnt = 0;

void strata_esp32_assert(int64_t cond, int64_t line) {
    if (!cond) {
        fprintf(stderr, "STRATA_ESP32_HOST: assert failed at line %" PRId64 "\n", line);
        exit(1);
    }
}

void strata_esp32_exit(int64_t code) {
    exit((int)code);
}

int64_t strata_esp32_gpio_mode(int64_t pin, int64_t mode) {
    if (pin < 0 || pin >= MOCK_MAX_GPIO) return -1;
    s_gpio_mode[pin] = mode;
    return 0;
}

int64_t strata_esp32_gpio_write(int64_t pin, int64_t val) {
    if (pin < 0 || pin >= MOCK_MAX_GPIO) return -1;
    s_gpio_val[pin] = val ? 1 : 0;
    return 0;
}

int64_t strata_esp32_gpio_read(int64_t pin) {
    if (pin < 0 || pin >= MOCK_MAX_GPIO) return 0;
    return s_gpio_val[pin];
}

int64_t strata_esp32_delay_ms(int64_t ms) {
    if (ms > 0) s_now_us += ms * 1000;
    return 0;
}

int64_t strata_esp32_delay_us(int64_t us) {
    if (us > 0) s_now_us += us;
    return 0;
}

int64_t strata_esp32_millis(void) { return s_now_us / 1000; }
int64_t strata_esp32_micros(void) { return s_now_us; }
int64_t strata_esp32_yield(void)  { return 0; }
int64_t strata_esp32_wdt_reset(void) { return 0; }

int64_t strata_esp32_deep_sleep_ms(int64_t ms) {
    printf("[HOST] deep_sleep_ms(%" PRId64 ")\n", ms);
    return 0;
}

int64_t strata_esp32_restart(void) {
    printf("[HOST] restart()\n");
    return 0;
}

int64_t strata_esp32_log_info(const char *msg) {
    printf("[INFO] %s\n", msg ? msg : "");
    return msg ? (int64_t)strlen(msg) : 0;
}

int64_t strata_esp32_log_warn(const char *msg) {
    printf("[WARN] %s\n", msg ? msg : "");
    return msg ? (int64_t)strlen(msg) : 0;
}

int64_t strata_esp32_log_err(const char *msg) {
    fprintf(stderr, "[ERR] %s\n", msg ? msg : "");
    return msg ? (int64_t)strlen(msg) : 0;
}

int64_t strata_esp32_uart_init(int64_t port, int64_t baud, int64_t tx_pin, int64_t rx_pin) {
    (void)port; (void)baud; (void)tx_pin; (void)rx_pin;
    return 0;
}

int64_t strata_esp32_uart_write(int64_t port, const char *data) {
    (void)port;
    if (!data) return 0;
    printf("[UART] %s", data);
    return (int64_t)strlen(data);
}

int64_t strata_esp32_uart_read_byte(int64_t port) { (void)port; return -1; }

int64_t strata_esp32_pwm_init(int64_t channel, int64_t pin, int64_t freq_hz, int64_t res_bits) {
    (void)channel; (void)pin; (void)freq_hz; (void)res_bits;
    return 0;
}

int64_t strata_esp32_pwm_write(int64_t channel, int64_t duty) {
    if (channel >= 0 && channel < 16) s_pwm_duty[channel] = duty;
    return 0;
}

int64_t strata_esp32_adc_init(int64_t pin) { (void)pin; return 0; }
int64_t strata_esp32_adc_read_mv(int64_t pin) {
    /* Deterministic simulated voltage based on pin number (e.g. 1650 mV default) */
    return 1000 + ((pin * 37) % 2000);
}

int64_t strata_esp32_i2c_init(int64_t port, int64_t sda_pin, int64_t scl_pin, int64_t freq_hz) {
    (void)port; (void)sda_pin; (void)scl_pin; (void)freq_hz;
    return 0;
}

int64_t strata_esp32_i2c_write_reg(int64_t port, int64_t addr, int64_t reg, int64_t val) {
    (void)port; (void)addr; (void)reg; (void)val;
    return 0;
}

int64_t strata_esp32_i2c_read_reg(int64_t port, int64_t addr, int64_t reg) {
    (void)port; (void)addr; (void)reg;
    return 0;
}

int64_t strata_esp32_nvs_init(void) { return 0; }

int64_t strata_esp32_nvs_set_i64(const char *key, int64_t val) {
    if (!key) return -1;
    for (int i = 0; i < s_nvs_cnt; i++) {
        if (strncmp(s_nvs_keys[i], key, 31) == 0) {
            s_nvs_vals[i] = val;
            return 0;
        }
    }
    if (s_nvs_cnt >= MOCK_MAX_NVS) return -1;
    strncpy(s_nvs_keys[s_nvs_cnt], key, 31);
    s_nvs_keys[s_nvs_cnt][31] = '\0';
    s_nvs_vals[s_nvs_cnt] = val;
    s_nvs_cnt++;
    return 0;
}

int64_t strata_esp32_nvs_get_i64(const char *key, int64_t def_val) {
    if (!key) return def_val;
    for (int i = 0; i < s_nvs_cnt; i++) {
        if (strncmp(s_nvs_keys[i], key, 31) == 0) return s_nvs_vals[i];
    }
    return def_val;
}

int64_t strata_esp32_wifi_connect(const char *ssid, const char *pass, int64_t timeout_ms) {
    (void)pass; (void)timeout_ms;
    s_wifi_up = (ssid && ssid[0] != '\0') ? 1 : 0;
    return s_wifi_up;
}

int64_t strata_esp32_wifi_status(void) { return s_wifi_up; }
int64_t strata_esp32_wifi_disconnect(void) { s_wifi_up = 0; return 0; }
int64_t strata_esp32_wifi_rssi(void) { return s_wifi_up ? -55 : 0; }
int64_t strata_esp32_chip_id(void) { return 0x001122334455LL; }
int64_t strata_esp32_free_heap(void) { return 262144; }

int main(void) {
    int64_t rc = strata_app_main();
    (void)s_gpio_mode;
    (void)s_pwm_duty;
    return (int)(rc & 0xFF);
}
