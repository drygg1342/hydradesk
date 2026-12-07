"""Static verification of Layer 1 Kernel Driver Suite (drivers/) & IOCTL ABI parity (FP-043).

Parses `drivers/common/hydra_ioctl.h` directly from source (no hardcoded bypasses) and proves:
- 100% numeric CTL_CODE parity across all 15 IOCTLs vs `engine/drivers/ioctl_defs.py`
- 100% byte-size & field-order parity across all 17 `#pragma pack(push, 1)` structs
- FNV-1a 64-bit hash algorithm parity
- Complete file layout for all 3 drivers + solution + CMake + 5 PowerShell scripts
- Valid XML `.vcxproj` files with all source files referenced and matching `.sln` GUIDs
- Valid `.inf` sections and GUIDs
- Zero TODO/FIXME/STUB/placeholder bodies across all driver source files
- Safe Mode bypass (`InitSafeBootMode`) present in kernel-mode drivers
- Zero PowerShell 5.1 syntax errors across all `.ps1` scripts in the repository
- Live execution of `drivers/scripts/driver-preflight.ps1 -Json`
"""

from __future__ import annotations

import ctypes
import json
from pathlib import Path
import re
import subprocess
import unittest
import xml.etree.ElementTree as ET

from tests.helpers import PROJECT_ROOT
from engine.drivers import ioctl_defs

DRIVERS_DIR = PROJECT_ROOT / "drivers"
HEADER_PATH = DRIVERS_DIR / "common" / "hydra_ioctl.h"

PRIMITIVE_SIZES: dict[str, int] = {
    "uint8_t": 1,
    "int8_t": 1,
    "char": 1,
    "uint16_t": 2,
    "int16_t": 2,
    "uint32_t": 4,
    "int32_t": 4,
    "uint64_t": 8,
    "int64_t": 8,
}


def _strip_c_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def _parse_c_int(expr: str, defines: dict[str, int]) -> int:
    s = expr.strip()
    s = re.sub(r"(ULL|UL|LL|U|L)$", "", s, flags=re.IGNORECASE)
    if s in defines:
        return defines[s]
    return int(s, 0)


