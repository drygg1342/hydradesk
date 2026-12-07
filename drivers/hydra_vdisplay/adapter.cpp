/*++

Module Name:
    adapter.cpp

Abstract:
    IddCx 1.4 Indirect Display Adapter management, dynamic monitor arrival
    and departure, and physical monitor split-layout orchestration (2x1,
    1x2, 2x2) for hydra_vdisplay.dll.

--*/

#include "hydra_vdisplay.h"

namespace HydraVDisp {

HydraAdapterContext::HydraAdapterContext(WDFDEVICE Device)
    : m_WdfDevice(Device)
{
    for (uint32_t i = 0; i < HYDRA_MAX_VDISPLAYS; ++i) {
        m_Slots[i].ConnectorIndex = i;
        m_Slots[i].SeatId = 1;
        m_Slots[i].Active = false;
    }
}

HydraAdapterContext::~HydraAdapterContext()
{
    std::lock_guard<std::mutex> guard(m_Lock);
    for (uint32_t i = 0; i < HYDRA_MAX_VDISPLAYS; ++i) {
        if (m_Slots[i].Active && m_Slots[i].MonitorObject != nullptr) {
            (void)IddCxMonitorDeparture(m_Slots[i].MonitorObject);
            m_Slots[i].MonitorObject = nullptr;
            m_Slots[i].Active = false;
        }
    }
}

NTSTATUS HydraAdapterContext::InitAdapter()
{
    std::lock_guard<std::mutex> guard(m_Lock);
    if (m_Adapter != nullptr) {
        return STATUS_SUCCESS;
    }

    IDDCX_ADAPTER_CAPS adapterCaps = {};
    adapterCaps.Size = sizeof(adapterCaps);
    adapterCaps.MaxMonitorsSupported = HYDRA_MAX_VDISPLAYS;
    adapterCaps.EndPointDiagnostics.Size = sizeof(adapterCaps.EndPointDiagnostics);
    adapterCaps.EndPointDiagnostics.GammaSupport = IDDCX_FEATURE_IMPLEMENTATION_NONE;
    adapterCaps.EndPointDiagnostics.TransmissionType = IDDCX_TRANSMISSION_TYPE_WIRED_OTHER;

    adapterCaps.EndPointDiagnostics.pEndPointFriendlyName = L"HydraDesk Virtual Display Adapter";
    adapterCaps.EndPointDiagnostics.pEndPointManufacturerName = L"HydraDesk";
    adapterCaps.EndPointDiagnostics.pEndPointModelName = L"HYDRA-IDD-14";

    IDDCX_ENDPOINT_VERSION version = {};
    version.Size = sizeof(version);
    version.MajorVer = 1;
    version.MinorVer = 0;
    adapterCaps.EndPointDiagnostics.pFirmwareVersion = &version;
    adapterCaps.EndPointDiagnostics.pHardwareVersion = &version;

    WDF_OBJECT_ATTRIBUTES attrs;
    WDF_OBJECT_ATTRIBUTES_INIT_CONTEXT_TYPE(&attrs, WdfAdapterContextWrapper);

    IDARG_IN_ADAPTER_INIT adapterInit = {};
    adapterInit.WdfDevice = m_WdfDevice;
    adapterInit.pCaps = &adapterCaps;
    adapterInit.ObjectAttributes = &attrs;

    IDARG_OUT_ADAPTER_INIT adapterInitOut = {};
    NTSTATUS status = IddCxAdapterInitAsync(&adapterInit, &adapterInitOut);
    if (NT_SUCCESS(status)) {
        m_Adapter = adapterInitOut.AdapterObject;
        auto* adapterWrapper = HydraGetAdapterContextWrapper(m_Adapter);
        adapterWrapper->Context = this;
    }

    return status;
}

void HydraAdapterContext::OnAdapterInitFinished(const IDARG_IN_ADAPTER_INIT_FINISHED* Args)
{
    std::lock_guard<std::mutex> guard(m_Lock);
    if (Args == nullptr || !NT_SUCCESS(Args->AdapterInitStatus)) {
        m_AdapterReady = false;
        return;
    }

    m_AdapterReady = true;

    /* Arrive any connectors that were pre-staged prior to D0 init finish */
    for (uint32_t i = 0; i < HYDRA_MAX_VDISPLAYS; ++i) {
        if (m_Slots[i].Active && m_Slots[i].MonitorObject == nullptr) {
            (void)CreateAndArriveMonitorLocked(i);
        }
    }
}

NTSTATUS HydraAdapterContext::CreateAndArriveMonitorLocked(uint32_t ConnectorIndex)
{
    if (ConnectorIndex >= HYDRA_MAX_VDISPLAYS || m_Adapter == nullptr) {
        return STATUS_INVALID_PARAMETER;
    }

    MonitorSlotState& slot = m_Slots[ConnectorIndex];

    WDF_OBJECT_ATTRIBUTES attrs;
    WDF_OBJECT_ATTRIBUTES_INIT_CONTEXT_TYPE(&attrs, WdfMonitorContextWrapper);
    attrs.EvtCleanupCallback = HydraVDispEvtMonitorCleanup;

    IDDCX_MONITOR_INFO monitorInfo = {};
    monitorInfo.Size = sizeof(monitorInfo);
    monitorInfo.MonitorType = DISPLAYCONFIG_OUTPUT_TECHNOLOGY_DISPLAYPORT_EXTERNAL;
    monitorInfo.ConnectorIndex = ConnectorIndex;

    monitorInfo.MonitorDescription.Size = sizeof(monitorInfo.MonitorDescription);
    monitorInfo.MonitorDescription.Type = IDDCX_MONITOR_DESCRIPTION_TYPE_EDID;
    monitorInfo.MonitorDescription.DataSize = HYDRA_EDID_SIZE;
    monitorInfo.MonitorDescription.pData = slot.Edid;

    /* Deterministic ContainerId derived from base GUID + connector index */
    GUID containerId = GUID_DEVINTERFACE_HYDRA_VDISPLAY;
    containerId.Data4[7] = static_cast<unsigned char>(0x10 + ConnectorIndex);
    monitorInfo.MonitorContainerId = containerId;

    IDARG_IN_MONITORCREATE monitorCreate = {};
    monitorCreate.ObjectAttributes = &attrs;
    monitorCreate.pMonitorInfo = &monitorInfo;

    IDARG_OUT_MONITORCREATE monitorCreateOut = {};
    NTSTATUS status = IddCxMonitorCreate(m_Adapter, &monitorCreate, &monitorCreateOut);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    auto* monWrapper = HydraGetMonitorContextWrapper(monitorCreateOut.MonitorObject);
    monWrapper->Context = new (std::nothrow) HydraMonitorContext(
        monitorCreateOut.MonitorObject,
        this,
        ConnectorIndex
        );
    if (monWrapper->Context == nullptr) {
        WdfObjectDelete(monitorCreateOut.MonitorObject);
        return STATUS_INSUFFICIENT_RESOURCES;
    }

    IDARG_OUT_MONITORARRIVAL arrivalOut = {};
    status = IddCxMonitorArrival(monitorCreateOut.MonitorObject, &arrivalOut);
    if (!NT_SUCCESS(status)) {
        WdfObjectDelete(monitorCreateOut.MonitorObject);
        return status;
    }

    slot.MonitorObject = monitorCreateOut.MonitorObject;
    slot.Active = true;
    return STATUS_SUCCESS;
}

NTSTATUS HydraAdapterContext::DepartMonitorLocked(uint32_t ConnectorIndex)
{
    if (ConnectorIndex >= HYDRA_MAX_VDISPLAYS) {
        return STATUS_INVALID_PARAMETER;
    }

    MonitorSlotState& slot = m_Slots[ConnectorIndex];
    NTSTATUS status = STATUS_SUCCESS;

    if (slot.MonitorObject != nullptr) {
        status = IddCxMonitorDeparture(slot.MonitorObject);
        slot.MonitorObject = nullptr;
    }

    slot.Active = false;
    slot.Flags &= ~HYDRA_VDISP_FLAG_ACTIVE;
    slot.FramesPresented.store(0, std::memory_order_relaxed);
    return status;
}

NTSTATUS HydraAdapterContext::AddMonitor(const HYDRA_VDISP_CREATE_REQ& Req)
{
    if (Req.connector_index >= HYDRA_MAX_VDISPLAYS) {
        return STATUS_INVALID_PARAMETER;
    }
    if (Req.width < 320 || Req.width > 7680 || Req.height < 240 || Req.height > 4320) {
        return STATUS_INVALID_PARAMETER;
    }

    uint32_t refreshHz = (Req.refresh_hz >= 24 && Req.refresh_hz <= 240) ? Req.refresh_hz : 60;

    std::lock_guard<std::mutex> guard(m_Lock);
    MonitorSlotState& slot = m_Slots[Req.connector_index];

    /* If already active on this connector, depart cleanly first */
    if (slot.Active && slot.MonitorObject != nullptr) {
        (void)DepartMonitorLocked(Req.connector_index);
    }

    slot.ConnectorIndex = Req.connector_index;
    slot.SeatId = (Req.seat_id >= 1 && Req.seat_id <= HYDRA_MAX_SEATS) ? Req.seat_id : 1;
    slot.Width = Req.width;
    slot.Height = Req.height;
    slot.RefreshHz = refreshHz;
    slot.Flags = Req.flags | HYDRA_VDISP_FLAG_ACTIVE;
    slot.ParentX = Req.parent_x;
    slot.ParentY = Req.parent_y;
    slot.FramesPresented.store(0, std::memory_order_relaxed);

    if ((Req.flags & HYDRA_VDISP_FLAG_CUSTOM_EDID) != 0 && ValidateVesaEdid128(Req.edid)) {
        std::memcpy(slot.Edid, Req.edid, HYDRA_EDID_SIZE);
    } else {
        GenerateVesaEdid14(slot.Edid, Req.connector_index, slot.Width, slot.Height, slot.RefreshHz);
    }

    slot.Active = true;
    if (m_AdapterReady && m_Adapter != nullptr) {
        return CreateAndArriveMonitorLocked(Req.connector_index);
    }

    return STATUS_SUCCESS;
}

NTSTATUS HydraAdapterContext::RemoveMonitor(uint32_t ConnectorIndex)
{
    if (ConnectorIndex >= HYDRA_MAX_VDISPLAYS) {
        return STATUS_INVALID_PARAMETER;
    }

    std::lock_guard<std::mutex> guard(m_Lock);
    return DepartMonitorLocked(ConnectorIndex);
}

NTSTATUS HydraAdapterContext::ApplySplitLayout(const HYDRA_VDISP_SPLIT_REQ& Req)
{
    uint32_t cols = 1;
    uint32_t rows = 1;

    switch (Req.layout) {
    case HYDRA_SPLIT_NONE:
        cols = 0;
        rows = 0;
        break;
    case HYDRA_SPLIT_2X1:
        cols = 2;
        rows = 1;
        break;
    case HYDRA_SPLIT_1X2:
        cols = 1;
        rows = 2;
        break;
    case HYDRA_SPLIT_2X2:
        cols = 2;
        rows = 2;
        break;
    default:
        return STATUS_INVALID_PARAMETER;
    }

    if (cols == 0 || rows == 0) {
        /* Tear down all existing split-tile virtual monitors */
        std::lock_guard<std::mutex> guard(m_Lock);
        for (uint32_t i = 0; i < HYDRA_MAX_VDISPLAYS; ++i) {
            if (m_Slots[i].Active && (m_Slots[i].Flags & HYDRA_VDISP_FLAG_SPLIT_TILE) != 0) {
                (void)DepartMonitorLocked(i);
            }
        }
        return STATUS_SUCCESS;
    }

    uint32_t tileCount = cols * rows;
    if (Req.base_connector + tileCount > HYDRA_MAX_VDISPLAYS) {
        return STATUS_INVALID_PARAMETER;
    }
    if (Req.total_width < 640 || Req.total_height < 480) {
        return STATUS_INVALID_PARAMETER;
    }

    uint32_t tileW = (Req.total_width / cols) & ~1U;  /* Even pixel width for EDID DTD */
    uint32_t tileH = (Req.total_height / rows) & ~1U; /* Even pixel height */
    uint32_t refreshHz = (Req.refresh_hz >= 24 && Req.refresh_hz <= 240) ? Req.refresh_hz : 60;

    std::lock_guard<std::mutex> guard(m_Lock);

    /* Remove previous split tiles before arriving new split geometry */
    for (uint32_t i = 0; i < HYDRA_MAX_VDISPLAYS; ++i) {
        if (m_Slots[i].Active && (m_Slots[i].Flags & HYDRA_VDISP_FLAG_SPLIT_TILE) != 0) {
            (void)DepartMonitorLocked(i);
        }
    }

    NTSTATUS finalStatus = STATUS_SUCCESS;
    uint32_t idx = 0;
    for (uint32_t r = 0; r < rows; ++r) {
        for (uint32_t c = 0; c < cols; ++c) {
            uint32_t conn = Req.base_connector + idx;
            uint32_t seatId = (idx < 4 && Req.seat_ids[idx] >= 1 && Req.seat_ids[idx] <= HYDRA_MAX_SEATS)
                                ? Req.seat_ids[idx]
                                : (idx + 1);

            MonitorSlotState& slot = m_Slots[conn];
            if (slot.Active && slot.MonitorObject != nullptr) {
                (void)DepartMonitorLocked(conn);
            }

            slot.ConnectorIndex = conn;
            slot.SeatId = seatId;
            slot.Width = tileW;
            slot.Height = tileH;
            slot.RefreshHz = refreshHz;
            slot.Flags = Req.flags | HYDRA_VDISP_FLAG_ACTIVE | HYDRA_VDISP_FLAG_SPLIT_TILE;
            slot.ParentX = c * tileW;
            slot.ParentY = r * tileH;
            slot.FramesPresented.store(0, std::memory_order_relaxed);

            GenerateVesaEdid14(slot.Edid, conn, tileW, tileH, refreshHz);
            slot.Active = true;

            if (m_AdapterReady && m_Adapter != nullptr) {
                NTSTATUS st = CreateAndArriveMonitorLocked(conn);
                if (!NT_SUCCESS(st) && NT_SUCCESS(finalStatus)) {
                    finalStatus = st;
                }
            }
            ++idx;
        }
    }

    return finalStatus;
}

void HydraAdapterContext::ListMonitors(HYDRA_VDISP_LIST_RESP& Resp)
{
    std::memset(&Resp, 0, sizeof(Resp));
    Resp.max_connectors = HYDRA_MAX_VDISPLAYS;

    std::lock_guard<std::mutex> guard(m_Lock);
    uint32_t count = 0;
    for (uint32_t i = 0; i < HYDRA_MAX_VDISPLAYS; ++i) {
        const MonitorSlotState& slot = m_Slots[i];
        if (!slot.Active) {
            continue;
        }
        HYDRA_VDISP_INFO& info = Resp.monitors[count++];
        info.connector_index = slot.ConnectorIndex;
        info.seat_id = slot.SeatId;
        info.width = slot.Width;
        info.height = slot.Height;
        info.refresh_hz = slot.RefreshHz;
        info.active = 1;
        info.flags = slot.Flags;
        info.parent_x = slot.ParentX;
        info.parent_y = slot.ParentY;
        info.reserved = 0;
        info.frames_presented = slot.FramesPresented.load(std::memory_order_relaxed);
    }
    Resp.count = count;
}

bool HydraAdapterContext::GetSlotSnapshot(
    uint32_t ConnectorIndex,
    MonitorModeSpec& ModeOut,
    uint8_t (&EdidOut)[HYDRA_EDID_SIZE]
    )
{
    if (ConnectorIndex >= HYDRA_MAX_VDISPLAYS) {
        return false;
    }

    std::lock_guard<std::mutex> guard(m_Lock);
    const MonitorSlotState& slot = m_Slots[ConnectorIndex];
    ModeOut.Width = slot.Width;
    ModeOut.Height = slot.Height;
    ModeOut.RefreshHz = slot.RefreshHz;
    std::memcpy(EdidOut, slot.Edid, HYDRA_EDID_SIZE);
    return slot.Active;
}

std::atomic<uint64_t>* HydraAdapterContext::GetSlotFrameCounter(uint32_t ConnectorIndex)
{
    if (ConnectorIndex >= HYDRA_MAX_VDISPLAYS) {
        return nullptr;
    }
    return &m_Slots[ConnectorIndex].FramesPresented;
}

} // namespace HydraVDisp

_Use_decl_annotations_
NTSTATUS HydraVDispEvtAdapterInitFinished(
    IDDCX_ADAPTER AdapterObject,
    const IDARG_IN_ADAPTER_INIT_FINISHED* pInArgs
    )
{
    auto* wrapper = HydraGetAdapterContextWrapper(AdapterObject);
    if (wrapper != nullptr && wrapper->Context != nullptr) {
        wrapper->Context->OnAdapterInitFinished(pInArgs);
    }
    return STATUS_SUCCESS;
}

_Use_decl_annotations_
NTSTATUS HydraVDispEvtAdapterCommitModes(
    IDDCX_ADAPTER AdapterObject,
    const IDARG_IN_COMMITMODES* pInArgs
    )
{
    UNREFERENCED_PARAMETER(AdapterObject);
    UNREFERENCED_PARAMETER(pInArgs);
    return STATUS_SUCCESS;
}
