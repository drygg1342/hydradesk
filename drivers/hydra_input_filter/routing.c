/*++

Module Name:
    routing.c

Abstract:
    Spinlock-protected routing table, seat lock bitmap, Ctrl+F12 seat rotation,
    emergency recovery, and circular ring buffer telemetry for hydra_input_filter.

--*/

#include "hydra_input_filter.h"

static
BOOLEAN
HydraWideContainsCaseInsensitive(
    _In_ PCWSTR Haystack,
    _In_ const uint16_t* Needle,
    _In_ ULONG MaxNeedleChars
    )
{
    ULONG hLen = 0;
    ULONG nLen = 0;
    ULONG i, j;

    if (Haystack == NULL || Needle == NULL) {
        return FALSE;
    }

    while (hLen < HYDRA_MAX_PATH_CHARS && Haystack[hLen] != L'\0') {
        hLen++;
    }
    while (nLen < MaxNeedleChars && Needle[nLen] != 0) {
        nLen++;
    }

    if (nLen == 0 || nLen > hLen) {
        return FALSE;
    }

    for (i = 0; i <= hLen - nLen; ++i) {
        BOOLEAN match = TRUE;
        for (j = 0; j < nLen; ++j) {
            WCHAR a = Haystack[i + j];
            WCHAR b = (WCHAR)Needle[j];
            if (a >= L'a' && a <= L'z') a = (WCHAR)(a - (L'a' - L'A'));
            if (b >= L'a' && b <= L'z') b = (WCHAR)(b - (L'a' - L'A'));
            if (a != b) {
                match = FALSE;
                break;
            }
        }
        if (match) {
            return TRUE;
        }
    }

    return FALSE;
}

