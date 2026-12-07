/*++

Module Name:
    control.cpp

Abstract:
    UMDF 2.0 Control Interface (\\.\HydraVDisplay + Device Interface GUID)
    and IOCTL dispatcher (0x820..0x824) for hydra_vdisplay.dll.

--*/

#include "hydra_vdisplay.h"

_Use_decl_annotations_
NTSTATUS HydraVDispSetupControlInterface(
    WDFDEVICE Device
    )
{
    DECLARE_CONST_UNICODE_STRING(dosDeviceName, HYDRA_VDISP_DOS_DEVICE_NAME);

    NTSTATUS status = WdfDeviceCreateDeviceInterface(
        Device,
        &GUID_DEVINTERFACE_HYDRA_VDISPLAY,
        nullptr
        );
    if (!NT_SUCCESS(status)) {
        return status;
    }

    status = WdfDeviceCreateSymbolicLink(Device, &dosDeviceName);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    WDF_IO_QUEUE_CONFIG queueConfig;
    WDF_IO_QUEUE_CONFIG_INIT_DEFAULT_QUEUE(&queueConfig, WdfIoQueueDispatchSequential);
    queueConfig.EvtIoDeviceControl = HydraVDispEvtIoDeviceControl;

    WDFQUEUE queue = nullptr;
    status = WdfIoQueueCreate(Device, &queueConfig, WDF_NO_OBJECT_ATTRIBUTES, &queue);
    return status;
}

_Use_decl_annotations_
VOID HydraVDispEvtIoDeviceControl(
    WDFQUEUE Queue,
    WDFREQUEST Request,
    size_t OutputBufferLength,
    size_t InputBufferLength,
    ULONG IoControlCode
    )
{
    UNREFERENCED_PARAMETER(OutputBufferLength);
    UNREFERENCED_PARAMETER(InputBufferLength);

    WDFDEVICE device = WdfIoQueueGetDevice(Queue);
    auto* wrapper = HydraGetAdapterContextWrapper(device);
    if (wrapper == nullptr || wrapper->Context == nullptr) {
        WdfRequestComplete(Request, STATUS_INVALID_DEVICE_STATE);
        return;
    }

    HydraVDisp::HydraAdapterContext* adapter = wrapper->Context;
    NTSTATUS status = STATUS_INVALID_DEVICE_REQUEST;
    ULONG_PTR bytesReturned = 0;

    switch (IoControlCode) {
    case IOCTL_HYDRA_VDISP_GET_VERSION: {
        PHYDRA_VERSION_INFO outInfo = nullptr;
        status = WdfRequestRetrieveOutputBuffer(
            Request,
            sizeof(HYDRA_VERSION_INFO),
            reinterpret_cast<PVOID*>(&outInfo),
            nullptr
            );
        if (NT_SUCCESS(status)) {
            outInfo->abi_version = HYDRA_IOCTL_ABI_VERSION;
            outInfo->driver_version = HYDRA_DRIVER_VERSION_1_0;
            outInfo->capabilities =
                HYDRA_CAP_VDISP_IDDCX_14 |
                HYDRA_CAP_VDISP_CUSTOM_EDID |
                HYDRA_CAP_VDISP_SPLIT_MODE |
                HYDRA_CAP_VDISP_D3D11_SWAPCHAIN;
            outInfo->reserved = HYDRA_MAX_VDISPLAYS;
            bytesReturned = sizeof(HYDRA_VERSION_INFO);
        }
        break;
    }

    case IOCTL_HYDRA_VDISP_ADD_MONITOR: {
        const HYDRA_VDISP_CREATE_REQ* req = nullptr;
        status = WdfRequestRetrieveInputBuffer(
            Request,
            sizeof(HYDRA_VDISP_CREATE_REQ),
            reinterpret_cast<PVOID*>(&req),
            nullptr
            );
        if (NT_SUCCESS(status)) {
            status = adapter->AddMonitor(*req);
        }
        break;
    }

    case IOCTL_HYDRA_VDISP_REMOVE_MONITOR: {
        const HYDRA_VDISP_REMOVE_REQ* req = nullptr;
        status = WdfRequestRetrieveInputBuffer(
            Request,
            sizeof(HYDRA_VDISP_REMOVE_REQ),
            reinterpret_cast<PVOID*>(&req),
            nullptr
            );
        if (NT_SUCCESS(status)) {
            status = adapter->RemoveMonitor(req->connector_index);
        }
        break;
    }

    case IOCTL_HYDRA_VDISP_SET_SPLIT: {
        const HYDRA_VDISP_SPLIT_REQ* req = nullptr;
        status = WdfRequestRetrieveInputBuffer(
            Request,
            sizeof(HYDRA_VDISP_SPLIT_REQ),
            reinterpret_cast<PVOID*>(&req),
            nullptr
            );
        if (NT_SUCCESS(status)) {
            status = adapter->ApplySplitLayout(*req);
        }
        break;
    }

    case IOCTL_HYDRA_VDISP_LIST: {
        PHYDRA_VDISP_LIST_RESP resp = nullptr;
        status = WdfRequestRetrieveOutputBuffer(
            Request,
            sizeof(HYDRA_VDISP_LIST_RESP),
            reinterpret_cast<PVOID*>(&resp),
            nullptr
            );
        if (NT_SUCCESS(status)) {
            adapter->ListMonitors(*resp);
            bytesReturned = sizeof(HYDRA_VDISP_LIST_RESP);
        }
        break;
    }

    default:
        status = STATUS_INVALID_DEVICE_REQUEST;
        break;
    }

    WdfRequestCompleteWithInformation(Request, status, bytesReturned);
}
