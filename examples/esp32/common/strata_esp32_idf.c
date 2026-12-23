/*
 * strata_esp32_idf.c — Real ESP-IDF v5.x (with v4.4+ compatibility guards) driver shim
 * for STRATA Option B (`strata-esp32` / `--target esp32*`).
 *
 * Covers: ESP32, ESP32-S2, ESP32-S3, ESP32-C3, ESP32-C6, ESP32-H2, ESP32-P4.
 * Note on ESP-IDF v5 API changes (documented in docs/ESP32.md):
 *   - Uses `esp_adc/adc_oneshot.h` on IDF >= 5.0 (falls back to `driver/adc.h` on v4.x)
 *   - Uses `driver/i2c_master.h` on IDF >= 5.3 (falls back to `driver/i2c.h` on older IDF)
 *   - Initializes NVS safely (erases on ESP_ERR_NVS_NO_FREE_PAGES / NEW_VERSION_FOUND)
 */
#if defined(ESP_PLATFORM) && !defined(STRATA_ESP32_HOST)

#include "strata_esp32.h"

#include "esp_idf_version.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_sleep.h"
#include "esp_mac.h"
#include "esp_task_wdt.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"
#include "driver/gpio.h"
#include "driver/uart.h"
#include "driver/ledc.h"
#include "rom/ets_sys.h"

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
  #include "esp_adc/adc_oneshot.h"
#else
  #include "driver/adc.h"
#endif

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 3, 0)
  #include "driver/i2c_master.h"
#else
  #include "driver/i2c.h"
#endif

static const char *TAG = "strata";
static int s_wifi_connected = 0;
static int s_wifi_inited = 0;
static EventGroupHandle_t s_wifi_eg = NULL;
#define WIFI_CONNECTED_BIT BIT0
#define WIFI_FAIL_BIT      BIT1

void strata_esp32_assert(int64_t cond, int64_t line) {
    if (!cond) {
        ESP_LOGE(TAG, "STRATA assert failed at line %" PRId64, line);
        vTaskDelay(pdMS_TO_TICKS(100));
        abort();
    }
}

void strata_esp32_exit(int64_t code) {
    ESP_LOGI(TAG, "STRATA app exited with code %" PRId64, code);
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}

/* ---------------- GPIO ---------------- */
int64_t strata_esp32_gpio_mode(int64_t pin, int64_t mode) {
    gpio_config_t cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.pin_bit_mask = 1ULL << (uint64_t)pin;
    cfg.intr_type = GPIO_INTR_DISABLE;
    if (mode == 1) {
        cfg.mode = GPIO_MODE_INPUT_OUTPUT;
    } else {
        cfg.mode = GPIO_MODE_INPUT;
        if (mode == 2) cfg.pull_up_en = GPIO_PULLUP_ENABLE;
        if (mode == 3) cfg.pull_down_en = GPIO_PULLDOWN_ENABLE;
    }
    return (int64_t)gpio_config(&cfg);
}

int64_t strata_esp32_gpio_write(int64_t pin, int64_t val) {
    return (int64_t)gpio_set_level((gpio_num_t)pin, val ? 1 : 0);
}

int64_t strata_esp32_gpio_read(int64_t pin) {
    return (int64_t)gpio_get_level((gpio_num_t)pin);
}

/* ---------------- Timing / Power / WDT ---------------- */
int64_t strata_esp32_delay_ms(int64_t ms) {
    if (ms <= 0) {
        taskYIELD();
        return 0;
    }
    TickType_t ticks = pdMS_TO_TICKS((uint32_t)ms);
    if (ticks == 0) ticks = 1; /* Avoid busy-loop starving IDLE task WDT */
    vTaskDelay(ticks);
    return 0;
}

int64_t strata_esp32_delay_us(int64_t us) {
    if (us > 0) ets_delay_us((uint32_t)us);
    return 0;
}

int64_t strata_esp32_millis(void) {
    return (int64_t)(esp_timer_get_time() / 1000LL);
}

