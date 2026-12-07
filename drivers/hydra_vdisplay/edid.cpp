/*++

Module Name:
    edid.cpp

Abstract:
    Authentic 128-byte VESA E-EDID 1.4 generator, parser, and validator for
    hydra_vdisplay.dll:
      - Fixed 8-byte header (00 FF FF FF FF FF FF 00)
      - Manufacturer PNP ID 'HYD' (0x23, 0x24)
      - Detailed Timing Descriptor (DTD #1) with CVT-RB blanking & pixel clock
      - Display Range Limits (0xFD), Monitor Name (0xFC), Serial (0xFF)
      - Exact modular checksum (sum(bytes[0..127]) % 256 == 0)

--*/

#include "hydra_vdisplay.h"
#include <cstdio>

namespace HydraVDisp {

static constexpr uint8_t kEdidHeader[8] = {
    0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00
};

static uint32_t ClampU32(uint32_t val, uint32_t lo, uint32_t hi)
{
    if (val < lo) return lo;
    if (val > hi) return hi;
    return val;
}

static void WriteTextDescriptor(
    uint8_t* Desc,
    uint8_t Tag,
    const char* Text
    )
{
    std::memset(Desc, 0, 18);
    Desc[0] = 0x00;
    Desc[1] = 0x00;
    Desc[2] = 0x00;
    Desc[3] = Tag;
    Desc[4] = 0x00;

    size_t len = (Text != nullptr) ? std::strlen(Text) : 0;
    if (len > 13) {
        len = 13;
    }

    for (size_t i = 0; i < 13; ++i) {
        if (i < len) {
            Desc[5 + i] = static_cast<uint8_t>(Text[i]);
        } else if (i == len) {
            Desc[5 + i] = 0x0A; /* VESA EDID string terminator LF */
        } else {
            Desc[5 + i] = 0x20; /* VESA EDID space padding */
        }
    }
}

void GenerateVesaEdid14(
    uint8_t (&EdidOut)[HYDRA_EDID_SIZE],
    uint32_t ConnectorIndex,
    uint32_t Width,
    uint32_t Height,
    uint32_t RefreshHz
    )
{
    std::memset(EdidOut, 0, HYDRA_EDID_SIZE);

    /* 0..7: Fixed VESA EDID Header */
    std::memcpy(EdidOut, kEdidHeader, sizeof(kEdidHeader));

    /*
     * 8..9: Manufacturer PNP ID "HYD" (5-bit packed ASCII, big-endian)
     *   'H'=8, 'Y'=25, 'D'=4 => (8<<10)|(25<<5)|4 = 0x2324
     */
    const uint16_t pnpId = static_cast<uint16_t>(
        ((('H' - 64) & 0x1F) << 10) |
        ((('Y' - 64) & 0x1F) << 5) |
        (('D' - 64) & 0x1F)
        );
    EdidOut[8] = static_cast<uint8_t>((pnpId >> 8) & 0xFF);
    EdidOut[9] = static_cast<uint8_t>(pnpId & 0xFF);

    /* 10..11: Product Code (little-endian) */
    const uint16_t productCode = static_cast<uint16_t>(0x0100U + (ConnectorIndex & 0xFFU));
    EdidOut[10] = static_cast<uint8_t>(productCode & 0xFF);
    EdidOut[11] = static_cast<uint8_t>((productCode >> 8) & 0xFF);

    /* 12..15: Numeric Serial Number (little-endian) */
    const uint32_t serial = 0x48594401UL + ConnectorIndex;
    EdidOut[12] = static_cast<uint8_t>(serial & 0xFF);
    EdidOut[13] = static_cast<uint8_t>((serial >> 8) & 0xFF);
    EdidOut[14] = static_cast<uint8_t>((serial >> 16) & 0xFF);
    EdidOut[15] = static_cast<uint8_t>((serial >> 24) & 0xFF);

    /* 16..17: Manufacture Week & Year (2026 - 1990 = 36) */
    EdidOut[16] = 1;
    EdidOut[17] = 36;

    /* 18..19: EDID Structure Version 1.4 */
    EdidOut[18] = 1;
    EdidOut[19] = 4;

    /* 20..24: Basic Display Parameters (Digital 8-bit DisplayPort, ~96 DPI) */
    const uint32_t hActive = ClampU32(Width, 320, 4095);
    const uint32_t vActive = ClampU32(Height, 240, 4095);
    const uint32_t hz = ClampU32(RefreshHz, 24, 240);

    const uint32_t hImageMm = ClampU32((hActive * 254U) / 960U, 160, 4095);
    const uint32_t vImageMm = ClampU32((vActive * 254U) / 960U, 100, 4095);

    EdidOut[20] = 0xA5; /* Digital, 8-bit primary depth, DisplayPort */
    EdidOut[21] = static_cast<uint8_t>(ClampU32(hImageMm / 10U, 16, 255));
    EdidOut[22] = static_cast<uint8_t>(ClampU32(vImageMm / 10U, 10, 255));
    EdidOut[23] = 120;  /* Gamma 2.20 */
    EdidOut[24] = 0x06; /* RGB 4:4:4 + Preferred Timing Mode in DTD #1 */

    /* 25..34: Standard sRGB Color Chromaticity Coordinates */
    static constexpr uint8_t kSrgbChroma[10] = {
        0xEE, 0x91, 0xA3, 0x54, 0x4C, 0x99, 0x26, 0x0F, 0x50, 0x54
    };
    std::memcpy(&EdidOut[25], kSrgbChroma, sizeof(kSrgbChroma));

    /* 35..37: Established Timings (640x480@60, 800x600@60, 1024x768@60) */
    EdidOut[35] = 0x21;
    EdidOut[36] = 0x08;
    EdidOut[37] = 0x00;

    /* 38..53: Standard Timings (mark unused slots as 0x01, 0x01 per VESA spec) */
    for (size_t i = 38; i < 54; i += 2) {
        EdidOut[i] = 0x01;
        EdidOut[i + 1] = 0x01;
    }
    /* Slot 0: 1920x1080 @ 60Hz (16:9), Slot 1: 1280x720 @ 60Hz (16:9) */
    EdidOut[38] = static_cast<uint8_t>((1920 / 8) - 31); /* 209 = 0xD1 */
    EdidOut[39] = 0xC0;                                /* 16:9, 60 Hz */
    EdidOut[40] = static_cast<uint8_t>((1280 / 8) - 31); /* 129 = 0x81 */
    EdidOut[41] = 0xC0;                                /* 16:9, 60 Hz */

    /*
     * 54..71: Detailed Timing Descriptor #1 (Preferred Mode)
     * Uses CVT-RB-aligned blanking: HBlank=160 (FP=48, Sync=32, BP=80),
     * VBlank>=31 (FP=3, Sync=5, BP=VBlank-8).
     */
    const uint32_t hBlank = 160;
    const uint32_t hSyncOffset = 48;
    const uint32_t hSyncWidth = 32;

    const uint32_t vBlank = ClampU32((vActive * 3U) / 100U + 6U, 31, 4095);
    const uint32_t vSyncOffset = 3;
    const uint32_t vSyncWidth = 5;

    const uint64_t hTotal = static_cast<uint64_t>(hActive) + hBlank;
    const uint64_t vTotal = static_cast<uint64_t>(vActive) + vBlank;
    const uint64_t pixelClockHz = hTotal * vTotal * static_cast<uint64_t>(hz);
    const uint32_t pixelClock10kHz = ClampU32(
        static_cast<uint32_t>((pixelClockHz + 5000ULL) / 10000ULL),
        1,
        65535
        );

    uint8_t* dtd = &EdidOut[54];
    dtd[0] = static_cast<uint8_t>(pixelClock10kHz & 0xFF);
    dtd[1] = static_cast<uint8_t>((pixelClock10kHz >> 8) & 0xFF);
    dtd[2] = static_cast<uint8_t>(hActive & 0xFF);
    dtd[3] = static_cast<uint8_t>(hBlank & 0xFF);
    dtd[4] = static_cast<uint8_t>((((hActive >> 8) & 0x0F) << 4) | ((hBlank >> 8) & 0x0F));
    dtd[5] = static_cast<uint8_t>(vActive & 0xFF);
    dtd[6] = static_cast<uint8_t>(vBlank & 0xFF);
    dtd[7] = static_cast<uint8_t>((((vActive >> 8) & 0x0F) << 4) | ((vBlank >> 8) & 0x0F));
    dtd[8] = static_cast<uint8_t>(hSyncOffset & 0xFF);
    dtd[9] = static_cast<uint8_t>(hSyncWidth & 0xFF);
    dtd[10] = static_cast<uint8_t>(((vSyncOffset & 0x0F) << 4) | (vSyncWidth & 0x0F));
    dtd[11] = static_cast<uint8_t>(
        (((hSyncOffset >> 8) & 0x03) << 6) |
        (((hSyncWidth >> 8) & 0x03) << 4) |
        (((vSyncOffset >> 4) & 0x03) << 2) |
        ((vSyncWidth >> 4) & 0x03)
        );
    dtd[12] = static_cast<uint8_t>(hImageMm & 0xFF);
    dtd[13] = static_cast<uint8_t>(vImageMm & 0xFF);
    dtd[14] = static_cast<uint8_t>((((hImageMm >> 8) & 0x0F) << 4) | ((vImageMm >> 8) & 0x0F));
    dtd[15] = 0x00; /* H border */
    dtd[16] = 0x00; /* V border */
    dtd[17] = 0x1E; /* Non-interlaced, digital separate sync, +H/+V */

    /* 72..89: Display Range Limits Descriptor (Tag 0xFD) */
    uint8_t* rangeDesc = &EdidOut[72];
    rangeDesc[0] = 0x00;
    rangeDesc[1] = 0x00;
    rangeDesc[2] = 0x00;
    rangeDesc[3] = 0xFD;
    rangeDesc[4] = 0x00;
    rangeDesc[5] = 24;   /* Min V-rate (Hz) */
    rangeDesc[6] = 240;  /* Max V-rate (Hz) */
    rangeDesc[7] = 15;   /* Min H-rate (kHz) */
    rangeDesc[8] = 255;  /* Max H-rate (kHz) */
    rangeDesc[9] = 65;   /* Max pixel clock = 650 MHz */
    rangeDesc[10] = 0x00;
    rangeDesc[11] = 0x0A;
    std::memset(&rangeDesc[12], 0x20, 6);

    /* 90..107: Display Product Name Descriptor (Tag 0xFC) */
    char nameBuf[16]{};
    std::snprintf(nameBuf, sizeof(nameBuf), "HydraDesk Virt #%u", ConnectorIndex + 1);
    WriteTextDescriptor(&EdidOut[90], 0xFC, nameBuf);

    /* 108..125: Display Serial Number Descriptor (Tag 0xFF) */
    char serialBuf[16]{};
    std::snprintf(serialBuf, sizeof(serialBuf), "HYD-%04u", ConnectorIndex + 1);
    WriteTextDescriptor(&EdidOut[108], 0xFF, serialBuf);

    /* 126: Extension block count = 0 */
    EdidOut[126] = 0x00;

    /* 127: Modular checksum so sum(EdidOut[0..127]) % 256 == 0 */
    uint32_t sum = 0;
    for (size_t i = 0; i < 127; ++i) {
        sum += EdidOut[i];
    }
    EdidOut[127] = static_cast<uint8_t>((256U - (sum & 0xFFU)) & 0xFFU);
}

bool ValidateVesaEdid128(const uint8_t Edid[HYDRA_EDID_SIZE])
{
    if (std::memcmp(Edid, kEdidHeader, sizeof(kEdidHeader)) != 0) {
        return false;
    }

    uint32_t sum = 0;
    for (size_t i = 0; i < HYDRA_EDID_SIZE; ++i) {
        sum += Edid[i];
    }
    return (sum & 0xFFU) == 0;
}

bool ParsePreferredModeFromEdid(
    const uint8_t Edid[HYDRA_EDID_SIZE],
    MonitorModeSpec& ModeOut
    )
{
    if (!ValidateVesaEdid128(Edid)) {
        return false;
    }

    const uint8_t* dtd = &Edid[54];
    const uint32_t pixelClock10kHz =
        static_cast<uint32_t>(dtd[0]) | (static_cast<uint32_t>(dtd[1]) << 8);
    if (pixelClock10kHz == 0) {
        return false;
    }

    const uint32_t hActive =
        static_cast<uint32_t>(dtd[2]) | (static_cast<uint32_t>((dtd[4] >> 4) & 0x0F) << 8);
    const uint32_t hBlank =
        static_cast<uint32_t>(dtd[3]) | (static_cast<uint32_t>(dtd[4] & 0x0F) << 8);
    const uint32_t vActive =
        static_cast<uint32_t>(dtd[5]) | (static_cast<uint32_t>((dtd[7] >> 4) & 0x0F) << 8);
    const uint32_t vBlank =
        static_cast<uint32_t>(dtd[6]) | (static_cast<uint32_t>(dtd[7] & 0x0F) << 8);

    if (hActive < 320 || vActive < 240) {
        return false;
    }

    const uint64_t denom = static_cast<uint64_t>(hActive + hBlank) * static_cast<uint64_t>(vActive + vBlank);
    uint32_t hz = 60;
    if (denom > 0) {
        const uint64_t pixelClockHz = static_cast<uint64_t>(pixelClock10kHz) * 10000ULL;
        hz = ClampU32(static_cast<uint32_t>((pixelClockHz + (denom / 2ULL)) / denom), 24, 240);
    }

    ModeOut.Width = hActive;
    ModeOut.Height = vActive;
    ModeOut.RefreshHz = hz;
    return true;
}

static void FillVideoSignalInfo(
    DISPLAYCONFIG_VIDEO_SIGNAL_INFO& SignalInfo,
    uint32_t Width,
    uint32_t Height,
    uint32_t RefreshHz
    )
{
    const uint32_t hTotal = Width + 160;
    const uint32_t vTotal = Height + ClampU32((Height * 3U) / 100U + 6U, 31, 4095);
    const uint64_t pixelRate = static_cast<uint64_t>(hTotal) * vTotal * RefreshHz;

    SignalInfo.pixelRate = pixelRate;
    SignalInfo.hSyncFreq.Numerator = static_cast<UINT32>(vTotal * RefreshHz);
    SignalInfo.hSyncFreq.Denominator = 1;
    SignalInfo.vSyncFreq.Numerator = RefreshHz;
    SignalInfo.vSyncFreq.Denominator = 1;
    SignalInfo.activeSize.cx = Width;
    SignalInfo.activeSize.cy = Height;
    SignalInfo.totalSize.cx = hTotal;
    SignalInfo.totalSize.cy = vTotal;
    SignalInfo.AdditionalSignalInfo.vSyncFreqDivider = 0;
    SignalInfo.AdditionalSignalInfo.videoStandard = 255;
    SignalInfo.scanLineOrdering = DISPLAYCONFIG_SCANLINE_ORDERING_PROGRESSIVE;
}

void FillTargetMode(
    IDDCX_TARGET_MODE& TargetMode,
    uint32_t Width,
    uint32_t Height,
    uint32_t RefreshHz
    )
{
    std::memset(&TargetMode, 0, sizeof(TargetMode));
    TargetMode.Size = sizeof(TargetMode);
    TargetMode.TargetVideoSignalInfo.targetVideoSignalInfo.activeSize.cx = Width;
    TargetMode.TargetVideoSignalInfo.targetVideoSignalInfo.activeSize.cy = Height;
    FillVideoSignalInfo(TargetMode.TargetVideoSignalInfo.targetVideoSignalInfo, Width, Height, RefreshHz);
}

void FillMonitorMode(
    IDDCX_MONITOR_MODE& MonitorMode,
    uint32_t Width,
    uint32_t Height,
    uint32_t RefreshHz,
    IDDCX_MONITOR_MODE_ORIGIN Origin
    )
{
    std::memset(&MonitorMode, 0, sizeof(MonitorMode));
    MonitorMode.Size = sizeof(MonitorMode);
    MonitorMode.Origin = Origin;
    FillVideoSignalInfo(MonitorMode.MonitorVideoSignalInfo, Width, Height, RefreshHz);
}

} // namespace HydraVDisp
