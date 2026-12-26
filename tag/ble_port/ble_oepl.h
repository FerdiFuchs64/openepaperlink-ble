#pragma once

#include <stdint.h>

struct AvailDataInfo;
struct blockRequest;

bool bleOeplInit();
struct AvailDataInfo *bleOeplGetAvailDataInfo();
bool bleOeplRequestBlock(const struct blockRequest *request);
bool bleOeplReceiveBlock(uint8_t *blockBuffer, uint16_t blockSize, uint8_t blockId, uint32_t timeoutMs);
void bleOeplSendAck();
void bleOeplAbort();
void bleOeplPoll();
