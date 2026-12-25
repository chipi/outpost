"""`modelgate serve` (RFC-0052 section 2.2, ADR-0044): the proxy Mission Control's planner calls instead of a provider.

A unit of its own: it writes MCAP and the `outpost.ModelCall` schema, which come from runfile, while the gateway library imports nothing of the lab."""

__version__ = "0.1.0"
