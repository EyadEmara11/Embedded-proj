#include <stdio.h>
#include <math.h>
#include <string.h>
#include "pico/stdlib.h"
#include "hardware/adc.h"
#include "hardware/gpio.h"
#include "pico/time.h"

// ========================== CONFIG FLAGS =========================
#define DEBUG_BYPASS_HAT_AI   0   // set to 1 for debugging without hat/AI

// ========================== PIN DEFINES ==========================

// Pots on ADC 0,1,2 = GPIO 26,27,28
#define POT_AMP_PIN         26
#define POT_FREQ_PIN        27
#define POT_PHASE_PIN       28

// Hat sensor (KY-033 S pin -> GP2)
#define HAT_SENSOR_PIN      2

// L298N side A → linear actuator on OUT1/OUT2
#define ACT_IN1_PIN         6      // Pico → IN1
#define ACT_IN2_PIN         7      // Pico → IN2

// L298N side B → lock motor on OUT3/OUT4
#define LOCK_IN1_PIN        8      // Pico → IN3
#define LOCK_IN2_PIN        9      // Pico → IN4

// Limit switches (tray fully out / in)
#define LIMIT_EXTENDED_PIN  10
#define LIMIT_RETRACTED_PIN 11

// Timing
#define MAIN_LOOP_PERIOD_MS     20      // 50 Hz status update
#define MATCH_HOLD_TIME_MS      3000    // must hold match for 3 s
#define UNLOCK_PULSE_MS         800     // time to drive lock motor
#define EXTEND_TIMEOUT_MS       8000    // safety timeouts
#define RETRACT_TIMEOUT_MS      8000

// Tolerance for parameters
#define PARAM_TOLERANCE         0.02f   // ±2%

// ========================== DATA TYPES ===========================
typedef enum {
    ST_INIT = 0,
    ST_IDLE,
    ST_AWAIT_HAT,
    ST_TUNING_READING,
    ST_TUNING_CHECKING,
    ST_TUNING_MATCH_TIMER,
    ST_TUNING_MATCHED,
    ST_REWARD_EXTEND,
    ST_REWARD_UNLOCK,
    ST_REWARD_RETRACT,
    ST_ERROR
} main_state_t;

typedef enum {
    HAT_OFF = 0,
    HAT_ON
} hat_state_t;

typedef struct {
    float amp;
    float freq;
    float phase;
} signal_params_t;

typedef struct {
    signal_params_t target;
    signal_params_t current;
    bool            target_valid;
} puzzle_context_t;

// ========================== GLOBALS ==============================
static main_state_t     g_state          = ST_INIT;
static hat_state_t      g_hat_state      = HAT_OFF;
static puzzle_context_t g_ctx            = {0};
static bool             g_ai_ok          = false;   // from AI (Python)

static absolute_time_t  g_match_deadline;
static absolute_time_t  g_unlock_deadline;
static absolute_time_t  g_extend_deadline;
static absolute_time_t  g_retract_deadline;

// ========================== HARDWARE HELPERS =====================
// --- Actuator (linear stage) on L298N OUT1/OUT2 ---
static void actuator_stop(void) {
    gpio_put(ACT_IN1_PIN, 0);
    gpio_put(ACT_IN2_PIN, 0);
}

static void actuator_extend(void) {
    gpio_put(ACT_IN1_PIN, 1);
    gpio_put(ACT_IN2_PIN, 0);
}

static void actuator_retract(void) {
    gpio_put(ACT_IN1_PIN, 0);
    gpio_put(ACT_IN2_PIN, 1);
}

// --- Lock motor on L298N OUT3/OUT4 ---
static void lock_motor_stop(void) {
    gpio_put(LOCK_IN1_PIN, 0);
    gpio_put(LOCK_IN2_PIN, 0);
}

static void lock_motor_unlock_dir(void) {
    // Choose the direction that unlocks physically;
    // swap IN1/IN2 wires if backwards.
    gpio_put(LOCK_IN1_PIN, 1);
    gpio_put(LOCK_IN2_PIN, 0);
}

