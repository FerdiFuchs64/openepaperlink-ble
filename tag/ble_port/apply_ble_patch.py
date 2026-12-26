#!/usr/bin/env python3
from pathlib import Path
import re
import shutil
import subprocess
import sys

repo = Path(__file__).resolve().parents[1]
tag_fw = Path(sys.argv[1]).resolve()
repo_root = tag_fw.parent
s112_root = Path(sys.argv[2]).resolve()
s112_headers = s112_root / "headers"

def replace_function(source: Path, pattern: str, replacement: str, label: str):
    text = source.read_text(encoding="utf-8")
    match = re.search(pattern, text, re.MULTILINE)
    if not match:
        raise SystemExit(f"Could not locate {label} in {source}")
    start = match.start()
    brace = text.find("{", match.start(), match.end())
    if brace < 0:
        raise SystemExit(f"Could not locate opening brace for {label}")
    depth = 0
    end = None
    for pos in range(brace, len(text)):
        char = text[pos]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = pos + 1
                break
    if end is None:
        raise SystemExit(f"Unbalanced body for {label}")
    source.write_text(text[:start] + replacement + text[end:], encoding="utf-8")

# Drop only decorative startup illustrations; image decoding, SPI flash,
# display drivers, overlays and the real image rendering path stay intact.
subprocess.run(
    ["python3", str(repo / "ble_port" / "apply_minimal_ui.py"),
     str(tag_fw / "src" / "userinterface.cpp")],
    check=True,
)

# The upstream erase wait uses RTC0 + WFE between flash status polls.
# RTC0 is reserved by S112 in BLE mode, so that wait can never complete and
# the watchdog resets the tag during every image erase. Use Arduino delay()
# only in the BLE build; keep the original low-power RTC wait for 802.15.4.
eeprom_cpp = tag_fw / "src" / "eeprom.cpp"
eeprom_cpp_text = eeprom_cpp.read_text(encoding="utf-8")
erase_wait_anchor = """        initRTC0(2);
        __WFE();
        __SEV();
        __WFE();"""
erase_wait_ble = """#ifdef BLE_OEPL
        delay(2);
#else
        initRTC0(2);
        __WFE();
        __SEV();
        __WFE();
#endif"""
if erase_wait_anchor not in eeprom_cpp_text:
    raise SystemExit("Could not locate EEPROM erase wait RTC0 sequence")
eeprom_cpp.write_text(
    eeprom_cpp_text.replace(erase_wait_anchor, erase_wait_ble, 1),
    encoding="utf-8",
)

# Instrument the nRF52811 external-flash SPI path. The original byte routine
# waits forever for EVENTS_READY; with BLE active that would turn a peripheral
# fault into an opaque watchdog reset. Bound the wait and report SPI state.
eeprom_spi = tag_fw / "hal" / "Newton_M3_nRF52811" / "eeprom_spi.cpp"
eeprom_spi_text = eeprom_spi.read_text(encoding="utf-8")
spi_byte_anchor = """uint8_t eepromSPIByte(uint8_t data) {
    // setupEepromHWSPI(true);
    NRF_SPI1->TXD = data;
    while (!NRF_SPI1->EVENTS_READY) {
    }
    data = NRF_SPI1->RXD;

    NRF_SPI1->EVENTS_READY = 0;
    return data;
}"""
spi_byte_diag = """uint8_t eepromSPIByte(uint8_t data) {
    // setupEepromHWSPI(true);
    NRF_SPI1->EVENTS_READY = 0;
    NRF_SPI1->TXD = data;
    const uint32_t spiStarted = micros();
    while (!NRF_SPI1->EVENTS_READY) {
        if ((uint32_t)(micros() - spiStarted) > 20000UL) {
            printf("BLE DIAG: SPI1 READY timeout tx=0x%02X enable=0x%08lX events=0x%08lX\\n",
                   data, (unsigned long)NRF_SPI1->ENABLE,
                   (unsigned long)NRF_SPI1->EVENTS_READY);
            printf("BLE DIAG: SPI1 pins SCK=%u MOSI=%u MISO=%u CS=%u\\n",
                   (unsigned)FLASH_CLK, (unsigned)FLASH_MOSI,
                   (unsigned)FLASH_MISO, (unsigned)FLASH_CS);
            NVIC_SystemReset();
        }
    }
    data = NRF_SPI1->RXD;
    NRF_SPI1->EVENTS_READY = 0;
    return data;
}"""
if spi_byte_anchor not in eeprom_spi_text:
    raise SystemExit("Could not locate eepromSPIByte for BLE SPI diagnostics")
eeprom_spi_text = eeprom_spi_text.replace(spi_byte_anchor, spi_byte_diag, 1)
setup_anchor = """            } else {
                NRF_SPI1->ENABLE = (SPI_ENABLE_ENABLE_Enabled << SPI_ENABLE_ENABLE_Pos);
            }"""
