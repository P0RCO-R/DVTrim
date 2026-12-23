"""Shared helpers for the P1-B1 scalar-core test harness.

Reads/writes uncompressed 16-bit RGB TIFFs (single- or multi-strip), parses
CM 2.9 XMLs with the validated Python reference, and defines the test sets.
"""
from __future__ import annotations
import struct
import sys
from pathlib import Path
import numpy as np

ROOT = Path("/mnt/data/DV")
P1 = ROOT / "work/v1_2/p1_core"
PYREF = ROOT / "cm_offline_reverse/python"
ASSETS = ROOT / "cm_offline_reverse/assets"
BINARY = ROOT / "extracted/cm_offline"

sys.path.insert(0, str(PYREF))
from cm_offline_ref import parse_xml, read_rgb16_tiff  # noqa: E402
from cm29_params import CM29Params  # noqa: E402
from cm29_lut import load_lut  # noqa: E402


def read_tiff(path):
    """Uncompressed 16-bit RGB TIFF -> (H,W,3) uint16; handles strip arrays."""
    b = Path(path).read_bytes()
    ifd = struct.unpack("<I", b[4:8])[0]
    n = struct.unpack("<H", b[ifd:ifd + 2])[0]
    tags = {}
    for i in range(n):
        tag, typ, cnt, val = struct.unpack("<HHII", b[ifd + 2 + i * 12:ifd + 14 + i * 12])
        tags[tag] = (typ, cnt, val)
    w, h = tags[256][2], tags[257][2]
    offs, cnts = [], []
    for t, arr in ((273, offs), (279, cnts)):
        typ, cnt, val = tags[t]
        if cnt == 1:
            arr.append(val)
        else:
            arr.extend(struct.unpack("<%dI" % cnt, b[val:val + 4 * cnt]))
    data = b"".join(b[o:o + c] for o, c in zip(offs, cnts))
    a = np.frombuffer(data, dtype="<u2")
    return a.reshape(h, w, 3)


def write_tiff(path, img):
    """Minimal single-strip uncompressed RGB16 TIFF (matches cm_offline_ref)."""
    img = np.ascontiguousarray(img, dtype="<u2")
    h, w, _ = img.shape
    raw = img.tobytes()
    ifd_off = 8 + len(raw)
    entries = []

    def e(tag, typ, cnt, val):
        entries.append(struct.pack("<HHII", tag, typ, cnt, val))

    e(256, 3, 1, w); e(257, 3, 1, h); e(258, 3, 3, 0); e(259, 3, 1, 1)
    e(262, 3, 1, 2); e(273, 4, 1, 8); e(277, 3, 1, 3); e(279, 4, 1, len(raw))
    e(284, 3, 1, 1)
    bps_off = ifd_off + 2 + len(entries) * 12 + 4
    e(258, 3, 3, bps_off)
    ifd = struct.pack("<H", len(entries)) + b"".join(entries) + struct.pack("<I", 0)
    Path(path).write_bytes(b"II*\x00" + struct.pack("<I", ifd_off) + raw + ifd +
                           struct.pack("<3H", 16, 16, 16))


