/*++

Module Name:
    hydra_vdisplay.h

Abstract:
    Internal declarations for the HydraDesk Control UMDF 2.0 + IddCx 1.4
    Indirect Display Driver (hydra_vdisplay.dll).

--*/

#ifndef HYDRA_VDISPLAY_H
#define HYDRA_VDISPLAY_H

#pragma once

#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <windows.h>
#include <wdf.h>
#include <iddcx.h>
#include <d3d11_2.h>
#include <dxgi1_4.h>
#include <wrl.h>
#include <avrt.h>

#include <array>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>

#include "../common/hydra_ioctl.h"

/* Device interface GUID: {A57E0002-7D14-4C3B-9E82-200000000002} */
DEFINE_GUID(
    GUID_DEVINTERFACE_HYDRA_VDISPLAY,
    0xa57e0002, 0x7d14, 0x4c3b,
    0x9e, 0x82, 0x20, 0x00, 0x00, 0x00, 0x00, 0x02
    );

namespace HydraVDisp {

struct MonitorModeSpec {
    uint32_t Width;
    uint32_t Height;
    uint32_t RefreshHz;
};

/* EDID 1.4 helpers (edid.cpp) */
void GenerateVesaEdid14(
    uint8_t (&EdidOut)[HYDRA_EDID_SIZE],
    uint32_t ConnectorIndex,
    uint32_t Width,
    uint32_t Height,
    uint32_t RefreshHz
    );

bool ValidateVesaEdid128(const uint8_t Edid[HYDRA_EDID_SIZE]);

bool ParsePreferredModeFromEdid(
    const uint8_t Edid[HYDRA_EDID_SIZE],
    MonitorModeSpec& ModeOut
    );

void FillTargetMode(
    IDDCX_TARGET_MODE& TargetMode,
    uint32_t Width,
    uint32_t Height,
    uint32_t RefreshHz
    );

void FillMonitorMode(
    IDDCX_MONITOR_MODE& MonitorMode,
    uint32_t Width,
    uint32_t Height,
    uint32_t RefreshHz,
    IDDCX_MONITOR_MODE_ORIGIN Origin
    );

/* D3D11 / DXGI device wrapper for IddCx swapchain processing (swapchain.cpp) */
class Direct3DDevice {
public:
    explicit Direct3DDevice(LUID AdapterLuid);
    Direct3DDevice();
    HRESULT Init();

    LUID AdapterLuid{};
    Microsoft::WRL::ComPtr<IDXGIFactory5> DxgiFactory;
    Microsoft::WRL::ComPtr<IDXGIAdapter1> Adapter;
    Microsoft::WRL::ComPtr<ID3D11Device> Device;
    Microsoft::WRL::ComPtr<ID3D11DeviceContext> DeviceContext;
};

/* Background D3D11 swapchain frame acquisition loop (swapchain.cpp) */
class SwapChainProcessor {
public:
    SwapChainProcessor(
        IDDCX_SWAPCHAIN hSwapChain,
        std::shared_ptr<Direct3DDevice> Device,
        HANDLE NewFrameEvent,
        std::atomic<uint64_t>* FrameCounter
        );
    ~SwapChainProcessor();

    SwapChainProcessor(const SwapChainProcessor&) = delete;
    SwapChainProcessor& operator=(const SwapChainProcessor&) = delete;

private:
    void Run();
    void RunCore();

    IDDCX_SWAPCHAIN m_hSwapChain;
    std::shared_ptr<Direct3DDevice> m_Device;
    HANDLE m_hAvailableBufferEvent;
    HANDLE m_hTerminateEvent;
    std::atomic<uint64_t>* m_FrameCounter;
    std::thread m_Thread;
};

class HydraAdapterContext;

struct MonitorSlotState {
    bool Active{false};
    uint32_t ConnectorIndex{0};
    uint32_t SeatId{1};
    uint32_t Width{1920};
    uint32_t Height{1080};
    uint32_t RefreshHz{60};
    uint32_t Flags{0};
    uint32_t ParentX{0};
    uint32_t ParentY{0};
    uint8_t Edid[HYDRA_EDID_SIZE]{};
    IDDCX_MONITOR MonitorObject{nullptr};
    std::atomic<uint64_t> FramesPresented{0};
};

/* Per-IDDCX_MONITOR WDF context (monitor.cpp) */
class HydraMonitorContext {
public:
    HydraMonitorContext(IDDCX_MONITOR Monitor, HydraAdapterContext* Adapter, uint32_t ConnectorIndex);
    ~HydraMonitorContext();

    void AssignSwapChain(IDDCX_SWAPCHAIN SwapChain, LUID RenderAdapter, HANDLE NewFrameEvent);
    void UnassignSwapChain();

