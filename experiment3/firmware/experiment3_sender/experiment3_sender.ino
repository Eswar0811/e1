/*
 * EH-CLAP v3 -- Experiment 3 (RF Fingerprint CNN) real-hardware sender.
 *
 * Duplicated and adapted from firmware/sender_node02.ino -- that file
 * (with NODE_ID hardcoded to 2) is literally the firmware that produced
 * the real captures this repo already ships and trains on:
 *
 *     ehclap_rf_original/node{1,2,3}.iq        (RTL-SDR raw captures)
 *     ehclap_rf_original/node{1,2,3}_tx.csv    (this sketch's "CSV," lines)
 *
 * which ehclap_rf_original/rf_preprocess.py burst-detects and STFTs into
 * ehclap_rf_original/node{1,2,3}_dataset/spectrograms/, which
 * experiment3.dataset loads to train the CNN that tells the three
 * physical boards apart by analog TX-chain fingerprint (never by packet
 * content). ehclap_rf_original/diagnose_captures.py cross-checks burst
 * detection against this file's Timestamp_ms column as ground truth.
 *
 * The only change from the original: NODE_ID is now a build-time
 * parameter instead of a hardcoded "NODE02" literal, so the SAME sketch
 * flashes to any of the three physical Heltec boards (or a future 4th)
 * instead of needing a hand-edited copy per board. The CSV column schema,
 * LoRa PHY config, and ~1125 ms TX cadence are all preserved byte-for-byte
 * from the original -- ehclap_rf_original/diagnose_captures.py's
 * DEFAULT_THRESHOLD_MAD / DEFAULT_MIN_GAP_MS per-node burst-detector
 * tuning (node1: 8.0 / 650 ms; node2/3: 6.0 / 120 ms) was calibrated
 * against exactly this signal chain and cadence -- do not change
 * RF_FREQUENCY, LORA_*, or the delay(1000) cadence without recalibrating
 * the receiver side to match.
 *
 * NOT compiled or flashed against real hardware in this environment (no
 * Arduino toolchain available) -- this is the original, already-validated
 * logic with NODE_ID parameterized; still verify on your bench before a
 * fresh capture run.
 */

#include "LoRaWan_APP.h"
#include "Arduino.h"
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <math.h>

#define RF_FREQUENCY                865000000  // Hz -- fixed, matches every existing capture
#define TX_OUTPUT_POWER             5           // dBm

#define LORA_BANDWIDTH              0           // 0: 125 kHz
#define LORA_SPREADING_FACTOR       7           // SF7
#define LORA_CODINGRATE             1           // 4/5
#define LORA_PREAMBLE_LENGTH        8
#define LORA_SYMBOL_TIMEOUT         0
#define LORA_FIX_LENGTH_PAYLOAD_ON  false
#define LORA_IQ_INVERSION_ON        false

#define BUFFER_SIZE                 128

// Which physical Heltec board this build is for -- set to 1, 2, or 3
// before each flash and match it to the board you're wiring up. Node
// identity in the LoRa payload comes from this, NOT from DEVICE_ID (which
// is the board's own eFuse MAC and needs no configuration).
#define NODE_ID                     2

// Free-form label for this capture session (voltage condition, capture
// date, run name, ...) -- carried through into every CSV row purely as
// telemetry. experiment3's CNN never reads this column (only the
// spectrograms matter); ehclap_rf_original/diagnose_captures.py doesn't
// either (it only needs Timestamp_ms). Change before each run if you want
// distinct sessions distinguishable in the log.
#define RUN_LABEL                   "V5.0"

char txpacket[BUFFER_SIZE];
char nodeLabel[8];

double txNumber = 0;
bool lora_idle = true;

unsigned long authStart = 0;
unsigned long authEnd = 0;
unsigned long txStart = 0;
unsigned long txEnd   = 0;
float txTime_ms = 0;
float energy_uJ = 0;


unsigned long totalPackets = 0;
unsigned long txSuccess = 0;
unsigned long txFailed  = 0;

Adafruit_INA219 ina219;

static RadioEvents_t RadioEvents;

void OnTxDone(void);
void OnTxTimeout(void);

String DEVICE_ID;

String getDeviceID() {
    uint64_t chipId = ESP.getEfuseMac();
    char deviceId[13]; // 12 hex chars + null terminator

    sprintf(deviceId, "%04X%08X",
            (uint16_t)(chipId >> 32),
            (uint32_t)chipId);

    return String(deviceId);
}

// Kept from the original sender: real behavior seen on node3's real
// capture run (battery-powered, voltage drooped through FULL/NORMAL/LIGHT
// over the session) -- not consumed by experiment3's CNN, carried purely
// as telemetry/schema parity with the historical node{1,2,3}_tx.csv files.
const char* selectAuthMode(float busVoltage_V) {
    if (busVoltage_V >= 4.00f) return "FULL";
    if (busVoltage_V >= 3.70f) return "NORMAL";
    return "LIGHT";
}

void setup() {
    Serial.begin(115200);
    delay(2000);
    Serial.println("===== BOARD STARTED =====");
    Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);

    snprintf(nodeLabel, sizeof(nodeLabel), "NODE%03d", NODE_ID);


    DEVICE_ID = getDeviceID();
    Serial.print("Device ID: ");
    Serial.println(DEVICE_ID);
    Serial.print("Node: ");
    Serial.println(nodeLabel);

    Wire.begin();

    if (!ina219.begin()) {
        Serial.println("INA219 not found. Check wiring.");
        while (1) {
            delay(1000);
        }
    }

    ina219.setCalibration_32V_2A();
    Serial.println("INA219 ready");

    txNumber = 0;

    RadioEvents.TxDone = OnTxDone;
    RadioEvents.TxTimeout = OnTxTimeout;

    Radio.Init(&RadioEvents);
    Radio.SetChannel(RF_FREQUENCY);

    Radio.SetTxConfig(
        MODEM_LORA,
        TX_OUTPUT_POWER,
        0,
        LORA_BANDWIDTH,
        LORA_SPREADING_FACTOR,
        LORA_CODINGRATE,
        LORA_PREAMBLE_LENGTH,
        LORA_FIX_LENGTH_PAYLOAD_ON,
        true,
        0,
        0,
        LORA_IQ_INVERSION_ON,
        3000
    );
    Serial.println();