setup_diag = """            } else {
                NRF_SPI1->ENABLE = (SPI_ENABLE_ENABLE_Enabled << SPI_ENABLE_ENABLE_Pos);
                NRF_SPI1->EVENTS_READY = 0;
                printf("BLE DIAG: SPI1 re-enabled ENABLE=0x%08lX\\n",
                       (unsigned long)NRF_SPI1->ENABLE);
            }"""
if setup_anchor not in eeprom_spi_text:
    raise SystemExit("Could not locate SPI1 re-enable path")
eeprom_spi.write_text(eeprom_spi_text.replace(setup_anchor, setup_diag, 1), encoding="utf-8")

# The M3 BWR fast-diff path reads the previous red framebuffer from the
# controller RAM and only falls back to a full refresh after it detects a red
# pixel change. Keep that optimization out of the BLE profile: always send both
# complete planes and use the panel's full-refresh waveform. This costs time and
# energy, but avoids leaving a partially written controller framebuffer when a
# red-plane change is detected during a fast update.
epd_driver = tag_fw / "src" / "epd_driver" / "unissd.cpp"
epd_driver_text = epd_driver.read_text(encoding="utf-8")
fast_diff_anchor = """void epdPrepareDiff(uint8_t lut) {
    if (lut == EPD_LUT_DEFAULT || shownAddr == 0xFFFFFFFF) return;"""
fast_diff_ble = """void epdPrepareDiff(uint8_t lut) {
#ifdef BLE_OEPL
    (void)lut;
    printf("BLE DIAG: M3 BWR fast diff disabled; use full two-plane refresh\\n");
    return;
#endif
    if (lut == EPD_LUT_DEFAULT || shownAddr == 0xFFFFFFFF) return;"""
if fast_diff_ble not in epd_driver_text:
    if fast_diff_anchor not in epd_driver_text:
        raise SystemExit("Could not locate M3 BWR fast-diff entry point in unissd.cpp")
    epd_driver_text = epd_driver_text.replace(fast_diff_anchor, fast_diff_ble, 1)
if "BLE DIAG: EPD full refresh planes" not in epd_driver_text:
    planes_anchor = """    if (!tag.thirdColor) {
        c_end = 1;
    }
#ifdef DEBUG_EPD"""
    planes_diag = """    if (!tag.thirdColor) {
        c_end = 1;
    }
#ifdef BLE_OEPL
    printf("BLE DIAG: EPD full refresh planes=%u thirdColor=%u controller=0x%02X\\n",
           c_end, (unsigned)tag.thirdColor, (unsigned)epd->controllerType);
#endif
#ifdef DEBUG_EPD"""
    if planes_anchor not in epd_driver_text:
        raise SystemExit("Could not locate full-refresh BWR plane selection")
    epd_driver_text = epd_driver_text.replace(planes_anchor, planes_diag, 1)
epd_driver.write_text(epd_driver_text, encoding="utf-8")

# Harden the shared decompressor's allocation path. BWR images keep two
# decompression contexts alive at once; a failed cache/dictionary allocation
# must be reported as a failed open instead of dereferencing a null buffer.
compression_cpp = repo_root / "common" / "compression.cpp"
compression_text = compression_cpp.read_text(encoding="utf-8")
flash_open_anchor = """bool decompress::openFromFlash(uint32_t eepBase, uint32_t cSize) {
    this->setupContext();
    this->ctx->source_read_cb = decompCallback;"""
flash_open_checked = """bool decompress::openFromFlash(uint32_t eepBase, uint32_t cSize) {
    this->setupContext();
    if (!this->ctx || !this->compBuffer || !this->outCache) {
        printf("BLE DIAG: zlib context/cache allocation FAILED\\n");
        return false;
    }
    this->ctx->source_read_cb = decompCallback;"""
if flash_open_checked not in compression_text:
    if flash_open_anchor not in compression_text:
        raise SystemExit("Could not locate openFromFlash allocation setup")
    compression_text = compression_text.replace(flash_open_anchor, flash_open_checked, 1)
dict_anchor = """    if (!this->dictionary) printf("FS: window malloc failed\\n");

    uzlib_uncompress_init(this->ctx, this->dictionary, window);"""
dict_checked = """    if (!this->dictionary) this->dictionary = (uint8_t *)malloc(window);
    if (!this->dictionary) {
        printf("BLE DIAG: zlib dictionary allocation FAILED bytes=%u\\n", window);
        return false;
    }

    uzlib_uncompress_init(this->ctx, this->dictionary, window);"""
if dict_checked not in compression_text:
    if dict_anchor not in compression_text:
        raise SystemExit("Could not locate upstream zlib dictionary allocation line")
    compression_text = compression_text.replace(dict_anchor, dict_checked, 1)
