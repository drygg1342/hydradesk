/*++

Module Name:
    filter.c

Abstract:
    KMDF upper filter attachment for kbdclass and mouclass stacks.
    - Queries hardware/PDO/instance properties and hashes with FNV-1a 64-bit
    - Wraps IOCTL_INTERNAL_KEYBOARD_CONNECT and IOCTL_INTERNAL_MOUSE_CONNECT
    - Intercepts interrupt-level ClassService packets at DISPATCH_LEVEL
    - Enforces seat lock, Ctrl+F12 seat rotation, Ctrl+Alt+F12 emergency reset,
      and lock-free-fast circular ring telemetry for GUI highlight blinking.

--*/

#include "hydra_input_filter.h"

#ifdef ALLOC_PRAGMA
#pragma alloc_text(PAGE, HydraFilterEvtDeviceAdd)
#endif

static
VOID
HydraForwardRequestAndForget(
    _In_ WDFREQUEST Request,
    _In_ WDFIOTARGET Target
    )
{
    WDF_REQUEST_SEND_OPTIONS options;
    BOOLEAN sent;

    WdfRequestFormatRequestUsingCurrentType(Request);
    WDF_REQUEST_SEND_OPTIONS_INIT(&options, WDF_REQUEST_SEND_OPTION_SEND_AND_FORGET);

    sent = WdfRequestSend(Request, Target, &options);
    if (!sent) {
        NTSTATUS status = WdfRequestGetStatus(Request);
        WdfRequestComplete(Request, status);
    }
}

static
VOID
HydraNormalizeAndStoreId(
    _Inout_ PHYDRA_FILTER_CONTEXT Ctx,
    _In_opt_ PCWSTR RawId
    )
{
    SIZE_T i;

    RtlZeroMemory(Ctx->DeviceIdString, sizeof(Ctx->DeviceIdString));

    if (RawId == NULL || RawId[0] == L'\0') {
        Ctx->DeviceHash = 0;
        return;
    }

    for (i = 0; i < (HYDRA_MAX_PATH_CHARS - 1) && RawId[i] != L'\0'; ++i) {
        WCHAR ch = RawId[i];
        if (ch >= L'a' && ch <= L'z') {
            ch = (WCHAR)(ch - (L'a' - L'A'));
        }
        Ctx->DeviceIdString[i] = ch;
    }
    Ctx->DeviceIdString[i] = L'\0';

    Ctx->DeviceHash = HydraHashWideStringFnv1a(
        (const uint16_t*)Ctx->DeviceIdString,
        HYDRA_MAX_PATH_CHARS
        );
}

static
ULONG
HydraInferDeviceTypeFromClass(
    _In_ WDFDEVICE Device
    )
{
    NTSTATUS status;
    WDFMEMORY mem = NULL;
    PWSTR className = NULL;
    ULONG inferred = HYDRA_DEV_UNKNOWN;

    status = WdfDeviceAllocAndQueryProperty(
        Device,
        DevicePropertyClassName,
        PagedPool,
        WDF_NO_OBJECT_ATTRIBUTES,
        &mem
        );
    if (NT_SUCCESS(status) && mem != NULL) {
        className = (PWSTR)WdfMemoryGetBuffer(mem, NULL);
        if (className != NULL) {
            if (_wcsicmp(className, L"Keyboard") == 0) {
                inferred = HYDRA_DEV_KEYBOARD;
            } else if (_wcsicmp(className, L"Mouse") == 0) {
                inferred = HYDRA_DEV_MOUSE;
            }
        }
        WdfObjectDelete(mem);
    }

    return inferred;
}

