#include "LoRaWan_APP.h"
#include "Arduino.h"
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <math.h>

#define RF_FREQUENCY                915000000  // Hz
#define TX_OUTPUT_POWER             5           // dBm

#define LORA_BANDWIDTH              0           // 0: 125 kHz
#define LORA_SPREADING_FACTOR       7           // SF7
#define LORA_CODINGRATE             1           // 4/5
#define LORA_PREAMBLE_LENGTH        8
#define LORA_SYMBOL_TIMEOUT         0
#define LORA_FIX_LENGTH_PAYLOAD_ON  false
#define LORA_IQ_INVERSION_ON        false

#define BUFFER_SIZE                 128

// Change this before each voltage run:
#define EXP5_LABEL                  "V5.0"

char txpacket[BUFFER_SIZE];

double txNumber = 0;
bool lora_idle = true;

unsigned long authStart = 0;
unsigned long authEnd = 0;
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

    DEVICE_ID = getDeviceID();
    Serial.print("Device ID: ");
    Serial.println(DEVICE_ID);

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

    Serial.println("EH-CLAP Sender Started");
    Serial.print("Experiment Label: ");
    Serial.println(EXP5_LABEL);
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
        float current_mA   = fabs(ina219.getCurrent_mA());
        float power_mW     = ina219.getPower_mW();

        const char* authMode = selectAuthMode(busVoltage_V);

        unsigned long timestamp = millis();

        authEnd = micros();
        float authTime_ms = (authEnd - authStart) / 1000.0;
        energy_uJ = power_mW * authTime_ms;

        // LoRa packet
        snprintf(
            txpacket,
            BUFFER_SIZE,
            "NODE02,%lu,%.2f,%.2f,%s,%s,OK",
            (unsigned long)txNumber,
            busVoltage_V,
            current_mA,
            DEVICE_ID.c_str(),
            authMode
        );

        Serial.println("--------------------------------");
        Serial.printf("Packet number : %lu\n", (unsigned long)txNumber);
        Serial.printf("Voltage Label : %s\n", EXP5_LABEL);
        Serial.printf("Device ID     : %s\n", DEVICE_ID.c_str());
        Serial.printf("Bus Voltage   : %.2f V\n", busVoltage_V);
        Serial.printf("Current       : %.2f mA\n", current_mA);
        Serial.printf("Power         : %.2f mW\n", power_mW);
        Serial.printf("Energy        : %.2f uJ\n", energy_uJ);
        Serial.printf("Auth Time     : %.2f ms\n", authTime_ms);
        Serial.printf("Auth Mode     : %s\n", authMode);
        Serial.printf("Sending packet \"%s\"\n", txpacket);

        // CSV output
        Serial.print("CSV,");

        Serial.printf(
            "%s,%lu,%lu,%.2f,%.2f,%.2f,%.2f,%s,%s,%lu,%lu\n",
            EXP5_LABEL,
            (unsigned long)txNumber,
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
        Radio.Send((uint8_t *)txpacket, strlen(txpacket));

        lora_idle = false;
    }

    Radio.IrqProcess();
}

//------------------------------------------------------------

void OnTxDone(void)
{
    txSuccess++;

    Serial.println("TX Done");

    lora_idle = true;
}

//------------------------------------------------------------

void OnTxTimeout(void)
{
    txFailed++;

    Radio.Sleep();

    Serial.println("TX Timeout");

    lora_idle = true;
}
