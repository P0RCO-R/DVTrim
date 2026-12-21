#!/usr/bin/env python3
"""Build-time generator for the fixed CM 2.9 kernel tables (docs/V1_1_DECISIONS.md R08/R14).

Only the Python standard library is used.  Input is a kernel-object dump that
the *user* supplies locally (``--kobj``); no dump, table image or media data
is stored in this repository.  The script writes one C++ translation unit,
``cm29_fixed_data.cpp``, for the read-only ``dvtrim::cm29::FixedTables``
declared in ``src/cm29_fixed.hpp``.

Fixed data extracted (byte-for-byte, little-endian float32, layout of
``tests/reference/dee_renderer_cm29.py`` ``KernelTables.from_kobj``):

  * the four fixed tables ``t_pq_in``, ``t_oetf``, ``t_pq_out``, ``t_bt1886``,
    each checked for its exact length and SHA-256 (R08);
  * the four fixed 3x3 matrices ``lms_to_ipt``, ``ipt_to_lms``, ``lms_to_rgb``,
    ``rgb_to_yuv`` (row-major, stride 0x20);
  * the fixed scalar constants of the colour kernel (clamps, scales,
    offsets, LUT index scales and the two integer index limits).

Ignored: every per-frame / per-RPU field (``ycc_to_rgb``, ``rgb_to_lms``,
``y_off``/``u_off``/``v_off``, the tone-map constants regenerated with
T1/T2/T3 -- ``ToneTables.constants`` -- and the T1/T2/T3 tables), plus all
unrelated bytes of the dump.  The dump is therefore never hashed or bound
as a whole: only the fixed values listed above must match the canonical
digest below, so a locally produced dump of any size that carries the same
fixed data generates byte-identical output.

The dump is untrusted input: it is read as bytes only and parsed with
``struct``; nothing from it is imported or executed.
"""
import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

# Minimum dump length used by the reference loader (kernel object at 0xb610c0).
KOBJ_MIN_BYTES = 0x120000

# R08: (member, byte offset, float32 count, byte length, SHA-256 hex).
FIXED_TABLES = (
    ('t_pq_in', 0x56C, 16384, 65536,
     'f22122d0a98bab55a6caecfe6a8b401de4ee421c0b31f4ed3fdba5a6e4bb27ec'),
    ('t_oetf', 0x10574, 32768, 131072,
     'ee56a2ef5382aa9f944b010833d6f3a4872dc6f1c27fc69e2fcc9f498799bf1c'),
    ('t_pq_out', 0x46908, 16384, 65536,
     '8c5c8be6f175fcec77b5f1216185b5a7d65bd67ff7031e21fb313b2dd81577bb'),
    ('t_bt1886', 0x76918, 16384, 65536,
     '3aac1bc9f3f7ba95f46c5d632a09511b0a99b2d10cc72e68e56517becf1be1f1'),
)

# Fixed 3x3 matrices: 9 float32 at base + 0x20 * (3 * row + col).
FIXED_MATRICES = (
    ('lms_to_ipt', 0x440),
    ('ipt_to_lms', 0x46380),
    ('lms_to_rgb', 0x464A0),
    ('rgb_to_yuv', 0x46740),
)

# Fixed scalar constants (float32) in member / emission order.
FIXED_SCALARS = (
    ('rgb_min', 0x1C0),
    ('rgb_max', 0x1E0),
    ('norm_off', 0x240),
    ('norm_scale', 0x260),
    ('pq_in_scale', 0x564),
    ('pq_in_off', 0x568),
    ('lms_scale', 0x1056C),
    ('tone_prescale', 0x40720),
    ('tone_preoff', 0x40740),
    ('t1_scale', 0x40FC8),
    ('t2_scale', 0x41FCC),
    ('t3_scale', 0x42FD0),
    ('pq_out_scale', 0x46900),
    ('pq_out_off', 0x46904),
    ('rgb_off', 0x465C0),
    ('rgb_lo', 0x465E0),
    ('rgb_hi', 0x46600),
    ('bt1886_scale', 0x76910),
    ('bt1886_off', 0x76914),
    ('out_scale', 0x46660),
    ('out_off', 0x46640),
    ('y_off_out', 0x46860),
    ('u_off_out', 0x46880),
    ('v_off_out', 0x468A0),
    ('out_min', 0x468C0),
    ('out_max', 0x468E0),
)

# Integer constants are compile-time constants of the reference (not dump data).
FIXED_INTS = (
    ('idx_max', 16382),
    ('idx1022', 1022),
    ('idx_max_out', 16382),
)

# IPT clamps are compile-time constants in the reference (not read from the dump).
FIXED_IPT_CLAMPS = (
    ('lms_to_ipt_imin', 0.0),
    ('lms_to_ipt_imax', 1.0),
    ('lms_to_ipt_pmin', -0.5),
    ('lms_to_ipt_pmax', 0.5),
)