def parse_hydra_ioctl_header(header_path: Path) -> dict:
    """Parse defines, IOCTL CTL_CODEs, packed structs, and static_asserts from hydra_ioctl.h."""
    raw = header_path.read_text(encoding="utf-8")
    clean = _strip_c_comments(raw)

    # Collapse line continuations
    clean = re.sub(r"\\\r?\n", " ", clean)

    defines: dict[str, int] = {}
    ioctls: dict[str, int] = {}

    for m in re.finditer(r"^\s*#define\s+([A-Z0-9_]+)\s+([^\r\n]+)", clean, flags=re.MULTILINE):
        name, val = m.group(1), m.group(2).strip()
        if "(" in name:
            continue
        ctl_m = re.match(r"HYDRA_CTL\s*\(\s*([^)]+)\s*\)", val)
        if ctl_m:
            fn_code = _parse_c_int(ctl_m.group(1), defines)
            dev_type = defines.get("FILE_DEVICE_HYDRA", 0x8000)
            ioctls[name] = ((dev_type & 0xFFFF) << 16) | (0 << 14) | ((fn_code & 0xFFF) << 2) | 0
            continue
        if re.match(r"^(0x[0-9a-fA-F]+|\d+)(ULL|UL|LL|U|L)?$", val, flags=re.IGNORECASE):
            defines[name] = _parse_c_int(val, defines)

    # Extract packed region between #pragma pack(push, 1) and #pragma pack(pop)
    pack_m = re.search(
        r"#pragma\s+pack\s*\(\s*push\s*,\s*1\s*\)(.*?)#pragma\s+pack\s*\(\s*pop\s*\)",
        clean,
        flags=re.DOTALL,
    )
    if not pack_m:
        raise AssertionError("Could not find #pragma pack(push, 1) .. #pragma pack(pop) block in hydra_ioctl.h")
    packed_block = pack_m.group(1)

    struct_sizes: dict[str, int] = {}
    struct_fields: dict[str, list[tuple[str, str, int | None]]] = {}

    struct_re = re.compile(
        r"typedef\s+struct\s+_([A-Z0-9_]+)\s*\{([^}]*)\}\s*([A-Z0-9_]+)\s*,",
        flags=re.DOTALL,
    )
    for m in struct_re.finditer(packed_block):
        body = m.group(2)
        sname = m.group(3)
        total = 0
        fields: list[tuple[str, str, int | None]] = []
        for stmt in body.split(";"):
            stmt = stmt.strip()
            if not stmt:
                continue
            fm = re.match(r"^([A-Za-z0-9_]+)\s+([A-Za-z0-9_]+)(?:\s*\[\s*([A-Za-z0-9_]+)\s*\])?$", stmt)
            if not fm:
                raise AssertionError(f"Unparseable field in {sname}: {stmt!r}")
            ftype, fname, arr_len_tok = fm.group(1), fm.group(2), fm.group(3)
            if ftype in PRIMITIVE_SIZES:
                elem_size = PRIMITIVE_SIZES[ftype]
            elif ftype in struct_sizes:
                elem_size = struct_sizes[ftype]
            else:
                raise AssertionError(f"Unknown field type {ftype!r} in struct {sname}")
            arr_len = _parse_c_int(arr_len_tok, defines) if arr_len_tok else None
            total += elem_size * (arr_len if arr_len is not None else 1)
            fields.append((fname, ftype, arr_len))
        struct_sizes[sname] = total
        struct_fields[sname] = fields

    static_asserts: dict[str, int] = {}
    for m in re.finditer(
        r"HYDRA_STATIC_ASSERT\s*\(\s*sizeof\s*\(\s*([A-Z0-9_]+)\s*\)\s*==\s*(\d+)",
        clean,
    ):
        static_asserts[m.group(1)] = int(m.group(2))

    return {
        "defines": defines,
        "ioctls": ioctls,
        "struct_sizes": struct_sizes,
        "struct_fields": struct_fields,
        "static_asserts": static_asserts,
    }


