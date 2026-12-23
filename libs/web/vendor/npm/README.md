# libs/web/vendor/npm: protobufjs, @mcap/core, @foxglove/ws-protocol and KaTeX, for the viewer's page and the lessons

Vendored for ADR-0042 decision 10 (a protobuf decoder for the page, no build step, no npm at run
time; approved by the operator, 2026-12-16). The page decodes the Foxglove channels with the schema
the reader advertises (a protobuf `FileDescriptorSet`), through `Root.fromDescriptor` and
reflection, so no message has a hand-written decoder.

**What these files are.** jsDelivr's prebuilt ES-module bundles of
`protobufjs@7.5.4/ext/descriptor` and of the small `@protobufjs/*` modules it imports,
**unmodified**, fetched with `curl` on 2026-12-16 from `https://cdn.jsdelivr.net` and kept at the
same path segments, so that the bundles' own absolute imports
(`/npm/@protobufjs/aspromise@1.1.2/+esm`) load without rewriting. A file is named `+esm`, with no
extension, as in the URL; the server that serves this folder must give it a JavaScript content type
(the sensor's `view` does it by name; the Observatory's static server does not yet). A page that
loads the viewer maps the prefix in its import map, `"/npm/": "<where this folder is served>/"`;
see `libs/web/viewer/CONTRACT.md`.

protobufjs 7.5.4 is the version asked for. The newest 7.x on npm is 7.6.6; its bundle was not
checked. Each file's header names the jsDelivr build that made it (Rollup and esbuild versions
differ between files).

| File | Source URL | sha256 |
| --- | --- | --- |
| `protobufjs@7.5.4/ext/descriptor/+esm` | <https://cdn.jsdelivr.net/npm/protobufjs@7.5.4/ext/descriptor/+esm> | `aab5e5f6eb6da470b9871b29c97844a276c5cc602f6ad93afab8030b104bdf15` |
| `@protobufjs/aspromise@1.1.1/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/aspromise@1.1.1/+esm> | `e8674a126d398b8c951fa905ee3d04304821d96fdfe9cd7b67b492168b11b353` |
| `@protobufjs/aspromise@1.1.2/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/aspromise@1.1.2/+esm> | `9322c8adccf33c3718cde036db4dee24eceadb606d453186778d714a5283810c` |
| `@protobufjs/base64@1.1.2/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/base64@1.1.2/+esm> | `b7d5da74d052170c5d18b034d294260e32122e847e66e2acafeb948cf7f2f426` |
| `@protobufjs/codegen@2.0.4/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/codegen@2.0.4/+esm> | `5e1e9d1f039c9caaa67befb9f31508cf57c97122a89da33c9c91ccba97ce8940` |
| `@protobufjs/eventemitter@1.1.0/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/eventemitter@1.1.0/+esm> | `5900069ba4f21bff5ac98f05c3c429071fcd4dd3667bc4ad179b2d9c09006d9a` |
| `@protobufjs/fetch@1.1.0/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/fetch@1.1.0/+esm> | `c11da534ca8b38f6df83755649e4c7f1d0507e3c94438809375b82437f6944b0` |
| `@protobufjs/float@1.0.2/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/float@1.0.2/+esm> | `f4345823637d10cf5c0c0bd915cd1bb775063c641163f7f2495b3e68c2866bf2` |
| `@protobufjs/inquire@1.1.0/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/inquire@1.1.0/+esm> | `176987c1ccac35c61316ed8e58917cad733c2fe25a59128ca66893ec72d5a9c2` |
| `@protobufjs/path@1.1.2/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/path@1.1.2/+esm> | `febb4919261ce3acbbbcacdc7f91a8c3b1cf8ab806fac4a9ace7c13adb8c4a13` |
| `@protobufjs/pool@1.1.0/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/pool@1.1.0/+esm> | `b0883bc478f3a14fdcc98c87f2e7ff940ab7fcdd5682d70a9316d7ff1ebd91e9` |
| `@protobufjs/utf8@1.1.0/+esm` | <https://cdn.jsdelivr.net/npm/@protobufjs/utf8@1.1.0/+esm> | `cc02a3aef16f173f217d7c5203202b131167dd6badc21ac4da9862931ba0bd7f` |

`@protobufjs/aspromise@1.1.1` is imported by `@protobufjs/fetch@1.1.0`;
`@protobufjs/aspromise@1.1.2` by the descriptor bundle. Both are kept because each importer names
its own.

