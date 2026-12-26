#include <Arduino.h>
#include "zigbee.h"

// The BLE-only build must never touch NRF_RADIO directly: S112 owns it.
// These compatibility symbols keep unrelated legacy code linkable while all
// check-in and image-transfer traffic is handled by ble_oepl.cpp.
uint8_t channelList[6] = {0};

void radioPrvDisable(void) {}
bool radioInit(void) { return true; }
bool radioRxEnable(bool) { return true; }
void send_broadcast(uint8_t[], int) {}
void send_msg(uint8_t[], uint8_t[], int) {}
int32_t radioRxDequeuePkt(void *, uint32_t, int8_t *, uint8_t *) { return -1; }
void radioRxFlush(void) {}
bool radioRxPending(void) { return false; }
bool radioTxLL(const void *) { return true; }
bool radioSetChannel(uint_fast8_t) { return true; }
