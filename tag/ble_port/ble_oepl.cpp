#include <Arduino.h>
#include <string.h>

#include <ble.h>
#include <ble_gap.h>
#include <ble_gatt.h>
#include <ble_gatts.h>
#include <nrf_error.h>
#include <nrf_sdm.h>
#include <nrf_soc.h>
#include <nrf_nvic.h>

#include "ble_oepl.h"
#include "hal.h"

// Nordic's SoftDevice NVIC wrapper keeps a shadow of application IRQ state.
extern "C" {
nrf_nvic_state_t nrf_nvic_state = {0};
}
#include "powermgt.h"
#include "userinterface.h"
#include "../../shared/oepl-proto.h"
#include "../../shared/oepl-definitions.h"

extern uint8_t mSelfMac[8];
extern volatile uint8_t currentChannel;

namespace {
constexpr uint16_t kServiceUuid = 0x1337;
constexpr uint16_t kControlUuid = 0x1337;
constexpr uint16_t kAttMtu = 247;
constexpr uint16_t kMaxWriteValue = kAttMtu - 3;
// S112 reports 0x200023D0 as the minimum application RAM boundary for
// the current MTU, GATT attribute table and peripheral role configuration.
// Keep this value identical to the generated linker-script RAM origin.
constexpr uint32_t kAppRamStart = 0x200023D0UL;
constexpr uint8_t kConnectionConfigTag = 1;
constexpr uint16_t kAdvInterval = 160;  // 100 ms
constexpr uint32_t kAdvWindowMs = 15000;
constexpr uint32_t kInfoWaitMs = 20000;
constexpr uint32_t kNotifyWaitMs = 1500;
constexpr uint8_t kBleCmdSetCustomMac = 9;
constexpr uint8_t kBleCmdResetToDefault = 10;
constexpr uint8_t kBleCmdDeepSleep = 20;
constexpr uint8_t kBleCmdSetLed = 21;
constexpr uint8_t kBleCmdReboot = 23;
constexpr uint8_t kBleCmdAvailData = 100;
constexpr uint8_t kBleCmdBlockData = 101;
constexpr uint8_t kBleCmdErrorPart = 196;
constexpr uint8_t kBleCmdAckPart = 197;
constexpr uint8_t kBleCmdRequest = 198;
constexpr uint8_t kBleCmdAck = 199;
constexpr uint8_t kBlockPacketBytes = 230;
constexpr uint16_t kBlockPacketFrameBytes = 5 + kBlockPacketBytes;

uint8_t advHandle = BLE_GAP_ADV_SET_HANDLE_NOT_SET;
uint8_t advDataBytes[31] __attribute__((aligned(4)));
uint8_t eventBytes[512] __attribute__((aligned(4)));
uint16_t connectionHandle = BLE_CONN_HANDLE_INVALID;
uint16_t serviceHandle = BLE_GATT_HANDLE_INVALID;
ble_gatts_char_handles_t controlHandles = {};
bool softdeviceEnabled = false;
bool bleEnabled = false;
bool advertising = false;
bool advertisingSetConfigured = false;
volatile bool connected = false;
volatile bool notificationsEnabled = false;
volatile bool availDataReady = false;
volatile bool blockPacketReady = false;
volatile bool blockPacketOverflow = false;
volatile uint8_t txCompleteCount = 0;
volatile uint8_t advCounter = 0;
AvailDataInfo receivedAvailData = {};
struct {
    uint8_t blockId;
    uint8_t packetId;
    uint8_t checksum;
    uint8_t data[kBlockPacketBytes];
} receivedBlockPacket;

static void faultHandler(uint32_t, uint32_t, uint32_t) {
    NVIC_SystemReset();
}

static bool checksumValid(const uint8_t *data, uint16_t length) {
    if (length < 2) return false;
    uint8_t sum = 0;
    for (uint16_t i = 1; i < length; ++i) sum = (uint8_t)(sum + data[i]);
    return sum == data[0];
}

static void handleWrite(const ble_gatts_evt_write_t *writeEvent) {
    if (writeEvent->handle == controlHandles.cccd_handle) {
        notificationsEnabled = writeEvent->len >= 2 && (writeEvent->data[0] & 0x01);
        return;
    }
    if (writeEvent->handle != controlHandles.value_handle || writeEvent->offset != 0 || writeEvent->len < 2) return;

    const uint8_t *data = writeEvent->data;
    if (data[0] != 0) return;
    const uint8_t command = data[1];

    // The AP sends native ATC_BLE_OEPL command IDs. Convert commands that
    // have an equivalent in the upstream tag firmware into the original
    // COMMAND_DATA record; common/oepl-protocol.cpp then executes the existing
    // executeCommand() path and returns its normal OEPL transfer ACK.
    const auto queueOeplCommand = [](uint8_t argument, const uint8_t *payload, uint8_t payloadLength) {
        memset(&receivedAvailData, 0, sizeof(receivedAvailData));
        receivedAvailData.dataType = DATATYPE_COMMAND_DATA;
        receivedAvailData.dataTypeArgument = argument;
        if (payload && payloadLength) {
            const uint8_t copyLength = payloadLength > 12 ? 12 : payloadLength;
            memcpy(&receivedAvailData.dataVer, payload, copyLength);
        }
        uint8_t sum = 0;
        const uint8_t *record = reinterpret_cast<const uint8_t *>(&receivedAvailData);
        for (uint16_t i = 1; i < sizeof(receivedAvailData); ++i) sum = (uint8_t)(sum + record[i]);
        receivedAvailData.checksum = sum;
        availDataReady = true;
    };

    // The original 12-byte struct ledFlash payload is preserved byte-for-byte.
    if (command == kBleCmdSetLed && writeEvent->len == 14) {
        queueOeplCommand(4, data + 2, 12);
        return;
    }

    // These IDs and payloads match OpenEPaperLink_AP's get_ATC_BLE_OEPL_command().
    // The shared OEPL command handler performs the corresponding native operation.
    if (command == kBleCmdSetCustomMac && writeEvent->len == 10) {
        queueOeplCommand(0x23, data + 2, 8);
        return;
    }
    if (command == kBleCmdReboot && writeEvent->len == 2) {
        queueOeplCommand(CMD_DO_REBOOT, nullptr, 0);
        return;
    }
    if (command == kBleCmdDeepSleep && writeEvent->len == 2) {
        queueOeplCommand(CMD_DO_DEEPSLEEP, nullptr, 0);
        return;
    }
    if (command == kBleCmdResetToDefault && writeEvent->len == 4 && data[2] == 0x12 && data[3] == 0x34) {
        queueOeplCommand(CMD_DO_RESET_SETTINGS, nullptr, 0);
        return;
    }

    if (command == kBleCmdAvailData && writeEvent->len == sizeof(AvailDataInfo) + 2) {
        const uint8_t *payload = data + 2;
        if (checksumValid(payload, sizeof(AvailDataInfo))) {
            memcpy(&receivedAvailData, payload, sizeof(receivedAvailData));
            availDataReady = true;
        }
        return;
    }

    if (command == kBleCmdBlockData && writeEvent->len == kBlockPacketFrameBytes) {
        if (blockPacketReady) {
            blockPacketOverflow = true;
            return;
        }
        receivedBlockPacket.checksum = data[2];
        receivedBlockPacket.blockId = data[3];
        receivedBlockPacket.packetId = data[4];
        memcpy(receivedBlockPacket.data, data + 5, kBlockPacketBytes);
        blockPacketReady = true;
    }
}

static void handleBleEvent(const ble_evt_t *event) {
    switch (event->header.evt_id) {
        case BLE_GAP_EVT_CONNECTED:
            connectionHandle = event->evt.gap_evt.conn_handle;
            connected = true;
            advertising = false;
            break;

        case BLE_GAP_EVT_DISCONNECTED:
            connected = false;
            notificationsEnabled = false;
            connectionHandle = BLE_CONN_HANDLE_INVALID;
            break;

        case BLE_GATTS_EVT_WRITE:
            handleWrite(&event->evt.gatts_evt.params.write);
            break;

        case BLE_GATTS_EVT_EXCHANGE_MTU_REQUEST:
            sd_ble_gatts_exchange_mtu_reply(
                event->evt.gatts_evt.conn_handle,
                kAttMtu
            );
            break;

        case BLE_GATTS_EVT_SYS_ATTR_MISSING:
            sd_ble_gatts_sys_attr_set(
                event->evt.gatts_evt.conn_handle,
                nullptr,
                0,
                BLE_GATTS_SYS_ATTR_FLAG_SYS_SRVCS | BLE_GATTS_SYS_ATTR_FLAG_USR_SRVCS
            );
            break;

        case BLE_GATTS_EVT_HVN_TX_COMPLETE:
            txCompleteCount += event->evt.gatts_evt.params.hvn_tx_complete.count;
            break;

        default:
            break;
    }
}

// S112 routes SoftDevice events through SWI2. Drain the event queue here, as
// Nordic's nrf_sdh event poller does, so the SoftDevice can continue scheduling
// radio events while the application is waiting for a block packet.
static void drainSoftdeviceEvents() {
    while (softdeviceEnabled) {
        uint16_t length = sizeof(eventBytes);
        const uint32_t error = sd_ble_evt_get(eventBytes, &length);
        if (error != NRF_SUCCESS) break;
        handleBleEvent(reinterpret_cast<const ble_evt_t *>(eventBytes));
    }
}

static bool configureGatt() {
    ble_uuid_t serviceUuid = {};
    serviceUuid.type = BLE_UUID_TYPE_BLE;
    serviceUuid.uuid = kServiceUuid;
    Serial.println("BLE init: adding GATT service");
    uint32_t error = sd_ble_gatts_service_add(BLE_GATTS_SRVC_TYPE_PRIMARY, &serviceUuid, &serviceHandle);
    if (error != NRF_SUCCESS) {
        Serial.print("BLE GATT service add failed: "); Serial.println((unsigned long)error);
        return false;
    }
    Serial.print("BLE GATT service added, handle "); Serial.println(serviceHandle);

    ble_gatts_char_md_t charMetadata = {};
    charMetadata.char_props.write = 1;
    charMetadata.char_props.write_wo_resp = 1;
    charMetadata.char_props.notify = 1;

    ble_gatts_attr_md_t cccdMetadata = {};
    BLE_GAP_CONN_SEC_MODE_SET_OPEN(&cccdMetadata.read_perm);
    BLE_GAP_CONN_SEC_MODE_SET_OPEN(&cccdMetadata.write_perm);
    cccdMetadata.vloc = BLE_GATTS_VLOC_STACK;
    charMetadata.p_cccd_md = &cccdMetadata;

    ble_gatts_attr_md_t valueMetadata = {};
    BLE_GAP_CONN_SEC_MODE_SET_OPEN(&valueMetadata.read_perm);
    BLE_GAP_CONN_SEC_MODE_SET_OPEN(&valueMetadata.write_perm);
    valueMetadata.vloc = BLE_GATTS_VLOC_STACK;
    valueMetadata.vlen = 1;

    ble_uuid_t characteristicUuid = {};
    characteristicUuid.type = BLE_UUID_TYPE_BLE;
    characteristicUuid.uuid = kControlUuid;

    ble_gatts_attr_t valueAttribute = {};
    valueAttribute.p_uuid = &characteristicUuid;
    valueAttribute.p_attr_md = &valueMetadata;
    valueAttribute.init_len = 0;
    valueAttribute.init_offs = 0;
    valueAttribute.max_len = kMaxWriteValue;
    valueAttribute.p_value = nullptr;

    Serial.println("BLE init: adding GATT characteristic");
    error = sd_ble_gatts_characteristic_add(
        serviceHandle,
        &charMetadata,
        &valueAttribute,
        &controlHandles
    );
    if (error != NRF_SUCCESS) {
        Serial.print("BLE GATT characteristic add failed: "); Serial.println((unsigned long)error);
        return false;
    }
    Serial.print("BLE GATT characteristic added, value handle ");
    Serial.println(controlHandles.value_handle);
    Serial.print("BLE GATT CCCD handle "); Serial.println(controlHandles.cccd_handle);
    return true;
}

static void dumpNvicStateBeforeSoftdevice() {
    const uint32_t enabledMask = NVIC->ISER[0];
    Serial.println("S112 pre-enable NVIC diagnostic:");
    for (uint8_t irq = 0; irq < 32; ++irq) {
        if ((enabledMask & (1UL << irq)) != 0) {
            const uint32_t priority = NVIC_GetPriority(static_cast<IRQn_Type>(irq));
            Serial.print("  IRQ ");
            Serial.print(irq);
            Serial.print(" enabled, priority ");
            Serial.println(priority);
        }
    }
    Serial.print("  NVIC ISER0 mask: 0x");
    Serial.println(enabledMask, HEX);
}

static bool startSoftdevice() {
    if (bleEnabled) return true;

    nrf_clock_lf_cfg_t clockConfig = {};
    clockConfig.source = NRF_CLOCK_LF_SRC_RC;
    clockConfig.rc_ctiv = 16;
    clockConfig.rc_temp_ctiv = 2;
    clockConfig.accuracy = NRF_CLOCK_LF_ACCURACY_250_PPM;

    // RTC0 is reserved/blocked by S112. The legacy OEPL/Arduino startup
    // enables its IRQ before BLE initialization; S112 rejects that state
    // with NRF_ERROR_SDM_INCORRECT_INTERRUPT_CONFIGURATION (0x1001).
    // Disable only this reserved IRQ. RTC1 remains available to the app core.
    dumpNvicStateBeforeSoftdevice();
    NVIC_DisableIRQ(RTC0_IRQn);
    NVIC_ClearPendingIRQ(RTC0_IRQn);
    Serial.println("S112: disabled pre-enabled RTC0 IRQ (reserved by SoftDevice)");

    // S112 requires every application IRQ that remains enabled to use an
    // application priority (2..7). Image/flash code can enable SPIM1 (IRQ 4)
    // at priority 0 between BLE sessions; that made the next
    // sd_softdevice_enable() fail with 0x1001. Normalize only enabled IRQs
    // with an invalid priority before handing control back to the SoftDevice.
    const uint32_t enabledMask = NVIC->ISER[0];
    for (uint8_t irq = 0; irq < 32; ++irq) {
        if ((enabledMask & (1UL << irq)) == 0) continue;
        const uint32_t priority = NVIC_GetPriority(static_cast<IRQn_Type>(irq));
        if (priority < 2) {
            NVIC_SetPriority(static_cast<IRQn_Type>(irq), 6);
            Serial.print("S112: normalized IRQ ");
            Serial.print(irq);
            Serial.println(" priority to 6");
        }
    }
    dumpNvicStateBeforeSoftdevice();

    uint32_t error = sd_softdevice_enable(&clockConfig, faultHandler);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 enable failed: "); Serial.println((unsigned long)error);
        return false;
    }
    softdeviceEnabled = true;

