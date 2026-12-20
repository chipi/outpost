# Golden files of the phone wire

Wire messages of every type and the control messages, packed by the Python codec
(`libs/sensor/src/outpost_sensor/phonewire.py`, the reference for [`../WIRE.md`](../WIRE.md)). The
app's Swift encoder (RFC-0047 step P-2) is tested against these same bytes: it must produce each
`.bin` file from the sample the index describes, and its decoder must read it back to the same header.

| File | What |
| --- | --- |
| `hello.bin`, `color.bin`, `depth.bin`, `depth_confidence.bin`, `imu.bin`, `pose.bin`, `status.bin` | one binary message of the type: 4-byte big-endian header length, the header as UTF-8 JSON, the payload |
| `control_start.json`, `control_stop.json` | the reader's text messages, as the driver sends them |
| `error.json` | the phone's text reply to a control message it refuses (here `{"start": ["gps"]}`) |
| `index.json` | each file, its direction, and the decoded header and payload size of each binary one |

Sizes are small: a 4 x 3 colour image (a 651-byte JPEG, held as bytes in the generator so a
different Pillow does not change it), a 4 x 3 depth and confidence. The `seq` of the sample
messages is 1, not 0, so a counter is covered; `hello` is 0. The pose and the status carry a
`limited` tracking state with a reason, the case that has a string in it.

The header is compact JSON (no spaces after `,` or `:`) with its keys in the order the index
shows, numbers as Python's `json` writes them (`14.5`, `100.0`, `1000000000`). An encoder that
cannot match the text byte for byte compares the decoded header and the payload instead; the
payloads must match exactly.

## Regenerate

After a deliberate change of the wire (and WIRE.md):

```bash
cd libs/sensor && uv run python tests/phone_golden.py
```

The values are fixed in `libs/sensor/tests/phone_golden.py`. `make test-sensor` runs
`tests/test_phone_golden.py`, which fails when a committed file differs from what the codec makes
now, when a file is missing or is left over, and when a binary file no longer decodes to the header
in `index.json`. Review the diff of these files like any wire change: the Swift tests read them.
