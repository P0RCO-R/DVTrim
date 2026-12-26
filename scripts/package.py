#!/usr/bin/env python3
"""DVTrim 1.2.2 packaging tool (Python standard library only).

Default action: create the distributable source archive
``DVTrim-<version>-source.zip`` from an exact whitelist of the 1.2.2 sources
(cm_offline and DEE, plus the native VapourSynth filter adapter), the
vendored VapourSynth 4 plugin headers and their licences, the bundled
fixed/offline data, the Rust lockfile, tests (including the manual plugin
benchmark), the DEE Python reference module and documentation.  The only
binary files allowed are the bundled data under ``cm29_data/`` and the small
test golden/RPU files under ``tests/native/data/``.  The whitelist never
includes generated files, the old 1.0 code, film/media files, caches or paths
outside the archive.

Platform archives (``linux-x86_64`` / ``windows-x64``) contain only
``DVTrim.py``, the freshly built native library and a ``docs/`` directory with
the user-facing documentation, licence/data notices and explicitly supplied
third-party licence files.  They are only created when the caller passes
``--ack-data-rights`` (confirming local authorization to redistribute the data
used by the native library) and at least one ``--third-party-license PATH``.
The native library is checked for the matching version and x86-64 architecture
before and after the archive is written.

The script only writes local files below ``--out`` (or the inspected path);
it never uploads, publishes or pushes anything.
"""
import argparse
import hashlib
import os
import re
import stat
import struct
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / 'dist'
VERSION_RE = re.compile(r'^[0-9A-Za-z][0-9A-Za-z._+-]*$')