    ble_cfg_t config = {};
    config.gap_cfg.role_count_cfg.adv_set_count = 1;
    config.gap_cfg.role_count_cfg.periph_role_count = 1;
    error = sd_ble_cfg_set(BLE_GAP_CFG_ROLE_COUNT, &config, kAppRamStart);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 role config failed: "); Serial.println((unsigned long)error);
        return false;
    }

    memset(&config, 0, sizeof(config));
    config.conn_cfg.conn_cfg_tag = kConnectionConfigTag;
    config.conn_cfg.params.gatt_conn_cfg.att_mtu = kAttMtu;
    error = sd_ble_cfg_set(BLE_CONN_CFG_GATT, &config, kAppRamStart);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 MTU config failed: "); Serial.println((unsigned long)error);
        return false;
    }

    memset(&config, 0, sizeof(config));
    config.conn_cfg.conn_cfg_tag = kConnectionConfigTag;
    config.conn_cfg.params.gatts_conn_cfg.hvn_tx_queue_size = 1;
    error = sd_ble_cfg_set(BLE_CONN_CFG_GATTS, &config, kAppRamStart);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 GATTS config failed: "); Serial.println((unsigned long)error);
        return false;
    }

    memset(&config, 0, sizeof(config));
    config.gatts_cfg.attr_tab_size.attr_tab_size = 2048;
    error = sd_ble_cfg_set(BLE_GATTS_CFG_ATTR_TAB_SIZE, &config, kAppRamStart);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 attribute table config failed: "); Serial.println((unsigned long)error);
        return false;
    }

    uint32_t ramStart = kAppRamStart;
    error = sd_ble_enable(&ramStart);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 BLE enable failed: "); Serial.print((unsigned long)error); Serial.print(" required RAM 0x"); Serial.println((unsigned long)ramStart, HEX);
        return false;
    }
    bleEnabled = true;

    // SoftDevice application events are delivered through SWI2_EGU2. Merely
    // defining the vector handler is not enough: enable it through the
    // SoftDevice NVIC API and use an application-safe priority.
    error = sd_nvic_SetPriority(SWI2_EGU2_IRQn, 6);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 event IRQ priority failed: "); Serial.println((unsigned long)error);
        return false;
    }
    error = sd_nvic_EnableIRQ(SWI2_EGU2_IRQn);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 event IRQ enable failed: "); Serial.println((unsigned long)error);
        return false;
    }
    Serial.println("S112 BLE stack enabled; event IRQ active");

    Serial.println("BLE init: setting public address");
    ble_gap_addr_t address = {};
    address.addr_type = BLE_GAP_ADDR_TYPE_PUBLIC;
    for (uint8_t i = 0; i < 6; ++i) address.addr[i] = mSelfMac[5 - i];
    error = sd_ble_gap_addr_set(&address);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 address set failed: "); Serial.println((unsigned long)error);
        return false;
    }
    Serial.println("BLE init: public address set");

    ble_gap_conn_params_t connectionParams = {};
    connectionParams.min_conn_interval = 6;
    connectionParams.max_conn_interval = 12;
    connectionParams.slave_latency = 0;
    connectionParams.conn_sup_timeout = 400;
    Serial.println("BLE init: setting preferred connection parameters");
    error = sd_ble_gap_ppcp_set(&connectionParams);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 connection parameters failed: "); Serial.println((unsigned long)error);
        return false;
    }
    Serial.println("BLE init: preferred connection parameters set");

    Serial.println("BLE init: entering GATT configuration");
    const bool gattReady = configureGatt();
    Serial.print("BLE init: GATT configuration ");
    Serial.println(gattReady ? "complete" : "failed");
    return gattReady;
}