static
VOID
HydraPopulateDeviceIdentity(
    _In_ WDFDEVICE Device,
    _Inout_ PHYDRA_FILTER_CONTEXT Ctx
    )
{
    NTSTATUS status;
    WDFMEMORY hwIdMem = NULL;
    WDFMEMORY pdoMem = NULL;
    WCHAR combined[HYDRA_MAX_PATH_CHARS];
    PCWSTR hwIdStr = L"";
    PCWSTR pdoStr = L"";

    RtlZeroMemory(combined, sizeof(combined));

    status = WdfDeviceAllocAndQueryProperty(
        Device,
        DevicePropertyHardwareID,
        PagedPool,
        WDF_NO_OBJECT_ATTRIBUTES,
        &hwIdMem
        );
    if (NT_SUCCESS(status) && hwIdMem != NULL) {
        hwIdStr = (PCWSTR)WdfMemoryGetBuffer(hwIdMem, NULL);
        if (hwIdStr == NULL) {
            hwIdStr = L"";
        }
    }

    status = WdfDeviceAllocAndQueryProperty(
        Device,
        DevicePropertyPhysicalDeviceObjectName,
        PagedPool,
        WDF_NO_OBJECT_ATTRIBUTES,
        &pdoMem
        );
    if (NT_SUCCESS(status) && pdoMem != NULL) {
        pdoStr = (PCWSTR)WdfMemoryGetBuffer(pdoMem, NULL);
        if (pdoStr == NULL) {
            pdoStr = L"";
        }
    }

    if (hwIdStr[0] != L'\0' && pdoStr[0] != L'\0') {
        (VOID)RtlStringCchPrintfW(
            combined,
            HYDRA_MAX_PATH_CHARS,
            L"%s|%s",
            hwIdStr,
            pdoStr
            );
    } else if (hwIdStr[0] != L'\0') {
        (VOID)RtlStringCchCopyW(combined, HYDRA_MAX_PATH_CHARS, hwIdStr);
    } else if (pdoStr[0] != L'\0') {
        (VOID)RtlStringCchCopyW(combined, HYDRA_MAX_PATH_CHARS, pdoStr);
    } else {
        (VOID)RtlStringCchPrintfW(
            combined,
            HYDRA_MAX_PATH_CHARS,
            L"PDO_%p",
            (PVOID)WdfDeviceWdmGetPhysicalDevice(Device)
            );
    }

    HydraNormalizeAndStoreId(Ctx, combined);

    if (hwIdMem != NULL) {
        WdfObjectDelete(hwIdMem);
    }
    if (pdoMem != NULL) {
        WdfObjectDelete(pdoMem);
    }
}

_Use_decl_annotations_
NTSTATUS
HydraFilterEvtDeviceAdd(
    WDFDRIVER Driver,
    PWDFDEVICE_INIT DeviceInit
    )
{
    NTSTATUS status;
    WDF_OBJECT_ATTRIBUTES attributes;
    WDF_IO_QUEUE_CONFIG queueConfig;
    WDFDEVICE device = NULL;
    WDFQUEUE queue = NULL;
    PHYDRA_FILTER_CONTEXT ctx = NULL;

    UNREFERENCED_PARAMETER(Driver);
    PAGED_CODE();

    WdfFdoInitSetFilter(DeviceInit);

    WDF_OBJECT_ATTRIBUTES_INIT_CONTEXT_TYPE(&attributes, HYDRA_FILTER_CONTEXT);
    attributes.EvtCleanupCallback = HydraFilterEvtCleanup;

    status = WdfDeviceCreate(&DeviceInit, &attributes, &device);
    if (!NT_SUCCESS(status)) {
        KdPrint(("HydraInputFilter: WdfDeviceCreate failed 0x%08X\n", status));
        return status;
    }

    ctx = HydraGetFilterContext(device);
    RtlZeroMemory(ctx, sizeof(*ctx));
    InitializeListHead(&ctx->ListEntry);
    ctx->Device = device;
    ctx->IoTarget = WdfDeviceGetIoTarget(device);
    ctx->AssignedSeatId = 1;
    ctx->TargetSessionId = 1;
    ctx->DeviceType = HydraInferDeviceTypeFromClass(device);

    HydraPopulateDeviceIdentity(device, ctx);

    WDF_IO_QUEUE_CONFIG_INIT_DEFAULT_QUEUE(&queueConfig, WdfIoQueueDispatchParallel);
    queueConfig.EvtIoInternalDeviceControl = HydraFilterEvtInternalDeviceControl;

    status = WdfIoQueueCreate(device, &queueConfig, WDF_NO_OBJECT_ATTRIBUTES, &queue);
    if (!NT_SUCCESS(status)) {
        KdPrint(("HydraInputFilter: WdfIoQueueCreate failed 0x%08X\n", status));
        return status;
    }

    WdfSpinLockAcquire(g_HydraInput.StateLock);
    InsertTailList(&g_HydraInput.FilterListHead, &ctx->ListEntry);
    ctx->RegisteredInList = TRUE;
    if (ctx->DeviceType == HYDRA_DEV_KEYBOARD) {
        g_HydraInput.Stats.attached_keyboards++;
    } else if (ctx->DeviceType == HYDRA_DEV_MOUSE) {
        g_HydraInput.Stats.attached_mice++;
    }
    HydraRoutingRefreshDeviceLocked(ctx);
    WdfSpinLockRelease(g_HydraInput.StateLock);

    KdPrint(("HydraInputFilter: Attached device type=%lu hash=0x%016llX seat=%lu\n",
             ctx->DeviceType,
             ctx->DeviceHash,
             ctx->AssignedSeatId));

    return STATUS_SUCCESS;
}