## @mcap/core, for the viewer's file source (V5a)

Vendored for the viewer's recorded source ([`../../viewer/CONTRACT.md`](../../viewer/CONTRACT.md)):
the official MCAP reader, so no MCAP parser is written by hand. Operator's instruction, 2026-12-16.
Fetched with `curl` on 2026-12-16 from jsDelivr, **unmodified**, at the same path segments, so the
bundles' own absolute imports (`/npm/@foxglove/crc@0.0.3/+esm`) load without rewriting. `@mcap/core`
2.4.0 is the newest stable (`latest`) on npm that day.

| File | Source URL | sha256 |
| --- | --- | --- |
| `@mcap/core@2.4.0/+esm` | <https://cdn.jsdelivr.net/npm/@mcap/core@2.4.0/+esm> | `7a95e07288372c7b84f05f01bf1e794698a65f414effe778cf5805762bfceda0` |
| `@foxglove/crc@0.0.3/+esm` | <https://cdn.jsdelivr.net/npm/@foxglove/crc@0.0.3/+esm> | `7a03bfe4b0d72b3eb6d8a7af4a0a21fa94e9960bd23146f0cf19f64110fa3e41` |
| `heap-js@2.7.1/+esm` | <https://cdn.jsdelivr.net/npm/heap-js@2.7.1/+esm> | `ced1c410eb1a4aea85d22b4a31561dc5568ed7b5b866850835537c08229bdbfd` |

`@mcap/core` imports `@foxglove/crc` and `heap-js`, and these import nothing. Licences, each file
fetched from `https://cdn.jsdelivr.net/npm/<package>/LICENSE` (`LICENSE.md` for crc) and kept here:
`LICENSE-mcap-core.txt` (@mcap/core, MIT, Copyright (c) Foxglove Technologies Inc),
`LICENSE-foxglove-crc.txt` (@foxglove/crc, MIT) and `LICENSE-heap-js.txt` (heap-js, BSD-3-Clause,
Copyright (c) 2017, Ignacio Lago).

## @foxglove/ws-protocol, for the viewer's live source (B13)

Vendored for the viewer's live source (`libs/web/viewer/foxglove.js`): Foxglove's own WebSocket
client, in place of a client written by hand (review finding B13, approved by the operator,
2026-12-16). Fetched from jsDelivr on 2026-12-16, **unmodified**, at the same path segments, so the
bundles' own absolute imports (`/npm/debug@4.4.0/+esm`) load without rewriting; a second fetch the
same day gave the same bytes. `@foxglove/ws-protocol` 0.8.0 imports `debug` and `eventemitter3`;
`debug` imports `ms`; `tslib` is inside the client's bundle.

| File | Source URL | sha256 |
| --- | --- | --- |
| `@foxglove/ws-protocol@0.8.0/+esm` | <https://cdn.jsdelivr.net/npm/@foxglove/ws-protocol@0.8.0/+esm> | `af40ac613638e9c3761543991b76a4446041957af957d2b4224bddc924d25e94` |
| `eventemitter3@5.0.1/+esm` | <https://cdn.jsdelivr.net/npm/eventemitter3@5.0.1/+esm> | `4eff19822df4e686cda03ed8d4f13efc1e210a05fd1c04b0dbb5602fa3b016b7` |
| `debug@4.4.0/+esm` | <https://cdn.jsdelivr.net/npm/debug@4.4.0/+esm> | `b0199800a7a420b69efe9718150907a0839545fca64e597aed50e42ac82a61d7` |
| `ms@2.1.3/+esm` | <https://cdn.jsdelivr.net/npm/ms@2.1.3/+esm> | `67ce155fd3f7c28d215913fb964ac1e8303406e44d21d8d54346f2ba5a31e45b` |

Licences, all MIT, kept here: `LICENSE-foxglove-ws-protocol.txt` (Copyright (c) Foxglove
Technologies Inc, sha256 `da11235665c17d4c1634072dae92b8ba1b38d6fdde2ccf19a6bbede33253f58d`),
`LICENSE-eventemitter3.txt` (Copyright (c) 2014 Arnout Kazemier, sha256
`3aecc12b1cb28832b5f65ab64291de96568c3f236a74d646281b4491f7bcadbf`), `LICENSE-debug.txt` (Copyright
(c) 2014-2017 TJ Holowaychuk, sha256
`3a61c6c96caf5c1d9b623fb9b04c822b783dfcb78aa7e49c76a3f643e6ed7f95`) and `LICENSE-ms.txt` (Copyright
(c) 2020 Vercel, Inc., sha256 `1662fae9b5314d11cf51284e2dcd1f006a354f7343f08712a730fcff9a359801`).

