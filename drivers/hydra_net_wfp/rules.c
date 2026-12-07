/*++

Module Name:
    rules.c

Abstract:
    EX_SPIN_LOCK-protected per-seat IPv4 rule table and HydraDesk 3-mode
    Application/Folder path matching engine (all_apps, selected_only,
    all_except_selected) handling both NT device paths (\Device\HarddiskVolumeN\...)
    and normalized Win32 drive paths (C:\...).

--*/

#include "hydra_net_wfp.h"

static __inline
WCHAR
HydraToUpperW(
    _In_ WCHAR Ch
    )
{
    if (Ch >= L'a' && Ch <= L'z') {
        return (WCHAR)(Ch - (L'a' - L'A'));
    }
    if (Ch == L'/') {
        return L'\\';
    }
    return Ch;
}

/*
 * Normalizes either "\Device\HarddiskVolume3\Program Files\App\a.exe"
 * or "C:\Program Files\App\a.exe" to its volume-relative path starting with '\':
 * "\Program Files\App\a.exe".
 */
static
PCWSTR
HydraStripVolumePrefix(
    _In_ PCWSTR Path,
    _In_ ULONG CharLen,
    _Out_ PULONG OutLen
    )
{
    /* Win32 drive letter form: "C:\..." -> "\..." */
    if (CharLen >= 3 &&
        ((Path[0] >= L'A' && Path[0] <= L'Z') || (Path[0] >= L'a' && Path[0] <= L'z')) &&
        Path[1] == L':' &&
        (Path[2] == L'\\' || Path[2] == L'/')) {
        *OutLen = CharLen - 2;
        return Path + 2;
    }

    /* NT device path form: "\Device\HarddiskVolumeX\..." -> find 3rd backslash */
    if (CharLen > 8 && Path[0] == L'\\') {
        ULONG slashes = 0;
        ULONG i;
        for (i = 0; i < CharLen; ++i) {
            if (Path[i] == L'\\') {
                slashes++;
                if (slashes == 3) {
                    *OutLen = CharLen - i;
                    return Path + i;
                }
            }
        }
    }

    *OutLen = CharLen;
    return Path;
}

static
ULONG
HydraWideLenBounded(
    _In_ const uint16_t* Str,
    _In_ ULONG MaxChars
    )
{
    ULONG len = 0;
    while (len < MaxChars && Str[len] != 0) {
        len++;
    }
    return len;
}

static
BOOLEAN
HydraPathMatchesRule(
    _In_ PCWSTR NtImagePath,
    _In_ ULONG NtImageChars,
    _In_ const HYDRA_NET_APP_RULE* Rule
    )
{
    ULONG ruleRawLen = HydraWideLenBounded(Rule->path, HYDRA_MAX_PATH_CHARS);
    ULONG imgRelLen = 0;
    ULONG ruleRelLen = 0;
    PCWSTR imgRel;
    PCWSTR ruleRel;
    ULONG i;

    if (NtImageChars == 0 || ruleRawLen == 0) {
        return FALSE;
    }

    /* Trim trailing backslash from folder rules for clean boundary checks */
    while (ruleRawLen > 1 &&
           (Rule->path[ruleRawLen - 1] == L'\\' || Rule->path[ruleRawLen - 1] == L'/')) {
        ruleRawLen--;
    }

    imgRel = HydraStripVolumePrefix(NtImagePath, NtImageChars, &imgRelLen);
    ruleRel = HydraStripVolumePrefix((PCWSTR)Rule->path, ruleRawLen, &ruleRelLen);

    if (ruleRelLen == 0 || imgRelLen == 0) {
        return FALSE;
    }

    if (Rule->kind == HYDRA_NET_RULE_KIND_FOLDER) {
        if (imgRelLen < ruleRelLen) {
            return FALSE;
        }
        for (i = 0; i < ruleRelLen; ++i) {
            if (HydraToUpperW(imgRel[i]) != HydraToUpperW(ruleRel[i])) {
                return FALSE;
            }
        }
        /* Must match full path or stop at a directory boundary '\' */
        if (imgRelLen == ruleRelLen || HydraToUpperW(imgRel[ruleRelLen]) == L'\\') {
            return TRUE;
        }
        return FALSE;
    }

    /* HYDRA_NET_RULE_KIND_APP: full normalized relative path match OR filename-only match */
    if (imgRelLen == ruleRelLen) {
        BOOLEAN exact = TRUE;
        for (i = 0; i < ruleRelLen; ++i) {
            if (HydraToUpperW(imgRel[i]) != HydraToUpperW(ruleRel[i])) {
                exact = FALSE;
                break;
            }
        }
        if (exact) {
            return TRUE;
        }
    }

    /* If rule is a bare executable name (e.g. "steam.exe"), compare against image basename */
    if (ruleRel[0] != L'\\' && imgRelLen > ruleRelLen) {
        ULONG baseOffset = imgRelLen - ruleRelLen;
        if (HydraToUpperW(imgRel[baseOffset - 1]) == L'\\') {
            for (i = 0; i < ruleRelLen; ++i) {
                if (HydraToUpperW(imgRel[baseOffset + i]) != HydraToUpperW(ruleRel[i])) {
                    return FALSE;
                }
            }
            return TRUE;
        }
    }

    return FALSE;
}