# Executed-path flags of the sdr_100_10 L2 kernel copy (int32 at offset).
FIXED_FLAGS = (
    (0x20, 0),
    (0x220, 0),
    (0x560, 1),
    (0x40FC0, 0),
    (0x40C80, 0),
    (0x40CE0, 0),
    (0x46360, 0),
    (0x46720, 0),
    (0x46620, 2),
)

# SHA-256 of the canonical fixed-value stream: the four tables' raw bytes in
# the order above, then the four matrices (row-major float32 bytes), then the
# 26 scalars (float32 bytes).  Every fixed value emitted below is covered.
CANONICAL_FIXED_SHA256 = (
    'c0c852300aa5c837cfe030ad491cc5bc4cd8ed565030c434683f6bf8f9db67b3'
)

# Digests of the matrix and scalar groups (diagnostics / tests).
FIXED_MATRICES_SHA256 = (
    '676ee9c4d0d2300aa8031cfa0384ea8728d11f61cb517853e2d6bc53793f18d8'
)
FIXED_SCALARS_SHA256 = (
    'c07908668cbffd387268c3b526563ab362f1ca311703080179216f160b0e309e'
)

ARRAY_CHUNK = 4096
VALUES_PER_LINE = 8
_HEX64 = re.compile(r'^[0-9a-f]{64}$')


