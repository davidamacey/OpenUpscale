"""The measurements that need a model. All weights come from the model store; nothing is downloaded."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np
import torch
from torchmetrics.functional.image import structural_similarity_index_measure
from torchmetrics.functional.text import char_error_rate

from grader.metrics import Reading, Readings, compare

if TYPE_CHECKING:
    from grader.clips import Clip, Version

UVQ_PACKAGE = Path(__file__).resolve().parents[1] / "third_party" / "uvq"


def _batch(rgb: np.ndarray, device: str) -> torch.Tensor:
    return torch.from_numpy(rgb).to(device).permute(2, 0, 1)[None].float() / 255


class Arniqa:
    """No-reference picture quality, 0 to 1, trained on KADID-10k."""

    names = ("arniqa",)

    def __init__(self, models: Path, device: str) -> None:
        from torchmetrics.image.arniqa import ARNIQA

        self.device = device
        # torchmetrics loads through torch.hub: give it a cache that already holds the files.
        with tempfile.TemporaryDirectory() as cache:
            checkpoints = Path(cache, "checkpoints")
            checkpoints.mkdir()
            for name in ("ARNIQA.pth", "regressor_kadid10k.pth"):
                (checkpoints / name).symlink_to((models / name).resolve(strict=True))
            torch.hub.set_dir(cache)
            self.model = ARNIQA(regressor_dataset="kadid10k", normalize=True).to(device)

    def _scores(self, version: Version) -> list[float]:
        with torch.inference_mode():
            return [self.model(_batch(rgb, self.device)).item() for rgb in version.stills]

    def prepare(self, clip: Clip) -> None:
        self.baseline = self._scores(clip.baseline)

    def measure(self, version: Version) -> Readings:
        return {"arniqa": compare(self._scores(version), self.baseline)}


class Uvq:
    """Google's UVQ 1.5 video quality, 1 to 5, on one frame a second. It stretches to 1920x1080."""

    names = ("uvq",)

    def __init__(self, models: Path, device: str) -> None:
        sys.path.append(str(UVQ_PACKAGE))
        from uvq1p5_pytorch.utils.uvq1p5 import UVQ1p5

        self.device = device
        self.model = UVQ1p5(pretrained=False)
        for part in ("content", "distortion", "aggregation"):
            getattr(self.model, f"{part}_net").load_state_dict(models / f"uvq1p5_{part}_net.pth")
        self.model.uvq1p5_core.eval().to(device)

    def _scores(self, version: Version) -> list[float]:
        found = self.model.infer(
            str(version.file), self.seconds, transpose=False, device=self.device, batch_size=4
        )
        return found["per_frame_scores"]

    def prepare(self, clip: Clip) -> None:
        # Rounded down: the reader fills missing seconds with black.
        self.seconds = max(1, int(clip.seconds))
        self.baseline = self._scores(clip.baseline)

    def measure(self, version: Version) -> Readings:
        return {"uvq": compare(self._scores(version), self.baseline)}


class SourceMatch:
    """SSIM with the plain resize, both at the source's size."""

    names = ("source_match",)

    def __init__(self, device: str) -> None:
        self.device = device

    def _small(self, version: Version) -> list[torch.Tensor]:
        return [
            _batch(cv2.resize(rgb, self.size, interpolation=cv2.INTER_AREA), self.device)
            for rgb in version.stills
        ]

    def prepare(self, clip: Clip) -> None:
        self.size = clip.coded_size
        self.baseline = self._small(clip.baseline)

    def measure(self, version: Version) -> Readings:
        scores = [
            structural_similarity_index_measure(picture, base, data_range=1.0).item()
            for picture, base in zip(self._small(version), self.baseline, strict=True)
        ]
        return {"source_match": compare(scores, [1.0] * len(scores))}


class EmbeddingMatch:
    """How alike the least alike parts are to DINOv2: 5th percentile of the patches' cosine."""

    names = ("embedding_match",)
    MODEL = "vit_small_patch14_reg4_dinov2.lvd142m"
    PATCH = 14
    PATCH_ROWS = 36
    PERCENTILE = 0.05

    def __init__(self, models: Path, device: str) -> None:
        import timm

        self.device = device
        self.model = timm.create_model(
            self.MODEL,
            pretrained=False,
            num_classes=0,
            dynamic_img_size=True,
            checkpoint_path=str(models / f"{self.MODEL}.safetensors"),
        )
        self.model.eval().to(device)
        colours = self.model.pretrained_cfg
        self.mean, self.std = (
            torch.tensor(colours[key], device=device).view(1, 3, 1, 1) for key in ("mean", "std")
        )

    def _features(self, version: Version) -> list[torch.Tensor]:
        found = []
        with torch.inference_mode():
            for rgb in version.stills:
                rows = self.PATCH_ROWS
                columns = round(rows * rgb.shape[1] / rgb.shape[0])
                small = cv2.resize(
                    rgb, (columns * self.PATCH, rows * self.PATCH), interpolation=cv2.INTER_AREA
                )
                batch = (_batch(small, self.device) - self.mean) / self.std
                tokens = self.model.forward_features(batch)[0, self.model.num_prefix_tokens :]
                found.append(torch.nn.functional.normalize(tokens, dim=1))
        return found

    def prepare(self, clip: Clip) -> None:
        self.baseline = self._features(clip.baseline)

    def measure(self, version: Version) -> Readings:
        scores = [
            (picture * base).sum(dim=1).quantile(self.PERCENTILE).item()
            for picture, base in zip(self._features(version), self.baseline, strict=True)
        ]
        return {"embedding_match": compare(scores, [1.0] * len(scores))}


