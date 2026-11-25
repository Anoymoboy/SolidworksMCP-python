"""Print the VBA source in a SOLIDWORKS .swp macro (an OLE compound file).

Minimal CFB reader (MS-CFB) plus MS-OVBA decompression; no third-party
packages. usage: read_swp.py FILE.swp
"""
import struct
import sys


def read_cfb(data: bytes) -> dict[str, bytes]:
    sector_shift, mini_shift = struct.unpack_from("<HH", data, 30)
    ssz, msz = 1 << sector_shift, 1 << mini_shift
    n_fat, first_dir, _, mini_cutoff, first_minifat, n_minifat, first_difat, n_difat = (
        struct.unpack_from("<IIIIIIII", data, 44)
    )
    difat = list(struct.unpack_from("<109I", data, 76))
    sec = first_difat
    for _ in range(n_difat):
        off = 512 + sec * ssz
        entries = struct.unpack_from(f"<{ssz // 4}I", data, off)
        difat += entries[:-1]
        sec = entries[-1]
    fat: list[int] = []
    for s in difat[:n_fat]:
        fat += struct.unpack_from(f"<{ssz // 4}I", data, 512 + s * ssz)

    def chain(start: int) -> bytes:
        out, s, seen = [], start, 0
        while s < 0xFFFFFFFA and seen < 100000:
            out.append(data[512 + s * ssz : 512 + (s + 1) * ssz])
            s, seen = fat[s], seen + 1
        return b"".join(out)

    directory = chain(first_dir)
    entries = []
    for i in range(len(directory) // 128):
        e = directory[i * 128 : (i + 1) * 128]
        name_len = struct.unpack_from("<H", e, 64)[0]
        name = e[: max(name_len - 2, 0)].decode("utf-16-le", "ignore")
        kind = e[66]
        start, size = struct.unpack_from("<IQ", e, 116)
        entries.append((name, kind, start, size))
    root = entries[0]
    mini_stream = chain(root[2])
    minifat = (
        list(struct.unpack_from(f"<{len(chain(first_minifat)) // 4}I", chain(first_minifat)))
        if n_minifat
        else []
    )

    def mini_chain(start: int) -> bytes:
        out, s = [], start
        while s < 0xFFFFFFFA:
            out.append(mini_stream[s * msz : (s + 1) * msz])
            s = minifat[s]
        return b"".join(out)

    streams = {}
    for name, kind, start, size in entries[1:]:
        if kind != 2:
            continue
        raw = mini_chain(start) if size < mini_cutoff else chain(start)
        streams[name] = raw[:size]
    return streams


def decompress(buf: bytes) -> bytes:
    """MS-OVBA 2.4.1 decompression of a CompressedContainer."""
    if not buf or buf[0] != 1:
        raise ValueError("not a compressed container")
    out = bytearray()
    pos = 1
    while pos < len(buf):
        header = struct.unpack_from("<H", buf, pos)[0]
        size = (header & 0x0FFF) + 3
        compressed = header & 0x8000
        chunk_end = min(pos + size, len(buf))
        pos += 2
        start = len(out)
        if not compressed:
            out += buf[pos : pos + 4096]
            pos += 4096
            continue
        while pos < chunk_end:
            flags = buf[pos]
            pos += 1
            for bit in range(8):
                if pos >= chunk_end:
                    break
                if not flags & (1 << bit):
                    out.append(buf[pos])
                    pos += 1
                else:
                    token = struct.unpack_from("<H", buf, pos)[0]
                    pos += 2
                    d = len(out) - start
                    bits = max((d - 1).bit_length(), 4)
                    length_mask = 0xFFFF >> bits
                    offset = (token >> (16 - bits)) + 1
                    length = (token & length_mask) + 3
                    for _ in range(length):
                        out.append(out[-offset])
    return bytes(out)


def main() -> None:
    streams = read_cfb(open(sys.argv[1], "rb").read())
    for name, raw in streams.items():
        for i in range(len(raw)):
            if raw[i] != 1:
                continue
            try:
                text = decompress(raw[i:]).decode("latin-1")
            except Exception:
                continue
            if "Attribute VB_Name" in text and len(text) > 40:
                print(f"===== {name} (offset {i})")
                print(text)
                break


if __name__ == "__main__":
    main()