static bool startAdvertising() {
    uint8_t *manufacturer = advDataBytes + 5;
    manufacturer[0] = 0x37;  // company identifier 0x1337, little endian
    manufacturer[1] = 0x13;
    manufacturer[2] = 2;     // OpenEPaperLink BLE advertising data version 2
    manufacturer[3] = (uint8_t)(tag.OEPLtype & 0xFF);
    manufacturer[4] = (uint8_t)(tag.OEPLtype >> 8);
    manufacturer[5] = fwVersion;
    manufacturer[6] = 0;
    manufacturer[7] = (uint8_t)(capabilities & 0x00FF);
    manufacturer[8] = 0;
    manufacturer[9] = (uint8_t)(batteryVoltage & 0xFF);
    manufacturer[10] = (uint8_t)(batteryVoltage >> 8);
    manufacturer[11] = (uint8_t)temperature;
    manufacturer[12] = advCounter++;

    // Flags AD structure followed by Manufacturer Specific Data (13-byte V2 payload).
    advDataBytes[0] = 0x02;
    advDataBytes[1] = 0x01;
    advDataBytes[2] = 0x06;
    advDataBytes[3] = 0x0E;
    advDataBytes[4] = 0xFF;

    ble_gap_adv_data_t advertisingData = {};
    advertisingData.adv_data.p_data = advDataBytes;
    advertisingData.adv_data.len = 18;
    advertisingData.scan_rsp_data.p_data = nullptr;
    advertisingData.scan_rsp_data.len = 0;

    ble_gap_adv_params_t advertisingParams = {};
    advertisingParams.properties.type = BLE_GAP_ADV_TYPE_CONNECTABLE_SCANNABLE_UNDIRECTED;
    advertisingParams.interval = kAdvInterval;
    advertisingParams.duration = 0;
    advertisingParams.max_adv_evts = 0;
    advertisingParams.filter_policy = BLE_GAP_ADV_FP_ANY;
    advertisingParams.primary_phy = BLE_GAP_PHY_1MBPS;
    advertisingParams.secondary_phy = BLE_GAP_PHY_1MBPS;

    if (!advertisingSetConfigured) advHandle = BLE_GAP_ADV_SET_HANDLE_NOT_SET;
    uint32_t error = sd_ble_gap_adv_set_configure(&advHandle, &advertisingData, &advertisingParams);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 advertising config failed: "); Serial.println((unsigned long)error);
        return false;
    }
    advertisingSetConfigured = true;
    error = sd_ble_gap_adv_start(advHandle, kConnectionConfigTag);
    if (error != NRF_SUCCESS) {
        Serial.print("S112 advertising start failed: "); Serial.println((unsigned long)error);
        return false;
    }
    advertising = true;
    Serial.println("OEPL BLE advertising started");
    return true;
}

