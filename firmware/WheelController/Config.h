#pragma once
#include <stdint.h>
namespace cfg {
// Read 接线与调试.md before changing these two gates.
#ifndef WHEEL_INTERFACE_CONFIRMED
#define WHEEL_INTERFACE_CONFIRMED true
#endif
#ifndef WHEEL_MECHANICS_CONFIRMED
#define WHEEL_MECHANICS_CONFIRMED true
#endif
constexpr bool INTERFACE_CONFIRMED = WHEEL_INTERFACE_CONFIRMED;
constexpr bool MECHANICS_CONFIRMED = WHEEL_MECHANICS_CONFIRMED;
// Tikn HS-04N, LOW-VOLTAGE INPUT variant (1.8/3.3/5 V).
// Supplier diagram: PNP/high input -> NPN/sinking output.
// COM -> ESP32 GND; X1/X2/X3 -> GPIO25/26/27.
// V+ -> regulated 5 V; V- -> output supply negative.
// Y1/Y2/Y3 -> DM542J PUL-/DIR-/ENA-; all three '+' -> 5 V.
// HIGH at X turns ON the sinking output Y. Do not join COM to V-.
constexpr const char *INTERFACE_PROFILE = "HS04N_HIGH_TO_NPN_5V";
constexpr bool OPTO_INPUT_ACTIVE_LOW = false;
// Preserve previous positive-direction driver input CURRENT state after polarity change.
// Actual A->B->C direction still requires mechanical calibration.
constexpr bool DIR_POSITIVE_GPIO_HIGH = false;
constexpr int STEP=25, DIR=26, ENA=27, HOME=32, STOP=33, ALARM=34;
constexpr int SCK=18, MISO=19, MOSI=23, CS_OUTER=21, CS_INNER=22;
constexpr bool ALARM_CONNECTED=false; // enable only after measuring ALM polarity
constexpr bool ALARM_ACTIVE_LOW=true;
constexpr int MOTOR_STEPS=200, MICROSTEPS=16, RING_TEETH=85, PINION_TEETH=20;
constexpr int REV=MOTOR_STEPS*MICROSTEPS*RING_TEETH/PINION_TEETH; // 13600
// Slow seek edge -> A sector centre, signed output pulses. Adjust mechanically or here.
constexpr int HOME_A_OFFSET_STEPS=0;
// Conservative software limit: 2 ms ON / >=2 ms OFF, <=250 Hz.
// Actual HS-04N propagation and driver recognition must be tested on hardware.
constexpr int TICK_US=100, PULSE_TICKS=20;
constexpr float MAX_SPEED=250, START_SPEED=40, ACCEL=100; // pulses/s, pulses/s^2
static_assert(MAX_SPEED<=250, "HS-04N profile: verify waveforms before increasing speed");
constexpr float HOME_SPEED=180, HOME_SLOW=60, JOG_SPEED=100;
constexpr uint32_t OUTER_STABLE_MS=600, TAG_GAP_MS=800;
// Finite waits in the NFC worker; the motor/control loop runs independently.
constexpr uint16_t NFC_READ_TIMEOUT_MS=300;
constexpr uint32_t NFC_POLL_PAUSE_MS=30, NFC_STATS_MS=2000;
constexpr uint32_t VERIFY_MS=3500, LINK_MS=3000, NFC_WATCHDOG_MS=4000;
constexpr uint32_t HOME_TIMEOUT_MS=180000, MOVE_TIMEOUT_MS=65000;
}
