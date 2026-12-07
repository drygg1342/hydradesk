/*++

Module Name:
    monitor.cpp

Abstract:
    IddCx 1.4 Monitor callbacks: EDID description parsing, default mode
    enumeration, target mode queries, and swapchain lifecycle binding.

--*/

#include "hydra_vdisplay.h"

namespace HydraVDisp {

static const MonitorModeSpec kStandardFallbackModes[] = {
    { 1920, 1080, 60 },
    { 1600,  900, 60 },
    { 1280,  720, 60 },
    {  960, 1080, 60 },
    { 1920,  540, 60 },
    {  960,  540, 60 },
    { 1024,  768, 60 },
    {  800,  600, 60 }
};

HydraMonitorContext::HydraMonitorContext(
    IDDCX_MONITOR Monitor,
    HydraAdapterContext* Adapter,
    uint32_t ConnectorIndex
    )
    : m_Monitor(Monitor)
    , m_Adapter(Adapter)
    , m_ConnectorIndex(ConnectorIndex)
{
}

HydraMonitorContext::~HydraMonitorContext()
{
    UnassignSwapChain();
}

void HydraMonitorContext::AssignSwapChain(
    IDDCX_SWAPCHAIN SwapChain,
    LUID RenderAdapter,
    HANDLE NewFrameEvent
    )
{
    std::lock_guard<std::mutex> guard(m_SwapChainLock);
    m_ProcessingThread.reset();

    auto d3dDevice = std::make_shared<Direct3DDevice>(RenderAdapter);
    if (FAILED(d3dDevice->Init())) {
        WdfObjectDelete(SwapChain);
        return;
    }

    std::atomic<uint64_t>* counter = (m_Adapter != nullptr)
        ? m_Adapter->GetSlotFrameCounter(m_ConnectorIndex)
        : nullptr;

    m_ProcessingThread = std::make_unique<SwapChainProcessor>(
        SwapChain,
        std::move(d3dDevice),
        NewFrameEvent,
        counter
        );
}

void HydraMonitorContext::UnassignSwapChain()
{
    std::lock_guard<std::mutex> guard(m_SwapChainLock);
    m_ProcessingThread.reset();
}

} // namespace HydraVDisp

_Use_decl_annotations_
VOID HydraVDispEvtMonitorCleanup(
    WDFOBJECT Object
    )
{
    auto* wrapper = HydraGetMonitorContextWrapper(Object);
    if (wrapper != nullptr) {
        wrapper->Cleanup();
    }
}

