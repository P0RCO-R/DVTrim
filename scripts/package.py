#!/usr/bin/env python3
"""Build DVTrim source and binary release archives and SHA256SUMS.

Layout per archive:
  * source package: complete source tree, build scripts, CI workflows and the
    two original fixed LUT inputs (dv_cm29_data/builtin_lut_65.bin and
    dv_cm29_data/lutobj_0x300.bin), byte-for-byte identical to the repository
    copies;
  * binary package: exactly three runtime files (DVTrim.py, dv_cm29.py and the
    native library) plus the necessary documentation and licence notices. No
    external LUT file and no dv_cm29_data/ directory; the fixed LUT bytes are
    embedded inside the native library and are verified against the inputs.

Every archive carries the documentation set (README.md, README.zh-CN.md,
NOTICE.md, LICENSE, CHANGELOG.md, docs/BUILD.md and docs/ALGORITHM.md) and is
validated after creation. The LICENSE file is the MIT License for the project
source code, scripts, and documentation; it does not cover the LUT data,
which is under separate authorization (see NOTICE.md). The script is
cross-platform and uses only the Python standard library.
"""
import argparse
import hashlib
import os
import re
import stat
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / 'dist'
VERSION_RE = re.compile(r'^[0-9A-Za-z][0-9A-Za-z._+-]*$')

RUNTIME_FILES = ('DVTrim.py', 'dv_cm29.py')
DOC_FILES = (
    'README.md',
    'README.zh-CN.md',
    'NOTICE.md',
    'LICENSE',
    'CHANGELOG.md',
    'docs/BUILD.md',
    'docs/ALGORITHM.md',
)
SOURCE_EXTRA = (
    'CMakeLists.txt',
    'Makefile',
    'requirements.txt',
    '.gitignore',
    '.github/workflows/ci.yml',
    '.github/workflows/release.yml',
)
SOURCE_DIRS = ('src', 'scripts')
NATIVE_BINARIES = {'linux': 'libdvtrim.so', 'windows': 'dvtrim.dll'}
LUT_FILES = (
    ('dv_cm29_data/builtin_lut_65.bin', 3 * 65 * 65 * 65 * 4),
    ('dv_cm29_data/lutobj_0x300.bin', 0x80 + 9 * 4),
)
FORBIDDEN_SUFFIXES = ('.pyc', '.pyo', '.pdb', '.lib', '.exp', '.obj', '.o', '.ilk')
BINARY_SUFFIXES = ('.so', '.dll', '.pyd', '.exe', '.dylib')


class PackagingError(Exception):
    pass


def _fail(message):
    print('[DVTrim] ERROR: %s' % message, file=sys.stderr)
    raise SystemExit(1)


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _read_lut_inputs():
    """Return the two fixed LUT inputs as (relative path, bytes) pairs."""
    result = []
    for rel, minimum in LUT_FILES:
        path = ROOT / rel
        if not path.is_file():
            raise PackagingError('required LUT input is missing: %s' % rel)
        data = path.read_bytes()
        exact = rel.endswith('builtin_lut_65.bin')
        if (exact and len(data) != minimum) or (not exact and len(data) < minimum):
            raise PackagingError('%s has the wrong size: %d bytes, expected %s%d bytes'
                                 % (rel, len(data), '' if exact else 'at least ', minimum))
        result.append((rel, data))
    return result


def _read_generated_header():
    """Locate the generated embedding header and return its size/SHA-256 metadata."""
    candidates = [ROOT / 'build/generated/dvtrim_embedded_data.hpp']
    build_dir = ROOT / 'build'
    if build_dir.is_dir():
        candidates += sorted(build_dir.glob('*/generated/dvtrim_embedded_data.hpp'))
    for path in candidates:
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8')
        found = {}
        for key, pattern in (('lut_size', r'kLut65Size\s*=\s*(\d+)\s*;'),
                             ('ranges_size', r'kRangesSize\s*=\s*(\d+)\s*;')):
            match = re.search(pattern, text)
            if match:
                found[key] = int(match.group(1))
        for key, pattern in (('lut_sha', r'kLut65Sha256\[32\]\s*=\s*\{([^}]*)\}'),
                             ('ranges_sha', r'kRangesSha256\[32\]\s*=\s*\{([^}]*)\}')):
            match = re.search(pattern, text)
            if match:
                values = re.findall(r'0x([0-9a-fA-F]{2})', match.group(1))
                if len(values) == 32:
                    found[key] = ''.join(v.lower() for v in values)
        if len(found) == 4:
            return found
    raise PackagingError('generated embedding header dvtrim_embedded_data.hpp was not found under build/; '
                         'build the native library first')


