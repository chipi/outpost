"""The gateway as this process reaches it (RFC-0052 sections 3 and 6, RFC-0055 section 1): the installation's `gateway` block, as the host service hands it over.

There is one gateway configuration, the installation's (`runfile.installation.ModelGateway`, the Workshop's too). This process never reads the installation (RFC-0053 3.3); the host service gives it
the block's `base_url`, the alias of its segment with that alias's coordinate convention (`--gateway-base`, `--model`, `--coords`) and the key file's path in
`OUTPOST_MODELGATE_KEY_FILE_VISION` (a path, mode 0600, `outpost_modelgate.keyfile`; the file is the LiteLLM env file holding `LITELLM_API_KEY`). The vision timeout is B2's finding for ER 2
(`scripts/experiments/b2_vision.py`; the library's 20 s was set for a faster model) and is not a robot's value, so it is not in the profile.
"""

import os

from outpost_modelgate import Gateway, ModelEntry, Registry
from outpost_modelgate.keyfile import read_key_file

KEY_FILE_ENV = "OUTPOST_MODELGATE_KEY_FILE_VISION"
KEY_VAR = "LITELLM_API_KEY"
SEGMENTS = ("vision.point", "vision.detect")
VISION_TIMEOUT_S = 60


def registry(base_url: str, alias: str, coords: str) -> Registry:
    """One model serves both vision segments, as the Workshop's aliases do; ValueError (the library's) for a base or a convention it refuses."""
    entry = ModelEntry(alias=alias, provider_model_id=alias, adapter="openai", base_url=base_url, segments=SEGMENTS, coords=coords, timeout_s={"vision": VISION_TIMEOUT_S})
    return Registry([entry], {s: alias for s in SEGMENTS})


def from_arguments(base_url: str | None, alias: str | None, coords: str | None, environ=os.environ) -> tuple:
    """(the registry, the key): the host service's three values and the key file the environment names; keyfile.KeyFileError when it is missing or not mode 0600, the message never holding the key."""
    if not (base_url and alias and coords):
        raise ValueError("--gateway-base, --model and --coords are the installation's gateway block, which the host service gives this process (RFC-0055 section 1)")
    path = environ.get(KEY_FILE_ENV)
    if not path:
        raise ValueError(f"{KEY_FILE_ENV} is not set: the installation's gateway.key_file is how this process reaches a model (RFC-0052 section 3)")
    return registry(base_url, alias, coords), read_key_file(path, var=KEY_VAR)


def gateway_for(reg: Registry, run_clock=None) -> Gateway:
    """`run_clock`: a stepped run's, which its call records are stamped by."""
    return Gateway(reg) if run_clock is None else Gateway(reg, clock_ns=run_clock.time_ns, monotonic_ns=run_clock.monotonic_ns)
