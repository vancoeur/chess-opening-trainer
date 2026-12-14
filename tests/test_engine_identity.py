"""Kennung der Engine-Datei: eine neue Signatur darf den Zwischenspeicher nicht entwerten."""
import struct

from opening_trainer import engine_analysis as ea


def _macho(code: bytes, signature: bytes) -> bytes:
    """Kleinstes 64-Bit-Mach-O: ein Segment mit einem Abschnitt, dahinter die »Signatur«."""
    cmds_len = 72 + 80 + 16
    offset = 32 + cmds_len
    header = struct.pack("<8I", 0xfeedfacf, 0x0100000c, 0, 2, 2, cmds_len, 0, 0)
    segment = struct.pack("<II16s4Q4I", 0x19, 72 + 80, b"__TEXT", 0, len(code), 0, offset + len(code), 7, 5, 1, 0)
    section = struct.pack("<16s16s2Q8I", b"__text", b"__TEXT", 0, len(code), offset, 0, 0, 0, 0, 0, 0, 0)
    sign = struct.pack("<4I", 0x1d, 16, offset + len(code), len(signature))
    return header + segment + section + sign + code + signature


def _id(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return ea.binary_identity(p)


def test_new_signature_keeps_the_identity(tmp_path):
    a = _id(tmp_path, "a", _macho(b"rechenwerk" * 100, b"alt" * 50))
    b = _id(tmp_path, "b", _macho(b"rechenwerk" * 100, b"ganz neu" * 90))
    assert a == b and a.startswith("code:")


def test_changed_code_changes_the_identity(tmp_path):
    a = _id(tmp_path, "a", _macho(b"rechenwerk" * 100, b"sig"))
    b = _id(tmp_path, "b", _macho(b"rechenwerK" * 100, b"sig"))
    assert a != b


def test_other_files_use_the_whole_content(tmp_path):
    for name, data in (("skript", b"#!/bin/sh\necho engine\n"), ("kaputt", _macho(b"x" * 40, b"")[:60])):
        p = tmp_path / name
        p.write_bytes(data)
        assert ea.binary_identity(p) == ea.file_sha256(p)
    assert ea.binary_identity(tmp_path / "fehlt") is None