int64_t strata_esp32_micros(void) {
    return (int64_t)esp_timer_get_time();
}

int64_t strata_esp32_yield(void) {
    taskYIELD();
    return 0;
}

int64_t strata_esp32_wdt_reset(void) {
    return (int64_t)esp_task_wdt_reset();
}

int64_t strata_esp32_deep_sleep_ms(int64_t ms) {
    if (ms < 0) ms = 0;
    esp_sleep_enable_timer_wakeup((uint64_t)ms * 1000ULL);
    esp_deep_sleep_start();
    return 0;
}

int64_t strata_esp32_restart(void) {
    esp_restart();
    return 0;
}

/* ---------------- Logging & UART ---------------- */
int64_t strata_esp32_log_info(const char *msg) {
    if (!msg) return 0;
    ESP_LOGI(TAG, "%s", msg);
    return (int64_t)strlen(msg);
}

int64_t strata_esp32_log_warn(const char *msg) {
    if (!msg) return 0;
    ESP_LOGW(TAG, "%s", msg);
    return (int64_t)strlen(msg);
}

int64_t strata_esp32_log_err(const char *msg) {
    if (!msg) return 0;
    ESP_LOGE(TAG, "%s", msg);
    return (int64_t)strlen(msg);
}

int64_t strata_esp32_uart_init(int64_t port, int64_t baud, int64_t tx_pin, int64_t rx_pin) {
    uart_config_t cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.baud_rate = (int)baud;
    cfg.data_bits = UART_DATA_8_BITS;
    cfg.parity = UART_PARITY_DISABLE;
    cfg.stop_bits = UART_STOP_BITS_1;
    cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
    cfg.source_clk = UART_SCLK_DEFAULT;
#endif
    esp_err_t e = uart_driver_install((uart_port_t)port, 1024, 0, 0, NULL, 0);
    if (e != ESP_OK && e != ESP_ERR_INVALID_STATE) return (int64_t)e;
    e = uart_param_config((uart_port_t)port, &cfg);
    if (e != ESP_OK) return (int64_t)e;
    return (int64_t)uart_set_pin((uart_port_t)port, (int)tx_pin, (int)rx_pin, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
}

int64_t strata_esp32_uart_write(int64_t port, const char *data) {
    if (!data) return 0;
    return (int64_t)uart_write_bytes((uart_port_t)port, data, strlen(data));
}

int64_t strata_esp32_uart_read_byte(int64_t port) {
    uint8_t b = 0;
    int n = uart_read_bytes((uart_port_t)port, &b, 1, 0);
    return n == 1 ? (int64_t)b : -1;
}

/* ---------------- PWM (LEDC) ---------------- */
int64_t strata_esp32_pwm_init(int64_t channel, int64_t pin, int64_t freq_hz, int64_t res_bits) {
    ledc_timer_config_t tc;
    memset(&tc, 0, sizeof(tc));
    tc.speed_mode = LEDC_LOW_SPEED_MODE;
    tc.timer_num = (ledc_timer_t)(channel & 3);
    tc.duty_resolution = (ledc_timer_bit_t)res_bits;
    tc.freq_hz = (uint32_t)freq_hz;
    tc.clk_cfg = LEDC_AUTO_CLK;
    esp_err_t e = ledc_timer_config(&tc);
    if (e != ESP_OK) return (int64_t)e;

    ledc_channel_config_t cc;
    memset(&cc, 0, sizeof(cc));
    cc.speed_mode = LEDC_LOW_SPEED_MODE;
    cc.channel = (ledc_channel_t)(channel & 7);
    cc.timer_sel = (ledc_timer_t)(channel & 3);
    cc.intr_type = LEDC_INTR_DISABLE;
    cc.gpio_num = (int)pin;
    cc.duty = 0;
    cc.hpoint = 0;
    return (int64_t)ledc_channel_config(&cc);
}

int64_t strata_esp32_pwm_write(int64_t channel, int64_t duty) {
    esp_err_t e = ledc_set_duty(LEDC_LOW_SPEED_MODE, (ledc_channel_t)(channel & 7), (uint32_t)duty);
    if (e != ESP_OK) return (int64_t)e;
    return (int64_t)ledc_update_duty(LEDC_LOW_SPEED_MODE, (ledc_channel_t)(channel & 7));
}

/* ---------------- ADC ---------------- */
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
static adc_oneshot_unit_handle_t s_adc1 = NULL;
static int s_adc_inited = 0;
static int64_t _pin_to_adc1_ch(int64_t pin, adc_unit_t *unit_out, adc_channel_t *ch_out) {
    return (int64_t)adc_oneshot_io_to_channel((int)pin, unit_out, ch_out);
}
int64_t strata_esp32_adc_init(int64_t pin) {
    adc_unit_t unit = ADC_UNIT_1;
    adc_channel_t ch = ADC_CHANNEL_0;
    if (_pin_to_adc1_ch(pin, &unit, &ch) != ESP_OK || unit != ADC_UNIT_1) return -1;
    if (!s_adc_inited) {
        adc_oneshot_unit_init_cfg_t init_cfg = { .unit_id = ADC_UNIT_1, .clk_src = 0, .ulp_mode = ADC_ULP_MODE_DISABLE };
        esp_err_t e = adc_oneshot_new_unit(&init_cfg, &s_adc1);
        if (e != ESP_OK) return (int64_t)e;
        s_adc_inited = 1;
    }
    adc_oneshot_chan_cfg_t ccfg = { .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT };
    return (int64_t)adc_oneshot_config_channel(s_adc1, ch, &ccfg);
}
int64_t strata_esp32_adc_read_mv(int64_t pin) {
    if (!s_adc_inited) {
        if (strata_esp32_adc_init(pin) != 0) return -1;
    }
    adc_unit_t unit = ADC_UNIT_1;
    adc_channel_t ch = ADC_CHANNEL_0;
    if (_pin_to_adc1_ch(pin, &unit, &ch) != ESP_OK || unit != ADC_UNIT_1) return -1;
    int raw = 0;
    if (adc_oneshot_read(s_adc1, ch, &raw) != ESP_OK) return -1;
    /* Approximate uncalibrated conversion (3300 mV @ 12-bit); add adc_cali for precision */
    return (int64_t)((raw * 3300LL) / 4095LL);
}
#else
int64_t strata_esp32_adc_init(int64_t pin) {
    (void)pin;
    return (int64_t)adc1_config_width(ADC_WIDTH_BIT_12);
}
int64_t strata_esp32_adc_read_mv(int64_t pin) {
    (void)pin;
    int raw = adc1_get_raw(ADC1_CHANNEL_0);
    return (int64_t)((raw * 3300LL) / 4095LL);
}
#endif

/* ---------------- I2C ---------------- */
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 3, 0)
static i2c_master_bus_handle_t s_i2c_bus[2] = { NULL, NULL };
static uint32_t s_i2c_freq[2] = { 100000, 100000 };