_Use_decl_annotations_
VOID
HydraFilterEvtCleanup(
    WDFOBJECT Object
    )
{
    WDFDEVICE device = (WDFDEVICE)Object;
    PHYDRA_FILTER_CONTEXT ctx = HydraGetFilterContext(device);

    if (g_HydraInput.StateLock != NULL && ctx->RegisteredInList) {
        WdfSpinLockAcquire(g_HydraInput.StateLock);
        if (ctx->RegisteredInList) {
            RemoveEntryList(&ctx->ListEntry);
            ctx->RegisteredInList = FALSE;
            if (ctx->DeviceType == HYDRA_DEV_KEYBOARD &&
                g_HydraInput.Stats.attached_keyboards > 0) {
                g_HydraInput.Stats.attached_keyboards--;
            } else if (ctx->DeviceType == HYDRA_DEV_MOUSE &&
                       g_HydraInput.Stats.attached_mice > 0) {
                g_HydraInput.Stats.attached_mice--;
            }
        }
        WdfSpinLockRelease(g_HydraInput.StateLock);
    }
}

_Use_decl_annotations_
VOID
HydraFilterEvtInternalDeviceControl(
    WDFQUEUE Queue,
    WDFREQUEST Request,
    size_t OutputBufferLength,
    size_t InputBufferLength,
    ULONG IoControlCode
    )
{
    NTSTATUS status;
    WDFDEVICE device = WdfIoQueueGetDevice(Queue);
    PHYDRA_FILTER_CONTEXT ctx = HydraGetFilterContext(device);
    PCONNECT_DATA connectData = NULL;
    size_t length = 0;

    UNREFERENCED_PARAMETER(OutputBufferLength);

    if (g_HydraInput.SafeModeBypass) {
        HydraForwardRequestAndForget(Request, ctx->IoTarget);
        return;
    }

    switch (IoControlCode) {
    case IOCTL_INTERNAL_KEYBOARD_CONNECT:
        if (InputBufferLength < sizeof(CONNECT_DATA)) {
            WdfRequestComplete(Request, STATUS_INVALID_PARAMETER);
            return;
        }
        status = WdfRequestRetrieveInputBuffer(
            Request,
            sizeof(CONNECT_DATA),
            (PVOID*)&connectData,
            &length
            );
        if (!NT_SUCCESS(status)) {
            WdfRequestComplete(Request, status);
            return;
        }

        WdfSpinLockAcquire(g_HydraInput.StateLock);
        if (ctx->UpperConnectData.ClassService != NULL) {
            WdfSpinLockRelease(g_HydraInput.StateLock);
            WdfRequestComplete(Request, STATUS_SHARING_VIOLATION);
            return;
        }

        ctx->UpperConnectData = *connectData;
        if (ctx->DeviceType != HYDRA_DEV_KEYBOARD) {
            if (ctx->DeviceType == HYDRA_DEV_MOUSE && g_HydraInput.Stats.attached_mice > 0) {
                g_HydraInput.Stats.attached_mice--;
            }
            ctx->DeviceType = HYDRA_DEV_KEYBOARD;
            g_HydraInput.Stats.attached_keyboards++;
            HydraRoutingRefreshDeviceLocked(ctx);
        }
        WdfSpinLockRelease(g_HydraInput.StateLock);

        connectData->ClassDeviceObject = WdfDeviceWdmGetDeviceObject(device);
        connectData->ClassService = (PVOID)HydraKbdServiceCallback;
        break;

    case IOCTL_INTERNAL_MOUSE_CONNECT:
        if (InputBufferLength < sizeof(CONNECT_DATA)) {
            WdfRequestComplete(Request, STATUS_INVALID_PARAMETER);
            return;
        }
        status = WdfRequestRetrieveInputBuffer(
            Request,
            sizeof(CONNECT_DATA),
            (PVOID*)&connectData,
            &length
            );
        if (!NT_SUCCESS(status)) {
            WdfRequestComplete(Request, status);
            return;
        }

        WdfSpinLockAcquire(g_HydraInput.StateLock);
        if (ctx->UpperConnectData.ClassService != NULL) {
            WdfSpinLockRelease(g_HydraInput.StateLock);
            WdfRequestComplete(Request, STATUS_SHARING_VIOLATION);
            return;
        }

        ctx->UpperConnectData = *connectData;
        if (ctx->DeviceType != HYDRA_DEV_MOUSE) {
            if (ctx->DeviceType == HYDRA_DEV_KEYBOARD && g_HydraInput.Stats.attached_keyboards > 0) {
                g_HydraInput.Stats.attached_keyboards--;
            }
            ctx->DeviceType = HYDRA_DEV_MOUSE;
            g_HydraInput.Stats.attached_mice++;
            HydraRoutingRefreshDeviceLocked(ctx);
        }
        WdfSpinLockRelease(g_HydraInput.StateLock);

        connectData->ClassDeviceObject = WdfDeviceWdmGetDeviceObject(device);
        connectData->ClassService = (PVOID)HydraMouServiceCallback;
        break;

    default:
        break;
    }

    HydraForwardRequestAndForget(Request, ctx->IoTarget);
}