RUNTIME_FILES = ('DVTrim.py',)
# Source-tree documentation paths used by the source archive.
SOURCE_DOC_FILES = (
    'README.md',
    'README.zh-CN.md',
    'NOTICE.md',
    'LICENSE',
    'CHANGELOG.md',
    'docs/ALGORITHM.md',
    'docs/BUILD.md',
    'docs/V1_2_ISSUES.md',
)
SOURCE_DOCS = SOURCE_DOC_FILES + (
    'docs/V1_1_DECISIONS.md',
    'docs/V1_1_ISSUES.md',
    'docs/V1_1_SPECIFICATION.md',
    'docs/V1_1_TASKS.md',
    'docs/V1_1_VALIDATION.md',
    'docs/V1_2_PLAN.md',
)
# Platform archives keep the two runtime files and a docs/ directory at the
# root.  User-facing documentation, licences and data notices live under
# docs/; tests, experiments, historical reports and build output are excluded.
PLATFORM_DOC_FILES = (
    ('README.md', 'docs/README.md'),
    ('README.zh-CN.md', 'docs/README.zh-CN.md'),
    ('NOTICE.md', 'docs/NOTICE.md'),
    ('LICENSE', 'docs/LICENSE'),
    ('CHANGELOG.md', 'docs/CHANGELOG.md'),
    ('docs/ALGORITHM.md', 'docs/ALGORITHM.md'),
    ('docs/BUILD.md', 'docs/BUILD.md'),
    ('docs/V1_2_ISSUES.md', 'docs/V1_2_ISSUES.md'),
)
# Exact source whitelist: 1.2.2 CMake code for both engines (cm29_* and
# cm_offline_*), the native VapourSynth filter adapter, the vendored
# VapourSynth 4 plugin headers and their licences, build/package scripts, the
# table/offline-data generators, the locked Rust bridge, the tests (including
# tests/bench_plugin.py) and the DEE Python reference module
# tests/reference/dee_renderer_cm29.py.  Everything else in the working tree
# (old 1.0 sources, dv_cm29.py, dv_cm29_data, build/, dist/, .github/, caches,
# media) is excluded.
SOURCE_FILES = (
    'CMakeLists.txt',
    'Makefile',
    'requirements.txt',
    '.gitignore',
    'scripts/build-linux.sh',
    'scripts/build-msvc.bat',
    'scripts/build-mingw.bat',
    'scripts/gen_cm29_fixed.py',
    'scripts/gen_cm_offline_data.py',
    'scripts/package.py',
    'src/cm29_api.cpp',
    'src/cm29_api.h',
    'src/cm29_avx2.cpp',
    'src/cm29_avx2.hpp',
    'src/cm29_cache.cpp',
    'src/cm29_cache.hpp',
    'src/cm29_color.cpp',
    'src/cm29_color.hpp',
    'src/cm29_exports.map',
    'src/cm29_fixed.hpp',
    'src/cm29_frame.cpp',
    'src/cm29_frame.hpp',
    'src/cm29_rpu.cpp',
    'src/cm29_rpu.hpp',
    'src/cm29_tables.cpp',
    'src/cm29_tables.hpp',
    'src/cm29_types.hpp',
    'src/cm_annexb.hpp',
    'src/cm_rpu_file.hpp',
    'src/cm_offline_avx2.cpp',
    'src/cm_offline_avx2.hpp',
    'src/cm_offline_clip.cpp',
    'src/cm_offline_clip.hpp',
    'src/cm_offline_constants.hpp',
    'src/cm_offline_data.hpp',
    'src/cm_offline_frame.cpp',
    'src/cm_offline_frame.hpp',
    'src/cm_offline_kernels.cpp',
    'src/cm_offline_kernels.hpp',
    'src/cm_offline_lut.cpp',
    'src/cm_offline_lut.hpp',
    'src/cm_offline_meta.cpp',
    'src/cm_offline_meta.hpp',
    'src/cm_offline_params.cpp',
    'src/cm_offline_params.hpp',
    'src/cm_offline_rpu.cpp',
    'src/cm_offline_rpu.hpp',
    'src/cm_offline_warning.hpp',
    'src/dvtrim_vs.cpp',
    'cm29_data/tab_a.bin',
    'cm29_data/tab_b.bin',
    'cm29_data/tab_c.bin',
    'cm29_data/tab_d.bin',
    'cm29_data/lut_a.u16',
    'cm29_data/pq_a.bin',
    'cm29_data/mat_a.bin',
    'rpu_bridge/Cargo.toml',
    'rpu_bridge/Cargo.lock',
    'rpu_bridge/src/lib.rs',
    'third_party/vapoursynth/.gitattributes',
    'third_party/vapoursynth/LICENSE.LGPL-2.1',
    'third_party/vapoursynth/LICENSE.WTFPL-2.0',
    'third_party/vapoursynth/README.md',
    'third_party/vapoursynth/VSConstants4.h',
    'third_party/vapoursynth/VSHelper4.h',
    'third_party/vapoursynth/VapourSynth4.h',
    'tests/bench_plugin.py',
    'tests/test_vs.py',
    'tests/native/render_probe.cpp',
    'tests/native/render_rgb16_cli.cpp',
    'tests/native/offline_json_helpers.hpp',
    'tests/native/test_api.py',
    'tests/native/test_avx2.cpp',
    'tests/native/test_cache.cpp',
    'tests/native/test_color.cpp',
    'tests/native/test_color.py',
    'tests/native/test_fixed.py',
    'tests/native/test_frame.cpp',
    'tests/native/test_offline_api.cpp',
    'tests/native/test_offline_avx2.cpp',
    'tests/native/test_offline_core.cpp',
    'tests/native/test_offline_frame.cpp',
    'tests/native/test_offline_meta.cpp',
    'tests/native/test_offline_params.cpp',
    'tests/native/test_offline_rpu.cpp',
    'tests/native/test_rpu.cpp',
    'tests/native/test_tables.cpp',
    'tests/reference/dee_renderer_cm29.py',
    'tests/reference/test_l5.py',
    'tests/reference/test_native12.py',
    'tests/reference/test_offset.py',
    'tests/reference/test_reference_cm29.py',
)

# Small native-test golden/RPU files (P1-B3a).  They are needed by the CTest
# binaries in tests/native/ and are the only files allowed below
# tests/native/data/.  SHA256SUMS lists every one of them.
TEST_DATA_FILES = (
    'tests/native/data/README.md',
    'tests/native/data/SHA256SUMS',
    'tests/native/data/core_cases.h',
    'tests/native/data/core_01_in.bin',
    'tests/native/data/core_01_out.bin',
    'tests/native/data/core_02_in.bin',
    'tests/native/data/core_02_out.bin',
    'tests/native/data/core_03_in.bin',
    'tests/native/data/core_03_out.bin',
    'tests/native/data/core_04_in.bin',
    'tests/native/data/core_04_out.bin',
    'tests/native/data/core_05_in.bin',
    'tests/native/data/core_05_out.bin',
    'tests/native/data/frame_golden.h',
    'tests/native/data/frame_01_in.bin',
    'tests/native/data/frame_01_out.bin',
    'tests/native/data/frame_02_in.bin',
    'tests/native/data/frame_02_out.bin',
    'tests/native/data/frame_03_in.bin',
    'tests/native/data/frame_03_out.bin',
    'tests/native/data/frame_04_in.bin',
    'tests/native/data/frame_04_out.bin',
    'tests/native/data/params_golden.h',
    'tests/native/data/rpu_golden.h',
    'tests/native/data/rpu/rec_01.rpu',
    'tests/native/data/rpu/rec_02.rpu',
    'tests/native/data/rpu/rec_03.rpu',
    'tests/native/data/rpu/rec_04.rpu',
)