int64_t strata_esp32_i2c_init(int64_t port, int64_t sda_pin, int64_t scl_pin, int64_t freq_hz) {
    int p = (port == 1) ? 1 : 0;
    if (s_i2c_bus[p]) return 0;
    i2c_master_bus_config_t bc;
    memset(&bc, 0, sizeof(bc));
    bc.clk_source = I2C_CLK_SRC_DEFAULT;
    bc.i2c_port = (i2c_port_num_t)p;
    bc.sda_io_num = (gpio_num_t)sda_pin;
    bc.scl_io_num = (gpio_num_t)scl_pin;
    bc.glitch_ignore_cnt = 7;
    bc.flags.enable_internal_pullup = true;
    s_i2c_freq[p] = (uint32_t)(freq_hz > 0 ? freq_hz : 100000);
    return (int64_t)i2c_new_master_bus(&bc, &s_i2c_bus[p]);
}
int64_t strata_esp32_i2c_write_reg(int64_t port, int64_t addr, int64_t reg, int64_t val) {
    int p = (port == 1) ? 1 : 0;
    if (!s_i2c_bus[p]) return -1;
    i2c_device_config_t dc = { .dev_addr_length = I2C_ADDR_BIT_LEN_7, .device_address = (uint16_t)addr, .scl_speed_hz = s_i2c_freq[p] };
    i2c_master_dev_handle_t dev = NULL;
    esp_err_t e = i2c_master_bus_add_device(s_i2c_bus[p], &dc, &dev);
    if (e != ESP_OK) return (int64_t)e;
    uint8_t buf[2] = { (uint8_t)reg, (uint8_t)val };
    e = i2c_master_transmit(dev, buf, 2, 100);
    i2c_master_bus_rm_device(dev);
    return (int64_t)e;
}
int64_t strata_esp32_i2c_read_reg(int64_t port, int64_t addr, int64_t reg) {
    int p = (port == 1) ? 1 : 0;
    if (!s_i2c_bus[p]) return -1;
    i2c_device_config_t dc = { .dev_addr_length = I2C_ADDR_BIT_LEN_7, .device_address = (uint16_t)addr, .scl_speed_hz = s_i2c_freq[p] };
    i2c_master_dev_handle_t dev = NULL;
    esp_err_t e = i2c_master_bus_add_device(s_i2c_bus[p], &dc, &dev);
    if (e != ESP_OK) return -1;
    uint8_t tx = (uint8_t)reg, rx = 0;
    e = i2c_master_transmit_receive(dev, &tx, 1, &rx, 1, 100);
    i2c_master_bus_rm_device(dev);
    return (e == ESP_OK) ? (int64_t)rx : -1;
}
#else
int64_t strata_esp32_i2c_init(int64_t port, int64_t sda_pin, int64_t scl_pin, int64_t freq_hz) {
    i2c_config_t conf;
    memset(&conf, 0, sizeof(conf));
    conf.mode = I2C_MODE_MASTER;
    conf.sda_io_num = (int)sda_pin;
    conf.scl_io_num = (int)scl_pin;
    conf.sda_pullup_en = GPIO_PULLUP_ENABLE;
    conf.scl_pullup_en = GPIO_PULLUP_ENABLE;
    conf.master.clk_speed = (uint32_t)(freq_hz > 0 ? freq_hz : 100000);
    esp_err_t e = i2c_param_config((i2c_port_t)port, &conf);
    if (e != ESP_OK) return (int64_t)e;
    return (int64_t)i2c_driver_install((i2c_port_t)port, conf.mode, 0, 0, 0);
}
int64_t strata_esp32_i2c_write_reg(int64_t port, int64_t addr, int64_t reg, int64_t val) {
    uint8_t buf[2] = { (uint8_t)reg, (uint8_t)val };
    return (int64_t)i2c_master_write_to_device((i2c_port_t)port, (uint8_t)addr, buf, 2, pdMS_TO_TICKS(100));
}
int64_t strata_esp32_i2c_read_reg(int64_t port, int64_t addr, int64_t reg) {
    uint8_t tx = (uint8_t)reg, rx = 0;
    esp_err_t e = i2c_master_write_read_device((i2c_port_t)port, (uint8_t)addr, &tx, 1, &rx, 1, pdMS_TO_TICKS(100));
    return (e == ESP_OK) ? (int64_t)rx : -1;
}
#endif

