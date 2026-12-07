/*++

Module Name:
    callout.c

Abstract:
    WFP ALE Bind Redirect v4 and ALE Connect Redirect v4 callout registration,
    BFE state subscription, process Session ID token resolution, and writable
    layer data source IPv4 rewriting for hydra_net_wfp.sys.

--*/

#include <initguid.h>
#include "hydra_net_wfp.h"

/* {A57E0003-1000-4E2A-B001-300000000001} */
DEFINE_GUID(
    HYDRA_WFP_PROVIDER_GUID,
    0xa57e0003, 0x1000, 0x4e2a,
    0xb0, 0x01, 0x30, 0x00, 0x00, 0x00, 0x00, 0x01
    );

/* {A57E0003-1001-4E2A-B001-300000000002} */
DEFINE_GUID(
    HYDRA_WFP_SUBLAYER_GUID,
    0xa57e0003, 0x1001, 0x4e2a,
    0xb0, 0x01, 0x30, 0x00, 0x00, 0x00, 0x00, 0x02
    );

/* {A57E0003-1002-4E2A-B001-300000000003} */
DEFINE_GUID(
    HYDRA_WFP_BIND_CALLOUT_V4_GUID,
    0xa57e0003, 0x1002, 0x4e2a,
    0xb0, 0x01, 0x30, 0x00, 0x00, 0x00, 0x00, 0x03
    );

/* {A57E0003-1003-4E2A-B001-300000000004} */
DEFINE_GUID(
    HYDRA_WFP_CONNECT_CALLOUT_V4_GUID,
    0xa57e0003, 0x1003, 0x4e2a,
    0xb0, 0x01, 0x30, 0x00, 0x00, 0x00, 0x00, 0x04
    );

static
BOOLEAN
HydraIsLoopbackOrInvalidIpv4(
    _In_ ULONG Ipv4HostOrder
    )
{
    /* Loopback 127.0.0.0/8 or multicast/broadcast >= 224.0.0.0 */
    ULONG firstOctet = (Ipv4HostOrder >> 24) & 0xFFUL;
    if (firstOctet == 127UL || firstOctet >= 224UL) {
        return TRUE;
    }
    return FALSE;
}

static
NTSTATUS
HydraResolveProcessSessionId(
    _In_ UINT64 ProcessId,
    _Out_ PULONG SessionIdOut
    )
{
    NTSTATUS status;
    PEPROCESS process = NULL;
    PACCESS_TOKEN token = NULL;
    ULONG sessionId = 0;

    *SessionIdOut = 0;

    if (ProcessId == 0 || KeGetCurrentIrql() > APC_LEVEL) {
        return STATUS_UNSUCCESSFUL;
    }

    status = PsLookupProcessByProcessId((HANDLE)(ULONG_PTR)ProcessId, &process);
    if (!NT_SUCCESS(status) || process == NULL) {
        return status;
    }

    token = PsReferencePrimaryToken(process);
    if (token != NULL) {
        status = SeQuerySessionIdToken(token, &sessionId);
        PsDereferencePrimaryToken(token);
        if (NT_SUCCESS(status)) {
            *SessionIdOut = sessionId;
        }
    } else {
        status = STATUS_NO_TOKEN;
    }

    ObDereferenceObject(process);
    return status;
}

static
NTSTATUS
NTAPI
HydraAleNotifyFn(
    _In_ FWPS_CALLOUT_NOTIFY_TYPE NotifyType,
    _In_ const GUID* FilterKey,
    _Inout_ FWPS_FILTER3* Filter
    )
{
    UNREFERENCED_PARAMETER(NotifyType);
    UNREFERENCED_PARAMETER(FilterKey);
    UNREFERENCED_PARAMETER(Filter);
    return STATUS_SUCCESS;
}

