/*++

Module Name:
    control.c

Abstract:
    WDF Control Device (\Device\HydraInputFilter -> \\.\HydraInputFilter)
    handling user-mode service IOCTLs 0x800..0x805 with admin-only SDDL.

--*/

#include "hydra_input_filter.h"

#ifdef ALLOC_PRAGMA
#pragma alloc_text(PAGE, HydraDeskCreateDevice)
#endif

_Use_decl_annotations_
NTSTATUS
HydraDeskCreateDevice(
    WDFDRIVER Driver
    )
{
    NTSTATUS status;
    PWDFDEVICE_INIT controlInit = NULL;
    WDFDEVICE controlDevice = NULL;
    WDF_IO_QUEUE_CONFIG queueConfig;
    WDFQUEUE queue = NULL;
    DECLARE_CONST_UNICODE_STRING(ntDeviceName, HYDRA_INPUT_NT_DEVICE_NAME);
    DECLARE_CONST_UNICODE_STRING(dosDeviceName, HYDRA_INPUT_DOS_DEVICE_NAME);
    DECLARE_CONST_UNICODE_STRING(sddlString, HYDRA_ADMIN_ONLY_SDDL);

    PAGED_CODE();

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
    queueConfig.EvtIoDeviceControl = HydraDeskEvtIoDeviceControl;

    status = WdfIoQueueCreate(controlDevice, &queueConfig, WDF_NO_OBJECT_ATTRIBUTES, &queue);
    if (!NT_SUCCESS(status)) {
        WdfObjectDelete(controlDevice);
        return status;
    }

    WdfControlFinishInitializing(controlDevice);
    g_HydraInput.ControlDevice = controlDevice;

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
VOID
HydraDeskEvtIoDeviceControl(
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

    switch (IoControlCode) {
    case IOCTL_HYDRA_INPUT_GET_VERSION: {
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
                HYDRA_CAP_INPUT_KBD_FILTER |
                HYDRA_CAP_INPUT_MOU_FILTER |
                HYDRA_CAP_INPUT_HOTKEY_SWITCH |
                HYDRA_CAP_INPUT_SEAT_LOCK |
                HYDRA_CAP_INPUT_TELEMETRY |
                HYDRA_CAP_INPUT_SAFEMODE_BYPASS;
            outInfo->reserved = g_HydraInput.SafeModeBypass ? 1UL : 0UL;
            bytesReturned = sizeof(HYDRA_VERSION_INFO);
        }
        break;
    }

    case IOCTL_HYDRA_INPUT_SET_ROUTES: {
        const HYDRA_INPUT_ROUTE_TABLE* inTable = NULL;
        size_t actualLen = 0;
        status = WdfRequestRetrieveInputBuffer(
            Request,
            FIELD_OFFSET(HYDRA_INPUT_ROUTE_TABLE, entries),
            (PVOID*)&inTable,
            &actualLen
            );
        if (NT_SUCCESS(status)) {
            status = HydraRoutingReplaceTable(inTable, actualLen);
        }
        break;
    }

    case IOCTL_HYDRA_INPUT_GET_STATS: {
        PHYDRA_INPUT_STATS outStats = NULL;
        status = WdfRequestRetrieveOutputBuffer(
            Request,
            sizeof(HYDRA_INPUT_STATS),
            (PVOID*)&outStats,
            NULL
            );
        if (NT_SUCCESS(status)) {
            HydraRoutingSnapshotStats(outStats);
            bytesReturned = sizeof(HYDRA_INPUT_STATS);
        }
        break;
    }

    case IOCTL_HYDRA_INPUT_LOCK_SEAT: {
        const HYDRA_SEAT_LOCK_REQ* req = NULL;
        status = WdfRequestRetrieveInputBuffer(
            Request,
            sizeof(HYDRA_SEAT_LOCK_REQ),
            (PVOID*)&req,
            NULL
            );
        if (NT_SUCCESS(status)) {
            status = HydraRoutingSetSeatLock(req->seat_id, (req->locked != 0));
        }
        break;
    }

    case IOCTL_HYDRA_INPUT_POLL_EVENTS: {
        PHYDRA_INPUT_EVENT_BATCH outBatch = NULL;
        status = WdfRequestRetrieveOutputBuffer(
            Request,
            sizeof(HYDRA_INPUT_EVENT_BATCH),
            (PVOID*)&outBatch,
            NULL
            );
        if (NT_SUCCESS(status)) {
            HydraRoutingDrainEvents(outBatch);
            bytesReturned = sizeof(HYDRA_INPUT_EVENT_BATCH);
        }
        break;
    }

    case IOCTL_HYDRA_INPUT_SET_HOTKEY: {
        const HYDRA_HOTKEY_CONFIG* cfg = NULL;
        status = WdfRequestRetrieveInputBuffer(
            Request,
            sizeof(HYDRA_HOTKEY_CONFIG),
            (PVOID*)&cfg,
            NULL
            );
        if (NT_SUCCESS(status)) {
            status = HydraRoutingSetHotkey(cfg);
        }
        break;
    }

    default:
        UNREFERENCED_PARAMETER(InputBufferLength);
        UNREFERENCED_PARAMETER(OutputBufferLength);
        status = STATUS_INVALID_DEVICE_REQUEST;
        break;
    }

    WdfRequestCompleteWithInformation(Request, status, bytesReturned);
}