static bool sendNotification(const uint8_t *data, uint16_t length) {
    if (!connected || !notificationsEnabled || connectionHandle == BLE_CONN_HANDLE_INVALID) return false;

    const uint32_t started = millis();
    while ((uint32_t)(millis() - started) < kNotifyWaitMs) {
        const uint8_t previousCount = txCompleteCount;
        uint16_t txLength = length;
        ble_gatts_hvx_params_t params = {};
        params.handle = controlHandles.value_handle;
        params.type = BLE_GATT_HVX_NOTIFICATION;
        params.offset = 0;
        params.p_len = &txLength;
        params.p_data = data;

        const uint32_t error = sd_ble_gatts_hvx(connectionHandle, &params);
        if (error == NRF_SUCCESS) {
            const uint32_t txStarted = millis();
            while (connected && txCompleteCount == previousCount &&
                   (uint32_t)(millis() - txStarted) < kNotifyWaitMs) {
                delay(1);
            }
            return txCompleteCount != previousCount || !connected;
        }
        if (error != NRF_ERROR_RESOURCES) {
            Serial.print("S112 notify failed: "); Serial.println((unsigned long)error);
            return false;
        }
        delay(1);
    }
    return false;
}

// End one OEPL check-in without shutting down S112. Re-enabling the SoftDevice
// on every check-in is unsafe on this nRF52811 build: application IRQ state
// changes while the tag processes the image, and the next sd_softdevice_enable()
// can fail with 0x1001. Keep the BLE stack and its single advertising set alive.
static void endBleSession() {
    if (!softdeviceEnabled) return;

    if (connected && connectionHandle != BLE_CONN_HANDLE_INVALID) {
        sd_ble_gap_disconnect(connectionHandle, BLE_HCI_REMOTE_USER_TERMINATED_CONNECTION);
        const uint32_t started = millis();
        while (connected && (uint32_t)(millis() - started) < 500) delay(1);
    }
    if (advertising) {
        sd_ble_gap_adv_stop(advHandle);
        advertising = false;
    }

    connectionHandle = BLE_CONN_HANDLE_INVALID;
    connected = false;
    notificationsEnabled = false;
    availDataReady = false;
    blockPacketReady = false;
    blockPacketOverflow = false;
    txCompleteCount = 0;
}

