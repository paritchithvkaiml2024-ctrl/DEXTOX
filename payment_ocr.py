"""Optional, entirely local OCR. All image processing is in memory."""
import threading
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat

_engine = None
_lock = threading.Lock()


def preprocess(image):
    gray = ImageOps.grayscale(image)
    gray.thumbnail((1600,1600))
    if gray.width < 900:
        scale=min(900/gray.width,1600/gray.height)
        if scale>1:gray=gray.resize((max(1,round(gray.width*scale)),max(1,round(gray.height*scale))))
    return ImageEnhance.Contrast(ImageOps.autocontrast(gray.filter(ImageFilter.MedianFilter(3)))).enhance(1.2)


def uncertain_image(image):
    if image.width<8 or image.height<8:return True
    gray = ImageOps.grayscale(image)
    # Heuristic only, not a calibrated OCR probability. Blank/blurred frames abstain.
    return ImageStat.Stat(gray).stddev[0] < 12 or ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES).crop((2,2,gray.width-2,gray.height-2))).stddev[0] < 12


def extract(image):
    global _engine
    try:
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR
        with _lock:
            if _engine is None:
                _engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
            result, _ = _engine(np.array(preprocess(image).convert('RGB')))
        lines = result or []
        text = '\n'.join(row[1] for row in lines)[:10000]
        scores = [float(row[2]) for row in lines]
        return text, sum(scores)/len(scores) if scores else None, 'local_rapidocr'
    except ImportError:
        return '', None, 'ocr_unavailable'
    except Exception:
        # Third-party native adapters have heterogeneous errors. Never expose their
        # exception text (which may contain OCR fragments), or promote failure to facts.
        return '', None, 'ocr_failed'