    IDDCX_MONITOR GetMonitor() const { return m_Monitor; }
    HydraAdapterContext* GetAdapter() const { return m_Adapter; }
    uint32_t GetConnectorIndex() const { return m_ConnectorIndex; }

private:
    IDDCX_MONITOR m_Monitor;
    HydraAdapterContext* m_Adapter;
    uint32_t m_ConnectorIndex;
    std::mutex m_SwapChainLock;
    std::unique_ptr<SwapChainProcessor> m_ProcessingThread;
};

/* Per-WDFDEVICE / IDDCX_ADAPTER context (adapter.cpp) */
class HydraAdapterContext {
public:
    explicit HydraAdapterContext(WDFDEVICE Device);
    ~HydraAdapterContext();

    NTSTATUS InitAdapter();
    void OnAdapterInitFinished(const IDARG_IN_ADAPTER_INIT_FINISHED* Args);

    NTSTATUS AddMonitor(const HYDRA_VDISP_CREATE_REQ& Req);
    NTSTATUS RemoveMonitor(uint32_t ConnectorIndex);
    NTSTATUS ApplySplitLayout(const HYDRA_VDISP_SPLIT_REQ& Req);
    void ListMonitors(HYDRA_VDISP_LIST_RESP& Resp);

    bool GetSlotSnapshot(uint32_t ConnectorIndex, MonitorModeSpec& ModeOut, uint8_t (&EdidOut)[HYDRA_EDID_SIZE]);
    std::atomic<uint64_t>* GetSlotFrameCounter(uint32_t ConnectorIndex);

    WDFDEVICE GetWdfDevice() const { return m_WdfDevice; }
    IDDCX_ADAPTER GetAdapter() const { return m_Adapter; }

private:
    NTSTATUS CreateAndArriveMonitorLocked(uint32_t ConnectorIndex);
    NTSTATUS DepartMonitorLocked(uint32_t ConnectorIndex);

    WDFDEVICE m_WdfDevice;
    IDDCX_ADAPTER m_Adapter{nullptr};
    bool m_AdapterReady{false};
    std::mutex m_Lock;
    std::array<MonitorSlotState, HYDRA_MAX_VDISPLAYS> m_Slots;
};

struct WdfAdapterContextWrapper {
    HydraAdapterContext* Context;
    void Cleanup() {
        delete Context;
        Context = nullptr;
    }
};

struct WdfMonitorContextWrapper {
    HydraMonitorContext* Context;
    void Cleanup() {
        delete Context;
        Context = nullptr;
    }
};

} // namespace HydraVDisp

WDF_DECLARE_CONTEXT_TYPE_WITH_NAME(HydraVDisp::WdfAdapterContextWrapper, HydraGetAdapterContextWrapper)
WDF_DECLARE_CONTEXT_TYPE_WITH_NAME(HydraVDisp::WdfMonitorContextWrapper, HydraGetMonitorContextWrapper)

/* driver.cpp */
extern "C" DRIVER_INITIALIZE DriverEntry;
EVT_WDF_DRIVER_DEVICE_ADD HydraVDispEvtDeviceAdd;
EVT_WDF_DEVICE_D0_ENTRY HydraVDispEvtDeviceD0Entry;
EVT_WDF_OBJECT_CONTEXT_CLEANUP HydraVDispEvtDeviceCleanup;

/* adapter.cpp */
EVT_IDD_CX_ADAPTER_INIT_FINISHED HydraVDispEvtAdapterInitFinished;
EVT_IDD_CX_ADAPTER_COMMIT_MODES HydraVDispEvtAdapterCommitModes;

/* monitor.cpp */
EVT_WDF_OBJECT_CONTEXT_CLEANUP HydraVDispEvtMonitorCleanup;
EVT_IDD_CX_PARSE_MONITOR_DESCRIPTION HydraVDispEvtParseMonitorDescription;
EVT_IDD_CX_MONITOR_GET_DEFAULT_DESCRIPTION_MODES HydraVDispEvtMonitorGetDefaultModes;
EVT_IDD_CX_MONITOR_QUERY_TARGET_MODES HydraVDispEvtMonitorQueryTargetModes;
EVT_IDD_CX_MONITOR_ASSIGN_SWAPCHAIN HydraVDispEvtMonitorAssignSwapChain;
EVT_IDD_CX_MONITOR_UNASSIGN_SWAPCHAIN HydraVDispEvtMonitorUnassignSwapChain;

/* control.cpp */
NTSTATUS HydraVDispSetupControlInterface(WDFDEVICE Device);
EVT_WDF_IO_QUEUE_IO_DEVICE_CONTROL HydraVDispEvtIoDeviceControl;

#endif /* HYDRA_VDISPLAY_H */
