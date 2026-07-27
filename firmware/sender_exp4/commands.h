/*
 * Serial test-command console for Experiment 4 hardware validation.
 *
 * Non-blocking: exp4_poll_serial_command() returns EXP4_CMD_NONE on every
 * loop() iteration until a full line has arrived on Serial, so it never
 * stalls the periodic telemetry transmission.
 */
#ifndef EXP4_COMMANDS_H_
#define EXP4_COMMANDS_H_

typedef enum {
    EXP4_CMD_NONE,     // no complete line yet
    EXP4_CMD_MODE_FULL,
    EXP4_CMD_MODE_NORMAL,
    EXP4_CMD_MODE_LIGHT,
    EXP4_CMD_SEND,
    EXP4_CMD_REPLAY,
    EXP4_CMD_FORGE,
    EXP4_CMD_TAMPER,
    EXP4_CMD_STATUS,
    EXP4_CMD_UNKNOWN,
} Exp4Command;

// Call once per loop() iteration. Buffers characters internally; only
// returns non-EXP4_CMD_NONE once a '\n'-terminated line has been read and
// parsed. Recognizes exactly the commands in the brief: "mode full",
// "mode normal", "mode light", "send", "replay", "forge", "tamper",
// "status" (case-insensitive, surrounding whitespace ignored).
Exp4Command exp4_poll_serial_command();

#endif /* EXP4_COMMANDS_H_ */