// Full shutdown is reserved for an incomplete/failed initial stack setup.
static void stopSoftdevice() {
    if (!softdeviceEnabled) {
        bleEnabled = false;
        return;
    }
    endBleSession();
    sd_nvic_DisableIRQ(SWI2_EGU2_IRQn);
    NVIC_ClearPendingIRQ(SWI2_EGU2_IRQn);
    const uint32_t disableError = sd_softdevice_disable();
    if (disableError != NRF_SUCCESS) {
        Serial.print("S112 disable failed: ");
        Serial.println((unsigned long)disableError);
    }
    softdeviceEnabled = false;
    bleEnabled = false;
    advertisingSetConfigured = false;
    advHandle = BLE_GAP_ADV_SET_HANDLE_NOT_SET;
    serviceHandle = BLE_GATT_HANDLE_INVALID;
    controlHandles = {};
}

}  // namespace

// The linked nRF52811 vector table uses SWI2_EGU2_IRQHandler. The
// compatibility header can alias that name to SWI2_IRQHandler, so remove
// the alias and export the exact strong symbol referenced by the vector.
#ifdef SWI2_EGU2_IRQHandler
#undef SWI2_EGU2_IRQHandler
#endif
extern "C" void SWI2_EGU2_IRQHandler(void) {
    drainSoftdeviceEvents();
}

