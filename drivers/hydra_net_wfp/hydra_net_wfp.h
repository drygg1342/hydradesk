/*++

Module Name:
    hydra_net_wfp.h

Abstract:
    Internal definitions for the HydraDesk Control WFP ALE Bind/Connect Redirect v4
    Callout Driver (hydra_net_wfp.sys).

--*/

#ifndef HYDRA_NET_WFP_H
#define HYDRA_NET_WFP_H

#pragma once

#ifndef NDIS_SUPPORT_NDIS6
#define NDIS_SUPPORT_NDIS6 1
#endif

#ifndef NDIS630
#define NDIS630 1
#endif

#include <ntddk.h>
#include <wdf.h>
#include <wdmsec.h>
#include <ntstrsafe.h>
#include <ws2ipdef.h>
#include <inaddr.h>

#pragma warning(push)
#pragma warning(disable:4201)
#include <fwpsk.h>
#pragma warning(pop)
#include <fwpmk.h>

#include "../common/hydra_ioctl.h"

#define HYDRA_NET_POOL_TAG              'tNsA'

/* Dedicated WFP GUIDs (defined in callout.c via initguid.h) */
EXTERN_C const GUID HYDRA_WFP_PROVIDER_GUID;
EXTERN_C const GUID HYDRA_WFP_SUBLAYER_GUID;
EXTERN_C const GUID HYDRA_WFP_BIND_CALLOUT_V4_GUID;
EXTERN_C const GUID HYDRA_WFP_CONNECT_CALLOUT_V4_GUID;

/* Global driver state */
typedef struct _HYDRA_NET_GLOBAL {
    WDFDRIVER           Driver;
    WDFDEVICE           ControlDevice;
    PDEVICE_OBJECT      WdmDeviceObject;
    BOOLEAN             SafeModeBypass;

    /* WFP handles & IDs */
    HANDLE              EngineHandle;
    HANDLE              BfeRegHandle;
    UINT32              BindCalloutId;
    UINT32              ConnectCalloutId;
    UINT64              BindFilterId;
    UINT64              ConnectFilterId;
    LONG                CalloutsRegistered;

    /* Reader/Writer spinlock protecting rule tables */
    EX_SPIN_LOCK        RulesLock;
    ULONG               SeatRuleCount;
    ULONG               AppRuleCount;
    HYDRA_NET_SEAT_RULE SeatRules[HYDRA_MAX_SEATS];
    HYDRA_NET_APP_RULE  AppRules[HYDRA_MAX_IP_APPS];

    /* Atomic telemetry counters */
    volatile LONG64     BindRedirectedTotal;
    volatile LONG64     ConnectRedirectedTotal;
    volatile LONG64     FlowsEvaluatedTotal;
    volatile LONG64     FlowsBypassedTotal;
    volatile LONG64     PerSeatRedirects[HYDRA_MAX_SEATS];
} HYDRA_NET_GLOBAL, *PHYDRA_NET_GLOBAL;

extern HYDRA_NET_GLOBAL g_HydraNet;

/* driver.c */
DRIVER_INITIALIZE DriverEntry;
EVT_WDF_DRIVER_UNLOAD HydraNetEvtDriverUnload;

/* callout.c */
NTSTATUS
HydraWfpInitialize(
    _In_ PDEVICE_OBJECT DeviceObject
    );

VOID
HydraWfpCleanup(
    VOID
    );

/* rules.c */
VOID
HydraNetRulesInit(
    VOID
    );

NTSTATUS
HydraNetRulesReplace(
    _In_ const HYDRA_NET_RULES_TABLE* Table,
    _In_ SIZE_T BufferLength
    );

VOID
HydraNetRulesClear(
    VOID
    );

BOOLEAN
HydraNetRulesEvaluate(
    _In_ ULONG SessionId,
    _In_opt_ const FWP_BYTE_BLOB* AppIdBlob,
    _In_ BOOLEAN IsBindLayer,
    _Out_ PULONG TargetIpv4HostOrder,
    _Out_ PULONG MatchedSeatId
    );

VOID
HydraNetSnapshotStats(
    _Out_ PHYDRA_NET_STATS Stats
    );

/* control.c */
NTSTATUS
HydraNetControlCreateDevice(
    _In_ WDFDRIVER Driver,
    _Out_ PDEVICE_OBJECT* WdmDeviceOut
    );

EVT_WDF_IO_QUEUE_IO_DEVICE_CONTROL HydraNetControlEvtIoDeviceControl;

#endif /* HYDRA_NET_WFP_H */