setup_context_anchor = """void decompress::setupContext() {
    if (!this->ctx) this->ctx = new struct uzlib_uncomp;
    if (!this->compBuffer) this->compBuffer = (uint8_t *)malloc(ZLIB_CACHE_SIZE);
    this->ctx->source = this->compBuffer;
    this->ctx->source_limit = this->compBuffer + ZLIB_CACHE_SIZE;
    compressedPos = 0;
    decompressedPos = 0;
}"""
setup_context_checked = """void decompress::setupContext() {
    if (!this->ctx) this->ctx = new struct uzlib_uncomp;
    if (!this->compBuffer) this->compBuffer = (uint8_t *)malloc(ZLIB_CACHE_SIZE);
    if (!this->ctx || !this->compBuffer) {
        printf("BLE DIAG: zlib setup allocation FAILED\\n");
        return;
    }
    this->ctx->source = this->compBuffer;
    this->ctx->source_limit = this->compBuffer + ZLIB_CACHE_SIZE;
    compressedPos = 0;
    decompressedPos = 0;
}"""
if setup_context_checked not in compression_text:
    if setup_context_anchor not in compression_text:
        raise SystemExit("Could not locate zlib setupContext allocation path")
    compression_text = compression_text.replace(setup_context_anchor, setup_context_checked, 1)
# The BLE app has a smaller RAM window because S112 reserves part of the
# nRF52811 SRAM. The 2.9-inch M3 requests only 48-byte scanlines, so a 256-byte
# decompressed cache is sufficient and saves 1.5 KiB across the two BWR decoders.
compression_config = tag_fw / "src" / "compression.cpp"
compression_config_text = compression_config.read_text(encoding="utf-8")
cache_anchor = "#define OUT_CACHE_SIZE 1024"
cache_ble = "#ifdef BLE_OEPL\n#define OUT_CACHE_SIZE 256\n#else\n#define OUT_CACHE_SIZE 1024\n#endif"
if cache_ble not in compression_config_text:
    if cache_anchor not in compression_config_text:
        raise SystemExit("Could not locate upstream OUT_CACHE_SIZE setting")
    compression_config_text = compression_config_text.replace(cache_anchor, cache_ble, 1)
    compression_config.write_text(compression_config_text, encoding="utf-8")

compression_cpp.write_text(compression_text, encoding="utf-8")

# A BWR (2bpp) compressed image needs two independent zlib streams: one for
# the black plane and one for the red plane. Upstream ignored failure to open
# the second stream, which could leave a red image queued for drawing with an
# invalid decoder. Fail the draw explicitly so the deferred AP ACK is not sent,
# and log the image geometry/plane setup for diagnosis.
drawing_cpp = repo_root / "common" / "drawing.cpp"
drawing_text = drawing_cpp.read_text(encoding="utf-8")
decoder_alloc_anchor = """            decompress **decomp = (decompress **)calloc(sizeof(decompress *) * 2, 1);
            decomp[0] = new decompress;"""
decoder_alloc_checked = """            decompress **decomp = (decompress **)calloc(sizeof(decompress *) * 2, 1);
            if (!decomp) {
                printf("BLE DIAG: BWR decoder pointer allocation FAILED\\n");
                di->cleanUp = false;
                delete di;
                return false;
            }
            decomp[0] = new decompress;
            if (!decomp[0]) {
                printf("BLE DIAG: black-plane decoder allocation FAILED\\n");
                free(decomp);
                di->cleanUp = false;
                delete di;
                return false;
            }"""
if decoder_alloc_checked not in drawing_text:
    if decoder_alloc_anchor not in drawing_text:
        raise SystemExit("Could not locate BWR decoder allocation")
    drawing_text = drawing_text.replace(decoder_alloc_anchor, decoder_alloc_checked, 1)

black_stream_anchor = """            if (!decomp[0]->openFromFlash(addr, eih.size)) {
                printf("DRAW: failed to open\\n");
                delete di;
                delete decomp[0];
                free(decomp);
                return false;
            }"""
black_stream_checked = """            if (!decomp[0]->openFromFlash(addr, eih.size)) {
                printf("BLE DIAG: black-plane zlib stream open FAILED addr=0x%08lX size=%lu\\n",
                       (unsigned long)addr, (unsigned long)eih.size);
                di->cleanUp = false;  // no draw buffer has been attached yet
                delete di;
                delete decomp[0];
                free(decomp);
                return false;
            }"""
if black_stream_checked not in drawing_text:
    if black_stream_anchor not in drawing_text:
        raise SystemExit("Could not locate black-plane zlib stream failure path")
    drawing_text = drawing_text.replace(black_stream_anchor, black_stream_checked, 1)

red_stream_anchor = """                decomp[1] = new decompress;
                decomp[1]->openFromFlash(addr, eih.size);"""
