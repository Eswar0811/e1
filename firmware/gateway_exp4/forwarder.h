/*
 * The gateway's only job: relay raw over-the-air frames to the fog and
 * relay the fog's reply back, attaching link-layer RSSI/SNR on the uplink
 * hop -- never deciding a mode, never verifying anything. Firmware
 * counterpart of experiment4.gateway.Gateway (software-only path); see
 * that module's docstring for why RSSI/SNR are measured here and not by
 * the sender, and why refreshing crc16 (a hop-local integrity check) is
 * correct while the auth_tag (computed over signing_bytes(), which
 * excludes rssi/snr) is never touched.
 *
 * Serial framing toward the fog PC is the line-based text protocol
 * fog/fog.py expects (`Message : <payload>` uplink, `DECISION,node_id,
 * seq,reason` downlink) -- see gateway_exp4.ino's process_uplink_frame().
 */
#ifndef EXP4_GW_FORWARDER_H_
#define EXP4_GW_FORWARDER_H_

#include <stdint.h>
#include <stddef.h>

#define EXP4_GW_BUFFER_SIZE 160

// Overwrites `frame`'s rssi/snr fields with this hop's measured link
// quality and refreshes its crc16. Never reads packet_type/auth_level/
// payload -- returns false only if `frame_len` is too short to contain a
// valid header+trailer (the gateway drops such frames without forwarding
// them; it makes no authentication decision either way).
bool exp4_gateway_annotate_link_quality(uint8_t *frame, size_t frame_len, int16_t rssi_dbm, int8_t snr_db);

#endif /* EXP4_GW_FORWARDER_H_ */
