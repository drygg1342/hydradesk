/*++

Module Name:
    driver.cpp

Abstract:
    UMDF 2.0 + IddCx 1.4 Indirect Display Driver entry point and PnP
    device creation for hydra_vdisplay.dll.

--*/

#include "hydra_vdisplay.h"

extern "C" BOOL WINAPI DllMain(
    _In_ HINSTANCE Instance,
    _In_ DWORD Reason,
    _In_opt_ LPVOID Reserved
    )
{
    UNREFERENCED_PARAMETER(Instance);
    UNREFERENCED_PARAMETER(Reserved);

    if (Reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(Instance);
    }
    return TRUE;
}

_Use_decl_annotations_
extern "C" NTSTATUS DriverEntry(
    PDRIVER_OBJECT DriverObject,
    PUNICODE_STRING RegistryPath
    )
{
    WDF_DRIVER_CONFIG config;
    WDF_DRIVER_CONFIG_INIT(&config, HydraVDispEvtDeviceAdd);

    NTSTATUS status = WdfDriverCreate(
        DriverObject,
        RegistryPath,
        WDF_NO_OBJECT_ATTRIBUTES,
        &config,
        WDF_NO_HANDLE
        );
    return status;
}

_Use_decl_annotations_
NTSTATUS HydraVDispEvtDeviceAdd(
    WDFDRIVER Driver,
    PWDFDEVICE_INIT DeviceInit
    )
{
    UNREFERENCED_PARAMETER(Driver);

    WDF_PNPPOWER_EVENT_CALLBACKS pnpCallbacks;
    WDF_PNPPOWER_EVENT_CALLBACKS_INIT(&pnpCallbacks);
    pnpCallbacks.EvtDeviceD0Entry = HydraVDispEvtDeviceD0Entry;
    WdfDeviceInitSetPnpPowerEventCallbacks(DeviceInit, &pnpCallbacks);

    IDDCX_CLIENT_CONFIG iddConfig;
    IDDCX_CLIENT_CONFIG_INIT(&iddConfig);

    iddConfig.EvtIddCxAdapterInitFinished = HydraVDispEvtAdapterInitFinished;
    iddConfig.EvtIddCxParseMonitorDescription = HydraVDispEvtParseMonitorDescription;
    iddConfig.EvtIddCxMonitorGetDefaultDescriptionModes = HydraVDispEvtMonitorGetDefaultModes;
    iddConfig.EvtIddCxMonitorQueryModes = HydraVDispEvtMonitorQueryTargetModes;
    iddConfig.EvtIddCxAdapterCommitModes = HydraVDispEvtAdapterCommitModes;
    iddConfig.EvtIddCxMonitorAssignSwapChain = HydraVDispEvtMonitorAssignSwapChain;
    iddConfig.EvtIddCxMonitorUnassignSwapChain = HydraVDispEvtMonitorUnassignSwapChain;

    NTSTATUS status = IddCxDeviceInitConfig(DeviceInit, &iddConfig);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    WDF_OBJECT_ATTRIBUTES attrs;
    WDF_OBJECT_ATTRIBUTES_INIT_CONTEXT_TYPE(&attrs, HydraVDisp::WdfAdapterContextWrapper);
    attrs.EvtCleanupCallback = HydraVDispEvtDeviceCleanup;

    WDFDEVICE device = nullptr;
    status = WdfDeviceCreate(&DeviceInit, &attrs, &device);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    status = IddCxDeviceInitialize(device);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    auto* wrapper = HydraGetAdapterContextWrapper(device);
    wrapper->Context = new (std::nothrow) HydraVDisp::HydraAdapterContext(device);
    if (wrapper->Context == nullptr) {
        return STATUS_INSUFFICIENT_RESOURCES;
    }

    status = HydraVDispSetupControlInterface(device);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
NTSTATUS HydraVDispEvtDeviceD0Entry(
    WDFDEVICE Device,
    WDF_POWER_DEVICE_STATE PreviousState
    )
{
    UNREFERENCED_PARAMETER(PreviousState);

    auto* wrapper = HydraGetAdapterContextWrapper(Device);
    if (wrapper == nullptr || wrapper->Context == nullptr) {
        return STATUS_INVALID_DEVICE_STATE;
    }

    return wrapper->Context->InitAdapter();
}

_Use_decl_annotations_
VOID HydraVDispEvtDeviceCleanup(
    WDFOBJECT Object
    )
{
    auto* wrapper = HydraGetAdapterContextWrapper(Object);
    if (wrapper != nullptr) {
        wrapper->Cleanup();
    }
}