red_stream_checked = """                decomp[1] = new decompress;
                if (!decomp[1] || !decomp[1]->openFromFlash(addr, eih.size)) {
                    printf("BLE DIAG: red-plane zlib stream open FAILED addr=0x%08lX size=%lu\\n",
                           (unsigned long)addr, (unsigned long)eih.size);
                    if (decomp[1]) delete decomp[1];
                    delete decomp[0];
                    free(decomp);
                    di->cleanUp = false;  // decoder memory was released explicitly above
                    delete di;
                    return false;
                }
                printf("BLE DIAG: BWR image decoder ready width=%u height=%u bpp=%u\\n",
                       imgheader.width, imgheader.height, imgheader.bpp);"""
if red_stream_checked not in drawing_text:
    if red_stream_anchor not in drawing_text:
        raise SystemExit("Could not locate second zlib stream initialization for BWR images")
    drawing_text = drawing_text.replace(red_stream_anchor, red_stream_checked, 1)
if "BLE DIAG: EPD profile" not in drawing_text:
    image_profile_anchor = """            di->addItem((uint8_t *)decomp, imgheader.width, imgheader.height);"""
    image_profile_diag = """            printf("BLE DIAG: EPD profile thirdColor=%u controller=0x%02X image=%ux%u bpp=%u compressed=%lu\\n",
                   (unsigned)tag.thirdColor, (unsigned)epd->controllerType,
                   imgheader.width, imgheader.height, imgheader.bpp, (unsigned long)eih.size);
            di->addItem((uint8_t *)decomp, imgheader.width, imgheader.height);"""
    if image_profile_anchor not in drawing_text:
        raise SystemExit("Could not locate image header handoff for BWR diagnostics")
    drawing_text = drawing_text.replace(image_profile_anchor, image_profile_diag, 1)
drawing_cpp.write_text(drawing_text, encoding="utf-8")

# Install the BLE transport and radio compatibility layer into the extracted tree.
shutil.copy2(repo / "ble_port" / "ble_oepl.cpp", tag_fw / "src" / "ble_oepl.cpp")
shutil.copy2(repo / "ble_port" / "ble_oepl.h", tag_fw / "include" / "ble_oepl.h")
shutil.copy2(repo / "ble_port" / "ble_radio_stub.cpp",
             tag_fw / "hal" / "Newton_M3_nRF52811" / "ble_radio_stub.cpp")

# S112 v7.2.0 memory map from Nordic's nRF5 SDK 17.1.1 nRF52810 script.
# nRF52811 has the same 192 KB flash / 24 KB RAM geometry.
linker_script = tag_fw / "nrf52811_ble.ld"
shutil.copy2(
    s112_root / "toolchain" / "armgcc" / "armgcc_s112_nrf52810_xxaa.ld",
    linker_script,
)
# S112's sd_ble_enable() reports 0x200023D0 as the required RAM boundary
# for this BLE configuration. Keep the linker and sd_ble_cfg_set()/enable
# boundary identical; 0x20002000 is insufficient.
linker_text = linker_script.read_text(encoding="utf-8")
linker_text, ram_regions = re.subn(
    r"(RAM\s+\(rwx\)\s*:\s*ORIGIN\s*=\s*)0x[0-9a-fA-F]+(\s*,\s*LENGTH\s*=\s*)0x[0-9a-fA-F]+",
    r"\g<1>0x200023D0\g<2>0x3C30",
    linker_text,
    count=1,
)
if ram_regions != 1:
    raise SystemExit("Could not reserve the 8 KiB S112 RAM region in the linker script")
linker_script.write_text(linker_text, encoding="utf-8")

# Add a dedicated environment. The original IEEE 802.15.4 environment remains
# unchanged and is not built by this workflow.
ini = tag_fw / "platformio.ini"
ini_text = ini.read_text(encoding="utf-8")
if "[env:Newton_M3_BLE]" not in ini_text:
    ini_text += """

[env:Newton_M3_BLE]
    board_build.ldscript = nrf52811_ble.ld
    build_flags =
        -Wunused-macros
        -D BLE_OEPL
        -I../shared
        -I../common
        -I{headers}
        -Tnrf52811_ble.ld
    build_src_filter =
        +<*>
        +<../hal/Newton_M3_nRF52811/*>
        -<../hal/Newton_M3_nRF52811/zigbee.cpp>
""".format(headers=s112_headers.as_posix())
    ini.write_text(ini_text, encoding="utf-8")

