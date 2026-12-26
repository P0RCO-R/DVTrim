# VapourSynth 4 plugin headers

This directory vendors the unmodified VapourSynth 4 plugin development headers used to build DVTrim's native VapourSynth filter. It contains headers only. VapourSynth itself, including its runtime libraries, is a separate dependency and is not bundled with DVTrim.

## Source

- Upstream repository: <https://github.com/vapoursynth/vapoursynth>
- Release tag: `R82` (commit `e0fadcc1c8977e99b11ce2e478996a867a939874`)
- Upstream location: `include/` at that tag
- Retrieved: 2026-12-27 from `https://raw.githubusercontent.com/vapoursynth/vapoursynth/R82/include/<name>`

The files below match the R82 `include/` files byte for byte; `VSConstants4.h` is the upstream `include/VSConstants4.h`.

| File | SHA-256 |
| --- | --- |
| `VapourSynth4.h` | `d079c0e1602718204c36fe743079cf6667f832bc98f28a2bd54ff19b44cfc1db` |
| `VSHelper4.h` | `5748345b5462c19e755cc8037a4f69ad881b9af7aca624d322765db02db83784` |
| `VSConstants4.h` | `182ebd25cb0e0211292f940c761d0f23a0c08814f6a89d5de2e534a03e8c7d36` |

`VapourSynth4.h` declares VapourSynth API major version 4. R82 supports API 4.0 through 4.3; the header defaults to API 4.0 unless `VS_USE_API_41`, `VS_USE_API_42`, `VS_USE_API_43` or `VS_USE_LATEST_API` is defined. `VSHelper4.h` includes `VapourSynth4.h`. The headers are used only at compile time; the built plugin is loaded by a compatible VapourSynth 4 runtime.

## Licence

The licence of each file is the one stated in its own header; the header text is authoritative and the files are not edited when vendored.

- `VapourSynth4.h` — Copyright (c) 2012-2026 Fredrik Mellbin; GNU Lesser General Public License, version 2.1 or later. Full text: [`LICENSE.LGPL-2.1`](LICENSE.LGPL-2.1).
- `VSConstants4.h` — Copyright (c) 2021 Fredrik Mellbin; GNU Lesser General Public License, version 2.1 or later. Full text: [`LICENSE.LGPL-2.1`](LICENSE.LGPL-2.1).
- `VSHelper4.h` — Copyright (c) 2012-2020 Fredrik Mellbin; WTFPL (Do What The Fuck You Want To Public License), version 2. Full text: [`LICENSE.WTFPL-2.0`](LICENSE.WTFPL-2.0).

These headers remain under their upstream licences and are not covered by DVTrim's MIT License. See [`NOTICE.md`](../../NOTICE.md).

## Updating

Do not edit these headers locally. To update, replace the three files from a newer VapourSynth release, refresh the hashes above, update the source information, and update the licence statement in [`NOTICE.md`](../../NOTICE.md) if the upstream licence changes. The files are kept verbatim; the local [`.gitattributes`](.gitattributes) only relaxes `git diff --check` for the trailing spaces present in the upstream text.