static
ULONG
HydraGetActiveModifiers(
    _In_ const HYDRA_FILTER_CONTEXT* Ctx
    )
{
    ULONG mods = HYDRA_MOD_NONE;
    if (Ctx->CtrlDown)  mods |= HYDRA_MOD_CTRL;
    if (Ctx->AltDown)   mods |= HYDRA_MOD_ALT;
    if (Ctx->ShiftDown) mods |= HYDRA_MOD_SHIFT;
    if (Ctx->WinDown)   mods |= HYDRA_MOD_WIN;
    return mods;
}

static
BOOLEAN
HydraUpdateModifierState(
    _Inout_ PHYDRA_FILTER_CONTEXT Ctx,
    _In_ USHORT MakeCode,
    _In_ USHORT Flags
    )
{
    BOOLEAN isBreak = ((Flags & KEY_BREAK) != 0);
    BOOLEAN isE0 = ((Flags & KEY_E0) != 0);

    if (MakeCode == HYDRA_SCAN_CODE_CTRL) {
        Ctx->CtrlDown = !isBreak;
        return TRUE;
    }
    if (MakeCode == HYDRA_SCAN_CODE_ALT) {
        Ctx->AltDown = !isBreak;
        return TRUE;
    }
    if (!isE0 && (MakeCode == HYDRA_SCAN_CODE_LSHIFT || MakeCode == HYDRA_SCAN_CODE_RSHIFT)) {
        Ctx->ShiftDown = !isBreak;
        return TRUE;
    }
    if (isE0 && (MakeCode == HYDRA_SCAN_CODE_LWIN || MakeCode == HYDRA_SCAN_CODE_RWIN)) {
        Ctx->WinDown = !isBreak;
        return TRUE;
    }
    return FALSE;
}