def _verify_embedded(lib_bytes, lut_inputs):
    """Check that the native library embeds both LUT images byte-for-byte.

    The generated header must describe the current LUT inputs (size and
    SHA-256), and the raw bytes of each input must be present in the library.
    Returns the header metadata for reporting.
    """
    header = _read_generated_header()
    expected = (
        ('builtin_lut_65.bin', 'lut_size', 'lut_sha'),
        ('lutobj_0x300.bin', 'ranges_size', 'ranges_sha'),
    )
    by_name = {rel.rsplit('/', 1)[-1]: data for rel, data in lut_inputs}
    for label, size_key, sha_key in expected:
        data = by_name[label]
        size = len(data)
        sha = _sha256_bytes(data)
        if header[size_key] != size or header[sha_key] != sha:
            raise PackagingError('embedded %s metadata in the generated header does not match the LUT input '
                                 '(header: %d bytes, SHA-256 %s; input: %d bytes, SHA-256 %s); '
                                 'rebuild the native library'
                                 % (label, header[size_key], header[sha_key], size, sha))
        if lib_bytes.find(data) < 0:
            raise PackagingError('the native library does not contain the %s bytes; '
                                 'rebuild it from the current LUT inputs' % label)
    return header


def default_version():
    """Return the release version from the environment or CMakeLists.txt."""
    env = os.environ.get('DVTRIM_PACKAGE_VERSION', '').strip()
    if env:
        return env
    text = (ROOT / 'CMakeLists.txt').read_text(encoding='utf-8')
    match = re.search(r'project\s*\(\s*DVTrim\s+VERSION\s+([^\s)]+)', text)
    return match.group(1) if match else '0.0.0'


def _validate_version(version):
    # Release tags are named vX.Y.Z; package names carry the bare version.
    if version.startswith('v') and len(version) > 1 and version[1].isdigit():
        version = version[1:]
    if not VERSION_RE.match(version):
        _fail('invalid version string %r' % version)
    return version


def _walk(rel_dir):
    base = ROOT / rel_dir
    if not base.is_dir():
        return []
    result = []
    for path in sorted(base.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if '__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo'):
            continue
        result.append(rel)
    return result


def _read(rel):
    path = ROOT / rel
    if not path.is_file():
        raise PackagingError('required file is missing: %s' % rel)
    return path.read_bytes()


def _zip_date_time():
    epoch = os.environ.get('SOURCE_DATE_EPOCH')
    if epoch:
        try:
            stamp = time.gmtime(max(int(epoch), 315532800))[:6]
            return stamp
        except (ValueError, OverflowError):
            pass
    return (1980, 1, 1, 0, 0, 0)


def _file_mode(rel):
    if rel.endswith(('.sh', '.so', '.dll')):
        return 0o755
    return 0o644


def _add_bytes(zf, arcname, data, mode):
    info = zipfile.ZipInfo(arcname, date_time=_zip_date_time())
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | mode) << 16
    zf.writestr(info, data)


def _check_forbidden(rel, allow_lut_bins=False):
    """Reject cache, build and data paths; allow the two LUT inputs only in source packages."""
    lower = rel.lower()
    name = rel.rsplit('/', 1)[-1]
    if allow_lut_bins and rel in {lut for lut, _ in LUT_FILES}:
        return
    if name.endswith('.bin') or 'dv_cm29_data' in lower:
        raise PackagingError('LUT data path is forbidden in this archive: %s' % rel)
    if any(part in ('__pycache__', '.git', 'build', 'dist') for part in rel.split('/')):
        raise PackagingError('build or cache path is forbidden in this archive: %s' % rel)
    if name.endswith(FORBIDDEN_SUFFIXES):
        raise PackagingError('build artifact is forbidden in this archive: %s' % rel)


def _native_bytes(platform):
    name = NATIVE_BINARIES[platform]
    data = _read(name)
    if platform == 'linux' and not data.startswith(b'\x7fELF'):
        raise PackagingError('%s is not an ELF shared library; build it first' % name)
    if platform == 'windows' and not data.startswith(b'MZ'):
        raise PackagingError('%s is not a Windows DLL; build it first' % name)
    return name, data