class Lettering:
    """Share of characters that read differently. Only text the plain resize reads the same three times.

    The text itself stays in memory: only the share is reported.
    """

    names = ("lettering",)
    DETECT_SIZE = (736, 736)
    READ_SIZE = (100, 32)
    MIN_CHARACTERS = 3
    MIN_FRAMES = 3

    def __init__(self, models: Path) -> None:
        # Settings of the OpenCV Zoo examples for these two files.
        network = cv2.dnn.readNet(str(models / "text_detection_en_ppocrv3_2023may.onnx"))
        self.detector = cv2.dnn.TextDetectionModel_DB(network)
        self.detector.setBinaryThreshold(0.3)
        self.detector.setPolygonThreshold(0.5)
        self.detector.setUnclipRatio(2.0)
        self.detector.setMaxCandidates(200)
        self.detector.setInputSize(self.DETECT_SIZE)
        self.detector.setInputMean((123.675, 116.28, 103.53))
        self.detector.setInputScale(1 / 255 / np.array([0.229, 0.224, 0.225]))
        self.reader = cv2.dnn.TextRecognitionModel(
            cv2.dnn.readNet(str(models / "text_recognition_CRNN_EN_2021sep.onnx"))
        )
        self.reader.setDecodeType("CTC-greedy")
        self.reader.setVocabulary(list("0123456789abcdefghijklmnopqrstuvwxyz"))
        self.reader.setInputParams(1 / 127.5, self.READ_SIZE, (127.5,))

    def _boxes(self, rgb: np.ndarray) -> list[np.ndarray]:
        small = cv2.resize(rgb, self.DETECT_SIZE, interpolation=cv2.INTER_AREA)
        quads, _ = self.detector.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))
        scale = np.array([rgb.shape[1], rgb.shape[0]], np.float32) / self.DETECT_SIZE
        return [np.asarray(quad, np.float32) * scale.astype(np.float32) for quad in quads]

    def _read(self, rgb: np.ndarray, box: np.ndarray) -> str:
        right, bottom = self.READ_SIZE[0] - 1, self.READ_SIZE[1] - 1
        corners = np.array([[0, bottom], [0, 0], [right, 0], [right, bottom]], np.float32)
        flat = cv2.warpPerspective(rgb, cv2.getPerspectiveTransform(box, corners), self.READ_SIZE)
        return self.reader.recognize(cv2.cvtColor(flat, cv2.COLOR_RGB2GRAY))

    def prepare(self, clip: Clip) -> None:
        read = [
            [(box, self._read(rgb, box)) for box in self._boxes(rgb)]
            for rgb in clip.baseline.stills
        ]
        seen: dict[str, int] = {}
        for boxes in read:
            for text in {text for _, text in boxes if len(text) >= self.MIN_CHARACTERS}:
                seen[text] = seen.get(text, 0) + 1
        self.steady = [
            [(box, text) for box, text in boxes if seen.get(text, 0) >= self.MIN_FRAMES]
            for boxes in read
        ]

    def measure(self, version: Version) -> Readings:
        wrong = [
            max(char_error_rate(self._read(rgb, box), text).item() for box, text in boxes)
            for rgb, boxes in zip(version.stills, self.steady, strict=True)
            if boxes
        ]
        if not wrong:
            return {"lettering": None}
        return {"lettering": compare(wrong, [0.0] * len(wrong))}


class Faces:
    """Cosine of SFace between the same face in both. Only the number is reported, never the face."""

    names = ("faces",)
    # Smallest side of a face in source pixels.
    MIN_FACE = 48

    def __init__(self, models: Path) -> None:
        self.detector = cv2.FaceDetectorYN.create(
            str(models / "face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.8
        )
        self.recogniser = cv2.FaceRecognizerSF.create(
            str(models / "face_recognition_sface_2021dec.onnx"), ""
        )

    def _find(self, bgr: np.ndarray) -> list[np.ndarray]:
        """Boxes and landmarks at the size of the picture, found at the source's size."""
        self.detector.setInputSize(self.size)
        _, faces = self.detector.detect(cv2.resize(bgr, self.size, interpolation=cv2.INTER_AREA))
        # Columns: box as x, y, width, height; five points as x, y; score.
        scale = np.array([bgr.shape[1] / self.size[0], bgr.shape[0] / self.size[1]] * 7 + [1.0])
        return [
            (face * scale).astype(np.float32)
            for face in (() if faces is None else faces)
            if min(face[2], face[3]) >= self.MIN_FACE
        ]

    def _describe(self, bgr: np.ndarray, face: np.ndarray) -> np.ndarray:
        return self.recogniser.feature(self.recogniser.alignCrop(bgr, face)).copy()

    def prepare(self, clip: Clip) -> None:
        self.size = clip.coded_size
        self.known = []
        for rgb in clip.baseline.stills:
            bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            self.known.append([(face, self._describe(bgr, face)) for face in self._find(bgr)])

    def measure(self, version: Version) -> Readings:
        scores = []
        for rgb, faces in zip(version.stills, self.known, strict=True):
            if faces:
                bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                scores.append(
                    min(
                        self.recogniser.match(
                            self._describe(bgr, face), known, cv2.FaceRecognizerSF_FR_COSINE
                        )
                        for face, known in faces
                    )
                )
        reading: Reading | None = compare(scores, [1.0] * len(scores)) if scores else None
        return {"faces": reading}