_Use_decl_annotations_
VOID
HydraKbdServiceCallback(
    PDEVICE_OBJECT DeviceObject,
    PKEYBOARD_INPUT_DATA InputDataStart,
    PKEYBOARD_INPUT_DATA InputDataEnd,
    PULONG InputDataConsumed
    )
{
    WDFDEVICE device = WdfWdmDeviceGetWdfDeviceHandle(DeviceObject);
    PHYDRA_FILTER_CONTEXT ctx = HydraGetFilterContext(device);
    PSERVICE_CALLBACK_ROUTINE upperService;
    PDEVICE_OBJECT upperDevice;
    ULONG totalPackets = (ULONG)(InputDataEnd - InputDataStart);
    KEYBOARD_INPUT_DATA forwardBatch[HYDRA_BATCH_STACK_MAX];
    ULONG forwardCount = 0;
    ULONG i;

    upperService = (PSERVICE_CALLBACK_ROUTINE)ctx->UpperConnectData.ClassService;
    upperDevice = ctx->UpperConnectData.ClassDeviceObject;

    if (upperService == NULL || upperDevice == NULL) {
        *InputDataConsumed = totalPackets;
        return;
    }

    if (g_HydraInput.SafeModeBypass) {
        upperService(upperDevice, InputDataStart, InputDataEnd, InputDataConsumed);
        return;
    }

    WdfSpinLockAcquire(g_HydraInput.StateLock);

    for (i = 0; i < totalPackets; ++i) {
        KEYBOARD_INPUT_DATA pkt = InputDataStart[i];
        BOOLEAN isBreak = ((pkt.Flags & KEY_BREAK) != 0);
        BOOLEAN isModifierKey = HydraUpdateModifierState(ctx, pkt.MakeCode, pkt.Flags);
        ULONG currentMods = HydraGetActiveModifiers(ctx);
        ULONG seatId = ctx->AssignedSeatId;
        ULONG seatBit = (seatId >= 1 && seatId <= HYDRA_MAX_SEATS) ? (1UL << (seatId - 1)) : 0;
        ULONG evFlags = isBreak ? HYDRA_INPUT_EVENT_KEY_BREAK : HYDRA_INPUT_EVENT_KEY_MAKE;

        if ((pkt.Flags & KEY_E0) != 0) {
            evFlags |= HYDRA_INPUT_EVENT_KEY_E0;
        }

        g_HydraInput.Stats.kbd_packets_total++;

        /* Emergency Recovery Chord: Ctrl + Alt + F12 -> force all devices to Seat 1 */
        if (!isBreak &&
            pkt.MakeCode == HYDRA_SCAN_CODE_F12 &&
            ctx->CtrlDown &&
            ctx->AltDown) {
            HydraRoutingEmergencyResetAllLocked();
            g_HydraInput.Stats.hotkey_switches++;
            HydraRoutingPushEventLocked(
                ctx->DeviceHash,
                HYDRA_DEV_KEYBOARD,
                1,
                pkt.MakeCode,
                evFlags | HYDRA_INPUT_EVENT_EMERGENCY
                );
            continue;
        }

        /* Configured Kernel Switcher Chord (default Ctrl + F12) */
        if (!isBreak &&
            g_HydraInput.HotkeyConfig.enabled != 0 &&
            g_HydraInput.HotkeyConfig.scan_code != 0 &&
            pkt.MakeCode == (USHORT)g_HydraInput.HotkeyConfig.scan_code &&
            (currentMods & g_HydraInput.HotkeyConfig.modifiers) == g_HydraInput.HotkeyConfig.modifiers &&
            !ctx->AltDown) {
            ULONG newSeat = HydraRoutingCycleDeviceSeatLocked(ctx);
            g_HydraInput.Stats.hotkey_switches++;
            HydraRoutingPushEventLocked(
                ctx->DeviceHash,
                HYDRA_DEV_KEYBOARD,
                newSeat,
                pkt.MakeCode,
                evFlags | HYDRA_INPUT_EVENT_SWITCHED
                );
            continue;
        }

        /* Seat lock enforcement (allow modifier break packets through so keys do not stick) */
        if ((g_HydraInput.LockedSeatMask & seatBit) != 0 && !(isModifierKey && isBreak)) {
            g_HydraInput.Stats.packets_dropped_locked++;
            HydraRoutingPushEventLocked(
                ctx->DeviceHash,
                HYDRA_DEV_KEYBOARD,
                seatId,
                pkt.MakeCode,
                evFlags | HYDRA_INPUT_EVENT_DROPPED_LOCK
                );
            continue;
        }

        HydraRoutingPushEventLocked(
            ctx->DeviceHash,
            HYDRA_DEV_KEYBOARD,
            seatId,
            pkt.MakeCode,
            evFlags
            );

        if (seatId > 1) {
            pkt.UnitId = (USHORT)(seatId - 1);
            g_HydraInput.Stats.packets_redirected++;
        }

        forwardBatch[forwardCount++] = pkt;
        if (forwardCount == HYDRA_BATCH_STACK_MAX) {
            ULONG chunkConsumed = 0;
            WdfSpinLockRelease(g_HydraInput.StateLock);
            upperService(
                upperDevice,
                forwardBatch,
                forwardBatch + forwardCount,
                &chunkConsumed
                );
            forwardCount = 0;
            WdfSpinLockAcquire(g_HydraInput.StateLock);
        }
    }

    WdfSpinLockRelease(g_HydraInput.StateLock);

    if (forwardCount > 0) {
        ULONG chunkConsumed = 0;
        upperService(
            upperDevice,
            forwardBatch,
            forwardBatch + forwardCount,
            &chunkConsumed
            );
    }

    *InputDataConsumed = totalPackets;
}

