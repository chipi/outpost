"""The gateway as this process reaches it (RFC-0052 sections 3 and 6): the vision segment's key file, and the registry that names the model.

`OUTPOST_MODELGATE_KEY_FILE_VISION` is a path, mode 0600 (`outpost_modelgate.keyfile`), and is the only gateway name the host service gives this process (RFC-0053 3.3). The file is the
homelab LiteLLM's env file, as the B2 experiment reads it (`scripts/experiments/b2_vision.py`): `LITELLM_API_KEY` is the key and `LITELLM_API_BASE` the route. The registry is B2's: the aliases the
homelab's LiteLLM serves, each with its model's own coordinate convention (RFC-0052 section 6), the vision timeout B2 found ER 2 needs (the library's 20 s was set for a faster model), and ER 2 the
default of both vision segments. Neither the base, the aliases nor the timeout is a robot's value, so none is in the profile. **Not decided by an RFC**: the registry's source is open (the gateway
owner's `libs/modelgate` has no default registry), and this module is where it changes.
"""

import os

from outpost_modelgate import Gateway, ModelEntry, Registry
from outpost_modelgate.keyfile import read_key_file

KEY_FILE_ENV = "OUTPOST_MODELGATE_KEY_FILE_VISION"
KEY_VAR, BASE_VAR = "LITELLM_API_KEY", "LITELLM_API_BASE"
MODELS = {"robot-er2": "yx1000", "robot-vlm": "xy1000"}
DEFAULT_MODEL = "robot-er2"
VISION_TIMEOUT_S = 60


def registry(base_url: str) -> Registry:
    entries = [ModelEntry(alias=alias, provider_model_id=alias, adapter="openai", base_url=base_url, segments=("vision.point", "vision.detect"), coords=coords,
                          timeout_s={"vision": VISION_TIMEOUT_S}) for alias, coords in MODELS.items()]
    return Registry(entries, {"vision.point": DEFAULT_MODEL, "vision.detect": DEFAULT_MODEL})


def from_environment(environ=os.environ) -> tuple:
    """(the registry, the key) from the key file the environment names; keyfile.KeyFileError when it is missing or not mode 0600, the message never holding the key."""
    path = environ.get(KEY_FILE_ENV)
    if not path:
        raise ValueError(f"{KEY_FILE_ENV} is not set: the vision segment's key file is how this process reaches a model (RFC-0052 section 3)")
    return registry(read_key_file(path, var=BASE_VAR)), read_key_file(path, var=KEY_VAR)


def gateway_for(reg: Registry) -> Gateway:
    return Gateway(reg)
