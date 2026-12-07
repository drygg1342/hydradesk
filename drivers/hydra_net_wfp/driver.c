/*++

Module Name:
    driver.c

Abstract:
    DriverEntry and unload lifecycle for hydra_net_wfp.sys (WFP ALE
    Bind/Connect Redirect v4 Callout Driver). Supports automatic Safe Mode
    boot bypass (*InitSafeBootMode > 0).

--*/

#include "hydra_net_wfp.h"

HYDRA_NET_GLOBAL g_HydraNet;

#ifdef ALLOC_PRAGMA
#pragma alloc_text(INIT, DriverEntry)
#pragma alloc_text(PAGE, HydraNetEvtDriverUnload)
#endif

_Use_decl_annotations_
NTSTATUS
DriverEntry(
    PDRIVER_OBJECT DriverObject,
    PUNICODE_STRING RegistryPath
    )
{
    NTSTATUS status;
    WDF_DRIVER_CONFIG config;
    WDFDRIVER driver = NULL;
    PDEVICE_OBJECT wdmDevice = NULL;

    ExInitializeDriverRuntime(DrvRtPoolNxOptIn);
    RtlZeroMemory(&g_HydraNet, sizeof(g_HydraNet));

    if (InitSafeBootMode != NULL && *InitSafeBootMode > 0) {
        g_HydraNet.SafeModeBypass = TRUE;
        KdPrint(("HydraNetWfp: Safe Mode detected (%lu); bypassing WFP registration.\n",
                 *InitSafeBootMode));
    }

    WDF_DRIVER_CONFIG_INIT(&config, WDF_NO_EVENT_CALLBACK);
    config.DriverInitFlags |= WdfDriverInitNonPnpDriver;
    config.EvtDriverUnload = HydraNetEvtDriverUnload;
    config.DriverPoolTag = HYDRA_NET_POOL_TAG;

    status = WdfDriverCreate(
        DriverObject,
        RegistryPath,
        WDF_NO_OBJECT_ATTRIBUTES,
        &config,
        &driver
        );
    if (!NT_SUCCESS(status)) {
        KdPrint(("HydraNetWfp: WdfDriverCreate failed 0x%08X\n", status));
        return status;
    }

    g_HydraNet.Driver = driver;
    HydraNetRulesInit();

    status = HydraNetControlCreateDevice(driver, &wdmDevice);
    if (!NT_SUCCESS(status)) {
        KdPrint(("HydraNetWfp: HydraNetControlCreateDevice failed 0x%08X\n", status));
        return status;
    }

    g_HydraNet.WdmDeviceObject = wdmDevice;

    if (!g_HydraNet.SafeModeBypass) {
        status = HydraWfpInitialize(wdmDevice);
        if (!NT_SUCCESS(status)) {
            KdPrint(("HydraNetWfp: HydraWfpInitialize failed 0x%08X\n", status));
            return status;
        }
    }

    KdPrint(("HydraNetWfp: Loaded successfully (ABI 0x%08X, SafeModeBypass=%u).\n",
             HYDRA_IOCTL_ABI_VERSION,
             (ULONG)g_HydraNet.SafeModeBypass));

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
VOID
HydraNetEvtDriverUnload(
    WDFDRIVER Driver
    )
{
    UNREFERENCED_PARAMETER(Driver);
    PAGED_CODE();

    HydraWfpCleanup();
    HydraNetRulesClear();
    KdPrint(("HydraNetWfp: Unloaded cleanly.\n"));
}