bool bleOeplInit() {
    if (bleEnabled) return true;
    connectionHandle = BLE_CONN_HANDLE_INVALID;
    serviceHandle = BLE_GATT_HANDLE_INVALID;
    connected = false;
    notificationsEnabled = false;
    availDataReady = false;
    blockPacketReady = false;
    blockPacketOverflow = false;
    txCompleteCount = 0;

    Serial.println("BLE init: entering SoftDevice startup");
    if (!startSoftdevice()) {
        Serial.println("BLE init: SoftDevice/GATT startup failed; stopping stack");
        stopSoftdevice();
        return false;
    }
    Serial.println("BLE init: complete");
    return true;
}

struct AvailDataInfo *bleOeplGetAvailDataInfo() {
    availDataReady = false;
    blockPacketReady = false;
    blockPacketOverflow = false;

    Serial.println("OEPL BLE: entering AvailDataInfo session");
    if (!bleOeplInit()) {
        Serial.println("OEPL BLE: initialization failed");
        stopSoftdevice();
        return nullptr;
    }
    Serial.println("OEPL BLE: initialization returned; starting advertising");
    if (!startAdvertising()) {
        stopSoftdevice();
        return nullptr;
    }

    currentChannel = 1;
    const uint32_t advStarted = millis();
    while (!connected && (uint32_t)(millis() - advStarted) < kAdvWindowMs) delay(1);
    if (!connected) {
        Serial.println("OEPL BLE advertising timeout: no AP");
        stopSoftdevice();
        return nullptr;
    }
    Serial.println("OEPL BLE AP connected");