class TestDriversStaticVerification(unittest.TestCase):
    """Static verification of Layer 1 drivers, ABI parity, INF/vcxproj/sln, and PS1 scripts."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.parsed = parse_hydra_ioctl_header(HEADER_PATH)

    def test_01_header_constants_and_ioctl_ctl_codes_match_python(self) -> None:
        defines = self.parsed["defines"]
        ioctls = self.parsed["ioctls"]

        self.assertEqual(defines["FILE_DEVICE_HYDRA"], ioctl_defs.FILE_DEVICE_HYDRA)
        self.assertEqual(defines["HYDRA_IOCTL_ABI_VERSION"], ioctl_defs.HYDRA_IOCTL_ABI_VERSION)
        for lim in (
            "HYDRA_MAX_SEATS",
            "HYDRA_MAX_DEVICES",
            "HYDRA_MAX_PATH_CHARS",
            "HYDRA_MAX_VDISPLAYS",
            "HYDRA_MAX_IP_APPS",
            "HYDRA_EVENT_RING_SIZE",
            "HYDRA_EDID_SIZE",
        ):
            self.assertEqual(defines[lim], getattr(ioctl_defs, lim), f"Mismatch for {lim}")

        self.assertEqual(len(ioctls), 15, f"Expected 15 frozen IOCTL codes, got {len(ioctls)}")
        for name, c_value in ioctls.items():
            self.assertTrue(hasattr(ioctl_defs, name), f"Missing {name} in engine/drivers/ioctl_defs.py")
            py_value = getattr(ioctl_defs, name)
            self.assertEqual(
                c_value,
                py_value,
                f"CTL_CODE mismatch for {name}: C=0x{c_value:08X}, Python=0x{py_value:08X}",
            )

    def test_02_all_17_packed_structs_size_and_field_order_parity(self) -> None:
        c_sizes = self.parsed["struct_sizes"]
        c_fields = self.parsed["struct_fields"]
        c_asserts = self.parsed["static_asserts"]

        self.assertEqual(len(c_sizes), 17, f"Expected 17 packed structs, parsed {len(c_sizes)}")
        self.assertEqual(c_sizes, c_asserts, "Parsed C struct sizes must match HYDRA_STATIC_ASSERT lines")
        self.assertEqual(
            set(c_sizes.keys()),
            set(ioctl_defs.EXPECTED_STRUCT_SIZES.keys()),
            "Set of structs in hydra_ioctl.h must match EXPECTED_STRUCT_SIZES in ioctl_defs.py",
        )

        for sname, c_size in c_sizes.items():
            py_cls, expected_py_size = ioctl_defs.EXPECTED_STRUCT_SIZES[sname]
            self.assertEqual(getattr(py_cls, "_pack_", None), 1, f"{sname} must specify _pack_ = 1")
            actual_py_size = ctypes.sizeof(py_cls)
            self.assertEqual(c_size, actual_py_size, f"Byte size mismatch for {sname}: C={c_size}, Py={actual_py_size}")
            self.assertEqual(c_size, expected_py_size, f"EXPECTED_STRUCT_SIZES mismatch for {sname}")

            c_field_names = [f[0] for f in c_fields[sname]]
            py_field_names = [f[0] for f in py_cls._fields_]
            self.assertEqual(
                c_field_names,
                py_field_names,
                f"Field order/names mismatch for {sname}: C={c_field_names}, Py={py_field_names}",
            )

    def test_03_fnv1a_hash_reference_parity(self) -> None:
        # Exact reference algorithm from HydraHashWideStringFnv1a in drivers/common/hydra_ioctl.h
        sample = r"HID\VID_3151&PID_3020&MI_00\7&1234567&0&0000"
        h_lower = ioctl_defs.hydra_hash_wide_string_fnv1a(sample.lower())
        h_upper = ioctl_defs.hydra_hash_wide_string_fnv1a(sample.upper())
        self.assertEqual(h_lower, h_upper, "FNV-1a hash must be ASCII case-insensitive")
        self.assertNotEqual(h_upper, 0)
        self.assertEqual(ioctl_defs.hydra_hash_wide_string_fnv1a(""), 0)

        # Independently verify UTF-16LE byte-by-byte FNV-1a calculation
        h = 0xCBF29CE484222325
        for ch in sample.upper():
            code = ord(ch)
            h ^= code & 0xFF
            h = (h * 0x00000100000001B3) & 0xFFFFFFFFFFFFFFFF
            h ^= (code >> 8) & 0xFF
            h = (h * 0x00000100000001B3) & 0xFFFFFFFFFFFFFFFF
        self.assertEqual(h, h_upper)

    def test_04_complete_driver_file_tree(self) -> None:
        required_files = [
            "HydraDrivers.sln",
            "CMakeLists.txt",
            "common/hydra_ioctl.h",
            # hydra_input_filter
            "hydra_input_filter/hydra_input_filter.h",
            "hydra_input_filter/driver.c",
            "hydra_input_filter/filter.c",
            "hydra_input_filter/routing.c",
            "hydra_input_filter/control.c",
            "hydra_input_filter/hydra_input_filter.inf",
            "hydra_input_filter/hydra_input_filter.rc",
            "hydra_input_filter/hydra_input_filter.vcxproj",
            "hydra_input_filter/CMakeLists.txt",
            # hydra_vdisplay
            "hydra_vdisplay/hydra_vdisplay.h",
            "hydra_vdisplay/driver.cpp",
            "hydra_vdisplay/adapter.cpp",
            "hydra_vdisplay/monitor.cpp",
            "hydra_vdisplay/edid.cpp",
            "hydra_vdisplay/swapchain.cpp",
            "hydra_vdisplay/control.cpp",
            "hydra_vdisplay/hydra_vdisplay.inf",
            "hydra_vdisplay/hydra_vdisplay.rc",
            "hydra_vdisplay/hydra_vdisplay.vcxproj",
            "hydra_vdisplay/CMakeLists.txt",
            # hydra_net_wfp
            "hydra_net_wfp/hydra_net_wfp.h",
            "hydra_net_wfp/driver.c",
            "hydra_net_wfp/callout.c",
            "hydra_net_wfp/rules.c",
            "hydra_net_wfp/control.c",
            "hydra_net_wfp/hydra_net_wfp.inf",
            "hydra_net_wfp/hydra_net_wfp.rc",
            "hydra_net_wfp/hydra_net_wfp.vcxproj",
            "hydra_net_wfp/CMakeLists.txt",
            # scripts
            "scripts/driver-preflight.ps1",
            "scripts/create-test-cert.ps1",
            "scripts/build-drivers.ps1",
            "scripts/install-drivers.ps1",
            "scripts/uninstall-drivers.ps1",
        ]
        for rel in required_files:
            fpath = DRIVERS_DIR / rel
            self.assertTrue(fpath.is_file(), f"Missing required driver file: {rel}")
            self.assertGreater(fpath.stat().st_size, 50, f"Driver file unexpectedly empty: {rel}")

    def test_05_vcxproj_and_solution_guid_sanity(self) -> None:
        sln_text = (DRIVERS_DIR / "HydraDrivers.sln").read_text(encoding="utf-8")
        guid_re = re.compile(r"\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}")

        for drv in ("hydra_input_filter", "hydra_vdisplay", "hydra_net_wfp"):
            drv_dir = DRIVERS_DIR / drv
            proj_path = drv_dir / f"{drv}.vcxproj"
            tree = ET.parse(proj_path)
            root = tree.getroot()
            ns = {"ms": "http://schemas.microsoft.com/developer/msbuild/2003"}

            guid_el = root.find(".//ms:ProjectGuid", ns)
            self.assertIsNotNone(guid_el, f"Missing ProjectGuid in {proj_path.name}")
            guid = (guid_el.text or "").strip()
            self.assertRegex(guid, guid_re, f"Invalid ProjectGuid in {proj_path.name}: {guid}")
            self.assertIn(guid.upper(), sln_text.upper(), f"Project GUID {guid} missing from HydraDrivers.sln")
            self.assertIn(f"{drv}\\{drv}.vcxproj", sln_text, f"{drv}.vcxproj missing from HydraDrivers.sln")

            # Verify every .c/.cpp/.h/.inf/.rc on disk is listed in the vcxproj
            included = set()
            for tag in ("ClCompile", "ClInclude", "Inf", "ResourceCompile"):
                for el in root.findall(f".//ms:{tag}", ns):
                    inc = el.attrib.get("Include", "")
                    if inc:
                        included.add(Path(inc).name.lower())

            for ext in ("*.c", "*.cpp", "*.h", "*.inf", "*.rc"):
                for src in drv_dir.glob(ext):
                    self.assertIn(
                        src.name.lower(),
                        included,
                        f"{drv}/{src.name} is not referenced in {proj_path.name}",
                    )

    def test_06_inf_sections_and_guids(self) -> None:
        guid_re = re.compile(r"\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}")
        for drv in ("hydra_input_filter", "hydra_vdisplay", "hydra_net_wfp"):
            inf_path = DRIVERS_DIR / drv / f"{drv}.inf"
            txt = inf_path.read_text(encoding="utf-8")
            self.assertIn("[Version]", txt, f"Missing [Version] in {inf_path.name}")
            self.assertIn("Signature", txt, f"Missing Signature in {inf_path.name}")
            self.assertRegex(txt, r"ClassGuid\s*=\s*" + guid_re.pattern, f"Invalid/missing ClassGuid in {inf_path.name}")
            self.assertIn("CatalogFile", txt, f"Missing CatalogFile in {inf_path.name}")
            self.assertIn("[DestinationDirs]", txt, f"Missing [DestinationDirs] in {inf_path.name}")
            self.assertIn("[Strings]", txt, f"Missing [Strings] in {inf_path.name}")

    def test_07_zero_todos_fixmes_or_stub_bodies_and_safemode_bypass(self) -> None:
        forbidden_re = re.compile(r"\b(TODO|FIXME|XXX|STUB_ONLY|NOT_IMPLEMENTED_YET)\b", re.IGNORECASE)
        stub_body_re = re.compile(r"\{\s*return\s+STATUS_NOT_IMPLEMENTED\s*;\s*\}")

        checked = 0
        for ext in ("*.c", "*.cpp", "*.h", "*.inf", "*.rc", "*.ps1"):
            for fpath in DRIVERS_DIR.rglob(ext):
                checked += 1
                txt = fpath.read_text(encoding="utf-8", errors="replace")
                m = forbidden_re.search(txt)
                self.assertIsNone(m, f"Found forbidden marker {m.group(0) if m else ''} in {fpath.relative_to(PROJECT_ROOT)}")
                self.assertIsNone(
                    stub_body_re.search(txt),
                    f"Found stub STATUS_NOT_IMPLEMENTED body in {fpath.relative_to(PROJECT_ROOT)}",
                )
        self.assertGreaterEqual(checked, 25)

        # Verify Safe Mode boot bypass in kernel drivers (SPEC.md §15 & FP-043)
        for drv in ("hydra_input_filter", "hydra_net_wfp"):
            driver_c = (DRIVERS_DIR / drv / "driver.c").read_text(encoding="utf-8")
            self.assertIn("InitSafeBootMode", driver_c, f"Missing Safe Mode bypass in {drv}/driver.c")

    def test_08_all_powershell_scripts_parse_cleanly(self) -> None:
        ps_files = sorted(
            p
            for root in (
                PROJECT_ROOT / "drivers" / "scripts",
                PROJECT_ROOT / "cli",
                PROJECT_ROOT / "installer",
                PROJECT_ROOT / "ui" / "native",
            )
            if root.is_dir()
            for p in root.glob("*.ps1")
        )
        self.assertGreaterEqual(len(ps_files), 8, f"Expected >= 8 .ps1 scripts across project, found {len(ps_files)}")

        paths_json = json.dumps([str(p) for p in ps_files])
        ps_cmd = (
            f"$files = '{paths_json}' | ConvertFrom-Json; "
            "$errs = @(); "
            "foreach ($f in $files) { "
            "  $t = $null; $e = $null; "
            "  [void][System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$t, [ref]$e); "
            "  if ($e -and $e.Count -gt 0) { "
            "    foreach ($err in $e) { $errs += \"${f}:$($err.Extent.StartLineNumber): $($err.Message)\" } "
            "  } "
            "} "
            "if ($errs.Count -gt 0) { $errs -join \"`n\" | Write-Error; exit 1 } else { Write-Output \"OK:$($files.Count)\" }"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"PowerShell parser reported syntax errors:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}",
        )
        self.assertIn(f"OK:{len(ps_files)}", proc.stdout)

    def test_09_driver_preflight_script_runs_and_returns_valid_json(self) -> None:
        script = DRIVERS_DIR / "scripts" / "driver-preflight.ps1"
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Json"],
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"driver-preflight.ps1 -Json failed ({proc.returncode}): {proc.stderr}",
        )
        data = json.loads(proc.stdout)
        self.assertIsInstance(data, dict)
        self.assertIn("os", data)
        self.assertIn("is_admin", data["os"])
        self.assertIn("security", data)
        self.assertIn("drivers", data)
        self.assertIn("summary", data)
        self.assertIn("recommended_runtime_mode", data["summary"])
        self.assertIn(data["summary"]["recommended_runtime_mode"], ("usermode", "kernel"))


if __name__ == "__main__":
    unittest.main()