static
VOID
HydraAleClassifyCommon(
    _In_ BOOLEAN IsBindLayer,
    _In_ const FWPS_INCOMING_VALUES0* InFixedValues,
    _In_ const FWPS_INCOMING_METADATA_VALUES0* InMetaValues,
    _In_ const FWPS_FILTER3* Filter,
    _In_ UINT64 ClassifyContext,
    _Inout_ FWPS_CLASSIFY_OUT0* ClassifyOut
    )
{
    NTSTATUS status;
    ULONG sessionId = 0;
    ULONG localIpHost = 0;
    ULONG remoteIpHost = 0;
    ULONG targetIpHost = 0;
    ULONG matchedSeatId = 0;
    const FWP_BYTE_BLOB* appIdBlob = NULL;
    UINT64 classifyHandle = 0;
    PVOID writableData = NULL;
    BOOLEAN applied = FALSE;

    InterlockedIncrement64(&g_HydraNet.FlowsEvaluatedTotal);

    if (g_HydraNet.SafeModeBypass ||
        (ClassifyOut->rights & FWPS_RIGHT_ACTION_WRITE) == 0 ||
        !FWPS_IS_METADATA_FIELD_PRESENT(InMetaValues, FWPS_METADATA_FIELD_PROCESS_ID)) {
        InterlockedIncrement64(&g_HydraNet.FlowsBypassedTotal);
        ClassifyOut->actionType = FWP_ACTION_PERMIT;
        return;
    }

    /* Inspect source/remote addresses and process image path */
    if (IsBindLayer) {
        localIpHost = InFixedValues->incomingValue[FWPS_FIELD_ALE_BIND_REDIRECT_V4_IP_LOCAL_ADDRESS].value.uint32;
        if (InFixedValues->incomingValue[FWPS_FIELD_ALE_BIND_REDIRECT_V4_ALE_APP_ID].value.type == FWP_BYTE_BLOB_TYPE) {
            appIdBlob = InFixedValues->incomingValue[FWPS_FIELD_ALE_BIND_REDIRECT_V4_ALE_APP_ID].value.byteBlob;
        }
        /* Only redirect wildcard binds (0.0.0.0); preserve explicit local binds & loopback */
        if (localIpHost != 0 && HydraIsLoopbackOrInvalidIpv4(localIpHost)) {
            InterlockedIncrement64(&g_HydraNet.FlowsBypassedTotal);
            ClassifyOut->actionType = FWP_ACTION_PERMIT;
            return;
        }
    } else {
        localIpHost = InFixedValues->incomingValue[FWPS_FIELD_ALE_CONNECT_REDIRECT_V4_IP_LOCAL_ADDRESS].value.uint32;
        remoteIpHost = InFixedValues->incomingValue[FWPS_FIELD_ALE_CONNECT_REDIRECT_V4_IP_REMOTE_ADDRESS].value.uint32;
        if (InFixedValues->incomingValue[FWPS_FIELD_ALE_CONNECT_REDIRECT_V4_ALE_APP_ID].value.type == FWP_BYTE_BLOB_TYPE) {
            appIdBlob = InFixedValues->incomingValue[FWPS_FIELD_ALE_CONNECT_REDIRECT_V4_ALE_APP_ID].value.byteBlob;
        }
        /* Never hijack localhost IPC traffic (127.0.0.0/8) */
        if (HydraIsLoopbackOrInvalidIpv4(remoteIpHost) ||
            (localIpHost != 0 && HydraIsLoopbackOrInvalidIpv4(localIpHost))) {
            InterlockedIncrement64(&g_HydraNet.FlowsBypassedTotal);
            ClassifyOut->actionType = FWP_ACTION_PERMIT;
            return;
        }
    }

    status = HydraResolveProcessSessionId(InMetaValues->processId, &sessionId);
    if (!NT_SUCCESS(status) || sessionId == 0) {
        InterlockedIncrement64(&g_HydraNet.FlowsBypassedTotal);
        ClassifyOut->actionType = FWP_ACTION_PERMIT;
        return;
    }

    if (!HydraNetRulesEvaluate(sessionId, appIdBlob, IsBindLayer, &targetIpHost, &matchedSeatId)) {
        InterlockedIncrement64(&g_HydraNet.FlowsBypassedTotal);
        ClassifyOut->actionType = FWP_ACTION_PERMIT;
        return;
    }

    /* Skip redundant rewrite if already bound to target seat IP */
    if (localIpHost == targetIpHost || HydraIsLoopbackOrInvalidIpv4(targetIpHost)) {
        InterlockedIncrement64(&g_HydraNet.FlowsBypassedTotal);
        ClassifyOut->actionType = FWP_ACTION_PERMIT;
        return;
    }

    status = FwpsAcquireClassifyHandle0((PVOID)(ULONG_PTR)ClassifyContext, 0, &classifyHandle);
    if (!NT_SUCCESS(status)) {
        InterlockedIncrement64(&g_HydraNet.FlowsBypassedTotal);
        ClassifyOut->actionType = FWP_ACTION_PERMIT;
        return;
    }

    status = FwpsAcquireWritableLayerDataPointer0(
        classifyHandle,
        Filter->filterId,
        0,
        &writableData,
        ClassifyOut
        );
    if (NT_SUCCESS(status) && writableData != NULL) {
        if (IsBindLayer) {
            FWPS_BIND_REQUEST0* bindReq = (FWPS_BIND_REQUEST0*)writableData;
            PSOCKADDR_IN localSin = (PSOCKADDR_IN)&bindReq->localAddressAndPort;
            if (localSin->sin_family == AF_INET) {
                localSin->sin_addr.s_addr = RtlUlongByteSwap(targetIpHost);
                applied = TRUE;
            }
        } else {
            FWPS_CONNECT_REQUEST0* connReq = (FWPS_CONNECT_REQUEST0*)writableData;
            PSOCKADDR_IN localSin = (PSOCKADDR_IN)&connReq->localAddressAndPort;
            if (localSin->sin_family == AF_INET) {
                localSin->sin_addr.s_addr = RtlUlongByteSwap(targetIpHost);
                applied = TRUE;
            }
        }

        FwpsApplyModifiedLayerData0(classifyHandle, writableData, 0);
    }

    FwpsReleaseClassifyHandle0(classifyHandle);

    if (applied) {
        if (IsBindLayer) {
            InterlockedIncrement64(&g_HydraNet.BindRedirectedTotal);
        } else {
            InterlockedIncrement64(&g_HydraNet.ConnectRedirectedTotal);
        }
        if (matchedSeatId >= 1 && matchedSeatId <= HYDRA_MAX_SEATS) {
            InterlockedIncrement64(&g_HydraNet.PerSeatRedirects[matchedSeatId - 1]);
        }
    } else {
        InterlockedIncrement64(&g_HydraNet.FlowsBypassedTotal);
    }

    ClassifyOut->actionType = FWP_ACTION_PERMIT;
}