/* ---------------- NVS ---------------- */
int64_t strata_esp32_nvs_init(void) {
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        e = nvs_flash_init();
    }
    return (int64_t)e;
}

int64_t strata_esp32_nvs_set_i64(const char *key, int64_t val) {
    nvs_handle_t h;
    esp_err_t e = nvs_open("strata", NVS_READWRITE, &h);
    if (e != ESP_OK) return (int64_t)e;
    e = nvs_set_i64(h, key, val);
    if (e == ESP_OK) e = nvs_commit(h);
    nvs_close(h);
    return (int64_t)e;
}

int64_t strata_esp32_nvs_get_i64(const char *key, int64_t def_val) {
    nvs_handle_t h;
    if (nvs_open("strata", NVS_READONLY, &h) != ESP_OK) return def_val;
    int64_t out = def_val;
    if (nvs_get_i64(h, key, &out) != ESP_OK) out = def_val;
    nvs_close(h);
    return out;
}

/* ---------------- Wi-Fi STA ---------------- */
static void _wifi_evt_handler(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg; (void)data;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        s_wifi_connected = 0;
        if (s_wifi_eg) xEventGroupSetBits(s_wifi_eg, WIFI_FAIL_BIT);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        s_wifi_connected = 1;
        if (s_wifi_eg) xEventGroupSetBits(s_wifi_eg, WIFI_CONNECTED_BIT);
    }
}