_Use_decl_annotations_
VOID
HydraNetRulesInit(
    VOID
    )
{
    g_HydraNet.RulesLock = 0;
    g_HydraNet.SeatRuleCount = 0;
    g_HydraNet.AppRuleCount = 0;
}

_Use_decl_annotations_
NTSTATUS
HydraNetRulesReplace(
    const HYDRA_NET_RULES_TABLE* Table,
    SIZE_T BufferLength
    )
{
    KIRQL oldIrql;
    ULONG i;

    if (Table == NULL || BufferLength < sizeof(HYDRA_NET_RULES_TABLE)) {
        return STATUS_BUFFER_TOO_SMALL;
    }

    if (Table->abi_version != HYDRA_IOCTL_ABI_VERSION) {
        return STATUS_REVISION_MISMATCH;
    }

    if (Table->seat_rule_count > HYDRA_MAX_SEATS ||
        Table->app_rule_count > HYDRA_MAX_IP_APPS) {
        return STATUS_INVALID_PARAMETER;
    }

    oldIrql = ExAcquireSpinLockExclusive(&g_HydraNet.RulesLock);

    RtlZeroMemory(g_HydraNet.SeatRules, sizeof(g_HydraNet.SeatRules));
    RtlZeroMemory(g_HydraNet.AppRules, sizeof(g_HydraNet.AppRules));

    g_HydraNet.SeatRuleCount = Table->seat_rule_count;
    g_HydraNet.AppRuleCount = Table->app_rule_count;

    for (i = 0; i < Table->seat_rule_count; ++i) {
        g_HydraNet.SeatRules[i] = Table->seat_rules[i];
    }

    for (i = 0; i < Table->app_rule_count; ++i) {
        g_HydraNet.AppRules[i] = Table->app_rules[i];
        g_HydraNet.AppRules[i].path[HYDRA_MAX_PATH_CHARS - 1] = 0;
    }

    ExReleaseSpinLockExclusive(&g_HydraNet.RulesLock, oldIrql);
    return STATUS_SUCCESS;
}

_Use_decl_annotations_
VOID
HydraNetRulesClear(
    VOID
    )
{
    KIRQL oldIrql = ExAcquireSpinLockExclusive(&g_HydraNet.RulesLock);
    g_HydraNet.SeatRuleCount = 0;
    g_HydraNet.AppRuleCount = 0;
    RtlZeroMemory(g_HydraNet.SeatRules, sizeof(g_HydraNet.SeatRules));
    RtlZeroMemory(g_HydraNet.AppRules, sizeof(g_HydraNet.AppRules));
    ExReleaseSpinLockExclusive(&g_HydraNet.RulesLock, oldIrql);
}