# (label, xml, input tif, reference output tif, optional note)
E2E_CASES = [
    ("ramp_neutral", "cmtest/neutral_cm29_v205.xml", "cmtest/vramp.tif",
     "cmtest/vramp_rgb.tif", "neutral 1080-row ramp"),
    ("pat_neutral", "cmtest/neutral_cm29_v205.xml", "reverse_lut/patcolors.tif",
     "reverse_lut/patcolors_neutral_out.tif", "16 patch neutral"),
    ("pat_field6", "cmtest/field_6.xml", "reverse_lut/patcolors.tif",
     "cmtest/patrun/alpha.tif", "16 patch chromaWeight=0.2"),
    ("pat_field7", "cmtest/field_7.xml", "reverse_lut/patcolors.tif",
     "cmtest/patrun/beta.tif", "16 patch sat=0.4"),
    ("pat_field3", "cmtest/field_3.xml", "reverse_lut/patcolors.tif",
     "cmtest/patrun/gamma.tif", "16 patch lift=0.4"),
    ("sat_neutral", "cmtest/neutral_cm29_v205.xml", "reverse_lut/satcolors.tif",
     "reverse_lut/satcolors_sat_out.tif", "16 saturated patches neutral"),
    ("sat_field6", "cmtest/field_6.xml", "reverse_lut/satcolors.tif",
     "v1_2/p0_3c_review/out/satfield.tif", "16 saturated patches field_6"),
    ("ramp_lift", "reverse_tone/t3.xml", "cmtest/vramp.tif",
     "reverse_tone/lift.tif", "lift=0.4"),
    ("ramp_gain", "reverse_tone/t4.xml", "cmtest/vramp.tif",
     "reverse_tone/gain.tif", "gain=0.4"),
    ("ramp_gamma", "reverse_tone/t5.xml", "cmtest/vramp.tif",
     "reverse_tone/gamma.tif", "gamma=0.4"),
    ("ramp_lift_gamma", "cmtest/t_lift_gamma.xml", "cmtest/vramp.tif",
     "cmtest/lift_gamma.tif", "lift=0.4+gamma=0.4"),
    ("newcases_neutral", "cmtest/neutral_cm29_v205.xml",
     "v1_2/p0_3b_input/inputs/newcases.tif", "v1_2/p0_3b_input/out/refNeutral.tif",
     "P0-3b 64x64 boundary cases neutral"),
    ("newcases_lift", "cmtest/t_lift_gamma.xml",
     "v1_2/p0_3b_input/inputs/newcases.tif", "v1_2/p0_3b_input/out/refLift.tif",
     "P0-3b 64x64 boundary cases lift+gamma"),
    ("review_neutral", "cmtest/neutral_cm29_v205.xml",
     "v1_2/p0_3b_review/inputs/review_cases.tif", "v1_2/p0_3b_review/out/refNeutral.tif",
     "P0-3b review 64x64 cases neutral"),
    ("review_lift", "cmtest/t_lift_gamma.xml",
     "v1_2/p0_3b_review/inputs/review_cases.tif", "v1_2/p0_3b_review/out/refLift.tif",
     "P0-3b review 64x64 cases lift+gamma"),
]

# P0-2 review GDB-captured CM29Params cases (orig XMLs, 32-float layout).
PARAM_GDB_CASES = [
    ("revNeutral", "v1_2/p0_2_review/xml/orig/revNeutral.xml"),
    ("revL1A", "v1_2/p0_2_review/xml/orig/revL1A.xml"),
    ("revL1B", "v1_2/p0_2_review/xml/orig/revL1B.xml"),
    ("revL1C", "v1_2/p0_2_review/xml/orig/revL1C.xml"),
    ("revL1D", "v1_2/p0_2_review/xml/orig/revL1D.xml"),
    ("revL1E", "v1_2/p0_2_review/xml/orig/revL1E.xml"),
    ("revL1F", "v1_2/p0_2_review/xml/orig/revL1F.xml"),
    ("revL2", "v1_2/p0_2_review/xml/orig/revL2.xml"),
    ("revL2B", "v1_2/p0_2_review/xml/orig/revL2B.xml"),
    ("revMD", "v1_2/p0_2_review/xml/orig/revMD.xml"),
]

PARAM_FIELDS = [
    "target_min", "target_mid", "target_max", "target_min_pq", "target_max_pq",
    "source_min", "source_mid", "source_max", "source_min2", "source_mid2",
    "source_max2", "slope_min", "slope_mid", "slope_max", "sor", "c1", "c2",
    "c3", "slope", "offset", "power", "chroma_weight", "edge_weight", "field_5c",
    "ms_weight", "field_64",
]


def build_params(xml_rel):
    """Parse XML and build CM29Params with the validated Python reference."""
    l1, trim, smin, smax, tmin, tmax = parse_xml(str(ROOT / "work" / xml_rel))
    p = CM29Params.from_l1_l2(l1, source_min_nits=smin, source_max_nits=smax,
                              target_min_nits=tmin, target_max_nits=tmax, trim=trim)
    return p, dict(l1=l1, trim=trim, source_min_nits=smin, source_max_nits=smax,
                   target_min_nits=tmin, target_max_nits=tmax)


def params_to_list(p):
    return [float(getattr(p, f)) for f in PARAM_FIELDS]


def unique_rows(img):
    """Return (rows, mapping) for a row-constant image: row 0 of each run.

    For non-row-constant images returns every pixel flattened.
    """
    h, w, _ = img.shape
    if np.array_equal(img, np.broadcast_to(img[:, :1, :], img.shape)):
        return img[:, 0, :].copy(), "rows"
    return img.reshape(-1, 3).copy(), "pixels"