class GenerationError(Exception):
    pass


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _read_kobj(path):
    path = Path(path)
    if not path.is_file():
        raise GenerationError('kernel object input is missing or not a file: %s' % path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise GenerationError('cannot read kernel object %s: %s' % (path, exc)) from exc
    if len(raw) < KOBJ_MIN_BYTES:
        raise GenerationError(
            'kernel object %s is too small: %d bytes, expected at least %d bytes (0x%x)'
            % (path, len(raw), KOBJ_MIN_BYTES, KOBJ_MIN_BYTES))
    return raw


def _check_manifest():
    for name, _off, count, length, digest in FIXED_TABLES:
        if count * 4 != length:
            raise GenerationError('internal manifest error for %s: count/length mismatch' % name)
        if not _HEX64.match(digest):
            raise GenerationError('internal manifest error for %s: malformed digest' % name)
    for name, digest in (('canonical', CANONICAL_FIXED_SHA256),
                         ('matrices', FIXED_MATRICES_SHA256),
                         ('scalars', FIXED_SCALARS_SHA256)):
        if not _HEX64.match(digest):
            raise GenerationError('internal manifest error: malformed %s digest' % name)


def _extract(raw):
    """Validate the dump and return the fixed data as raw little-endian bytes."""
    _check_manifest()
    size = len(raw)

    def need(offset, length, label):
        if offset < 0 or offset + length > size:
            raise GenerationError(
                '%s at 0x%x (%d bytes) lies outside the kernel object (%d bytes)'
                % (label, offset, length, size))

    for offset, expected in FIXED_FLAGS:
        need(offset, 4, 'flag 0x%x' % offset)
        value = struct.unpack_from('<i', raw, offset)[0]
        if value != expected:
            raise GenerationError(
                'kernel object flag at 0x%x is %d, expected %d for the sdr_100_10 L2 path'
                % (offset, value, expected))

    tables = []
    for name, offset, _count, length, digest in FIXED_TABLES:
        need(offset, length, 'table %s' % name)
        data = bytes(raw[offset:offset + length])
        actual = _sha256(data)
        if actual != digest:
            raise GenerationError(
                'table %s at 0x%x (%d bytes) SHA-256 mismatch: got %s, expected %s'
                % (name, offset, length, actual, digest))
        tables.append((name, data))

    matrices = []
    for name, base in FIXED_MATRICES:
        parts = []
        for index in range(9):
            offset = base + 0x20 * index
            need(offset, 4, 'matrix %s[%d]' % (name, index))
            parts.append(bytes(raw[offset:offset + 4]))
        matrices.append((name, b''.join(parts)))
    if _sha256(b''.join(data for _name, data in matrices)) != FIXED_MATRICES_SHA256:
        raise GenerationError('fixed matrices do not match the canonical digest')

    scalars = []
    for name, offset in FIXED_SCALARS:
        need(offset, 4, 'scalar %s' % name)
        scalars.append((name, bytes(raw[offset:offset + 4])))
    if _sha256(b''.join(data for _name, data in scalars)) != FIXED_SCALARS_SHA256:
        raise GenerationError('fixed scalars do not match the canonical digest')

    stream = (b''.join(data for _name, data in tables) +
              b''.join(data for _name, data in matrices) +
              b''.join(data for _name, data in scalars))
    if _sha256(stream) != CANONICAL_FIXED_SHA256:
        raise GenerationError('fixed data does not match the canonical digest %s'
                              % CANONICAL_FIXED_SHA256)

    return {
        'tables': tables,
        'matrices': matrices,
        'scalars': scalars,
        'canonical': CANONICAL_FIXED_SHA256,
    }


def _words(data):
    if len(data) % 4:
        raise GenerationError('internal error: data length is not a multiple of 4')
    return list(struct.unpack('<%dI' % (len(data) // 4), data))


def _emit_words(lines, words, indent):
    pad = ' ' * indent
    per_line = 4 if indent >= 8 else VALUES_PER_LINE
    for start in range(0, len(words), per_line):
        part = words[start:start + per_line]
        lines.append(pad + ', '.join('0x%08xu' % w for w in part) + ',')


def _emit_array(lines, words, indent):
    """Emit a flat initializer, split in chunks so MSVC limits are not hit."""
    pad = ' ' * indent
    if len(words) <= ARRAY_CHUNK:
        _emit_words(lines, words, indent)
        return
    for start in range(0, len(words), ARRAY_CHUNK):
        part = words[start:start + ARRAY_CHUNK]
        lines.append('%s// entries %d..%d' % (pad, start, start + len(part) - 1))
        _emit_words(lines, part, indent)


def _generate_source(fixed):
    # The output depends only on the validated fixed values, never on the
    # source dump as a whole: dumps that differ only in dynamic or unrelated
    # bytes (and in size) generate byte-identical output.
    lines = [
        '// Generated by scripts/gen_cm29_fixed.py from a locally supplied kernel object.',
        '// Do not edit.  The fixed tables are third-party renderer data: this file is',
        '// a local build artifact and must not be committed or redistributed.',
        '// Canonical fixed-value SHA-256: %s' % fixed['canonical'],
        '#include "cm29_fixed.hpp"',
        '',
        '#include <bit>',
        '#include <cstddef>',
        '',
        'namespace dvtrim::cm29 {',
        'namespace {',
        '',
        '// Raw little-endian float32 bit patterns, stored as uint32 words so the',
        '// exact bit pattern (NaN payloads, signed zeros) survives verbatim.',
    ]

    for name, data in fixed['tables']:
        words = _words(data)
        lines.append('// %s: %d float32.' % (name, len(words)))
        lines.append('alignas(64) const std::uint32_t k%sBits[%d] = {' % (name, len(words)))
        _emit_array(lines, words, 4)
        lines.append('};')
        lines.append('')

    for name, data in fixed['matrices']:
        words = _words(data)
        lines.append('// %s: 3x3 row-major float32.' % name)
        lines.append('const std::uint32_t k%sBits[9] = {' % name)
        lines.append('    ' + ', '.join('0x%08xu' % w for w in words) + ',')
        lines.append('};')
        lines.append('')

    lines.append('// Fixed scalar constants (float32 bit patterns).')
    lines.append('const std::uint32_t kScalarBits[%d] = {' % len(fixed['scalars']))
    for name, data in fixed['scalars']:
        lines.append('    0x%08xu,  // %s' % (_words(data)[0], name))
    lines.append('};')
    lines.append('')

    lines.append('FixedTables make_fixed_tables() noexcept {')
    lines.append('    FixedTables t{};')
    for name, data in fixed['tables']:
        lines.append('    for (std::size_t i = 0; i < t.%s.size(); ++i) {' % name)
        lines.append('        t.%s[i] = std::bit_cast<float>(k%sBits[i]);' % (name, name))
        lines.append('    }')
    for name, _data in fixed['matrices']:
        lines.append('    for (std::size_t i = 0; i < 9; ++i) {')
        lines.append('        t.%s[i / 3][i %% 3] = std::bit_cast<float>(k%sBits[i]);' % (name, name))
        lines.append('    }')
    for index, (name, _data) in enumerate(fixed['scalars']):
        lines.append('    t.c.%s = std::bit_cast<float>(kScalarBits[%d]);' % (name, index))
    for name, value in FIXED_IPT_CLAMPS:
        lines.append('    t.c.%s = %r;' % (name, value))
    for name, value in FIXED_INTS:
        lines.append('    t.c.%s = %d;' % (name, value))
    lines.append('    return t;')
    lines.append('}')
    lines.append('')
    lines.append('}  // namespace')
    lines.append('')
    lines.append('const FixedTables &fixed_tables() noexcept {')
    lines.append('    // Function-local static: one immutable instance, initialised once,')
    lines.append('    // safe under concurrent first use (C++11 [stmt.dcl]/4).')
    lines.append('    static const FixedTables tables = make_fixed_tables();')
    lines.append('    return tables;')
    lines.append('}')
    lines.append('')
    lines.append('}  // namespace dvtrim::cm29')
    lines.append('')
    return '\n'.join(lines)


def generate(kobj_path):
    raw = _read_kobj(kobj_path)
    return _generate_source(_extract(raw))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--kobj', required=True,
                        help='locally supplied kernel-object dump (not stored in this repository)')
    parser.add_argument('--output', required=True,
                        help='path of the generated cm29_fixed_data.cpp')
    args = parser.parse_args(argv)
    try:
        text = generate(args.kobj)
        output = Path(args.output)
        try:
            output.write_text(text, encoding='utf-8', newline='\n')
        except OSError as exc:
            raise GenerationError('cannot write %s: %s' % (output, exc)) from exc
    except GenerationError as exc:
        print('gen_cm29_fixed.py: error: %s' % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