static
VOID
NTAPI
HydraAleBindClassifyFn(
    _In_ const FWPS_INCOMING_VALUES0* InFixedValues,
    _In_ const FWPS_INCOMING_METADATA_VALUES0* InMetaValues,
    _Inout_opt_ VOID* LayerData,
    _In_opt_ const VOID* ClassifyContext,
    _In_ const FWPS_FILTER3* Filter,
    _In_ UINT64 FlowContext,
    _Inout_ FWPS_CLASSIFY_OUT0* ClassifyOut
    )
{
    UNREFERENCED_PARAMETER(LayerData);
    UNREFERENCED_PARAMETER(FlowContext);

    HydraAleClassifyCommon(
        TRUE,
        InFixedValues,
        InMetaValues,
        Filter,
        (UINT64)(ULONG_PTR)ClassifyContext,
        ClassifyOut
        );
}

static
VOID
NTAPI
HydraAleConnectClassifyFn(
    _In_ const FWPS_INCOMING_VALUES0* InFixedValues,
    _In_ const FWPS_INCOMING_METADATA_VALUES0* InMetaValues,
    _Inout_opt_ VOID* LayerData,
    _In_opt_ const VOID* ClassifyContext,
    _In_ const FWPS_FILTER3* Filter,
    _In_ UINT64 FlowContext,
    _Inout_ FWPS_CLASSIFY_OUT0* ClassifyOut
    )
{
    UNREFERENCED_PARAMETER(LayerData);
    UNREFERENCED_PARAMETER(FlowContext);

    HydraAleClassifyCommon(
        FALSE,
        InFixedValues,
        InMetaValues,
        Filter,
        (UINT64)(ULONG_PTR)ClassifyContext,
        ClassifyOut
        );
}