## KaTeX, for the lessons' formulas (RFC-0049 amendment of 2026-12-23)

Vendored so that a lesson's formula is typeset as mathematics, large and centred, with no build step
and no network at run time: the lessons are written in TeX between `$...$` and `$$...$$`, and the
Workshop's page (`apps/workshop/src/outpost_workshop/web/lessons.js`) renders them with KaTeX. A new
dependency, approved by the operator in chat, 2026-12-23. KaTeX 0.19.1 is the newest stable (`latest`)
on npm that day.

Fetched with `curl` on 2026-12-23 from jsDelivr, **unmodified**, at the same path segments as the
URL. Only what a page needs is kept: the script (a UMD build; loaded by a dynamic `import()` it sets
`window.katex`), the stylesheet and the `.woff2` of each font the stylesheet names. The stylesheet
also names `.woff` and `.ttf` copies of each font; they are not kept, because every browser the
Workshop supports takes the `.woff2` first. The Workshop serves them through its `/lib/` route
(`vendor/npm` is on its allowlist).

| File | Source URL | sha256 |
| --- | --- | --- |
| `katex@0.19.1/dist/katex.min.js` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/katex.min.js> | `fa140498b8cfc8302cbe5e7cb1bdbc1f952bc38b3fa258ede09e73edbf9a74bc` |
| `katex@0.19.1/dist/katex.min.css` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/katex.min.css> | `00e0b094171b07f58422075f469b4feac2b2f7bce1aeec943c08da4d697f4dcf` |
| `katex@0.19.1/dist/fonts/KaTeX_AMS-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_AMS-Regular.woff2> | `0cdd387c9590a1a9f9794560022dbb59654a7d86f187aa0c81495ad42d3a7308` |
| `katex@0.19.1/dist/fonts/KaTeX_Caligraphic-Bold.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Caligraphic-Bold.woff2> | `de7701e42cf1f4cf0b766c03fb27977207eee2f4fd5d76fa82188406da43ea4c` |
| `katex@0.19.1/dist/fonts/KaTeX_Caligraphic-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Caligraphic-Regular.woff2> | `5d53e70ad607c2352162dec9e0923fb54ecdafaccbf604cd8dcf7d00facb989b` |
| `katex@0.19.1/dist/fonts/KaTeX_Fraktur-Bold.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Fraktur-Bold.woff2> | `74444efd593c005e3f4573b44524704c0af0a937fe911cca9e94068d0d140d3f` |
| `katex@0.19.1/dist/fonts/KaTeX_Fraktur-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Fraktur-Regular.woff2> | `51814d270d06ff0255dba0799994fa4d8c84d11f09951d47595f4abb1f3602dc` |
| `katex@0.19.1/dist/fonts/KaTeX_Main-Bold.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Main-Bold.woff2> | `0f60d1b897938ec918c8ce073092411baf9438f6739465693ff18b0f9d20b021` |
| `katex@0.19.1/dist/fonts/KaTeX_Main-BoldItalic.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Main-BoldItalic.woff2> | `99cd42a3c072d918f2f44984a807cf7aa16e13545fd0875fc07c6c65f99e715b` |
| `katex@0.19.1/dist/fonts/KaTeX_Main-Italic.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Main-Italic.woff2> | `97479ca6cce906abc961ecac96faa5f9ca2e61b8e7670d475826bcdee9a7c267` |
| `katex@0.19.1/dist/fonts/KaTeX_Main-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Main-Regular.woff2> | `c2342cd8b869e01752a9321dc17213fc40d4d04c79688c1d43f2cf316abd7866` |
| `katex@0.19.1/dist/fonts/KaTeX_Math-BoldItalic.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Math-BoldItalic.woff2> | `dc47344dbb6cb5b655c8460d561f4df5f501b90c804ad3c6cec65fe322351ab1` |
| `katex@0.19.1/dist/fonts/KaTeX_Math-Italic.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Math-Italic.woff2> | `7af58c5ec8f132a2ddde9027c6d7814decce4d3b822a11192a42a20e2e973264` |
| `katex@0.19.1/dist/fonts/KaTeX_SansSerif-Bold.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_SansSerif-Bold.woff2> | `e99ae51144bf1232efcc1bfe5add36262c6866b0faab24fa75740e1b98577a62` |
| `katex@0.19.1/dist/fonts/KaTeX_SansSerif-Italic.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_SansSerif-Italic.woff2> | `00b26ac825e2095056396e0553b8ac26d3f8ad158c3826e28b4c45b385c4714a` |
| `katex@0.19.1/dist/fonts/KaTeX_SansSerif-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_SansSerif-Regular.woff2> | `68e8c73ef42afd3ccec58bf0fba302cce448938e7fc020a5e31f8a952eee1342` |
| `katex@0.19.1/dist/fonts/KaTeX_Script-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Script-Regular.woff2> | `036d4e95149b69ff9bcc0cd55771efeb25ffa3947293e69acd78d5ac328c684b` |
| `katex@0.19.1/dist/fonts/KaTeX_Size1-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Size1-Regular.woff2> | `6b47c40166b6dbe21a5dfca7718413f2147fd2399be1ba605d8ad39cedf25dfe` |
| `katex@0.19.1/dist/fonts/KaTeX_Size2-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Size2-Regular.woff2> | `d04c54219f9eaec6d4d4fd42dfb28785975a4794d6b2fc71e566b9cd6db842dd` |
| `katex@0.19.1/dist/fonts/KaTeX_Size3-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Size3-Regular.woff2> | `73d591271b1604960cb10bb90fee021670af7297017e0e98480b332d11f51995` |
| `katex@0.19.1/dist/fonts/KaTeX_Size4-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Size4-Regular.woff2> | `a4af7d414440a1c1790825cfb700cf9cf43b0f2c4b04f0ebc523011ad9853ec0` |
| `katex@0.19.1/dist/fonts/KaTeX_Typewriter-Regular.woff2` | <https://cdn.jsdelivr.net/npm/katex@0.19.1/dist/fonts/KaTeX_Typewriter-Regular.woff2> | `71d517d67827787cfabdf186914cc3358eda539e37931941f2b2fd4a21f68c0b` |

The licence, MIT, Copyright (c) 2013-2020 Khan Academy and other contributors, is
`LICENSE-katex.txt` (fetched from `https://cdn.jsdelivr.net/npm/katex@0.19.1/LICENSE`, sha256
`766ccc1f306c885aa45542a9846bbd0a505b27a0374f146778171c2254ce18e3`).
`apps/workshop/tests/test_lesson_visual.py` holds the two main files to the hashes above and
parses every formula of every lesson with this copy when `node` is installed.