_Use_decl_annotations_
NTSTATUS HydraVDispEvtParseMonitorDescription(
    const IDARG_IN_PARSEMONITORDESCRIPTION* pInArgs,
    IDARG_OUT_PARSEMONITORDESCRIPTION* pOutArgs
    )
{
    if (pInArgs == nullptr || pOutArgs == nullptr) {
        return STATUS_INVALID_PARAMETER;
    }

    HydraVDisp::MonitorModeSpec preferred{ 1920, 1080, 60 };
    if (pInArgs->MonitorDescription.Type == IDDCX_MONITOR_DESCRIPTION_TYPE_EDID &&
        pInArgs->MonitorDescription.DataSize >= HYDRA_EDID_SIZE &&
        pInArgs->MonitorDescription.pData != nullptr) {
        const auto* edid = static_cast<const uint8_t*>(pInArgs->MonitorDescription.pData);
        (void)HydraVDisp::ParsePreferredModeFromEdid(edid, preferred);
    }

    pOutArgs->MonitorModeBufferOutputCount = 1;
    if (pInArgs->MonitorModeBufferInputCount == 0) {
        return STATUS_BUFFER_TOO_SMALL;
    }

    HydraVDisp::FillMonitorMode(
        pInArgs->pMonitorModes[0],
        preferred.Width,
        preferred.Height,
        preferred.RefreshHz,
        IDDCX_MONITOR_MODE_ORIGIN_MONITORDESCRIPTION
        );
    pOutArgs->PreferredMonitorModeIdx = 0;

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
NTSTATUS HydraVDispEvtMonitorGetDefaultModes(
    IDDCX_MONITOR MonitorObject,
    const IDARG_IN_GETDEFAULTDESCRIPTIONMODES* pInArgs,
    IDARG_OUT_GETDEFAULTDESCRIPTIONMODES* pOutArgs
    )
{
    auto* wrapper = HydraGetMonitorContextWrapper(MonitorObject);
    HydraVDisp::MonitorModeSpec primary{ 1920, 1080, 60 };
    uint8_t edidCopy[HYDRA_EDID_SIZE]{};

    if (wrapper != nullptr && wrapper->Context != nullptr && wrapper->Context->GetAdapter() != nullptr) {
        (void)wrapper->Context->GetAdapter()->GetSlotSnapshot(
            wrapper->Context->GetConnectorIndex(),
            primary,
            edidCopy
            );
    }

    std::vector<HydraVDisp::MonitorModeSpec> modes;
    modes.push_back(primary);
    for (const auto& m : HydraVDisp::kStandardFallbackModes) {
        if (m.Width != primary.Width || m.Height != primary.Height || m.RefreshHz != primary.RefreshHz) {
            modes.push_back(m);
        }
    }

    pOutArgs->DefaultMonitorModeBufferOutputCount = static_cast<UINT>(modes.size());
    pOutArgs->PreferredMonitorModeIdx = 0;

    if (pInArgs->DefaultMonitorModeBufferInputCount == 0) {
        return STATUS_BUFFER_TOO_SMALL;
    }

    UINT toCopy = static_cast<UINT>(modes.size());
    if (toCopy > pInArgs->DefaultMonitorModeBufferInputCount) {
        toCopy = pInArgs->DefaultMonitorModeBufferInputCount;
    }

    for (UINT i = 0; i < toCopy; ++i) {
        HydraVDisp::FillMonitorMode(
            pInArgs->pDefaultMonitorModes[i],
            modes[i].Width,
            modes[i].Height,
            modes[i].RefreshHz,
            IDDCX_MONITOR_MODE_ORIGIN_DRIVER
            );
    }

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
NTSTATUS HydraVDispEvtMonitorQueryTargetModes(
    IDDCX_MONITOR MonitorObject,
    const IDARG_IN_QUERYTARGETMODES* pInArgs,
    IDARG_OUT_QUERYTARGETMODES* pOutArgs
    )
{
    auto* wrapper = HydraGetMonitorContextWrapper(MonitorObject);
    HydraVDisp::MonitorModeSpec primary{ 1920, 1080, 60 };
    uint8_t edidCopy[HYDRA_EDID_SIZE]{};

    if (wrapper != nullptr && wrapper->Context != nullptr && wrapper->Context->GetAdapter() != nullptr) {
        (void)wrapper->Context->GetAdapter()->GetSlotSnapshot(
            wrapper->Context->GetConnectorIndex(),
            primary,
            edidCopy
            );
    }

    std::vector<HydraVDisp::MonitorModeSpec> modes;
    modes.push_back(primary);
    for (const auto& m : HydraVDisp::kStandardFallbackModes) {
        if (m.Width != primary.Width || m.Height != primary.Height || m.RefreshHz != primary.RefreshHz) {
            modes.push_back(m);
        }
    }

    pOutArgs->TargetModeBufferOutputCount = static_cast<UINT>(modes.size());
    if (pInArgs->TargetModeBufferInputCount == 0) {
        return STATUS_BUFFER_TOO_SMALL;
    }

    UINT toCopy = static_cast<UINT>(modes.size());
    if (toCopy > pInArgs->TargetModeBufferInputCount) {
        toCopy = pInArgs->TargetModeBufferInputCount;
    }

    for (UINT i = 0; i < toCopy; ++i) {
        HydraVDisp::FillTargetMode(
            pInArgs->pTargetModes[i],
            modes[i].Width,
            modes[i].Height,
            modes[i].RefreshHz
            );
    }

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
NTSTATUS HydraVDispEvtMonitorAssignSwapChain(
    IDDCX_MONITOR MonitorObject,
    const IDARG_IN_SETSWAPCHAIN* pInArgs
    )
{
    auto* wrapper = HydraGetMonitorContextWrapper(MonitorObject);
    if (wrapper == nullptr || wrapper->Context == nullptr || pInArgs == nullptr) {
        return STATUS_INVALID_PARAMETER;
    }

    wrapper->Context->AssignSwapChain(
        pInArgs->hSwapChain,
        pInArgs->RenderAdapterLuid,
        pInArgs->hNextSurfaceAvailable
        );
    return STATUS_SUCCESS;
}

_Use_decl_annotations_
NTSTATUS HydraVDispEvtMonitorUnassignSwapChain(
    IDDCX_MONITOR MonitorObject
    )
{
    auto* wrapper = HydraGetMonitorContextWrapper(MonitorObject);
    if (wrapper != nullptr && wrapper->Context != nullptr) {
        wrapper->Context->UnassignSwapChain();
    }
    return STATUS_SUCCESS;
}
