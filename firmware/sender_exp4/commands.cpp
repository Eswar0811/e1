#include "commands.h"

#include <Arduino.h>

static String line_buf;

static String to_lower_trimmed(const String &s) {
    String out = s;
    out.trim();
    out.toLowerCase();
    return out;
}

Exp4Command exp4_poll_serial_command() {
    while (Serial.available() > 0) {
        char c = (char)Serial.read();
        if (c == '\n') {
            String cmd = to_lower_trimmed(line_buf);
            line_buf = "";
            if (cmd.length() == 0) continue; // blank line -- keep reading
            if (cmd == "mode full") return EXP4_CMD_MODE_FULL;
            if (cmd == "mode normal") return EXP4_CMD_MODE_NORMAL;
            if (cmd == "mode light") return EXP4_CMD_MODE_LIGHT;
            if (cmd == "send") return EXP4_CMD_SEND;
            if (cmd == "replay") return EXP4_CMD_REPLAY;
            if (cmd == "forge") return EXP4_CMD_FORGE;
            if (cmd == "tamper") return EXP4_CMD_TAMPER;
            if (cmd == "status") return EXP4_CMD_STATUS;
            Serial.printf("WARN unrecognized command: \"%s\"\n", cmd.c_str());
            return EXP4_CMD_UNKNOWN;
        }
        if (c != '\r') {
            line_buf += c;
        }
    }
    return EXP4_CMD_NONE;
}