    const uint32_t connectedAt = millis();
    while (connected && !availDataReady &&
           (uint32_t)(millis() - connectedAt) < kInfoWaitMs) {
        delay(1);
    }
    // The official AP disconnects immediately after writing a deep-sleep
    // command. Preserve that already-received command even though the link is
    // gone; executeCommand() must still run after the GATT write was accepted.
    if (!availDataReady ||
        (!connected && receivedAvailData.dataType != DATATYPE_COMMAND_DATA)) {
        Serial.println("OEPL BLE: AvailDataInfo timeout");
        stopSoftdevice();
        return nullptr;
    }
    if (!connected) {
        Serial.println("OEPL BLE: AP disconnected after native command write");
    }
    Serial.println("OEPL BLE: AvailDataInfo received");

    return &receivedAvailData;
}

bool bleOeplRequestBlock(const struct blockRequest *request) {
    if (!request || !connected || !notificationsEnabled) return false;
    Serial.print("OEPL BLE: request block "); Serial.println(request->blockId);
    uint8_t frame[2 + sizeof(struct blockRequest)] = {0, kBleCmdRequest};
    memcpy(frame + 2, request, sizeof(struct blockRequest));
    uint8_t sum = 0;
    for (uint16_t i = 1; i < sizeof(struct blockRequest); ++i) {
        sum = (uint8_t)(sum + frame[2 + i]);
    }
    frame[2] = sum;
    return sendNotification(frame, sizeof(frame));
}

