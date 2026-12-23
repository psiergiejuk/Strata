/*
 * strata_esp32.h — C99 runtime header for STRATA Option B (`strata-esp32` / `--target esp32*`)
 * Zero dynamic allocation in generated STRATA code. Compatible with:
 *   - ESP-IDF v5.x (and v4.4+ guards) via `strata_esp32_idf.c`
 *   - Desktop host simulation (`-DSTRATA_ESP32_HOST`) via `strata_esp32_host.c`
 *   - Arduino-ESP32 (`.ino` generated with `strata-esp32 --arduino`)
 */
#ifndef STRATA_ESP32_H
#define STRATA_ESP32_H

#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <inttypes.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Chip profile defaults (overridable via -DSTRATA_ESP32_CHIP_* or menuconfig) */
#if defined(STRATA_ESP32_CHIP_ESP32C3)
  #define STRATA_ESP32_CHIP_NAME    "esp32c3"
  #define STRATA_ESP32_ISA          "rv32imc"
  #define STRATA_ESP32_LED_DEFAULT  8
  #define STRATA_ESP32_I2C_SDA_DEF  8
  #define STRATA_ESP32_I2C_SCL_DEF  9
#elif defined(STRATA_ESP32_CHIP_ESP32C6)
  #define STRATA_ESP32_CHIP_NAME    "esp32c6"
  #define STRATA_ESP32_ISA          "rv32imac"
  #define STRATA_ESP32_LED_DEFAULT  8
  #define STRATA_ESP32_I2C_SDA_DEF  6
  #define STRATA_ESP32_I2C_SCL_DEF  7
#elif defined(STRATA_ESP32_CHIP_ESP32H2)
  #define STRATA_ESP32_CHIP_NAME    "esp32h2"
  #define STRATA_ESP32_ISA          "rv32imac"
  #define STRATA_ESP32_LED_DEFAULT  8
  #define STRATA_ESP32_I2C_SDA_DEF  1
  #define STRATA_ESP32_I2C_SCL_DEF  2
#elif defined(STRATA_ESP32_CHIP_ESP32P4)
  #define STRATA_ESP32_CHIP_NAME    "esp32p4"
  #define STRATA_ESP32_ISA          "rv32imafc"
  #define STRATA_ESP32_LED_DEFAULT  2
  #define STRATA_ESP32_I2C_SDA_DEF  7
  #define STRATA_ESP32_I2C_SCL_DEF  8
#elif defined(STRATA_ESP32_CHIP_ESP32S2)
  #define STRATA_ESP32_CHIP_NAME    "esp32s2"
  #define STRATA_ESP32_ISA          "xtensa-lx7"
  #define STRATA_ESP32_LED_DEFAULT  15
  #define STRATA_ESP32_I2C_SDA_DEF  33
  #define STRATA_ESP32_I2C_SCL_DEF  34
#elif defined(STRATA_ESP32_CHIP_ESP32S3)
  #define STRATA_ESP32_CHIP_NAME    "esp32s3"
  #define STRATA_ESP32_ISA          "xtensa-lx7"
  #define STRATA_ESP32_LED_DEFAULT  48
  #define STRATA_ESP32_I2C_SDA_DEF  8
  #define STRATA_ESP32_I2C_SCL_DEF  9
#else
  #define STRATA_ESP32_CHIP_NAME    "esp32"
  #define STRATA_ESP32_ISA          "xtensa-lx6"
  #define STRATA_ESP32_LED_DEFAULT  2
  #define STRATA_ESP32_I2C_SDA_DEF  21
  #define STRATA_ESP32_I2C_SCL_DEF  22
#endif

/* Optional IRAM attribute for ISR-safe hot functions on ESP-IDF */
#if defined(ESP_PLATFORM) && !defined(STRATA_ESP32_HOST)
  #include "esp_attr.h"
  #define STRATA_IRAM IRAM_ATTR
  #define STRATA_DRAM DRAM_ATTR
#else
  #define STRATA_IRAM
  #define STRATA_DRAM
#endif

/* Slice type mirroring STRATA `[]u8` */
typedef struct {
    const uint8_t *ptr;
    int64_t len;
} strata_slice_u8;

static inline strata_slice_u8 strata_slice_from_cstr(const char *s) {
    strata_slice_u8 r;
    r.ptr = (const uint8_t *)s;
    r.len = s ? (int64_t)strlen(s) : 0;
    return r;
}

static inline strata_slice_u8 strata_slice_sub(strata_slice_u8 s, int64_t a, int64_t b) {
    if (a < 0) a = 0;
    if (b < a) b = a;
    if (b > s.len) b = s.len;
    if (a > s.len) a = s.len;
    strata_slice_u8 r;
    r.ptr = s.ptr + a;
    r.len = b - a;
    return r;
}

