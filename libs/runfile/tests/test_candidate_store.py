"""A candidate version in the profile store (RFC-0044 step 6b): `Store.save_candidate` writes the next version and its sidecar `N.candidate.json` and leaves `current`
alone, so a candidate never changes what the machine's other runs use; a version that changes nothing is refused; the sidecar is not a version.
Run: make test-libs, or cd libs/runfile && uv run python tests/test_candidate_store.py"""

import atexit
import copy
import json
import shutil
import tempfile
from pathlib import Path

from helpers import Checks, small_profile
from runfile.profile import checksum
from runfile.profilestore import Store, StoreError

c = Checks("candidate store")
tmp = Path(tempfile.mkdtemp(prefix="candidate-store-"))
atexit.register(shutil.rmtree, tmp, True)
src = tmp / "own.json"
src.write_text(json.dumps(small_profile()))
store = Store(tmp / "profiles")
store.seed("rover", src)
changed = copy.deepcopy(small_profile())
changed["locomotion"]["cruise_mps"] = 0.25
side = {"candidate": 1, "from": 1, "changes": []}

n = store.save_candidate("rover", changed, side)
c("a candidate is the next version", n == 2 and store.path("rover", 2).is_file(), n)
c("the store's current is untouched (a save would have made it 2)", store.current("rover") == 1 and (store.folder("rover") / "current").read_text() == "1\n")
c("its sidecar is N.candidate.json, with the checksum of the version beside it", store.candidate_path("rover", 2).name == "2.candidate.json"
        and json.loads(store.candidate_path("rover", 2).read_text())["checksum"] == checksum(changed))
c("the sidecar is not a version", store.versions("rover") == [1, 2], store.versions("rover"))
c("read gives the candidate's record, and None for a version that is not one", store.candidate("rover", 2)["from"] == 1 and store.candidate("rover", 1) is None)
for what, raw in (("the same content as a version", changed), ("a profile that is not valid", {"profile_version": 4})):
    try:
        store.save_candidate("rover", raw, side)
        said = "not refused"
    except StoreError as e:
        said = str(e)
    c(f"must fail: {what} is refused, nothing written", said != "not refused" and store.versions("rover") == [1, 2], said)
c.done()
