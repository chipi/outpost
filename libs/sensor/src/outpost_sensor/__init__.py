"""The sensor reader (ADR-0042): one program owns a depth camera, serves its streams to a browser
(the Foxglove WebSocket protocol) and its control seam (JSON-RPC). It imports the standard library,
numpy, foxglove and its drivers' SDKs, and nothing else of the lab."""

CONTRACT = 1  # the control seam's contract number (CONTRACT.md); `hello` answers it
PROTOCOL = "outpost-sensor"