// --- Hat sensor helpers ---
static bool hat_is_on_raw(void) {
    // Read the KY-033 digital output.
    // Most KY-033 boards:
    //   0 -> object detected (close / beam broken)
    //   1 -> no object
    return gpio_get(HAT_SENSOR_PIN) == 1;
}

static bool hat_is_on(void) {
    // We want: object present => hat worn => HAT_ON.
    // If hardware gives 0 for object detected, invert it:
    return !hat_is_on_raw();
}

// --- Limit switches ---
static bool limit_extended(void) {
    return gpio_get(LIMIT_EXTENDED_PIN) == 1;
}

static bool limit_retracted(void) {
    return gpio_get(LIMIT_RETRACTED_PIN) == 1;
}

// --- ADC helpers ---
static uint16_t read_adc_raw(uint gpio) {
    adc_select_input(gpio - 26);
    return adc_read();
}

static float map_adc_to_range(uint16_t raw, float min_val, float max_val) {
    return min_val + (max_val - min_val) * ((float)raw / 4095.0f);
}

// Chosen parameter ranges (match them in your web UI)
#define AMP_MIN     0.2f
#define AMP_MAX     1.0f
#define FREQ_MIN    1.0f
#define FREQ_MAX    10.0f
#define PHASE_MIN   0.0f
#define PHASE_MAX   360.0f

static void update_current_from_pots(void) {
    uint16_t raw_amp  = read_adc_raw(POT_AMP_PIN);
    uint16_t raw_freq = read_adc_raw(POT_FREQ_PIN);
    uint16_t raw_ph   = read_adc_raw(POT_PHASE_PIN);

    g_ctx.current.amp   = map_adc_to_range(raw_amp,  AMP_MIN,  AMP_MAX);
    g_ctx.current.freq  = map_adc_to_range(raw_freq, FREQ_MIN, FREQ_MAX);
    g_ctx.current.phase = map_adc_to_range(raw_ph,   PHASE_MIN, PHASE_MAX);
}

// --- Matching helpers ---
static bool within_tolerance(float target, float value) {
    if (target == 0.0f)
        return fabsf(value) < 0.001f;
    float rel = fabsf(value - target) / fabsf(target);
    return rel <= PARAM_TOLERANCE;
}

static bool all_params_match(void) {
    if (!g_ctx.target_valid) return false;
    return within_tolerance(g_ctx.target.amp,  g_ctx.current.amp)  &&
           within_tolerance(g_ctx.target.freq, g_ctx.current.freq) &&
           within_tolerance(g_ctx.target.phase,g_ctx.current.phase);
}

// =================== CLUE PARSING / TARGET COMPUTE ===============
static void compute_target_from_code(const char *code4) {
    int d1 = code4[0] - '0';
    int d2 = code4[1] - '0';
    int d3 = code4[2] - '0';
    int d4 = code4[3] - '0';

    int freq_int = d2 * 10 + d3;  // 00..99

    g_ctx.target.amp = AMP_MIN +
        (AMP_MAX - AMP_MIN) * ((float)d1 / 9.0f);

    g_ctx.target.freq = FREQ_MIN +
        (FREQ_MAX - FREQ_MIN) * ((float)freq_int / 99.0f);

    g_ctx.target.phase = (360.0f / 10.0f) * (float)d4;

    g_ctx.target_valid = true;
}

// ======================= SERIAL INPUT PARSING ====================

static void process_serial_line(char *line) {
    // Strip newline
    char *nl = strchr(line, '\n');
    if (nl) *nl = '\0';
    nl = strchr(line, '\r');
    if (nl) *nl = '\0';

    if (strncmp(line, "CODE:", 5) == 0) {
        char *code = line + 5;
        if (strlen(code) == 4 &&
            code[0] >= '0' && code[0] <= '9' &&
            code[1] >= '0' && code[1] <= '9' &&
            code[2] >= '0' && code[2] <= '9' &&
            code[3] >= '0' && code[3] <= '9') {

            compute_target_from_code(code);
            g_state = ST_AWAIT_HAT;
        }
    } else if (strncmp(line, "AI:", 3) == 0) {
        int val = line[3] - '0';
        g_ai_ok = (val == 1);
    }
}