_Use_decl_annotations_
NTSTATUS
HydraRoutingInit(
    WDFDRIVER Driver
    )
{
    NTSTATUS status;
    WDF_OBJECT_ATTRIBUTES lockAttrs;

    InitializeListHead(&g_HydraInput.FilterListHead);

    WDF_OBJECT_ATTRIBUTES_INIT(&lockAttrs);
    lockAttrs.ParentObject = Driver;

    status = WdfSpinLockCreate(&lockAttrs, &g_HydraInput.StateLock);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    /* Default seat configuration: Seat 1 active, Ctrl+F12 switcher enabled */
    g_HydraInput.ActiveSeatMask = 0x00000001UL;
    g_HydraInput.LockedSeatMask = 0x00000000UL;
    g_HydraInput.HotkeyConfig.enabled = 1;
    g_HydraInput.HotkeyConfig.modifiers = HYDRA_MOD_CTRL;
    g_HydraInput.HotkeyConfig.scan_code = HYDRA_DEFAULT_SWITCH_SCANCODE;
    g_HydraInput.HotkeyConfig.vkey = HYDRA_DEFAULT_SWITCH_VKEY;

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
VOID
HydraRoutingCleanup(
    VOID
    )
{
    if (g_HydraInput.StateLock != NULL) {
        WdfSpinLockAcquire(g_HydraInput.StateLock);
        g_HydraInput.RouteCount = 0;
        g_HydraInput.LockedSeatMask = 0;
        g_HydraInput.RingHead = 0;
        g_HydraInput.RingTail = 0;
        g_HydraInput.RingCount = 0;
        WdfSpinLockRelease(g_HydraInput.StateLock);
    }
}

_Use_decl_annotations_
VOID
HydraRoutingRefreshDeviceLocked(
    PHYDRA_FILTER_CONTEXT Ctx
    )
{
    ULONG i;
    ULONG matchedSeat = 1;
    ULONG matchedSession = 1;
    ULONG matchedFlags = HYDRA_ROUTE_FLAG_NONE;

    for (i = 0; i < g_HydraInput.RouteCount; ++i) {
        const HYDRA_INPUT_ROUTE_ENTRY* entry = &g_HydraInput.Routes[i];
        BOOLEAN matched = FALSE;

        if ((entry->flags & HYDRA_ROUTE_FLAG_ENABLED) == 0 && entry->flags != 0) {
            continue;
        }
        if (entry->device_type != HYDRA_DEV_UNKNOWN &&
            Ctx->DeviceType != HYDRA_DEV_UNKNOWN &&
            entry->device_type != Ctx->DeviceType) {
            continue;
        }

        if (entry->device_hash != 0 && entry->device_hash == Ctx->DeviceHash) {
            matched = TRUE;
        } else if (entry->instance_id[0] != 0 &&
                   HydraWideContainsCaseInsensitive(
                       Ctx->DeviceIdString,
                       entry->instance_id,
                       HYDRA_MAX_PATH_CHARS)) {
            matched = TRUE;
        }

        if (matched) {
            if (entry->seat_id >= 1 && entry->seat_id <= HYDRA_MAX_SEATS) {
                matchedSeat = entry->seat_id;
            }
            matchedSession = entry->target_session_id;
            matchedFlags = entry->flags;
            break;
        }
    }

    Ctx->AssignedSeatId = matchedSeat;
    Ctx->TargetSessionId = matchedSession;
    Ctx->RouteFlags = matchedFlags;
}

_Use_decl_annotations_
NTSTATUS
HydraRoutingReplaceTable(
    const HYDRA_INPUT_ROUTE_TABLE* Table,
    SIZE_T BufferLength
    )
{
    SIZE_T headerSize = FIELD_OFFSET(HYDRA_INPUT_ROUTE_TABLE, entries);
    SIZE_T requiredSize;
    ULONG i;
    PLIST_ENTRY link;

    if (Table == NULL || BufferLength < headerSize) {
        return STATUS_BUFFER_TOO_SMALL;
    }

    if (Table->abi_version != HYDRA_IOCTL_ABI_VERSION) {
        return STATUS_REVISION_MISMATCH;
    }

    if (Table->entry_count > HYDRA_MAX_DEVICES) {
        return STATUS_INVALID_PARAMETER;
    }

    requiredSize = headerSize + ((SIZE_T)Table->entry_count * sizeof(HYDRA_INPUT_ROUTE_ENTRY));
    if (BufferLength < requiredSize) {
        return STATUS_BUFFER_TOO_SMALL;
    }

    WdfSpinLockAcquire(g_HydraInput.StateLock);

    RtlZeroMemory(g_HydraInput.Routes, sizeof(g_HydraInput.Routes));
    g_HydraInput.RouteCount = Table->entry_count;

    /* Always keep Seat 1 enabled in ActiveSeatMask as recovery fallback */
    g_HydraInput.ActiveSeatMask = (Table->active_seat_mask & 0x00000FFFUL) | 0x00000001UL;

    for (i = 0; i < Table->entry_count; ++i) {
        g_HydraInput.Routes[i] = Table->entries[i];
        g_HydraInput.Routes[i].instance_id[HYDRA_MAX_PATH_CHARS - 1] = 0;

        if (g_HydraInput.Routes[i].device_hash == 0 &&
            g_HydraInput.Routes[i].instance_id[0] != 0) {
            g_HydraInput.Routes[i].device_hash = HydraHashWideStringFnv1a(
                g_HydraInput.Routes[i].instance_id,
                HYDRA_MAX_PATH_CHARS
                );
        }

        if (g_HydraInput.Routes[i].seat_id >= 1 &&
            g_HydraInput.Routes[i].seat_id <= HYDRA_MAX_SEATS) {
            g_HydraInput.ActiveSeatMask |= (1UL << (g_HydraInput.Routes[i].seat_id - 1));
        }
    }

    g_HydraInput.Stats.active_route_count = g_HydraInput.RouteCount;

    for (link = g_HydraInput.FilterListHead.Flink;
         link != &g_HydraInput.FilterListHead;
         link = link->Flink) {
        PHYDRA_FILTER_CONTEXT ctx = CONTAINING_RECORD(link, HYDRA_FILTER_CONTEXT, ListEntry);
        HydraRoutingRefreshDeviceLocked(ctx);
    }

    WdfSpinLockRelease(g_HydraInput.StateLock);
    return STATUS_SUCCESS;
}

_Use_decl_annotations_
NTSTATUS
HydraRoutingSetSeatLock(
    ULONG SeatId,
    BOOLEAN Locked
    )
{
    if (SeatId > HYDRA_MAX_SEATS) {
        return STATUS_INVALID_PARAMETER;
    }

    WdfSpinLockAcquire(g_HydraInput.StateLock);
    if (SeatId == 0) {
        g_HydraInput.LockedSeatMask = Locked ? 0x00000FFFUL : 0x00000000UL;
    } else {
        ULONG bit = 1UL << (SeatId - 1);
        if (Locked) {
            g_HydraInput.LockedSeatMask |= bit;
        } else {
            g_HydraInput.LockedSeatMask &= ~bit;
        }
    }
    g_HydraInput.Stats.locked_seat_mask = g_HydraInput.LockedSeatMask;
    WdfSpinLockRelease(g_HydraInput.StateLock);

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
NTSTATUS
HydraRoutingSetHotkey(
    const HYDRA_HOTKEY_CONFIG* Config
    )
{
    if (Config == NULL) {
        return STATUS_INVALID_PARAMETER;
    }

    WdfSpinLockAcquire(g_HydraInput.StateLock);
    g_HydraInput.HotkeyConfig = *Config;
    WdfSpinLockRelease(g_HydraInput.StateLock);

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
ULONG
HydraRoutingCycleDeviceSeatLocked(
    PHYDRA_FILTER_CONTEXT Ctx
    )
{
    ULONG mask = g_HydraInput.ActiveSeatMask | 0x00000001UL;
    ULONG startSeat = (Ctx->AssignedSeatId >= 1 && Ctx->AssignedSeatId <= HYDRA_MAX_SEATS)
                        ? Ctx->AssignedSeatId
                        : 1;
    ULONG offset;

    for (offset = 1; offset <= HYDRA_MAX_SEATS; ++offset) {
        ULONG candidate = ((startSeat - 1 + offset) % HYDRA_MAX_SEATS) + 1;
        if ((mask & (1UL << (candidate - 1))) != 0) {
            Ctx->AssignedSeatId = candidate;
            return candidate;
        }
    }

    Ctx->AssignedSeatId = 1;
    return 1;
}

_Use_decl_annotations_
VOID
HydraRoutingEmergencyResetAllLocked(
    VOID
    )
{
    PLIST_ENTRY link;

    g_HydraInput.LockedSeatMask = 0;
    g_HydraInput.Stats.locked_seat_mask = 0;

    for (link = g_HydraInput.FilterListHead.Flink;
         link != &g_HydraInput.FilterListHead;
         link = link->Flink) {
        PHYDRA_FILTER_CONTEXT ctx = CONTAINING_RECORD(link, HYDRA_FILTER_CONTEXT, ListEntry);
        ctx->AssignedSeatId = 1;
        ctx->TargetSessionId = 1;
    }
}

_Use_decl_annotations_
VOID
HydraRoutingPushEventLocked(
    UINT64 DeviceHash,
    ULONG DeviceType,
    ULONG SeatId,
    ULONG Code,
    ULONG Flags
    )
{
    LARGE_INTEGER qpc = KeQueryPerformanceCounter(NULL);
    PHYDRA_INPUT_EVENT slot;

    if (g_HydraInput.RingCount >= HYDRA_EVENT_RING_SIZE) {
        /* Overwrite oldest telemetry entry without blocking DISPATCH_LEVEL */
        g_HydraInput.RingTail = (g_HydraInput.RingTail + 1) % HYDRA_EVENT_RING_SIZE;
        g_HydraInput.RingCount--;
        g_HydraInput.RingDroppedSincePoll++;
        g_HydraInput.Stats.ring_overflows++;
    }

    slot = &g_HydraInput.EventRing[g_HydraInput.RingHead];
    slot->timestamp_qpc = (uint64_t)qpc.QuadPart;
    slot->device_hash = DeviceHash;
    slot->device_type = DeviceType;
    slot->seat_id = SeatId;
    slot->code = Code;
    slot->flags = Flags;

    g_HydraInput.RingHead = (g_HydraInput.RingHead + 1) % HYDRA_EVENT_RING_SIZE;
    g_HydraInput.RingCount++;
}

_Use_decl_annotations_
VOID
HydraRoutingDrainEvents(
    PHYDRA_INPUT_EVENT_BATCH Batch
    )
{
    ULONG count = 0;

    RtlZeroMemory(Batch, sizeof(*Batch));

    WdfSpinLockAcquire(g_HydraInput.StateLock);

    Batch->dropped_count = g_HydraInput.RingDroppedSincePoll;
    g_HydraInput.RingDroppedSincePoll = 0;

    while (g_HydraInput.RingCount > 0 && count < HYDRA_EVENT_RING_SIZE) {
        Batch->events[count++] = g_HydraInput.EventRing[g_HydraInput.RingTail];
        g_HydraInput.RingTail = (g_HydraInput.RingTail + 1) % HYDRA_EVENT_RING_SIZE;
        g_HydraInput.RingCount--;
    }

    Batch->event_count = count;

    WdfSpinLockRelease(g_HydraInput.StateLock);
}

_Use_decl_annotations_
VOID
HydraRoutingSnapshotStats(
    PHYDRA_INPUT_STATS Stats
    )
{
    WdfSpinLockAcquire(g_HydraInput.StateLock);
    *Stats = g_HydraInput.Stats;
    Stats->active_route_count = g_HydraInput.RouteCount;
    Stats->locked_seat_mask = g_HydraInput.LockedSeatMask;
    Stats->safe_mode_bypass = g_HydraInput.SafeModeBypass ? 1UL : 0UL;
    WdfSpinLockRelease(g_HydraInput.StateLock);
}