def _write_zip(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with zipfile.ZipFile(tmp, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname, data, mode in entries:
            _add_bytes(zf, arcname, data, mode)
    os.replace(tmp, path)


def _archive_kind(stem):
    for kind in ('source', 'linux-x86_64', 'windows-x64'):
        if stem.endswith('-' + kind):
            return kind
    return None


def _source_expected_files():
    files = set(RUNTIME_FILES) | set(DOC_FILES) | set(SOURCE_EXTRA)
    for directory in SOURCE_DIRS:
        files.update(_walk(directory))
    files.update(rel for rel, _ in LUT_FILES)
    return files


def _inspect_archive(path, lut_inputs=None):
    """Validate a package archive and return (top, manifest, embedded).

    The manifest is a list of (relative path, size) pairs. lut_inputs are the
    current (relative path, bytes) pairs from the working tree; they are
    required to validate the LUT copies in source packages and the embedded
    LUT data in binary packages. embedded is the header metadata reported for
    binary packages, otherwise None.
    """
    path = Path(path)
    if not path.is_file():
        raise PackagingError('archive not found: %s' % path)
    if lut_inputs is None:
        raise PackagingError('current LUT inputs are required to validate %s' % path)
    stem = path.name[:-4] if path.name.lower().endswith('.zip') else path.name
    kind = _archive_kind(stem)
    if kind is None:
        raise PackagingError('%s: unrecognized package archive name %s' % (path, stem))
    # Archives are named DVTrim-<version>-<kind>.zip; the single top-level
    # directory inside is DVTrim-<version> for source packages and the full
    # archive stem for binary packages.
    match = re.match(r'^DVTrim-(.+)-(?:source|linux-x86_64|windows-x64)$', stem)
    expected_tops = {stem}
    if match:
        expected_tops.add('DVTrim-%s' % match.group(1))
    embedded = None
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise PackagingError('%s: corrupt archive entry %s' % (path, bad))
        names = zf.namelist()
        if not names:
            raise PackagingError('%s: empty archive' % path)
        if len(set(names)) != len(names):
            raise PackagingError('%s: duplicate archive entries' % path)
        tops = {n.split('/', 1)[0] for n in names}
        if len(tops) != 1 or not tops <= expected_tops:
            raise PackagingError('%s: expected a single top-level directory (%s), got %s'
                                 % (path, ' or '.join(sorted(expected_tops)), sorted(tops)))
        top = tops.pop()
        rels = []
        for name in names:
            if not name.startswith(top + '/') or name.endswith('/'):
                raise PackagingError('%s: unexpected entry %s' % (path, name))
            rel = name[len(top) + 1:]
            _check_forbidden(rel, allow_lut_bins=(kind == 'source'))
            rels.append(rel)
        relset = set(rels)
        for rel in DOC_FILES + RUNTIME_FILES:
            if rel not in relset:
                raise PackagingError('%s: missing required file %s' % (path, rel))
        notice = zf.read(top + '/NOTICE.md').decode('utf-8')
        if 'LUT' not in notice or 'authorization' not in notice.lower():
            raise PackagingError('%s: NOTICE.md does not document the LUT terms' % path)
        if 'unofficial' not in notice.lower() or 'certification' not in notice.lower():
            raise PackagingError('%s: NOTICE.md does not carry the unofficial-project statement' % path)
        license_text = zf.read(top + '/LICENSE').decode('utf-8')
        if (not license_text.startswith('MIT License')
                or 'Copyright (c) 2026 P0RCO-R' not in license_text
                or 'Permission is hereby granted, free of charge' not in license_text):
            raise PackagingError('%s: LICENSE is not the MIT License (Copyright (c) 2026 P0RCO-R)' % path)
        if 'not apply to the two fixed LUT files' not in license_text:
            raise PackagingError('%s: LICENSE does not state that the LUT files are excluded' % path)
        if 'PENDING' in license_text or 'no license has been selected' in license_text.lower():
            raise PackagingError('%s: LICENSE still carries pending-license wording' % path)
        for readme, marker in (('README.md', 'short clip'), ('README.zh-CN.md', '短片')):
            first_line = zf.read(top + '/' + readme).decode('utf-8').split('\n', 1)[0]
            if 'AI' not in first_line or marker not in first_line:
                raise PackagingError('%s: %s does not start with the AI-developed / short-clip notice'
                                     % (path, readme))
        natives = [rel for rel in rels if rel.endswith(BINARY_SUFFIXES)]
        if kind == 'source':
            if natives:
                raise PackagingError('%s: source package contains binaries: %s' % (path, natives))
            expected = _source_expected_files()
            missing = sorted(expected - relset)
            if missing:
                raise PackagingError('%s: source package is missing %s' % (path, ', '.join(missing)))
            extra = sorted(relset - expected)
            if extra:
                raise PackagingError('%s: unexpected files in source package: %s' % (path, ', '.join(extra)))
            for rel, data in lut_inputs:
                if zf.read(top + '/' + rel) != data:
                    raise PackagingError('%s: %s in the archive differs from the working-tree input'
                                         % (path, rel))
        else:
            native_name = NATIVE_BINARIES['linux' if kind == 'linux-x86_64' else 'windows']
            allowed = set(DOC_FILES) | set(RUNTIME_FILES) | {'requirements.txt', native_name}
            if natives != [native_name]:
                raise PackagingError('%s: expected native library %s, got %s' % (path, native_name, natives))
            unexpected = sorted(relset - allowed)
            if unexpected:
                raise PackagingError('%s: unexpected files in binary package: %s' % (path, ', '.join(unexpected)))
            embedded = _verify_embedded(zf.read(top + '/' + native_name), lut_inputs)
        return top, [(rel, zf.getinfo(top + '/' + rel).file_size) for rel in sorted(rels)], embedded


def build_package(platform, version, out_dir):
    version = _validate_version(version)
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    lut_inputs = _read_lut_inputs()
    entries = []
    if platform == 'source':
        top = 'DVTrim-%s' % version
        files = list(RUNTIME_FILES) + list(DOC_FILES) + list(SOURCE_EXTRA)
        for directory in SOURCE_DIRS:
            files += _walk(directory)
        for rel in sorted(set(files)):
            _check_forbidden(rel)
            entries.append((top + '/' + rel, _read(rel), _file_mode(rel)))
        for rel, data in lut_inputs:
            entries.append((top + '/' + rel, data, 0o644))
        archive = out_dir / ('DVTrim-%s-source.zip' % version)
    else:
        top = 'DVTrim-%s-%s' % (version, 'linux-x86_64' if platform == 'linux' else 'windows-x64')
        native_name, native_data = _native_bytes(platform)
        _verify_embedded(native_data, lut_inputs)
        files = list(RUNTIME_FILES) + list(DOC_FILES) + ['requirements.txt']
        for rel in sorted(set(files)):
            _check_forbidden(rel)
            entries.append((top + '/' + rel, _read(rel), _file_mode(rel)))
        entries.append((top + '/' + native_name, native_data, 0o755 if platform == 'linux' else 0o644))
        archive = out_dir / (top + '.zip')
    entries.sort(key=lambda item: item[0])
    _write_zip(archive, entries)
    try:
        _, manifest, embedded = _inspect_archive(archive, lut_inputs)
    except PackagingError:
        archive.unlink(missing_ok=True)
        raise
    print('[DVTrim] Built %s (%d files, %d bytes)' % (archive, len(manifest), archive.stat().st_size))
    if embedded:
        print('[DVTrim] Embedded LUT verified: builtin_lut_65.bin %d bytes SHA-256 %s; '
              'lutobj_0x300.bin %d bytes SHA-256 %s'
              % (embedded['lut_size'], embedded['lut_sha'], embedded['ranges_size'], embedded['ranges_sha']))
    return archive


def write_checksums(out_dir):
    out_dir = Path(out_dir).resolve()
    archives = sorted(p for p in out_dir.glob('DVTrim-*.zip') if p.is_file())
    if not archives:
        _fail('no DVTrim-*.zip archives found in %s' % out_dir)
    lut_inputs = _read_lut_inputs()
    lines = []
    for archive in archives:
        _, manifest, _ = _inspect_archive(archive, lut_inputs)
        lines.append('%s  %s\n' % (_sha256_file(archive), archive.name))
        print('[DVTrim] %s  %s (%d files)' % (lines[-1].split()[0], archive.name, len(manifest)))
    target = out_dir / 'SHA256SUMS'
    with open(target, 'w', encoding='utf-8', newline='\n') as fp:
        fp.writelines(lines)
    print('[DVTrim] Wrote %s' % target)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--platform', choices=('linux', 'windows', 'source'))
    parser.add_argument('--version', default=None,
                        help='package version (default: project version from CMakeLists.txt)')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT,
                        help='output directory (default: dist)')
    parser.add_argument('--checksums', action='store_true',
                        help='write SHA256SUMS for all DVTrim-*.zip archives in --out')
    parser.add_argument('--inspect', type=Path, metavar='ARCHIVE',
                        help='validate an existing package archive and print its manifest')
    args = parser.parse_args(argv)
    try:
        lut_inputs = _read_lut_inputs()
        if args.inspect is not None:
            top, manifest, embedded = _inspect_archive(args.inspect, lut_inputs)
            print('[DVTrim] %s: OK (%d files)' % (args.inspect, len(manifest)))
            for rel, size in manifest:
                print('  %9d  %s/%s' % (size, top, rel))
            if embedded:
                print('[DVTrim] Embedded LUT verified: builtin_lut_65.bin %d bytes SHA-256 %s; '
                      'lutobj_0x300.bin %d bytes SHA-256 %s'
                      % (embedded['lut_size'], embedded['lut_sha'], embedded['ranges_size'], embedded['ranges_sha']))
            return
        if args.checksums:
            write_checksums(args.out)
            return
        if args.platform is None:
            parser.error('--platform is required unless --checksums or --inspect is used')
        version = args.version if args.version is not None else default_version()
        build_package(args.platform, version, args.out)
    except PackagingError as exc:
        _fail(str(exc))


if __name__ == '__main__':
    main()