bool bleOeplReceiveBlock(uint8_t *blockBuffer, uint16_t blockSize, uint8_t blockId, uint32_t timeoutMs) {
    if (!blockBuffer || !connected) return false;
    const uint32_t started = millis();
    const uint16_t expectedBytes = blockSize + sizeof(struct blockData);
    const uint8_t expectedPackets = (expectedBytes + kBlockPacketBytes - 1) / kBlockPacketBytes;
    uint8_t expectedPacket = 0;

    while (expectedPacket < expectedPackets &&
           (uint32_t)(millis() - started) < timeoutMs) {
        if (blockPacketOverflow) {
            blockPacketOverflow = false;
            const uint8_t errorFrame[2] = {0, kBleCmdErrorPart};
            sendNotification(errorFrame, sizeof(errorFrame));
            return false;
        }
        if (!blockPacketReady) {
            delay(1);
            continue;
        }

        uint8_t localPacket[kBlockPacketBytes];
        uint8_t localBlockId;
        uint8_t localPacketId;
        uint8_t localChecksum;
        memcpy(localPacket, receivedBlockPacket.data, sizeof(localPacket));
        localBlockId = receivedBlockPacket.blockId;
        localPacketId = receivedBlockPacket.packetId;
        localChecksum = receivedBlockPacket.checksum;
        blockPacketReady = false;

        uint8_t checksum = (uint8_t)(localBlockId + localPacketId);
        for (uint16_t i = 0; i < kBlockPacketBytes; ++i) {
            checksum = (uint8_t)(checksum + localPacket[i]);
        }

        if (checksum != localChecksum || localBlockId != blockId || localPacketId != expectedPacket) {
            const uint8_t errorFrame[2] = {0, kBleCmdErrorPart};
            if (!sendNotification(errorFrame, sizeof(errorFrame))) return false;
            continue;
        }

        const uint16_t offset = (uint16_t)expectedPacket * kBlockPacketBytes;
        uint16_t copyLength = expectedBytes - offset;
        if (copyLength > kBlockPacketBytes) copyLength = kBlockPacketBytes;
        memcpy(blockBuffer + offset, localPacket, copyLength);

        const uint8_t ackFrame[2] = {0, kBleCmdAckPart};
        if (!sendNotification(ackFrame, sizeof(ackFrame))) return false;
        ++expectedPacket;
    }

    const bool success = expectedPacket == expectedPackets;
    if (success) { Serial.print("OEPL BLE: block received "); Serial.println(blockId); }
    else { Serial.print("OEPL BLE: block timeout "); Serial.println(blockId); }
    return success;
}

void bleOeplSendAck() {
    Serial.println("OEPL BLE: transfer ACK");
    const uint8_t ackFrame[2] = {0, kBleCmdAck};
    sendNotification(ackFrame, sizeof(ackFrame));
    const uint32_t started = millis();
    while (connected && (uint32_t)(millis() - started) < 2000) delay(1);
    stopSoftdevice();
}

void bleOeplAbort() {
    Serial.println("OEPL BLE: aborting session");
    stopSoftdevice();
}

void bleOeplPoll() {
    // Events are drained by SD_EVT_IRQHandler.
}