# Keep the normal HEX post-action, but do not run the legacy OTA/full-flash
# packager: its 0x4000 bootloader layout is incompatible with S112 at 0x19000.
prepare = tag_fw / "preparefiles.py"
prepare_text = prepare.read_text(encoding="utf-8")
prepare_text = prepare_text.replace(
    'Import("env")\n',
    'Import("env")\nBLE_PROFILE = env.subst("$PIOENV") == "Newton_M3_BLE"\n',
    1,
)
for block in (
    '''env.AddPostAction(
    "$BUILD_DIR/${PROGNAME}.elf",
    env.VerboseAction(" ".join([
        "python", "make_ota.py", "$BUILD_DIR/${PROGNAME}.hex", "${PIOENV}-ota.bin"
    ]), "Generating OTA binary ${PIOENV}-ota.bin")       
)

''',
    '''env.AddPostAction(
    "$BUILD_DIR/${PROGNAME}.elf",
    env.VerboseAction(" ".join([
        "python", "mergehex.py", "OEPL_bootloader.hex", "$BUILD_DIR/${PROGNAME}.hex", "-o ${PIOENV}-full-flash.hex", "--overlap=replace"
    ]), "Generating full-flash including bootloader ${PIOENV}-full-flash.hex")       
)

''',
    '''env.AddPostAction(
    "$BUILD_DIR/${PROGNAME}.elf",
    env.VerboseAction(" ".join([
        "python", "hextobin.py", "${PIOENV}-full-flash.hex", "${PIOENV}-full-flash.bin"
    ]), "Generating full-flash including bootloader ${PIOENV}-full-flash.bin")       
)
''',
):
    if block not in prepare_text:
        raise SystemExit("Expected legacy post-build action not found in preparefiles.py")
    prepare_text = prepare_text.replace(block, "", 1)
prepare.write_text(
    prepare_text + '\nif not BLE_PROFILE:\n    pass  # Legacy actions above are intentionally omitted from the BLE profile.\n',
    encoding="utf-8",
)

# The shared protocol implementation is included into this translation unit.
synced = tag_fw / "src" / "syncedproto.cpp"
synced_text = synced.read_text(encoding="utf-8")
include_line = '#include "ble_oepl.h"\n'
common_line = '#include "../../common/oepl-protocol.cpp"'
if include_line not in synced_text:
    if common_line not in synced_text:
        raise SystemExit("Could not locate common protocol include in syncedproto.cpp")
    synced_text = synced_text.replace(common_line, include_line + common_line, 1)
synced.write_text(synced_text, encoding="utf-8")

# Replace only the radio-facing functions. The existing image cache, block
# validation, MD5 checks, EEPROM writes and display rendering remain in place.
common = repo_root / "common" / "oepl-protocol.cpp"
replace_function(
    common,
    r"^struct AvailDataInfo \*getAvailDataInfo\(\)\s*\{",
    """struct AvailDataInfo *getAvailDataInfo() {
    struct AvailDataInfo *avail = bleOeplGetAvailDataInfo();
    // A missed BLE advertising window is transient: keep the normal 30 s check-in cadence.
    dataReqLastAttempt = 0;
    if (!avail) printf("BLE DIAG: no AP; retrying at fixed base interval\\n");
    return avail;
}""",
    "getAvailDataInfo",
)
replace_function(
    common,
    r"^struct AvailDataInfo \*getShortAvailDataInfo\(\)\s*\{",
    """struct AvailDataInfo *getShortAvailDataInfo() {
    struct AvailDataInfo *avail = bleOeplGetAvailDataInfo();
    // A missed BLE advertising window is transient: keep the normal 30 s check-in cadence.
    dataReqLastAttempt = 0;
    return avail;
}""",
    "getShortAvailDataInfo",
)
replace_function(
    common,
    r"^static bool blockRxLoop\([^)]*\)\s*\{",
    """static bool blockRxLoop(const uint32_t timeout, uint8_t *blockbuffer, const uint16_t blockSize) {
    const uint32_t bleTimeout = timeout < 8000UL ? 8000UL : timeout;
    const bool success = bleOeplReceiveBlock(blockbuffer, blockSize, curBlock.blockId, bleTimeout);
    if (success) memset(curBlock.requestedParts, 0, sizeof(curBlock.requestedParts));
    return success;
}""",
    "blockRxLoop",
)
replace_function(
    common,
    r"^static struct blockRequestAck \*performBlockRequest\(\)\s*\{",
    """static struct blockRequestAck *performBlockRequest() {
    static struct blockRequestAck ack = {0, 0};
    if (!bleOeplRequestBlock(&curBlock)) return nullptr;
    ack.checksum = 0;
    ack.pleaseWaitMs = 0;
    return &ack;
}""",
    "performBlockRequest",
)
replace_function(
    common,
    r"^static void sendXferComplete\(\)\s*\{",
    """static void sendXferComplete() {
    bleOeplSendAck();
}""",
    "sendXferComplete",
)
common_text = common.read_text(encoding="utf-8")
# Add explicit diagnostics around the first image-storage operation. This distinguishes
# a flash erase failure (which displays EEPROM FAILED!) from a BLE block-transfer failure.
image_erase_anchor = """    uint8_t attempt = 5;
        while (attempt--) {
            if (eepromErase(getAddressForSlot(xferImgSlot), tag.imageSize / EEPROM_ERZ_SECTOR_SZ)) goto eraseSuccess;
        }"""