NATIVE_BINARIES = {'linux': 'libdvtrim.so', 'windows': 'dvtrim.dll'}
PLATFORM_TAGS = {'linux': 'linux-x86_64', 'windows': 'windows-x64'}
THIRD_PARTY_DIR = 'docs/THIRD_PARTY_LICENSES'
FORBIDDEN_PARTS = {
    '__pycache__', '.git', '.github', '.pytest_cache', 'build', 'dist',
    'target', 'dv_cm29_data', 'generated', 'node_modules',
}
FORBIDDEN_NAMES = {
    'dv_cm29.py', 'gen_embedded_data.py', 'embedded.cpp', 'planes.cpp',
    'color.hpp', 'export.hpp', 'kernel.hpp', 'cm29_fixed_data.cpp',
    'dvtrim_embedded_data.cpp', 'dvtrim_embedded_data.hpp',
    'compile_commands.json', 'builtin_lut_65.bin', 'lutobj_0x300.bin',
}
FORBIDDEN_SUFFIXES = (
    '.pyc', '.pyo', '.pdb', '.lib', '.exp', '.obj', '.o', '.ilk', '.a',
    '.so', '.dll', '.dylib', '.pyd', '.exe', '.bin', '.yuv', '.mkv', '.hevc',
    '.264', '.lwi', '.ffindex', '.vpy', '.zip', '.tmp', '.u16', '.rpu',
)
# The four fixed CM 2.9 tables plus the offline LUT/PQ/matrix data are the
# bundled binary data files; they are distributed under the project owner's
# LUT distribution rights (see NOTICE.md).  The only other binary files
# allowed are the small CTest golden/RPU files under tests/native/data/.
# Every other .bin/.u16/.rpu stays local.
FIXED_DATA_FILES = {
    'cm29_data/tab_a.bin',
    'cm29_data/tab_b.bin',
    'cm29_data/tab_c.bin',
    'cm29_data/tab_d.bin',
}
OFFLINE_DATA_FILES = {
    'cm29_data/lut_a.u16',
    'cm29_data/pq_a.bin',
    'cm29_data/mat_a.bin',
}
ALLOWED_DATA_FILES = FIXED_DATA_FILES | OFFLINE_DATA_FILES | set(TEST_DATA_FILES)


class PackagingError(Exception):
    pass


def _fail(message):
    print('[DVTrim] ERROR: %s' % message, file=sys.stderr)
    raise SystemExit(1)


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _project_version():
    text = (ROOT / 'CMakeLists.txt').read_text(encoding='utf-8')
    match = re.search(r'project\s*\(\s*DVTrim\s+VERSION\s+([^\s)]+)', text)
    if not match:
        raise PackagingError('cannot read the project version from CMakeLists.txt')
    return match.group(1)


def _resolve_version(requested):
    project = _project_version()
    version = requested if requested is not None else project
    if version.startswith('v') and len(version) > 1 and version[1].isdigit():
        version = version[1:]
    if not VERSION_RE.match(version):
        raise PackagingError('invalid version string %r' % version)
    if version != project:
        raise PackagingError('package version %s does not match CMakeLists.txt version %s'
                             % (version, project))
    return version


def _check_rel(rel, native_name=None):
    if not rel or rel.startswith('/') or '\\' in rel or ':' in rel:
        raise PackagingError('absolute or non-portable archive path is forbidden: %s' % rel)
    parts = rel.split('/')
    if any(part in ('', '.', '..') for part in parts):
        raise PackagingError('non-canonical archive path is forbidden: %s' % rel)
    if any(part in FORBIDDEN_PARTS for part in parts):
        raise PackagingError('build, cache or data directory is forbidden: %s' % rel)
    name = parts[-1]
    lower = name.lower()
    if name in FORBIDDEN_NAMES:
        raise PackagingError('old 1.0 or generated file is forbidden: %s' % rel)
    is_allowed_data = rel in ALLOWED_DATA_FILES
    if lower.endswith('.bin') and not is_allowed_data:
        raise PackagingError('binary data file is forbidden: %s' % rel)
    if native_name is not None and rel == native_name:
        return
    if lower.endswith(FORBIDDEN_SUFFIXES) and not is_allowed_data:
        raise PackagingError('binary, build or media file is forbidden: %s' % rel)


