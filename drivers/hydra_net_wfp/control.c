/*++

Module Name:
    control.c

Abstract:
    WDF Control Device (\Device\HydraNetWfp -> \\.\HydraNetWfp) and IOCTL
    dispatcher (0x840..0x843) with admin-only SDDL.

--*/

#include "hydra_net_wfp.h"

#ifdef ALLOC_PRAGMA
#pragma alloc_text(PAGE, HydraNetControlCreateDevice)
#endif

_Use_decl_annotations_
NTSTATUS
HydraNetControlCreateDevice(
    WDFDRIVER Driver,
    PDEVICE_OBJECT* WdmDeviceOut
    )
{
    NTSTATUS status;
    PWDFDEVICE_INIT controlInit = NULL;
    WDFDEVICE controlDevice = NULL;
    WDF_IO_QUEUE_CONFIG queueConfig;
    WDFQUEUE queue = NULL;
    DECLARE_CONST_UNICODE_STRING(ntDeviceName, HYDRA_NET_NT_DEVICE_NAME);
    DECLARE_CONST_UNICODE_STRING(dosDeviceName, HYDRA_NET_DOS_DEVICE_NAME);
    DECLARE_CONST_UNICODE_STRING(sddlString, HYDRA_ADMIN_ONLY_SDDL);

    PAGED_CODE();
    *WdmDeviceOut = NULL;

    controlInit = WdfControlDeviceInitAllocate(Driver, &sddlString);
    if (controlInit == NULL) {
        return STATUS_INSUFFICIENT_RESOURCES;
    }

    WdfDeviceInitSetDeviceType(controlInit, FILE_DEVICE_HYDRA);
    WdfDeviceInitSetIoType(controlInit, WdfDeviceIoBuffered);
    WdfDeviceInitSetExclusive(controlInit, FALSE);

    status = WdfDeviceInitAssignName(controlInit, &ntDeviceName);
    if (!NT_SUCCESS(status)) {
        WdfDeviceInitFree(controlInit);
        return status;
    }

    status = WdfDeviceCreate(&controlInit, WDF_NO_OBJECT_ATTRIBUTES, &controlDevice);
    if (!NT_SUCCESS(status)) {
        if (controlInit != NULL) {
            WdfDeviceInitFree(controlInit);
        }
        return status;
    }

    status = WdfDeviceCreateSymbolicLink(controlDevice, &dosDeviceName);
    if (!NT_SUCCESS(status)) {
        WdfObjectDelete(controlDevice);
        return status;
    }

    WDF_IO_QUEUE_CONFIG_INIT_DEFAULT_QUEUE(&queueConfig, WdfIoQueueDispatchSequential);
    queueConfig.EvtIoDeviceControl = HydraNetControlEvtIoDeviceControl;

    status = WdfIoQueueCreate(controlDevice, &queueConfig, WDF_NO_OBJECT_ATTRIBUTES, &queue);
    if (!NT_SUCCESS(status)) {
        WdfObjectDelete(controlDevice);
        return status;
    }

    WdfControlFinishInitializing(controlDevice);
    g_HydraNet.ControlDevice = controlDevice;
    *WdmDeviceOut = WdfDeviceWdmGetDeviceObject(controlDevice);

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
VOID
HydraNetControlEvtIoDeviceControl(
    WDFQUEUE Queue,
    WDFREQUEST Request,
    size_t OutputBufferLength,
    size_t InputBufferLength,
    ULONG IoControlCode
    )
{
    NTSTATUS status = STATUS_INVALID_DEVICE_REQUEST;
    ULONG_PTR bytesReturned = 0;

    UNREFERENCED_PARAMETER(Queue);
    UNREFERENCED_PARAMETER(OutputBufferLength);
    UNREFERENCED_PARAMETER(InputBufferLength);

    switch (IoControlCode) {
    case IOCTL_HYDRA_NET_GET_VERSION: {
        PHYDRA_VERSION_INFO outInfo = NULL;
        status = WdfRequestRetrieveOutputBuffer(
            Request,
            sizeof(HYDRA_VERSION_INFO),
            (PVOID*)&outInfo,
            NULL
            );
        if (NT_SUCCESS(status)) {
            outInfo->abi_version = HYDRA_IOCTL_ABI_VERSION;
            outInfo->driver_version = HYDRA_DRIVER_VERSION_1_0;
            outInfo->capabilities =
                HYDRA_CAP_NET_BIND_REDIRECT_V4 |
                HYDRA_CAP_NET_CONN_REDIRECT_V4 |
                HYDRA_CAP_NET_APP_RULES |
                HYDRA_CAP_NET_FOLDER_RULES |
                HYDRA_CAP_NET_SAFEMODE_BYPASS;
            outInfo->reserved = (uint32_t)InterlockedCompareExchange(&g_HydraNet.CalloutsRegistered, 0, 0);
            bytesReturned = sizeof(HYDRA_VERSION_INFO);
        }
        break;
    }

    case IOCTL_HYDRA_NET_SET_RULES: {
        const HYDRA_NET_RULES_TABLE* inTable = NULL;
        size_t actualLen = 0;
        status = WdfRequestRetrieveInputBuffer(
            Request,
            sizeof(HYDRA_NET_RULES_TABLE),
            (PVOID*)&inTable,
            &actualLen
            );
        if (NT_SUCCESS(status)) {
            status = HydraNetRulesReplace(inTable, actualLen);
        }
        break;
    }

    case IOCTL_HYDRA_NET_CLEAR_RULES:
        HydraNetRulesClear();
        status = STATUS_SUCCESS;
        break;

    case IOCTL_HYDRA_NET_GET_STATS: {
        PHYDRA_NET_STATS outStats = NULL;
        status = WdfRequestRetrieveOutputBuffer(
            Request,
            sizeof(HYDRA_NET_STATS),
            (PVOID*)&outStats,
            NULL
            );
        if (NT_SUCCESS(status)) {
            HydraNetSnapshotStats(outStats);
            bytesReturned = sizeof(HYDRA_NET_STATS);
        }
        break;
    }

    default:
        status = STATUS_INVALID_DEVICE_REQUEST;
        break;
    }

    WdfRequestCompleteWithInformation(Request, status, bytesReturned);
}