image_erase_diag = """    uint32_t imageEraseAddress = getAddressForSlot(xferImgSlot);
        uint16_t imageEraseSectors = tag.imageSize / EEPROM_ERZ_SECTOR_SZ;
        printf("BLE DIAG: image=%lu slotSize=%lu slots=%u slot=%u addr=0x%08lX sectors=%u flash=%lu\\n",
               (unsigned long)avail->dataSize, (unsigned long)tag.imageSize, imgSlots,
               xferImgSlot, (unsigned long)imageEraseAddress, imageEraseSectors,
               (unsigned long)eepromGetSize());
        uint8_t attempt = 5;
        uint8_t eraseAttempt = 0;
        while (attempt--) {
            ++eraseAttempt;
            printf("BLE DIAG: image erase attempt %u\\n", eraseAttempt);
            if (eepromErase(imageEraseAddress, imageEraseSectors)) {
                printf("BLE DIAG: image erase succeeded\\n");
                goto eraseSuccess;
            }
            printf("BLE DIAG: image erase attempt %u FAILED\\n", eraseAttempt);
        }"""
if image_erase_anchor not in common_text:
    raise SystemExit("Could not locate image erase retry loop for diagnostics")
common_text = common_text.replace(image_erase_anchor, image_erase_diag, 1)
avail_anchor = """bool processAvailDataInfo(struct AvailDataInfo *avail) {
#ifdef DEBUG_PROTO"""
avail_diag = """bool processAvailDataInfo(struct AvailDataInfo *avail) {
    printf("BLE DIAG: AvailDataInfo type=0x%02X size=%lu argument=0x%02X next=%u\\n",
           avail->dataType, (unsigned long)avail->dataSize,
           avail->dataTypeArgument, avail->nextCheckIn);
#ifdef DEBUG_PROTO"""
if avail_anchor not in common_text:
    raise SystemExit("Could not locate processAvailDataInfo for diagnostics")
common_text = common_text.replace(avail_anchor, avail_diag, 1)
old_call = "blockRxLoop(BLOCKSIZE_MS, blockbuffer);"
if old_call not in common_text:
    raise SystemExit("Could not find blockRxLoop call in getDataBlock")
common_text = common_text.replace(old_call, "blockRxLoop(8000UL, blockbuffer, blockSize);", 1)  # BLE needs a longer window than 802.15.4
switch_anchor = "    switch (avail->dataType) {"
if switch_anchor not in common_text:
    raise SystemExit("Could not find processAvailDataInfo switch")
common_text = common_text.replace(
    switch_anchor,
    switch_anchor + "\n        case DATATYPE_NOUPDATE:\n            sendXferComplete();\n            return true;",
    1,
)
fw_case = re.compile(r"        case DATATYPE_FW_UPDATE:.*?        case DATATYPE_NFC_URL_DIRECT:", re.DOTALL)
common_text, replaced = fw_case.subn(
    "        case DATATYPE_FW_UPDATE:\n            // The first BLE image prototype deliberately has no firmware updater.\n"
    "            bleOeplAbort();\n            return false;\n"
    "        case DATATYPE_NFC_URL_DIRECT:",
    common_text,
    count=1,
)
if replaced != 1:
    raise SystemExit("Could not isolate firmware-update case in shared protocol")
# The legacy 30 ms radio-settle sleep stops HFCLK and would tear down an
# active SoftDevice connection. Keep the BLE link clocked while yielding.
radio_sleep = "        doSleep(30);"
if radio_sleep not in common_text:
    raise SystemExit("Could not find post-block radio sleep")
common_text = common_text.replace(
    radio_sleep,
    "#ifdef BLE_OEPL\n        delay(30);\n#else\n        doSleep(30);\n#endif",
    1,
)

# Unknown data types must not leave the GATT connection open while the tag
# enters its normal sleep path.
switch_tail = "    }\n    return true;\n}\n\nvoid initializeProto()"
if switch_tail not in common_text:
    raise SystemExit("Could not find processAvailDataInfo switch tail")
common_text = common_text.replace(
    switch_tail,
    "        default:\n            bleOeplAbort();\n            return false;\n    }\n    return true;\n}\n\nvoid initializeProto()",
    1,
)
# A failed or exhausted block transfer must close the BLE session before
# the power manager enters its normal deep-sleep path.
common_text, abort_count = re.subn(
    r"(?m)^(\s*)return nullptr;",
    lambda match: f"{match.group(1)}bleOeplAbort();\n{match.group(1)}return nullptr;",
    common_text,
)
if abort_count != 3:
    raise SystemExit(f"Expected 3 getDataBlock failure exits, patched {abort_count}")


