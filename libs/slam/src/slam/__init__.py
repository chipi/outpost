"""A robot's own map and its place on it (RFC-0069).

`line` is what goes in and what comes out: the navigator, the recordings and the tests know it, and not the mapper behind it.
`process` runs a mapper as a program behind that line. `compare` sets a map beside the true home, for tests and the
Observatory; nothing that maps may import it (ADR-0022)."""
