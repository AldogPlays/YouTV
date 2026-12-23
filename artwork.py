"""Accept the small, static RGB/RGBA PNGs produced by the inspector canvas."""
import base64
import struct
import zlib


def logo(value):
    try:
        if not isinstance(value, str) or len(value) > 87384:
            raise ValueError
        data = base64.b64decode(value, validate=True)
        if len(data) > 65536 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError
        return base64.b64encode(_validate(data)).decode()
    except (ValueError, struct.error, zlib.error):
        raise ValueError("Choose a valid PNG logo up to 512 × 512 pixels and 64 KiB.") from None


def _validate(data):
    # Drop ancillary chunks (including text and profiles) before publication.
    output = bytearray(data[:8])
    compressed = bytearray()
    pos = 8
    while pos < len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + length + 12
        payload = data[pos + 8:end - 4]
        crc, = struct.unpack_from(">I", data, end - 4)
        if zlib.crc32(kind + payload) != crc:
            raise ValueError
        if pos == 8:
            if kind != b"IHDR":
                raise ValueError
            width, height, depth, color, method, filtering, interlace = struct.unpack(">IIBBBBB", payload)
            if (not 1 <= width <= 512 or not 1 <= height <= 512 or depth != 8
                    or color not in (2, 6) or method or filtering or interlace):
                raise ValueError
            stride = 1 + width * (3 if color == 2 else 4)
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            if payload or end != len(data):
                raise ValueError
            decoder = zlib.decompressobj()
            size = stride * height
            pixels = decoder.decompress(compressed, size + 1)
            if (not decoder.eof or decoder.unused_data or len(pixels) != size
                    or any(f > 4 for f in pixels[::stride])):
                raise ValueError
            return output + data[pos:end]
        elif kind[:1].islower() and kind != b"acTL":
            pos = end
            continue
        else:
            raise ValueError
        output.extend(data[pos:end])
        pos = end
    raise ValueError