Serial.println("========== RF CONFIG ==========");
Serial.printf("Frequency      : %lu Hz\n", RF_FREQUENCY);
Serial.println("Bandwidth      : 125 kHz");
Serial.printf("Spreading Fact.: SF%d\n", LORA_SPREADING_FACTOR);
Serial.printf("Coding Rate    : 4/%d\n", LORA_CODINGRATE + 4);
Serial.printf("Preamble       : %d\n", LORA_PREAMBLE_LENGTH);
Serial.printf("TX Power       : %d dBm\n", TX_OUTPUT_POWER);
Serial.printf("Node           : %s\n", nodeLabel);
Serial.printf("Device ID      : %s\n", DEVICE_ID.c_str());
Serial.println("===============================");
Serial.println();
Serial.println("Warm-up for RF stabilization...");
delay(10000);
Serial.println("Capture can begin now.");

    Serial.println("EH-CLAP Experiment 3 Sender Started");
    Serial.print("Run Label: ");
    Serial.println(RUN_LABEL);
    Serial.println();
Serial.println("========== SYSTEM READY ==========");
Serial.printf("Node      : %s\n", nodeLabel);
Serial.printf("Run Label : %s\n", RUN_LABEL);
Serial.println("Waiting for Experiment 3 capture...");
Serial.println("==================================");
}

void loop()
{
    if (lora_idle == true)
    {
        delay(1000);

        txNumber++;
        totalPackets++;

        authStart = micros();

        float busVoltage_V = ina219.getBusVoltage_V();
        if (busVoltage_V < 2.0 || busVoltage_V > 6.0)
{
    Serial.println("WARNING: INA219 voltage abnormal");
}
        float current_mA   = fabs(ina219.getCurrent_mA());
        float power_mW     = ina219.getPower_mW();

        const char* authMode = selectAuthMode(busVoltage_V);

        unsigned long timestamp = millis();

        authEnd = micros();
        float authTime_ms = (authEnd - authStart) / 1000.0;
        energy_uJ = power_mW * authTime_ms;

        // LoRa packet -- content is irrelevant to RF fingerprinting (that's
        // a physical-layer analog signature, not a function of payload
        // bytes); node id + packet counter are only for host-side bookkeeping.
        snprintf(
            txpacket,
            BUFFER_SIZE,
            "%s,%lu,%.2f,%.2f,%s,%s,OK",
            nodeLabel,
            (unsigned long)txNumber,
            busVoltage_V,
            current_mA,
            DEVICE_ID.c_str(),
            authMode
        );


        Serial.printf("Payload Length : %d bytes\n", strlen(txpacket));
        Serial.println("--------------------------------");
        Serial.printf("Packet number : %lu\n", (unsigned long)txNumber);
        Serial.printf("Run Label     : %s\n", RUN_LABEL);
        Serial.printf("Node          : %s\n", nodeLabel);
        Serial.printf("Device ID     : %s\n", DEVICE_ID.c_str());
        Serial.printf("Bus Voltage   : %.2f V\n", busVoltage_V);
        Serial.printf("Current       : %.2f mA\n", current_mA);
        Serial.printf("Power         : %.2f mW\n", power_mW);
        Serial.printf("Energy        : %.2f uJ\n", energy_uJ);
        Serial.printf("Auth Time     : %.2f ms\n", authTime_ms);
        Serial.printf("Auth Mode     : %s\n", authMode);
        Serial.printf("Sending packet \"%s\"\n", txpacket);

        // CSV output -- schema matches ehclap_rf_original/node{1,2,3}_tx.csv
        // exactly (Label,Packet,Timestamp_ms,Voltage_V,Current_mA,Power_mW,
        // Energy_uJ,DeviceID,AuthMode,TxSuccess,TxFailed): capture Serial at
        // 115200 baud into a file and it IS the next node's tx.csv.
        Serial.printf(
"CSV,%s,%lu,%lu,%.2f,%.2f,%.2f,%.2f,%s,%s,%lu,%lu\n",
RUN_LABEL,
totalPackets,
timestamp,
busVoltage_V,
current_mA,
power_mW,
energy_uJ,
DEVICE_ID.c_str(),
authMode,
txSuccess,
txFailed
);
        // Send LoRa packet
        txStart = micros();
        Radio.Send((uint8_t *)txpacket, strlen(txpacket));

        lora_idle = false;
    }

    Radio.IrqProcess();
}

//------------------------------------------------------------

void OnTxDone(void)
{
    txEnd = micros();
    txTime_ms = (txEnd - txStart) / 1000.0;

    txSuccess++;

    Serial.println("TX Done");
    Serial.printf("Time On Air : %.2f ms\n", txTime_ms);

    lora_idle = true;
}
//------------------------------------------------------------

void OnTxTimeout(void)
{
    txFailed++;

    Radio.Sleep();

    Serial.println("TX Timeout");
        Serial.printf("Failed Count : %lu\n", txFailed);

    lora_idle = true;
}