static
NTSTATUS
HydraWfpRegisterCalloutsAndFilters(
    _In_ PDEVICE_OBJECT DeviceObject
    )
{
    NTSTATUS status;
    FWPM_SESSION0 session;
    FWPM_PROVIDER0 provider;
    FWPM_SUBLAYER0 subLayer;
    FWPS_CALLOUT3 sCallout;
    FWPM_CALLOUT0 mCallout;
    FWPM_FILTER0 filter;
    BOOLEAN inTransaction = FALSE;

    if (InterlockedCompareExchange(&g_HydraNet.CalloutsRegistered, 0, 0) != 0) {
        return STATUS_SUCCESS;
    }

    RtlZeroMemory(&session, sizeof(session));
    session.flags = FWPM_SESSION_FLAG_DYNAMIC;

    status = FwpmEngineOpen0(
        NULL,
        RPC_C_AUTHN_WINNT,
        NULL,
        &session,
        &g_HydraNet.EngineHandle
        );
    if (!NT_SUCCESS(status)) {
        return status;
    }

    status = FwpmTransactionBegin0(g_HydraNet.EngineHandle, 0);
    if (!NT_SUCCESS(status)) {
        goto Cleanup;
    }
    inTransaction = TRUE;

    /* 1. Register dedicated WFP Provider */
    RtlZeroMemory(&provider, sizeof(provider));
    provider.providerKey = HYDRA_WFP_PROVIDER_GUID;
    provider.displayData.name = L"HydraDesk Control Network Provider";
    provider.displayData.description = L"Per-seat IPv4 bind and connect redirection provider";
    status = FwpmProviderAdd0(g_HydraNet.EngineHandle, &provider, NULL);
    if (!NT_SUCCESS(status) && status != STATUS_FWP_ALREADY_EXISTS) {
        goto Cleanup;
    }

    /* 2. Register dedicated Sublayer */
    RtlZeroMemory(&subLayer, sizeof(subLayer));
    subLayer.subLayerKey = HYDRA_WFP_SUBLAYER_GUID;
    subLayer.displayData.name = L"HydraDesk Control IP Redirect Sublayer";
    subLayer.displayData.description = L"Dedicated sublayer for per-workplace IPv4 source binding";
    subLayer.providerKey = (GUID*)&HYDRA_WFP_PROVIDER_GUID;
    subLayer.weight = 0x7FFF;
    status = FwpmSubLayerAdd0(g_HydraNet.EngineHandle, &subLayer, NULL);
    if (!NT_SUCCESS(status) && status != STATUS_FWP_ALREADY_EXISTS) {
        goto Cleanup;
    }

    /* 3. Register ALE Bind Redirect v4 Callout */
    RtlZeroMemory(&sCallout, sizeof(sCallout));
    sCallout.calloutKey = HYDRA_WFP_BIND_CALLOUT_V4_GUID;
    sCallout.classifyFn = HydraAleBindClassifyFn;
    sCallout.notifyFn = HydraAleNotifyFn;
    status = FwpsCalloutRegister3(DeviceObject, &sCallout, &g_HydraNet.BindCalloutId);
    if (!NT_SUCCESS(status)) {
        goto Cleanup;
    }

    RtlZeroMemory(&mCallout, sizeof(mCallout));
    mCallout.calloutKey = HYDRA_WFP_BIND_CALLOUT_V4_GUID;
    mCallout.displayData.name = L"HydraDesk ALE Bind Redirect v4";
    mCallout.displayData.description = L"Rewrites wildcard IPv4 bind address per workplace session";
    mCallout.providerKey = (GUID*)&HYDRA_WFP_PROVIDER_GUID;
    mCallout.applicableLayer = FWPM_LAYER_ALE_BIND_REDIRECT_V4;
    status = FwpmCalloutAdd0(g_HydraNet.EngineHandle, &mCallout, NULL, NULL);
    if (!NT_SUCCESS(status) && status != STATUS_FWP_ALREADY_EXISTS) {
        goto Cleanup;
    }

    RtlZeroMemory(&filter, sizeof(filter));
    filter.displayData.name = L"HydraDesk ALE Bind Redirect v4 Filter";
    filter.providerKey = (GUID*)&HYDRA_WFP_PROVIDER_GUID;
    filter.layerKey = FWPM_LAYER_ALE_BIND_REDIRECT_V4;
    filter.subLayerKey = HYDRA_WFP_SUBLAYER_GUID;
    filter.weight.type = FWP_EMPTY;
    filter.action.type = FWP_ACTION_CALLOUT_TERMINATING;
    filter.action.calloutKey = HYDRA_WFP_BIND_CALLOUT_V4_GUID;
    status = FwpmFilterAdd0(g_HydraNet.EngineHandle, &filter, NULL, &g_HydraNet.BindFilterId);
    if (!NT_SUCCESS(status)) {
        goto Cleanup;
    }

    /* 4. Register ALE Connect Redirect v4 Callout */
    RtlZeroMemory(&sCallout, sizeof(sCallout));
    sCallout.calloutKey = HYDRA_WFP_CONNECT_CALLOUT_V4_GUID;
    sCallout.classifyFn = HydraAleConnectClassifyFn;
    sCallout.notifyFn = HydraAleNotifyFn;
    status = FwpsCalloutRegister3(DeviceObject, &sCallout, &g_HydraNet.ConnectCalloutId);
    if (!NT_SUCCESS(status)) {
        goto Cleanup;
    }

    RtlZeroMemory(&mCallout, sizeof(mCallout));
    mCallout.calloutKey = HYDRA_WFP_CONNECT_CALLOUT_V4_GUID;
    mCallout.displayData.name = L"HydraDesk ALE Connect Redirect v4";
    mCallout.displayData.description = L"Rewrites outbound IPv4 source address per workplace session";
    mCallout.providerKey = (GUID*)&HYDRA_WFP_PROVIDER_GUID;
    mCallout.applicableLayer = FWPM_LAYER_ALE_CONNECT_REDIRECT_V4;
    status = FwpmCalloutAdd0(g_HydraNet.EngineHandle, &mCallout, NULL, NULL);
    if (!NT_SUCCESS(status) && status != STATUS_FWP_ALREADY_EXISTS) {
        goto Cleanup;
    }

    RtlZeroMemory(&filter, sizeof(filter));
    filter.displayData.name = L"HydraDesk ALE Connect Redirect v4 Filter";
    filter.providerKey = (GUID*)&HYDRA_WFP_PROVIDER_GUID;
    filter.layerKey = FWPM_LAYER_ALE_CONNECT_REDIRECT_V4;
    filter.subLayerKey = HYDRA_WFP_SUBLAYER_GUID;
    filter.weight.type = FWP_EMPTY;
    filter.action.type = FWP_ACTION_CALLOUT_TERMINATING;
    filter.action.calloutKey = HYDRA_WFP_CONNECT_CALLOUT_V4_GUID;
    status = FwpmFilterAdd0(g_HydraNet.EngineHandle, &filter, NULL, &g_HydraNet.ConnectFilterId);
    if (!NT_SUCCESS(status)) {
        goto Cleanup;
    }

    status = FwpmTransactionCommit0(g_HydraNet.EngineHandle);
    if (!NT_SUCCESS(status)) {
        goto Cleanup;
    }
    inTransaction = FALSE;

    InterlockedExchange(&g_HydraNet.CalloutsRegistered, 1);
    return STATUS_SUCCESS;

Cleanup:
    if (inTransaction && g_HydraNet.EngineHandle != NULL) {
        (VOID)FwpmTransactionAbort0(g_HydraNet.EngineHandle);
    }
    HydraWfpCleanup();
    return status;
}

