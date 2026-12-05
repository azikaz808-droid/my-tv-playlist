#!/usr/bin/env python3
"""Inspector for APKs: package, version, min/target SDK, native ABIs, debuggable."""
import json
import struct
import sys
import zipfile
from pathlib import Path

RES_STRING_POOL = 0x0001
RES_XML_START_ELEMENT = 0x0102
TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11
TYPE_INT_BOOLEAN = 0x12


def parse_strings(data, offset):
    count = struct.unpack_from("<I", data, offset + 8)[0]
    flags = struct.unpack_from("<I", data, offset + 16)[0]
    start = offset + struct.unpack_from("<I", data, offset + 20)[0]
    utf8 = bool(flags & 0x100)
    out = []
    for i in range(count):
        rel = struct.unpack_from("<I", data, offset + 28 + 4 * i)[0]
        p = start + rel
        if utf8:
            n = data[p]
            p += 1 if n < 0x80 else 2
            if n >= 0x80:
                n = ((n & 0x3F) << 8) | data[p - 1] if n & 0x40 else n & 0x7F
            bl = data[p]
            p += 1
            out.append(data[p:p + bl].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", data, p)[0]
            p += 2
            out.append(data[p:p + 2 * n].decode("utf-16-le", "replace"))
    return out


def str_at(strings, idx):
    return strings[idx] if 0 <= idx < len(strings) else ""


def inspect(apk: Path):
    info = {"file": apk.name, "package": "", "versionName": "", "versionCode": None,
            "minSdk": None, "targetSdk": None, "debuggable": None, "abis": []}
    try:
        with zipfile.ZipFile(apk) as z:
            data = z.read("AndroidManifest.xml")
            libs = sorted({n.split("/")[1] for n in z.namelist()
                           if n.startswith("lib/") and n.count("/") >= 2})
            info["abis"] = libs
    except Exception as exc:
        info["error"] = str(exc)
        return info

    offset, strings = 8, []
    while offset + 8 <= len(data):
        ctype, header_size, chunk_size = struct.unpack_from("<HHI", data, offset)
        if chunk_size < 8 or offset + chunk_size > len(data):
            break
        if ctype == RES_STRING_POOL:
            strings = parse_strings(data, offset)
        elif ctype == RES_XML_START_ELEMENT:
            tag = str_at(strings, struct.unpack_from("<I", data, offset + 20)[0])
            attr_start = struct.unpack_from("<H", data, offset + 24)[0]
            attr_size = struct.unpack_from("<H", data, offset + 26)[0]
            attr_count = struct.unpack_from("<H", data, offset + 28)[0]
            base = offset + 16 + attr_start
            attrs = {}
            for i in range(attr_count):
                a = base + i * attr_size
                name = str_at(strings, struct.unpack_from("<I", data, a + 4)[0])
                raw = struct.unpack_from("<I", data, a + 8)[0]
                atype = data[a + 15]
                adata = struct.unpack_from("<I", data, a + 16)[0]
                if raw != 0xFFFFFFFF:
                    val = str_at(strings, raw)
                elif atype == TYPE_STRING:
                    val = str_at(strings, adata)
                elif atype in (TYPE_INT_DEC, TYPE_INT_HEX):
                    val = adata
                elif atype == TYPE_INT_BOOLEAN:
                    val = adata != 0
                else:
                    val = adata
                attrs[name] = val
            if tag == "manifest":
                info["package"] = attrs.get("package", "")
                info["versionName"] = attrs.get("versionName", "")
                info["versionCode"] = attrs.get("versionCode")
            elif tag == "uses-sdk":
                info["minSdk"] = attrs.get("minSdkVersion")
                info["targetSdk"] = attrs.get("targetSdkVersion")
            elif tag == "application":
                info["debuggable"] = attrs.get("debuggable")
        offset += chunk_size
    return info


def main() -> int:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "apks")
    rows = [inspect(p) for p in sorted(folder.glob("*.apk"))]
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