// non-blocking serial line reader
static void poll_serial(void) {
    static char buf[64];
    static int idx = 0;

    int ch;
    while ((ch = getchar_timeout_us(0)) != PICO_ERROR_TIMEOUT) {
        if (ch == '\n' || ch == '\r') {
            if (idx > 0) {
                buf[idx] = '\0';
                process_serial_line(buf);
                idx = 0;
            }
        } else if (idx < (int)sizeof(buf) - 1) {
            buf[idx++] = (char)ch;
        }
    }
}

// ======================= STATE MACHINE HELPERS ===================

static void init_hardware(void) {
    stdio_init_all();

    // ADC
    adc_init();
    adc_gpio_init(POT_AMP_PIN);
    adc_gpio_init(POT_FREQ_PIN);
    adc_gpio_init(POT_PHASE_PIN);

    // Hat sensor
    gpio_init(HAT_SENSOR_PIN);
    gpio_set_dir(HAT_SENSOR_PIN, GPIO_IN);
    gpio_pull_down(HAT_SENSOR_PIN);  // adjust pull if needed

    // Actuator motor pins
    gpio_init(ACT_IN1_PIN);
    gpio_init(ACT_IN2_PIN);
    gpio_set_dir(ACT_IN1_PIN, GPIO_OUT);
    gpio_set_dir(ACT_IN2_PIN, GPIO_OUT);

    // Lock motor pins
    gpio_init(LOCK_IN1_PIN);
    gpio_init(LOCK_IN2_PIN);
    gpio_set_dir(LOCK_IN1_PIN, GPIO_OUT);
    gpio_set_dir(LOCK_IN2_PIN, GPIO_OUT);

    // Limit switches
    gpio_init(LIMIT_EXTENDED_PIN);
    gpio_set_dir(LIMIT_EXTENDED_PIN, GPIO_IN);
    gpio_pull_down(LIMIT_EXTENDED_PIN);

    gpio_init(LIMIT_RETRACTED_PIN);
    gpio_set_dir(LIMIT_RETRACTED_PIN, GPIO_IN);
    gpio_pull_down(LIMIT_RETRACTED_PIN);

    // Safe startup
    actuator_stop();
    lock_motor_stop();

    g_state = ST_IDLE;
    g_hat_state = HAT_OFF;
    g_ai_ok = false;
    g_ctx.target_valid = false;
}

// Hat state is like a parallel region
static void update_hat_state(void) {
    bool now = hat_is_on();
    if (now && g_hat_state == HAT_OFF) {
        g_hat_state = HAT_ON;
    } else if (!now && g_hat_state == HAT_ON) {
        g_hat_state = HAT_OFF;
        // if hat removed during match timer, reset back to checking
        if (g_state == ST_TUNING_MATCH_TIMER) {
            g_state = ST_TUNING_CHECKING;
        }
    }
}

// Pretty print status each loop for Python side
static void send_status(void) {
    printf("STAT state=%d hat=%d ai=%d At=%.3f Ac=%.3f Ft=%.3f Fc=%.3f Pt=%.3f Pc=%.3f\n",
           g_state,
           (g_hat_state == HAT_ON) ? 1 : 0,
           g_ai_ok ? 1 : 0,
           g_ctx.target.amp,
           g_ctx.current.amp,
           g_ctx.target.freq,
           g_ctx.current.freq,
           g_ctx.target.phase,
           g_ctx.current.phase);
}

// ======================= MAIN STATE MACHINE ======================