_Use_decl_annotations_
VOID
HydraMouServiceCallback(
    PDEVICE_OBJECT DeviceObject,
    PMOUSE_INPUT_DATA InputDataStart,
    PMOUSE_INPUT_DATA InputDataEnd,
    PULONG InputDataConsumed
    )
{
    WDFDEVICE device = WdfWdmDeviceGetWdfDeviceHandle(DeviceObject);
    PHYDRA_FILTER_CONTEXT ctx = HydraGetFilterContext(device);
    PSERVICE_CALLBACK_ROUTINE upperService;
    PDEVICE_OBJECT upperDevice;
    ULONG totalPackets = (ULONG)(InputDataEnd - InputDataStart);
    MOUSE_INPUT_DATA forwardBatch[HYDRA_BATCH_STACK_MAX];
    ULONG forwardCount = 0;
    ULONG i;

    upperService = (PSERVICE_CALLBACK_ROUTINE)ctx->UpperConnectData.ClassService;
    upperDevice = ctx->UpperConnectData.ClassDeviceObject;

    if (upperService == NULL || upperDevice == NULL) {
        *InputDataConsumed = totalPackets;
        return;
    }

    if (g_HydraInput.SafeModeBypass) {
        upperService(upperDevice, InputDataStart, InputDataEnd, InputDataConsumed);
        return;
    }

    WdfSpinLockAcquire(g_HydraInput.StateLock);

    for (i = 0; i < totalPackets; ++i) {
        MOUSE_INPUT_DATA pkt = InputDataStart[i];
        ULONG seatId = ctx->AssignedSeatId;
        ULONG seatBit = (seatId >= 1 && seatId <= HYDRA_MAX_SEATS) ? (1UL << (seatId - 1)) : 0;
        ULONG evFlags = 0;
        ULONG evCode = pkt.ButtonFlags;

        if (pkt.LastX != 0 || pkt.LastY != 0) {
            evFlags |= HYDRA_INPUT_EVENT_MOUSE_MOVE;
        }
        if ((pkt.ButtonFlags & (MOUSE_BUTTON_1_DOWN | MOUSE_BUTTON_1_UP |
                                MOUSE_BUTTON_2_DOWN | MOUSE_BUTTON_2_UP |
                                MOUSE_BUTTON_3_DOWN | MOUSE_BUTTON_3_UP |
                                MOUSE_BUTTON_4_DOWN | MOUSE_BUTTON_4_UP |
                                MOUSE_BUTTON_5_DOWN | MOUSE_BUTTON_5_UP)) != 0) {
            evFlags |= HYDRA_INPUT_EVENT_MOUSE_BUTTON;
        }
        if ((pkt.ButtonFlags & MOUSE_WHEEL) != 0) {
            evFlags |= HYDRA_INPUT_EVENT_MOUSE_WHEEL;
            evCode = (ULONG)pkt.ButtonData;
        }

        g_HydraInput.Stats.mou_packets_total++;

        if ((g_HydraInput.LockedSeatMask & seatBit) != 0) {
            g_HydraInput.Stats.packets_dropped_locked++;
            HydraRoutingPushEventLocked(
                ctx->DeviceHash,
                HYDRA_DEV_MOUSE,
                seatId,
                evCode,
                evFlags | HYDRA_INPUT_EVENT_DROPPED_LOCK
                );
            continue;
        }

        HydraRoutingPushEventLocked(
            ctx->DeviceHash,
            HYDRA_DEV_MOUSE,
            seatId,
            evCode,
            evFlags
            );

        if (seatId > 1) {
            pkt.UnitId = (USHORT)(seatId - 1);
            g_HydraInput.Stats.packets_redirected++;
        }

        forwardBatch[forwardCount++] = pkt;
        if (forwardCount == HYDRA_BATCH_STACK_MAX) {
            ULONG chunkConsumed = 0;
            WdfSpinLockRelease(g_HydraInput.StateLock);
            upperService(
                upperDevice,
                forwardBatch,
                forwardBatch + forwardCount,
                &chunkConsumed
                );
            forwardCount = 0;
            WdfSpinLockAcquire(g_HydraInput.StateLock);
        }
    }

    WdfSpinLockRelease(g_HydraInput.StateLock);

    if (forwardCount > 0) {
        ULONG chunkConsumed = 0;
        upperService(
            upperDevice,
            forwardBatch,
            forwardBatch + forwardCount,
            &chunkConsumed
            );
    }

    *InputDataConsumed = totalPackets;
}