# Do not tell the AP that a new image is complete until the M3 has actually
# run its display refresh. The tag first stores and validates the image, then
# disconnects without XFC, draws it with BLE disabled, and acknowledges the
# already-drawn version on the next periodic check-in. This keeps the AP queue
# alive if power loss or a display failure interrupts the refresh.
cache_old = """            if (findImgSlot != 0xFF) {
                // found a (complete)valid image slot for this version
                powerUp(INIT_RADIO);
                sendXferComplete();
                powerDown(INIT_RADIO);

                // mark as completed and draw from EEPROM"""
cache_new = """            if (findImgSlot != 0xFF) {
                // found a complete image slot; defer XFC until the display is refreshed
#ifdef BLE_OEPL
                nextCheckInFromAP = 0;
                printf("BLE DIAG: cached image found; defer AP ACK until refresh\\n");
                bleOeplAbort();
#else
                powerUp(INIT_RADIO);
                sendXferComplete();
                powerDown(INIT_RADIO);
#endif
                // mark as completed and draw from EEPROM"""
if cache_old not in common_text:
    raise SystemExit("Could not locate cached-image ACK-before-draw path")
common_text = common_text.replace(cache_old, cache_new, 1)

download_old = """                    powerUp(INIT_RADIO);
                    sendXferComplete();
                    powerDown(INIT_RADIO);

                    // not preload, draw now"""
download_new = """#ifdef BLE_OEPL
                    nextCheckInFromAP = 0;
                    printf("BLE DIAG: image stored and validated; defer AP ACK until refresh\\n");
                    bleOeplAbort();
#else
                    powerUp(INIT_RADIO);
                    sendXferComplete();
                    powerDown(INIT_RADIO);
#endif
                    // not preload, draw now"""
if download_old not in common_text:
    raise SystemExit("Could not locate new-image ACK-before-draw path")
common_text = common_text.replace(download_old, download_new, 1)

same_old = """        if (avail->dataVer == curDispDataVer) {
            // currently displayed, not doing anything except for sending an XFC"""
same_new = """        if (avail->dataVer == curDispDataVer) {
            // The version is persisted only after drawImageFromEeprom returns.
            // Therefore this is the safe point to acknowledge a previously drawn image.
#ifdef BLE_OEPL
            printf("BLE DIAG: image version already drawn; sending deferred AP ACK\\n");
#endif
            // currently displayed, not doing anything except for sending an XFC"""
if same_old not in common_text:
    raise SystemExit("Could not locate already-displayed image branch")
common_text = common_text.replace(same_old, same_new, 1)

draw_old = """                drawImageFromEeprom(findImgSlot, arg.lut);
                powerDown(INIT_EPD | INIT_EEPROM);"""
draw_new = """                    printf("BLE DIAG: refreshing cached image from slot %u\\n", findImgSlot);
                    drawImageFromEeprom(findImgSlot, arg.lut);
                    printf("BLE DIAG: cached image refresh returned\\n");
                    powerDown(INIT_EPD | INIT_EEPROM);"""
if draw_old not in common_text:
    raise SystemExit("Could not locate cached image draw call")
common_text = common_text.replace(draw_old, draw_new, 1)

draw_new_old = """                    drawImageFromEeprom(xferImgSlot, arg.lut);
                    powerDown(INIT_EPD | INIT_EEPROM);"""
draw_new_new = """                    printf("BLE DIAG: refreshing newly stored image from slot %u\\n", xferImgSlot);
                    drawImageFromEeprom(xferImgSlot, arg.lut);
                    printf("BLE DIAG: new image refresh returned\\n");
                    powerDown(INIT_EPD | INIT_EEPROM);"""
if draw_new_old not in common_text:
    raise SystemExit("Could not locate newly downloaded image draw call")
common_text = common_text.replace(draw_new_old, draw_new_new, 1)

# Emit both the incoming image version and the version that the firmware
# believes has completed a display refresh. This makes cache/skip decisions
# visible in serial logs without changing the image data or hash.
image_entry = """bool processImageDataAvail(struct AvailDataInfo *avail) {
#ifdef FWNRF"""
image_entry_diag = """bool processImageDataAvail(struct AvailDataInfo *avail) {
#ifdef BLE_OEPL
    printf("BLE DIAG: image incoming=%08lX%08lX displayed=%08lX%08lX size=%lu arg=0x%02X\\n",
           (unsigned long)(avail->dataVer >> 32),
           (unsigned long)(avail->dataVer & 0xFFFFFFFFUL),
           (unsigned long)(curDispDataVer >> 32),
           (unsigned long)(curDispDataVer & 0xFFFFFFFFUL),
           (unsigned long)avail->dataSize, avail->dataTypeArgument);
#endif
#ifdef FWNRF"""
if image_entry not in common_text:
    raise SystemExit("Could not locate processImageDataAvail entry for version diagnostics")
common_text = common_text.replace(image_entry, image_entry_diag, 1)

common.write_text(common_text, encoding="utf-8")