static void state_machine_step(void) {
    update_hat_state();

    switch (g_state) {
    case ST_INIT:
        init_hardware();
        break;

    case ST_IDLE:
        // Wait for CODE command from PC (handled in poll_serial)
        break;

    case ST_AWAIT_HAT:
        if (g_hat_state == HAT_ON && g_ai_ok) {
            g_state = ST_TUNING_READING;
        }
        break;

    case ST_TUNING_READING:
        // Must keep hat on AND AI OK
        if (g_hat_state == HAT_OFF || !g_ai_ok) {
            g_state = ST_AWAIT_HAT;
            break;
        }
        update_current_from_pots();
        g_state = ST_TUNING_CHECKING;
        break;

    case ST_TUNING_CHECKING:
        if (g_hat_state == HAT_OFF || !g_ai_ok) {
            g_state = ST_AWAIT_HAT;
            break;
        }
        if (all_params_match()) {
            g_match_deadline = make_timeout_time_ms(MATCH_HOLD_TIME_MS);
            g_state = ST_TUNING_MATCH_TIMER;
        } else {
            g_state = ST_TUNING_READING;
        }
        break;

    case ST_TUNING_MATCH_TIMER:
        if (g_hat_state == HAT_OFF || !g_ai_ok) {
            g_state = ST_TUNING_CHECKING;
            break;
        }
        update_current_from_pots();
        if (!all_params_match()) {
            g_state = ST_TUNING_CHECKING;
        } else if (absolute_time_diff_us(get_absolute_time(),
                                         g_match_deadline) <= 0) {
            g_state = ST_TUNING_MATCHED;
        }
        break;

    case ST_TUNING_MATCHED:
        // SUCCESS: start reward sequence
        // NEW ORDER: 1) actuator extend, 2) lock pulse, 3) actuator retract
        actuator_extend();
        g_extend_deadline = make_timeout_time_ms(EXTEND_TIMEOUT_MS);
        g_state = ST_REWARD_EXTEND;
        break;

    case ST_REWARD_EXTEND:
        // Extend until extended switch or timeout, then unlock
        if (limit_extended() ||
            absolute_time_diff_us(get_absolute_time(), g_extend_deadline) <= 0) {
            actuator_stop();
            // Now drive the lock motor to unlock
            lock_motor_unlock_dir();
            g_unlock_deadline = make_timeout_time_ms(UNLOCK_PULSE_MS);
            g_state = ST_REWARD_UNLOCK;
        }
        break;

    case ST_REWARD_UNLOCK:
        // After lock pulse, stop lock and retract actuator
        if (absolute_time_diff_us(get_absolute_time(), g_unlock_deadline) <= 0) {
            lock_motor_stop();
            actuator_retract();
            g_retract_deadline = make_timeout_time_ms(RETRACT_TIMEOUT_MS);
            g_state = ST_REWARD_RETRACT;
        }
        break;

    case ST_REWARD_RETRACT:
        // Retract until switch or timeout, then return to idle
        if (limit_retracted() ||
            absolute_time_diff_us(get_absolute_time(), g_retract_deadline) <= 0) {
            actuator_stop();
            g_ctx.target_valid = false;
            g_state = ST_IDLE;
        }
        break;

    case ST_ERROR:
    default:
        actuator_stop();
        lock_motor_stop();
        break;
    }
}

// =========================== MAIN ================================
int main() {
    init_hardware();
    sleep_ms(500);

#if DEBUG_BYPASS_HAT_AI
    // Debug mode: ignore hat + AI, go straight to tuning with a fixed target
    g_ctx.target.amp   = 0.5f;
    g_ctx.target.freq  = 5.0f;
    g_ctx.target.phase = 180.0f;
    g_ctx.target_valid = true;
    g_ai_ok            = true;
    g_hat_state        = HAT_ON;
    g_state            = ST_TUNING_READING;
#endif

    while (true) {
        poll_serial();           // handle CODE: and AI:
        state_machine_step();    // main logic
        send_status();           // status for server.py
        sleep_ms(MAIN_LOOP_PERIOD_MS);
    }
}
