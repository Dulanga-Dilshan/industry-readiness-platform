"""Recognize bounded raster icon formats without executing or decompressing images."""

import struct
import zlib


def _size(width, height):
    return 16 <= width <= 2048 and 16 <= height <= 2048


def _png(data):
    if len(data) < 45:
        return False
    pos = 8
    has_image = False
    while pos + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + length
        if end > len(data):
            return False
        chunk = data[pos + 8:end - 4]
        if pos == 8 and (kind != b"IHDR" or length != 13 or not _size(*struct.unpack_from(">II", chunk))):
            return False
        if zlib.crc32(data[pos + 4:end - 4]) != int.from_bytes(data[end - 4:end], "big"):
            return False
        if kind == b"IDAT" and length:
            has_image = True
        if kind == b"IEND":
            return length == 0 and has_image and end == len(data)
        pos = end
    return False


def _jpeg(data):
    if not data.endswith(b"\xff\xd9"):
        return False
    pos = 2
    dimensions = False
    while pos + 4 <= len(data) and data[pos] == 255:
        marker = data[pos + 1]
        length = int.from_bytes(data[pos + 2:pos + 4], "big")
        if length < 2 or pos + 2 + length > len(data):
            return False
        if marker in {0xC0, 0xC1, 0xC2} and length >= 8:
            height, width = struct.unpack_from(">HH", data, pos + 5)
            dimensions = _size(width, height)
        if marker == 0xDA:
            return dimensions and pos + 2 + length < len(data) - 2
        pos += 2 + length
    return False


def _ico(data):
    if len(data) < 22:
        return False
    count = int.from_bytes(data[4:6], "little")
    if not 1 <= count <= 32 or 6 + 16 * count > len(data):
        return False
    for pos in range(6, 6 + 16 * count, 16):
        width, height = data[pos] or 256, data[pos + 1] or 256
        size, offset = struct.unpack_from("<II", data, pos + 8)
        if not _size(width, height) or offset < 6 + 16 * count or offset + size > len(data):
            continue
        image = data[offset:offset + size]
        if image.startswith(b"\x89PNG\r\n\x1a\n") and _png(image):
            return True
        if len(image) >= 40:
            header, stored_width, stored_height = struct.unpack_from("<Iii", image)
            if 40 <= header < len(image) and stored_width == width and stored_height == 2 * height:
                depth = int.from_bytes(image[14:16], "little")
                if depth in {24, 32} and len(image) - header >= ((width * depth + 31) // 32) * 4 * height:
                    return True
    return False


def valid_image(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _png(data)
    if data.startswith(b"\xff\xd8"):
        return _jpeg(data)
    if data.startswith(b"\x00\x00\x01\x00"):
        return _ico(data)
    return False