int64_t strata_esp32_wifi_connect(const char *ssid, const char *pass, int64_t timeout_ms) {
#if !defined(CONFIG_SOC_WIFI_SUPPORTED) || CONFIG_SOC_WIFI_SUPPORTED == 0
    (void)ssid; (void)pass; (void)timeout_ms;
    ESP_LOGW(TAG, "Wi-Fi not supported on this chip target");
    return -1;
#else
    if (!s_wifi_inited) {
        strata_esp32_nvs_init();
        esp_netif_init();
        esp_event_loop_create_default();
        esp_netif_create_default_wifi_sta();
        wifi_init_config_t icfg = WIFI_INIT_CONFIG_DEFAULT();
        if (esp_wifi_init(&icfg) != ESP_OK) return -1;
        s_wifi_eg = xEventGroupCreate();
        esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &_wifi_evt_handler, NULL, NULL);
        esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &_wifi_evt_handler, NULL, NULL);
        s_wifi_inited = 1;
    }
    wifi_config_t wc;
    memset(&wc, 0, sizeof(wc));
    if (ssid) strncpy((char *)wc.sta.ssid, ssid, sizeof(wc.sta.ssid) - 1);
    if (pass) strncpy((char *)wc.sta.password, pass, sizeof(wc.sta.password) - 1);
    xEventGroupClearBits(s_wifi_eg, WIFI_CONNECTED_BIT | WIFI_FAIL_BIT);
    esp_wifi_set_mode(WIFI_MODE_STA);
    esp_wifi_set_config(WIFI_IF_STA, &wc);
    esp_wifi_start();
    EventBits_t bits = xEventGroupWaitBits(
        s_wifi_eg, WIFI_CONNECTED_BIT | WIFI_FAIL_BIT, pdFALSE, pdFALSE,
        pdMS_TO_TICKS((uint32_t)(timeout_ms > 0 ? timeout_ms : 10000)));
    return (bits & WIFI_CONNECTED_BIT) ? 1 : 0;
#endif
}

int64_t strata_esp32_wifi_status(void) { return s_wifi_connected ? 1 : 0; }
int64_t strata_esp32_wifi_disconnect(void) {
    s_wifi_connected = 0;
#if defined(CONFIG_SOC_WIFI_SUPPORTED) && CONFIG_SOC_WIFI_SUPPORTED != 0
    if (s_wifi_inited) return (int64_t)esp_wifi_disconnect();
#endif
    return 0;
}
int64_t strata_esp32_wifi_rssi(void) {
#if defined(CONFIG_SOC_WIFI_SUPPORTED) && CONFIG_SOC_WIFI_SUPPORTED != 0
    wifi_ap_record_t ap;
    if (s_wifi_connected && esp_wifi_sta_get_ap_info(&ap) == ESP_OK) return (int64_t)ap.rssi;
#endif
    return 0;
}

/* ---------------- System Info ---------------- */
int64_t strata_esp32_chip_id(void) {
    uint8_t mac[6] = { 0 };
    esp_efuse_mac_get_default(mac);
    int64_t id = 0;
    for (int i = 0; i < 6; i++) id = (id << 8) | mac[i];
    return id;
}

int64_t strata_esp32_free_heap(void) {
    return (int64_t)esp_get_free_heap_size();
}

#endif /* ESP_PLATFORM && !STRATA_ESP32_HOST */