static
VOID
NTAPI
HydraBfeStateCallback(
    _Inout_ VOID* Context,
    _In_ FWPM_SERVICE_STATE NewState
    )
{
    PDEVICE_OBJECT deviceObject = (PDEVICE_OBJECT)Context;

    if (NewState == FWPM_SERVICE_RUNNING &&
        !g_HydraNet.SafeModeBypass &&
        deviceObject != NULL) {
        (VOID)HydraWfpRegisterCalloutsAndFilters(deviceObject);
    }
}

_Use_decl_annotations_
NTSTATUS
HydraWfpInitialize(
    PDEVICE_OBJECT DeviceObject
    )
{
    NTSTATUS status;

    if (FwpmBfeStateGet0() == FWPM_SERVICE_RUNNING) {
        return HydraWfpRegisterCalloutsAndFilters(DeviceObject);
    }

    status = FwpmBfeStateSubscribeChanges0(
        DeviceObject,
        HydraBfeStateCallback,
        DeviceObject,
        &g_HydraNet.BfeRegHandle
        );
    return status;
}

_Use_decl_annotations_
VOID
HydraWfpCleanup(
    VOID
    )
{
    if (g_HydraNet.BfeRegHandle != NULL) {
        (VOID)FwpmBfeStateUnsubscribeChanges0(g_HydraNet.BfeRegHandle);
        g_HydraNet.BfeRegHandle = NULL;
    }

    if (g_HydraNet.EngineHandle != NULL) {
        if (g_HydraNet.BindFilterId != 0) {
            (VOID)FwpmFilterDeleteById0(g_HydraNet.EngineHandle, g_HydraNet.BindFilterId);
            g_HydraNet.BindFilterId = 0;
        }
        if (g_HydraNet.ConnectFilterId != 0) {
            (VOID)FwpmFilterDeleteById0(g_HydraNet.EngineHandle, g_HydraNet.ConnectFilterId);
            g_HydraNet.ConnectFilterId = 0;
        }
        (VOID)FwpmCalloutDeleteByKey0(g_HydraNet.EngineHandle, &HYDRA_WFP_BIND_CALLOUT_V4_GUID);
        (VOID)FwpmCalloutDeleteByKey0(g_HydraNet.EngineHandle, &HYDRA_WFP_CONNECT_CALLOUT_V4_GUID);
        (VOID)FwpmSubLayerDeleteByKey0(g_HydraNet.EngineHandle, &HYDRA_WFP_SUBLAYER_GUID);
        (VOID)FwpmProviderDeleteByKey0(g_HydraNet.EngineHandle, &HYDRA_WFP_PROVIDER_GUID);
        (VOID)FwpmEngineClose0(g_HydraNet.EngineHandle);
        g_HydraNet.EngineHandle = NULL;
    }

    if (g_HydraNet.BindCalloutId != 0) {
        (VOID)FwpsCalloutUnregisterById0(g_HydraNet.BindCalloutId);
        g_HydraNet.BindCalloutId = 0;
    }
    if (g_HydraNet.ConnectCalloutId != 0) {
        (VOID)FwpsCalloutUnregisterById0(g_HydraNet.ConnectCalloutId);
        g_HydraNet.ConnectCalloutId = 0;
    }

    InterlockedExchange(&g_HydraNet.CalloutsRegistered, 0);
}