## Licence

protobufjs and the `@protobufjs/*` packages are BSD-3-Clause, Copyright (c) 2016, Daniel Wirtz (the
`package.json` of `aspromise` and `utf8` say `"license": "BSD-3-Clause"`; the other `@protobufjs`
packages were not checked; `LICENSE-protobufjs.txt` is protobufjs 7.5.4's `LICENSE`, fetched from
`https://cdn.jsdelivr.net/npm/protobufjs@7.5.4/LICENSE`, sha256
`49d6a1c9a623784c61c6cb70f773f3457faceb1914a13c8560a9823b7631950c`). Its text:

    This license applies to all parts of protobuf.js except those files
    either explicitly including or referencing a different license or
    located in a directory containing a different LICENSE file.
    
    ---
    
    Copyright (c) 2016, Daniel Wirtz  All rights reserved.
    
    Redistribution and use in source and binary forms, with or without
    modification, are permitted provided that the following conditions are
    met:
    
    * Redistributions of source code must retain the above copyright
      notice, this list of conditions and the following disclaimer.
    * Redistributions in binary form must reproduce the above copyright
      notice, this list of conditions and the following disclaimer in the
      documentation and/or other materials provided with the distribution.
    * Neither the name of its author, nor the names of its contributors
      may be used to endorse or promote products derived from this software
      without specific prior written permission.
    
    THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
    "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
    LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
    A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
    OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
    SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
    LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
    DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
    THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
    (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
    OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
    
    ---
    
    Code generated by the command line utilities is owned by the owner
    of the input file used when generating it. This code is not
    standalone and requires a support library to be linked with it. This
    support library is itself covered by the above license.
