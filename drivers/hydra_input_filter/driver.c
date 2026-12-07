/*++

Module Name:
    driver.c

Abstract:
    DriverEntry and unload lifecycle for hydra_input_filter.sys (KMDF 1.15).
    Implements automatic Safe Mode boot bypass (*InitSafeBootMode > 0) so
    Windows recovery always boots with untouched keyboard/mouse stacks.

--*/

#include "hydra_input_filter.h"

HYDRA_INPUT_GLOBAL g_HydraInput;

#ifdef ALLOC_PRAGMA
#pragma alloc_text(INIT, DriverEntry)
#pragma alloc_text(PAGE, HydraInputEvtDriverUnload)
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

    RtlZeroMemory(&g_HydraInput, sizeof(g_HydraInput));

    /*
     * Safe Mode recovery bypass:
     * When Windows boots into Safe Mode (MINIMAL, NETWORK, or DSREPAIR),
     * bypass all input interception and routing while keeping the PnP filter
     * stack healthy and the control device queryable.
     */
    if (InitSafeBootMode != NULL && *InitSafeBootMode > 0) {
        g_HydraInput.SafeModeBypass = TRUE;
        g_HydraInput.Stats.safe_mode_bypass = 1;
        KdPrint(("HydraInputFilter: Safe Mode detected (%lu); enabling transparent bypass.\n",
                 *InitSafeBootMode));
    }

    WDF_DRIVER_CONFIG_INIT(&config, HydraFilterEvtDeviceAdd);
    config.EvtDriverUnload = HydraInputEvtDriverUnload;
    config.DriverPoolTag = HYDRA_INPUT_POOL_TAG;

    status = WdfDriverCreate(
        DriverObject,
        RegistryPath,
        WDF_NO_OBJECT_ATTRIBUTES,
        &config,
        &driver
        );
    if (!NT_SUCCESS(status)) {
        KdPrint(("HydraInputFilter: WdfDriverCreate failed 0x%08X\n", status));
        return status;
    }

    g_HydraInput.Driver = driver;

    status = HydraRoutingInit(driver);
    if (!NT_SUCCESS(status)) {
        KdPrint(("HydraInputFilter: HydraRoutingInit failed 0x%08X\n", status));
        return status;
    }

    status = HydraDeskCreateDevice(driver);
    if (!NT_SUCCESS(status)) {
        KdPrint(("HydraInputFilter: HydraDeskCreateDevice failed 0x%08X\n", status));
        HydraRoutingCleanup();
        return status;
    }

    KdPrint(("HydraInputFilter: Loaded successfully (ABI 0x%08X, SafeModeBypass=%u).\n",
             HYDRA_IOCTL_ABI_VERSION,
             (ULONG)g_HydraInput.SafeModeBypass));

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
VOID
HydraInputEvtDriverUnload(
    WDFDRIVER Driver
    )
{
    UNREFERENCED_PARAMETER(Driver);
    PAGED_CODE();

    HydraRoutingCleanup();
    KdPrint(("HydraInputFilter: Unloaded cleanly.\n"));
}