/* Volatile MMIO helpers (safe for ESP32 peripheral register access) */
static inline int64_t strata_mem_ld8(int64_t addr)  { return (int64_t)(*(volatile uint8_t *)(uintptr_t)addr); }
static inline int64_t strata_mem_st8(int64_t addr, int64_t v)  { *(volatile uint8_t *)(uintptr_t)addr = (uint8_t)v; return 0; }
static inline int64_t strata_mem_ld32(int64_t addr) { return (int64_t)(*(volatile uint32_t *)(uintptr_t)addr); }
static inline int64_t strata_mem_st32(int64_t addr, int64_t v) { *(volatile uint32_t *)(uintptr_t)addr = (uint32_t)v; return 0; }
static inline int64_t strata_mem_ld64(int64_t addr) { return (int64_t)(*(volatile uint64_t *)(uintptr_t)addr); }
static inline int64_t strata_mem_st64(int64_t addr, int64_t v) { *(volatile uint64_t *)(uintptr_t)addr = (uint64_t)v; return 0; }

/* Safe integer / float helpers */
static inline int64_t strata_abs_i64(int64_t x) { return x < 0 ? -x : x; }
static inline int64_t strata_min_i64(int64_t a, int64_t b) { return a < b ? a : b; }
static inline int64_t strata_max_i64(int64_t a, int64_t b) { return a > b ? a : b; }
static inline int64_t strata_clamp_i64(int64_t x, int64_t lo, int64_t hi) {
    return x < lo ? lo : (x > hi ? hi : x);
}
static inline int64_t strata_f64_to_bits(double d) {
    int64_t b = 0;
    memcpy(&b, &d, sizeof(b));
    return b;
}
static inline double strata_f64_from_bits(int64_t b) {
    double d = 0.0;
    memcpy(&d, &b, sizeof(d));
    return d;
}

/* GPIO constants */
static inline int64_t strata_esp32_LOW(void) { return 0; }
static inline int64_t strata_esp32_HIGH(void) { return 1; }
static inline int64_t strata_esp32_INPUT(void) { return 0; }
static inline int64_t strata_esp32_OUTPUT(void) { return 1; }
static inline int64_t strata_esp32_INPUT_PULLUP(void) { return 2; }
static inline int64_t strata_esp32_INPUT_PULLDOWN(void) { return 3; }
static inline int64_t strata_esp32_LED_BUILTIN(void) { return STRATA_ESP32_LED_DEFAULT; }

/* Runtime lifecycle & assertions */
void strata_esp32_assert(int64_t cond, int64_t line);
void strata_esp32_exit(int64_t code);

/* GPIO */
int64_t strata_esp32_gpio_mode(int64_t pin, int64_t mode);
int64_t strata_esp32_gpio_write(int64_t pin, int64_t val);
int64_t strata_esp32_gpio_read(int64_t pin);

/* Timing, watchdog & power */
int64_t strata_esp32_delay_ms(int64_t ms);
int64_t strata_esp32_delay_us(int64_t us);
int64_t strata_esp32_millis(void);
int64_t strata_esp32_micros(void);
int64_t strata_esp32_yield(void);
int64_t strata_esp32_wdt_reset(void);
int64_t strata_esp32_deep_sleep_ms(int64_t ms);
int64_t strata_esp32_restart(void);

/* Logging & UART */
int64_t strata_esp32_log_info(const char *msg);
int64_t strata_esp32_log_warn(const char *msg);
int64_t strata_esp32_log_err(const char *msg);
int64_t strata_esp32_uart_init(int64_t port, int64_t baud, int64_t tx_pin, int64_t rx_pin);
int64_t strata_esp32_uart_write(int64_t port, const char *data);
int64_t strata_esp32_uart_read_byte(int64_t port);

/* PWM (LEDC) & ADC */
int64_t strata_esp32_pwm_init(int64_t channel, int64_t pin, int64_t freq_hz, int64_t res_bits);
int64_t strata_esp32_pwm_write(int64_t channel, int64_t duty);
int64_t strata_esp32_adc_init(int64_t pin);
int64_t strata_esp32_adc_read_mv(int64_t pin);

/* I2C */
int64_t strata_esp32_i2c_init(int64_t port, int64_t sda_pin, int64_t scl_pin, int64_t freq_hz);
int64_t strata_esp32_i2c_write_reg(int64_t port, int64_t addr, int64_t reg, int64_t val);
int64_t strata_esp32_i2c_read_reg(int64_t port, int64_t addr, int64_t reg);

/* NVS */
int64_t strata_esp32_nvs_init(void);
int64_t strata_esp32_nvs_set_i64(const char *key, int64_t val);
int64_t strata_esp32_nvs_get_i64(const char *key, int64_t def_val);

/* Wi-Fi STA */
int64_t strata_esp32_wifi_connect(const char *ssid, const char *pass, int64_t timeout_ms);
int64_t strata_esp32_wifi_status(void);
int64_t strata_esp32_wifi_disconnect(void);
int64_t strata_esp32_wifi_rssi(void);

/* System info */
int64_t strata_esp32_chip_id(void);
int64_t strata_esp32_free_heap(void);

/* Entry points generated by `strata-esp32` */
int64_t strata_app_main(void);

#ifdef __cplusplus
}
#endif

#endif /* STRATA_ESP32_H */
