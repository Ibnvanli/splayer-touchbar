#!/usr/bin/env python3
"""
精确替换 asar 里的单个文件，保留所有 unpacked 标记和结构。

用法：
    python3 rebuild_asar.py <原始.asar> <新文件> <输出.asar> [asar内路径]

示例：
    python3 rebuild_asar.py app.asar.orig index.js app.asar.new out/main/index.js
"""
import struct, json, sys, os

def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 1

    src      = sys.argv[1]
    new_file = sys.argv[2]
    dst      = sys.argv[3]
    target   = sys.argv[4] if len(sys.argv) > 4 else "out/main/index.js"

    data = open(src, "rb").read()
    f1, hdr_size, hdr_str_size, json_size = struct.unpack("<IIII", data[:16])

    aligned = (json_size + 3) & ~3
    if hdr_size != 8 + aligned:
        print(f"❌ header size 校验失败: {hdr_size} != {8+aligned}")
        return 1
    if hdr_str_size != 4 + aligned:
        print(f"❌ header string size 校验失败")
        return 1

    data_start = 16 + aligned
    header = json.loads(data[16:16+json_size].decode("utf-8"))

    # 定位目标
    parts = target.strip("/").split("/")
    node = header
    for p in parts:
        if p not in node.get("files", {}):
            print(f"❌ 找不到 {target}")
            return 1
        node = node["files"][p]

    old_off = int(node["offset"])
    old_sz  = int(node["size"])
    new_content = open(new_file, "rb").read()
    delta = len(new_content) - old_sz

    print(f"替换 {target}")
    print(f"  {old_sz} -> {len(new_content)} 字节 (delta {delta:+d})")

    node["size"] = len(new_content)
    if "integrity" in node:
        del node["integrity"]

    cnt = 0
    def bump(n):
        nonlocal cnt
        for name, ch in n.get("files", {}).items():
            if "offset" in ch and int(ch["offset"]) > old_off:
                ch["offset"] = str(int(ch["offset"]) + delta)
                cnt += 1
            if "files" in ch:
                bump(ch)
    bump(header)
    print(f"  调整 {cnt} 个文件 offset")

    new_json = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    json_len = len(new_json)              # ← padding 前的真实长度
    pad = (4 - json_len % 4) % 4
    new_json += b"\x00" * pad
    new_aligned = len(new_json)           # ← padding 后的长度

    out = bytearray()
    out += struct.pack("<IIII", 4, 8 + new_aligned, 4 + new_aligned, json_len)
    out += new_json
    out += data[data_start:data_start+old_off]
    out += new_content
    out += data[data_start+old_off+old_sz:]

    open(dst, "wb").write(out)
    print(f"✅ {dst}: {len(out)} 字节 (原 {len(data)})")

    # 自校验
    with open(dst, "rb") as f:
        d2 = f.read()
    a, b, c, e = struct.unpack("<IIII", d2[:16])
    al = (e + 3) & ~3
    assert b == 8 + al, f"hdr_size 校验失败 {b} != {8+al}"
    h2 = json.loads(d2[16:16+e].decode("utf-8").rstrip("\x00"))
    n2 = h2
    for p in parts:
        n2 = n2["files"][p]
    print(f"✅ 自校验通过: {target} size={n2['size']}")

    def count(n):
        c = 0
        for name, ch in n.get("files", {}).items():
            c += count(ch) if "files" in ch else 1
        return c
    print(f"✅ 文件总数: {count(h2)}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
