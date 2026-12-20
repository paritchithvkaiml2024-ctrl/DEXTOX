import base64
import binascii
import io
import os
import threading
import math
from functools import cached_property


class Vision:
    def __init__(self):
        self.lock = threading.Lock()

    @cached_property
    def face_models(self):
        from facenet_pytorch import InceptionResnetV1, MTCNN
        return MTCNN(keep_all=True), InceptionResnetV1(pretrained="vggface2").eval()

    @cached_property
    def objects(self):
        from ultralytics import YOLO
        return YOLO(os.getenv("DEXTOX_YOLO_WEIGHTS", "yolo11n.pt"))

    @staticmethod
    def image(encoded):
        from PIL import Image
        try:
            if len(encoded) > 2_000_000:
                raise ValueError
            raw = base64.b64decode(encoded, validate=True)
            with Image.open(io.BytesIO(raw)) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"} or image.width * image.height > 4_000_000:
                    raise ValueError
                return image.convert("RGB")
        except (OSError, binascii.Error, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError("Use a JPEG, PNG or WebP image under 4 megapixels.") from exc

    def faces(self, image):
        import torch
        detector, model = self.face_models
        boxes, scores = detector.detect(image)
        if boxes is None:
            return []
        if len(boxes) > 1:
            # Do not collapse several detections into one apparently certain face.
            return [None, None]
        accepted = [box for box, score in zip(boxes, scores) if score >= .95]
        if not accepted:
            return []
        crops = detector.extract(image, accepted, None)
        with torch.inference_mode():
            return model(crops).tolist()

    def enroll(self, encoded):
        with self.lock:
            image = self.image(encoded)
            if not self.lighting_ok(image):
                raise ValueError('Improve the lighting before enrollment.')
            faces = self.faces(image)
        if len(faces) != 1 or faces[0] is None:
            raise ValueError("Enrollment needs exactly one clearly visible face.")
        if not faces[0] or not all(math.isfinite(v) for v in faces[0]) or not math.hypot(*faces[0]):
            raise ValueError('Face embedding is invalid. Try a clearer photograph.')
        return faces[0]

    @staticmethod
    def lighting_ok(image):
        from PIL import ImageStat
        mean = ImageStat.Stat(image.convert('L')).mean[0]
        return 25 <= mean <= 235

    def detect_objects(self, image):
        if not self.lighting_ok(image):
            return []
        with self.lock:
            result=self.objects.predict(image,conf=.25,imgsz=640,max_det=20,verbose=False)[0]
            return [{'label':result.names[int(index)],'confidence':float(score)}
                    for index,score in zip(result.boxes.cls.tolist(),result.boxes.conf.tolist())
                    if math.isfinite(float(score)) and 0<=float(score)<=1]

    @staticmethod
    def match(faces, profiles):
        if len(faces) > 1:
            return None, "multiple_faces"
        if not faces or faces[0] is None:
            return None, "unknown"
        def similarity(vector):
            left = faces[0]
            if len(left) != len(vector) or not all(math.isfinite(x) for x in [*left, *vector]):
                return -1
            scale = math.hypot(*left) * math.hypot(*vector)
            return sum(a*b for a, b in zip(left, vector)) / scale if scale else -1
        scores = sorted(((similarity(p["embedding"]), p["id"]) for p in profiles), reverse=True)
        if scores and scores[0][0] >= .80 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= .12):
            return scores[0][1], "tentative_match"
        return None, "unknown_or_ambiguous"

    def inspect(self, encoded, profiles):
        with self.lock:
            image = self.image(encoded)
            if not self.lighting_ok(image):
                return dict(identity=None, labels=[], uncertain=True, face_status='poor_lighting')
            result = self.objects.predict(image, conf=.45, imgsz=640, max_det=20, verbose=False)[0]
            labels = {result.names[int(index)] for index in result.boxes.cls.tolist()}
            faces = self.faces(image) if profiles else []
        identity, status = self.match(faces, profiles)
        if not faces and "person" not in labels:
            status = "no_face"
        return {"identity": identity, "labels": sorted(labels - {"person"}),
                "uncertain": identity is None and (bool(faces) or "person" in labels),
                "face_status": status}