def _read(rel):
    path = ROOT / rel
    if path.is_symlink() or not path.is_file():
        raise PackagingError('required source file is missing or not a regular file: %s' % rel)
    return path.read_bytes()

def _platform_doc_bytes(source_rel):
    """Read a platform doc and adjust links for the docs/ archive layout."""
    data = _read(source_rel)
    if source_rel in ('README.md', 'README.zh-CN.md'):
        text = data.decode('utf-8').replace('](docs/', '](')
        data = text.encode('utf-8')
    elif source_rel.startswith('docs/'):
        text = data.decode('utf-8').replace('](../', '](')
        data = text.encode('utf-8')
    return data


def _source_expected_files():
    return (set(SOURCE_FILES) | set(SOURCE_DOCS) | set(RUNTIME_FILES)
            | set(TEST_DATA_FILES) | set(_v12_docs()))


def _v12_docs():
    """docs/v1_2/*.md (reports and design notes), never docs/v1_2/experiments."""
    directory = ROOT / 'docs' / 'v1_2'
    docs = []
    if directory.is_dir():
        for path in sorted(directory.glob('*.md')):
            if path.is_symlink() or not path.is_file():
                raise PackagingError('docs/v1_2 entry is not a regular file: %s' % path)
            docs.append('docs/v1_2/' + path.name)
    if not docs:
        raise PackagingError('docs/v1_2 has no Markdown reports to package')
    return tuple(docs)


def _zip_date_time():
    epoch = os.environ.get('SOURCE_DATE_EPOCH')
    if epoch:
        try:
            return time.gmtime(max(int(epoch), 315532800))[:6]
        except (ValueError, OverflowError):
            pass
    return (1980, 1, 1, 0, 0, 0)


def _file_mode(rel):
    if rel.endswith('.sh') or rel.endswith('.so'):
        return 0o755
    return 0o644