# BLE has no channel-roaming fallback. Keep its check-in cadence fixed at
# INTERVAL_BASE after every missed AP window instead of inheriting the legacy
# exponential/backoff interval. This guarantees recurring BLE advertisements.
power = tag_fw / "src" / "powermgt.cpp"
replace_function(
    power,
    r"^void addAverageValue\(\)\s*\{",
    """void addAverageValue() {
#ifdef BLE_OEPL
    dataReqAttemptArr[dataReqAttemptArrayIndex % POWER_SAVING_SMOOTHING] = INTERVAL_BASE;
    dataReqAttemptArrayIndex++;
#else
    uint16_t curval = INTERVAL_AT_MAX_ATTEMPTS - INTERVAL_BASE;
    curval *= dataReqLastAttempt;
    curval /= DATA_REQ_MAX_ATTEMPTS;
    curval += INTERVAL_BASE;
    dataReqAttemptArr[dataReqAttemptArrayIndex % POWER_SAVING_SMOOTHING] = curval;
    dataReqAttemptArrayIndex++;
#endif
}""",
    "BLE fixed-interval AP retry",
)

# Channel scanning and roaming are 802.15.4-specific. The BLE AP is found by
# advertising; the tag remains in the normal check-in state.
main = tag_fw / "src" / "main.cpp"
main_text = main.read_text(encoding="utf-8")
if '#include "ble_oepl.h"' not in main_text:
    main_text = main_text.replace(
        '#include "comms.h"\n',
        '#include "comms.h"\n#ifdef BLE_OEPL\n#include "ble_oepl.h"\n#endif\n',
        1,
    )
main.write_text(main_text, encoding="utf-8")

replace_function(
    main,
    r"^uint8_t channelSelect\(uint8_t rounds\)\s*\{",
    "uint8_t channelSelect(uint8_t) {\n    return 1;\n}",
    "channelSelect",
)
replace_function(
    main,
    r"^static void roamIfWeak\(\)\s*\{",
    "static void roamIfWeak() {\n    // BLE advertisements replace IEEE 802.15.4 roaming scans.\n}",
    "roamIfWeak",
)
main_text = main.read_text(encoding="utf-8")
no_update_branch = """        } else {
            // no data transfer, just sleep.
        }"""
if no_update_branch not in main_text:
    raise SystemExit("Could not find no-update branch in TagAssociated")
main_text = main_text.replace(
    no_update_branch,
    """        } else {
            if (!processAvailDataInfo(avail)) {
#ifdef BLE_OEPL
                bleOeplAbort();
#endif
                nextCheckInFromAP = 0;
            }
        }""",
    1,
)
# Also close the BLE session for every other processing error, not only a
# failed block request. Success already closes it through sendXferComplete().
main_text = main_text.replace(
    """            } else {
                // failed transfer, let the algorithm determine next sleep interval (not the AP)
                nextCheckInFromAP = 0;
            }""",
    """            } else {
#ifdef BLE_OEPL
                bleOeplAbort();
#endif
                // failed transfer, let the algorithm determine next sleep interval (not the AP)
                nextCheckInFromAP = 0;
            }""",
    1,
)
startup = re.compile(r"    if \(tagSettings\.enableFastBoot\) \{.*?    mainLoop\(\);", re.DOTALL)
replacement = """    // BLE-only check-in: do not run the 802.15.4 channel scan or radio association.
    currentChannel = 1;
    initPowerSaving(INTERVAL_BASE);
    currentTagMode = TAG_MODE_ASSOCIATED;
    powerUp(INIT_EEPROM);
    writeSettings();
    powerDown(INIT_EEPROM);
    mainLoop();"""
main_text, count = startup.subn(replacement, main_text, count=1)
if count != 1:
    raise SystemExit("Could not replace the legacy startup/channel scan block")

# The AP forms BLE-family tag IDs as MAC[0..5] + company ID 0x1337.
# Make the tag's own 64-bit OEPL address use the same suffix.
mac_anchor = '    boardGetOwnMac(mSelfMac);\n    printf("MAC>'
if mac_anchor not in main_text:
    raise SystemExit("Could not find the MAC print following boardGetOwnMac")
main_text = main_text.replace(
    mac_anchor,
    '    boardGetOwnMac(mSelfMac);\n#ifdef BLE_OEPL\n    mSelfMac[6] = 0x37;\n    mSelfMac[7] = 0x13;\n#endif\n    printf("MAC>',
    1,
)
main.write_text(main_text, encoding="utf-8")

print("BLE OEPL patch applied")
print("  - S112 memory map: flash 0x19000..0x2FFFF, app RAM 0x200023D0..0x5FFF")
print("  - radio path: BLE peripheral, UUID 0x1337, manufacturer 0x1337")
print("  - block transport: 230-byte BLE packets, per-packet ACK/CRC")
print("  - retained: M3 display, SPI EEPROM, image decoder, cache and power manager")
print("  - firmware OTA: deliberately disabled in this first BLE build")