_Use_decl_annotations_
BOOLEAN
HydraNetRulesEvaluate(
    ULONG SessionId,
    const FWP_BYTE_BLOB* AppIdBlob,
    BOOLEAN IsBindLayer,
    PULONG TargetIpv4HostOrder,
    PULONG MatchedSeatId
    )
{
    KIRQL oldIrql;
    ULONG i;
    const HYDRA_NET_SEAT_RULE* matchedSeat = NULL;
    BOOLEAN shouldRedirect = FALSE;
    PCWSTR imgPath = NULL;
    ULONG imgChars = 0;

    *TargetIpv4HostOrder = 0;
    *MatchedSeatId = 0;

    if (AppIdBlob != NULL && AppIdBlob->data != NULL && AppIdBlob->size >= sizeof(WCHAR)) {
        imgPath = (PCWSTR)AppIdBlob->data;
        imgChars = AppIdBlob->size / sizeof(WCHAR);
        while (imgChars > 0 && imgPath[imgChars - 1] == L'\0') {
            imgChars--;
        }
    }

    oldIrql = ExAcquireSpinLockShared(&g_HydraNet.RulesLock);

    for (i = 0; i < g_HydraNet.SeatRuleCount; ++i) {
        const HYDRA_NET_SEAT_RULE* rule = &g_HydraNet.SeatRules[i];
        if (rule->session_id != SessionId) {
            continue;
        }
        if ((rule->flags & HYDRA_NET_SEAT_FLAG_ENABLED) == 0 || rule->ipv4_host_order == 0) {
            continue;
        }
        if (IsBindLayer &&
            (rule->flags & (HYDRA_NET_SEAT_FLAG_BIND | HYDRA_NET_SEAT_FLAG_CONNECT)) != 0 &&
            (rule->flags & HYDRA_NET_SEAT_FLAG_BIND) == 0) {
            continue;
        }
        if (!IsBindLayer &&
            (rule->flags & (HYDRA_NET_SEAT_FLAG_BIND | HYDRA_NET_SEAT_FLAG_CONNECT)) != 0 &&
            (rule->flags & HYDRA_NET_SEAT_FLAG_CONNECT) == 0) {
            continue;
        }
        matchedSeat = rule;
        break;
    }

    if (matchedSeat != NULL) {
        if (matchedSeat->binding_mode == HYDRA_IP_MODE_ALL_APPS) {
            shouldRedirect = TRUE;
        } else {
            BOOLEAN inList = FALSE;
            if (imgPath != NULL && imgChars > 0) {
                for (i = 0; i < g_HydraNet.AppRuleCount; ++i) {
                    const HYDRA_NET_APP_RULE* appRule = &g_HydraNet.AppRules[i];
                    if ((appRule->flags & HYDRA_NET_RULE_FLAG_ENABLED) == 0) {
                        continue;
                    }
                    if (HydraPathMatchesRule(imgPath, imgChars, appRule)) {
                        inList = TRUE;
                        break;
                    }
                }
            }

            if (matchedSeat->binding_mode == HYDRA_IP_MODE_SELECTED_ONLY) {
                shouldRedirect = inList;
            } else if (matchedSeat->binding_mode == HYDRA_IP_MODE_ALL_EXCEPT_SELECTED) {
                shouldRedirect = !inList;
            }
        }

        if (shouldRedirect) {
            *TargetIpv4HostOrder = matchedSeat->ipv4_host_order;
            *MatchedSeatId = matchedSeat->seat_id;
        }
    }

    ExReleaseSpinLockShared(&g_HydraNet.RulesLock, oldIrql);
    return shouldRedirect;
}

_Use_decl_annotations_
VOID
HydraNetSnapshotStats(
    PHYDRA_NET_STATS Stats
    )
{
    KIRQL oldIrql;
    ULONG i;

    RtlZeroMemory(Stats, sizeof(*Stats));

    Stats->bind_redirected_total = (uint64_t)InterlockedCompareExchange64(&g_HydraNet.BindRedirectedTotal, 0, 0);
    Stats->connect_redirected_total = (uint64_t)InterlockedCompareExchange64(&g_HydraNet.ConnectRedirectedTotal, 0, 0);
    Stats->flows_evaluated_total = (uint64_t)InterlockedCompareExchange64(&g_HydraNet.FlowsEvaluatedTotal, 0, 0);
    Stats->flows_bypassed_total = (uint64_t)InterlockedCompareExchange64(&g_HydraNet.FlowsBypassedTotal, 0, 0);
    Stats->callouts_registered = (uint32_t)InterlockedCompareExchange(&g_HydraNet.CalloutsRegistered, 0, 0);
    Stats->safe_mode_bypass = g_HydraNet.SafeModeBypass ? 1UL : 0UL;

    for (i = 0; i < HYDRA_MAX_SEATS; ++i) {
        Stats->per_seat_redirects[i] =
            (uint64_t)InterlockedCompareExchange64(&g_HydraNet.PerSeatRedirects[i], 0, 0);
    }

    oldIrql = ExAcquireSpinLockShared(&g_HydraNet.RulesLock);
    Stats->active_seat_rules = g_HydraNet.SeatRuleCount;
    Stats->active_app_rules = g_HydraNet.AppRuleCount;
    ExReleaseSpinLockShared(&g_HydraNet.RulesLock, oldIrql);
}