def _write_zip(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with zipfile.ZipFile(tmp, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname, data, mode in sorted(entries, key=lambda item: item[0]):
            info = zipfile.ZipInfo(arcname, date_time=_zip_date_time())
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | mode) << 16
            zf.writestr(info, data)
    os.replace(tmp, path)


def _validate_native(platform, data, version):
    name = NATIVE_BINARIES[platform]
    if platform == 'linux':
        if len(data) < 64 or data[:4] != b'\x7fELF':
            raise PackagingError('%s is not an ELF shared library' % name)
        if data[4] != 2 or data[5] != 1:
            raise PackagingError('%s is not a 64-bit little-endian ELF library' % name)
        e_type = struct.unpack_from('<H', data, 16)[0]
        e_machine = struct.unpack_from('<H', data, 18)[0]
        if e_type != 3 or e_machine != 0x3E:
            raise PackagingError('%s is not an x86-64 ELF shared object (type %d, machine 0x%x)'
                                 % (name, e_type, e_machine))
    else:
        if len(data) < 64 or data[:2] != b'MZ':
            raise PackagingError('%s is not a Windows PE DLL' % name)
        pe = struct.unpack_from('<I', data, 0x3C)[0]
        if pe + 26 > len(data) or data[pe:pe + 4] != b'PE\0\0':
            raise PackagingError('%s has no valid PE header' % name)
        machine = struct.unpack_from('<H', data, pe + 4)[0]
        magic = struct.unpack_from('<H', data, pe + 24)[0]
        if machine != 0x8664 or magic != 0x20B:
            raise PackagingError('%s is not an x86-64 PE32+ DLL (machine 0x%x, magic 0x%x)'
                                 % (name, machine, magic))
    marker = version.encode('ascii') + b'\x00'
    if marker not in data:
        raise PackagingError('%s does not report version %s (stale or mismatched build)'
                             % (name, version))


def _load_native(platform, lib_path, version):
    name = NATIVE_BINARIES[platform]
    path = Path(lib_path) if lib_path is not None else ROOT / 'build' / 'runtime' / name
    if not path.is_file():
        raise PackagingError('native library not found: %s (build it with scripts/build-linux.sh '
                             'or scripts/build-mingw.bat/build-msvc.bat, or pass --lib PATH)' % path)
    data = path.read_bytes()
    _validate_native(platform, data, version)
    return name, data


def _load_third_party_licenses(paths):
    if not paths:
        raise PackagingError('platform packages require at least one explicit --third-party-license PATH')
    entries = []
    seen = set()
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            raise PackagingError('third-party license file not found: %s' % raw)
        name = path.name
        if not name or name in ('.', '..') or any(ch in name for ch in '/\\:'):
            raise PackagingError('invalid third-party license file name: %s' % raw)
        rel = THIRD_PARTY_DIR + '/' + name
        _check_rel(rel)
        if rel in seen:
            raise PackagingError('duplicate third-party license file name: %s' % name)
        data = path.read_bytes()
        if not data.strip():
            raise PackagingError('third-party license file is empty: %s' % raw)
        try:
            data.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise PackagingError('third-party license file is not UTF-8 text: %s (%s)' % (raw, exc))
        seen.add(rel)
        entries.append((rel, data, 0o644))
    return entries


def _inspect_archive(path, expected_version=None):
    path = Path(path)
    if not path.is_file():
        raise PackagingError('archive not found: %s' % path)
    stem = path.name[:-4] if path.name.lower().endswith('.zip') else path.name
    match = re.match(r'^DVTrim-([0-9A-Za-z][0-9A-Za-z._+-]*)-(source|linux-x86_64|windows-x64)$', stem)
    if not match:
        raise PackagingError('%s: unrecognized package archive name %s' % (path, stem))
    version, kind = match.group(1), match.group(2)
    if not VERSION_RE.match(version):
        raise PackagingError('%s: invalid version in archive name' % path)
    if expected_version is not None and version != expected_version:
        raise PackagingError('%s: archive version %s does not match expected %s'
                             % (path, version, expected_version))
    platform = {'linux-x86_64': 'linux', 'windows-x64': 'windows'}.get(kind)
    native_name = NATIVE_BINARIES[platform] if platform else None
    expected_top = 'DVTrim-%s' % version if kind == 'source' else stem
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise PackagingError('%s: corrupt archive entry %s' % (path, bad))
        names = zf.namelist()
        if not names:
            raise PackagingError('%s: empty archive' % path)
        if len(set(names)) != len(names):
            raise PackagingError('%s: duplicate archive entries' % path)
        tops = {name.split('/', 1)[0] for name in names}
        if tops != {expected_top}:
            raise PackagingError('%s: expected a single top-level directory %s, got %s'
                                 % (path, expected_top, sorted(tops)))
        rels = []
        for name in names:
            if name.endswith('/') or not name.startswith(expected_top + '/'):
                raise PackagingError('%s: unexpected entry %s' % (path, name))
            rel = name[len(expected_top) + 1:]
            _check_rel(rel, native_name=native_name)
            rels.append(rel)
        relset = set(rels)
        if kind == 'source':
            expected = _source_expected_files()
            missing = sorted(expected - relset)
            extra = sorted(relset - expected)
            if missing:
                raise PackagingError('%s: source package is missing %s' % (path, ', '.join(missing)))
            if extra:
                raise PackagingError('%s: unexpected files in source package: %s'
                                     % (path, ', '.join(extra)))
        else:
            third_party = sorted(rel for rel in relset if rel.startswith(THIRD_PARTY_DIR + '/'))
            if not third_party:
                raise PackagingError('%s: platform package has no third-party license file' % path)
            for rel in third_party:
                if rel.count('/') != 2 or zf.getinfo(expected_top + '/' + rel).file_size == 0:
                    raise PackagingError('%s: invalid third-party license entry %s' % (path, rel))
            expected = ({archive_rel for _, archive_rel in PLATFORM_DOC_FILES}
                        | set(RUNTIME_FILES) | {native_name} | set(third_party))
            missing = sorted(expected - relset)
            extra = sorted(relset - expected)
            if missing:
                raise PackagingError('%s: platform package is missing %s' % (path, ', '.join(missing)))
            if extra:
                raise PackagingError('%s: unexpected files in platform package: %s'
                                     % (path, ', '.join(extra)))
            _validate_native(platform, zf.read(expected_top + '/' + native_name), version)
        manifest = [(rel, zf.getinfo(expected_top + '/' + rel).file_size) for rel in sorted(rels)]
        return expected_top, manifest, kind, version


def build_source(version, out_dir):
    out_dir = Path(out_dir).resolve()
    top = 'DVTrim-%s' % version
    entries = []
    for rel in sorted(_source_expected_files()):
        _check_rel(rel)
        entries.append((top + '/' + rel, _read(rel), _file_mode(rel)))
    archive = out_dir / (top + '-source.zip')
    _write_zip(archive, entries)
    try:
        _, manifest, _, _ = _inspect_archive(archive, version)
    except PackagingError:
        archive.unlink(missing_ok=True)
        raise
    print('[DVTrim] Built %s (%d files, %d bytes)' % (archive, len(manifest), archive.stat().st_size))
    return archive


def build_platform(platform, version, out_dir, lib_path, license_paths, ack_data_rights):
    if not ack_data_rights:
        raise PackagingError('refusing to create a platform package: local authorization to '
                             'redistribute the data used by the native library must be confirmed '
                             'with --ack-data-rights')
    native_name, native_data = _load_native(platform, lib_path, version)
    license_entries = _load_third_party_licenses(license_paths)
    out_dir = Path(out_dir).resolve()
    top = 'DVTrim-%s-%s' % (version, PLATFORM_TAGS[platform])
    entries = []
    for source_rel, archive_rel in sorted(PLATFORM_DOC_FILES):
        _check_rel(archive_rel)
        entries.append((top + '/' + archive_rel, _platform_doc_bytes(source_rel),
                        _file_mode(archive_rel)))
    for rel in sorted(RUNTIME_FILES):
        _check_rel(rel)
        entries.append((top + '/' + rel, _read(rel), _file_mode(rel)))
    entries.append((top + '/' + native_name, native_data,
                    0o755 if platform == 'linux' else 0o644))
    for rel, data, mode in license_entries:
        entries.append((top + '/' + rel, data, mode))
    archive = out_dir / (top + '.zip')
    _write_zip(archive, entries)
    try:
        _, manifest, _, _ = _inspect_archive(archive, version)
    except PackagingError:
        archive.unlink(missing_ok=True)
        raise
    print('[DVTrim] Built %s (%d files, %d bytes)' % (archive, len(manifest), archive.stat().st_size))
    return archive


def write_checksums(out_dir):
    out_dir = Path(out_dir).resolve()
    archives = sorted(p for p in out_dir.glob('DVTrim-*.zip') if p.is_file())
    if not archives:
        _fail('no DVTrim-*.zip archives found in %s' % out_dir)
    lines = []
    for archive in archives:
        _, manifest, _, _ = _inspect_archive(archive)
        lines.append('%s  %s\n' % (_sha256_file(archive), archive.name))
        print('[DVTrim] %s  %s (%d files)' % (lines[-1].split()[0], archive.name, len(manifest)))
    target = out_dir / 'SHA256SUMS'
    with open(target, 'w', encoding='utf-8', newline='\n') as fp:
        fp.writelines(lines)
    print('[DVTrim] Wrote %s' % target)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description='DVTrim 1.2.2 source/platform packaging (local only)')
    parser.add_argument('--platform', choices=('source', 'linux', 'windows'), default=None,
                        help='package kind (default: source)')
    parser.add_argument('--version', default=None,
                        help='package version (must match CMakeLists.txt; default: project version)')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT,
                        help='output directory (default: dist)')
    parser.add_argument('--lib', type=Path, default=None,
                        help='native library for platform packages (default: build/runtime/<name>)')
    parser.add_argument('--third-party-license', action='append', default=[], metavar='PATH',
                        help='third-party license file to include in a platform package (repeatable, required)')
    parser.add_argument('--ack-data-rights', action='store_true',
                        help='confirm local authorization to redistribute the data used by the native library; '
                             'required for platform packages')
    parser.add_argument('--checksums', action='store_true',
                        help='write SHA256SUMS for all DVTrim-*.zip archives in --out')
    parser.add_argument('--inspect', type=Path, metavar='ARCHIVE',
                        help='validate an existing package archive and print its manifest')
    args = parser.parse_args(argv)
    try:
        if args.inspect is not None:
            top, manifest, kind, version = _inspect_archive(args.inspect)
            print('[DVTrim] %s: OK (%s %s, %d files)' % (args.inspect, kind, version, len(manifest)))
            for rel, size in manifest:
                print('  %9d  %s/%s' % (size, top, rel))
            return
        if args.checksums:
            write_checksums(args.out)
            return
        version = _resolve_version(args.version)
        platform = args.platform or 'source'
        if platform == 'source':
            build_source(version, args.out)
        else:
            build_platform(platform, version, args.out, args.lib,
                           args.third_party_license, args.ack_data_rights)
    except PackagingError as exc:
        _fail(str(exc))


if __name__ == '__main__':
    main()
