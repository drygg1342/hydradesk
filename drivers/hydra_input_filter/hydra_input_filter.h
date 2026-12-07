/*++

Module Name:
    hydra_input_filter.h

Abstract:
    Internal definitions for the HydraDesk Control KMDF 1.15 Input Upper Filter
    Driver (hydra_input_filter.sys) attaching above kbdclass and mouclass.

--*/

#ifndef HYDRA_INPUT_FILTER_H
#define HYDRA_INPUT_FILTER_H

#pragma once

#include <ntddk.h>
#include <wdf.h>
#include <wdmsec.h>
#include <ntddkbd.h>
#include <ntddmou.h>
#include <kbdmou.h>
#include <ntstrsafe.h>

#include "../common/hydra_ioctl.h"

#define HYDRA_INPUT_POOL_TAG            'nIsA'
#define HYDRA_SCAN_CODE_CTRL            0x1D
#define HYDRA_SCAN_CODE_LSHIFT          0x2A
#define HYDRA_SCAN_CODE_RSHIFT          0x36
#define HYDRA_SCAN_CODE_ALT             0x38
#define HYDRA_SCAN_CODE_LWIN            0x5B
#define HYDRA_SCAN_CODE_RWIN            0x5C
#define HYDRA_SCAN_CODE_F12             0x58
#define HYDRA_BATCH_STACK_MAX           32

/* Forward declarations */
typedef struct _HYDRA_FILTER_CONTEXT HYDRA_FILTER_CONTEXT, *PHYDRA_FILTER_CONTEXT;

/* Global driver state protected by StateLock (DISPATCH_LEVEL safe) */
typedef struct _HYDRA_INPUT_GLOBAL {
    WDFDRIVER           Driver;
    WDFDEVICE           ControlDevice;
    WDFSPINLOCK         StateLock;
    BOOLEAN             SafeModeBypass;

    ULONG               ActiveSeatMask;
    ULONG               LockedSeatMask;
    HYDRA_HOTKEY_CONFIG HotkeyConfig;

    ULONG               RouteCount;
    HYDRA_INPUT_ROUTE_ENTRY Routes[HYDRA_MAX_DEVICES];

    /* Circular telemetry ring buffer */
    HYDRA_INPUT_EVENT   EventRing[HYDRA_EVENT_RING_SIZE];
    ULONG               RingHead;
    ULONG               RingTail;
    ULONG               RingCount;
    ULONG               RingDroppedSincePoll;

    /* Live statistics */
    HYDRA_INPUT_STATS   Stats;

    /* List of currently attached filter devices */
    LIST_ENTRY          FilterListHead;
} HYDRA_INPUT_GLOBAL, *PHYDRA_INPUT_GLOBAL;

/* Per-PnP-stack filter device context */
struct _HYDRA_FILTER_CONTEXT {
    LIST_ENTRY          ListEntry;
    WDFDEVICE           Device;
    WDFIOTARGET         IoTarget;

    ULONG               DeviceType;
    UINT64              DeviceHash;
    WCHAR               DeviceIdString[HYDRA_MAX_PATH_CHARS];

    CONNECT_DATA        UpperConnectData;

    ULONG               AssignedSeatId;
    ULONG               TargetSessionId;
    ULONG               RouteFlags;

    BOOLEAN             CtrlDown;
    BOOLEAN             AltDown;
    BOOLEAN             ShiftDown;
    BOOLEAN             WinDown;
    BOOLEAN             RegisteredInList;
};

WDF_DECLARE_CONTEXT_TYPE_WITH_NAME(HYDRA_FILTER_CONTEXT, HydraGetFilterContext)

extern HYDRA_INPUT_GLOBAL g_HydraInput;

/* driver.c */
DRIVER_INITIALIZE DriverEntry;
EVT_WDF_DRIVER_UNLOAD HydraInputEvtDriverUnload;

/* filter.c */
EVT_WDF_DRIVER_DEVICE_ADD HydraFilterEvtDeviceAdd;
EVT_WDF_OBJECT_CONTEXT_CLEANUP HydraFilterEvtCleanup;
EVT_WDF_IO_QUEUE_IO_INTERNAL_DEVICE_CONTROL HydraFilterEvtInternalDeviceControl;

VOID
HydraKbdServiceCallback(
    _In_ PDEVICE_OBJECT DeviceObject,
    _In_ PKEYBOARD_INPUT_DATA InputDataStart,
    _In_ PKEYBOARD_INPUT_DATA InputDataEnd,
    _Inout_ PULONG InputDataConsumed
    );

VOID
HydraMouServiceCallback(
    _In_ PDEVICE_OBJECT DeviceObject,
    _In_ PMOUSE_INPUT_DATA InputDataStart,
    _In_ PMOUSE_INPUT_DATA InputDataEnd,
    _Inout_ PULONG InputDataConsumed
    );

/* routing.c */
NTSTATUS
HydraRoutingInit(
    _In_ WDFDRIVER Driver
    );

VOID
HydraRoutingCleanup(
    VOID
    );

NTSTATUS
HydraRoutingReplaceTable(
    _In_ const HYDRA_INPUT_ROUTE_TABLE* Table,
    _In_ SIZE_T BufferLength
    );

VOID
HydraRoutingRefreshDeviceLocked(
    _Inout_ PHYDRA_FILTER_CONTEXT Ctx
    );

NTSTATUS
HydraRoutingSetSeatLock(
    _In_ ULONG SeatId,
    _In_ BOOLEAN Locked
    );

NTSTATUS
HydraRoutingSetHotkey(
    _In_ const HYDRA_HOTKEY_CONFIG* Config
    );

ULONG
HydraRoutingCycleDeviceSeatLocked(
    _Inout_ PHYDRA_FILTER_CONTEXT Ctx
    );

VOID
HydraRoutingEmergencyResetAllLocked(
    VOID
    );

VOID
HydraRoutingPushEventLocked(
    _In_ UINT64 DeviceHash,
    _In_ ULONG DeviceType,
    _In_ ULONG SeatId,
    _In_ ULONG Code,
    _In_ ULONG Flags
    );

VOID
HydraRoutingDrainEvents(
    _Out_ PHYDRA_INPUT_EVENT_BATCH Batch
    );

VOID
HydraRoutingSnapshotStats(
    _Out_ PHYDRA_INPUT_STATS Stats
    );

/* control.c */
NTSTATUS
HydraDeskCreateDevice(
    _In_ WDFDRIVER Driver
    );

EVT_WDF_IO_QUEUE_IO_DEVICE_CONTROL HydraDeskEvtIoDeviceControl;

#endif /* HYDRA_INPUT_FILTER_H */
