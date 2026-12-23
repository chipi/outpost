"""The detection models the OAK driver offers, each pinned by the sha256 of its archive (AGENTS.md rule 7, ADR-0042 decision 13).

A model is never "latest": the driver asks the model zoo for `<name>:<version>` and, after depthai has loaded the archive, hashes the file and
refuses the stream when the hash is not the one here. Updating a model is a reviewed change of this table with the new sha256, made as
libs/sensor/README.md says; the old hash stays in the history, not in the table. No SDK import: a test reads this table without depthai.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPin:
    name: str  # the zoo's model name, `<owner>/<model>`
    version: str  # the zoo's version tag: never "latest"
    platform: str  # the chip the archive is built for (the OAK-D Lite's is RVC2)
    archive: str  # the file depthai downloads, which `sha256` is the hash of
    size_bytes: int
    sha256: str
    source: str  # where the model is described; the archive is fetched by depthai's model zoo API
    default_threshold: float  # the confidence threshold the model's own archive ships with
    input_px: tuple[int, int]  # the picture the network reads, width and height: the zoo identifier's own `512x384` (the archive's `getInputSize()` is read after loading and is the truth)

    @property
    def zoo_identifier(self) -> str:
        return f"{self.name}:{self.version}"


# Pinned 2026-12-16 with depthai 3.13.0: `dai.getModelFromZoo(dai.NNModelDescription("luxonis/yolov6-nano:r2-coco-512x384", platform="RVC2"),
# useCached=False)` twice, and the unversioned "yolov6-nano" once; all three files hashed the same.
YOLOV6_NANO_COCO = ModelPin(
    name="luxonis/yolov6-nano",
    version="r2-coco-512x384",
    platform="RVC2",
    archive="YOLOv6_Nano-R2_COCO_512x384.rvc2.tar.xz",
    size_bytes=8054568,
    sha256="926124b2f926d644e8ce6fd1ea8f90c30ebfe569bdb17105055718299a426a00",
    source="https://models.luxonis.com/luxonis/yolov6-nano/aim_RFFiRGVUcFAVE894kxRbRm",
    default_threshold=0.5,
    input_px=(512, 384),
)

MODELS = (YOLOV6_NANO_COCO,)
DEFAULT = MODELS[0]  # the one a stream runs: a second model would be a setting, not a guess
