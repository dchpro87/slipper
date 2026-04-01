"""
Detect individual till-slip rectangles on an A4 page and crop them.

Strategy
--------
1. Convert to greyscale → Gaussian blur → Canny edges → dilate.
2. Find external contours and keep those whose area exceeds
   MIN_SLIP_AREA_RATIO of the full page.
3. Approximate each contour to a 4-point polygon (perspective crop)
   or fall back to the bounding rectangle.
4. Crop and save each slip as a temporary JPG.
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import config


def _pil_to_cv(pil_img: Image.Image) -> np.ndarray:
    """PIL Image → OpenCV BGR ndarray."""
    rgb = np.array(pil_img)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def _cv_to_pil(cv_img: np.ndarray) -> Image.Image:
    """OpenCV BGR ndarray → PIL Image."""
    rgb = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


def _order_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 points as [top-left, top-right, bottom-right, bottom-left]."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    d = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(d)]
    rect[3] = pts[np.argmax(d)]
    return rect


def _four_point_transform(image: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Perspective-warp *image* so that *pts* maps to a rectangle."""
    rect = _order_points(pts)
    (tl, tr, br, bl) = rect

    width_a = np.linalg.norm(br - bl)
    width_b = np.linalg.norm(tr - tl)
    max_w = max(int(width_a), int(width_b))

    height_a = np.linalg.norm(tr - br)
    height_b = np.linalg.norm(tl - bl)
    max_h = max(int(height_a), int(height_b))

    dst = np.array([
        [0, 0],
        [max_w - 1, 0],
        [max_w - 1, max_h - 1],
        [0, max_h - 1],
    ], dtype="float32")

    M = cv2.getPerspectiveTransform(rect, dst)
    return cv2.warpPerspective(image, M, (max_w, max_h))


def detect_and_crop_slips(
    page_image: Image.Image,
    output_dir: Path | None = None,
    page_label: str = "page",
) -> list[Path]:
    """
    Detect till-slip contours on *page_image* and save each crop as a JPG.

    Returns the list of JPG file paths.
    """
    output_dir = output_dir or config.TEMP_CROPS_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    img = _pil_to_cv(page_image)
    h, w = img.shape[:2]
    page_area = h * w

    # Pre-processing
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(grey, config.BLUR_KERNEL, 0)
    edges = cv2.Canny(blurred, config.CANNY_LOW, config.CANNY_HIGH)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    dilated = cv2.dilate(edges, kernel, iterations=config.DILATE_ITERATIONS)

    # Find contours
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    saved: list[Path] = []
    slip_idx = 0

    for cnt in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(cnt)
        if area < config.MIN_SLIP_AREA_RATIO * page_area:
            continue

        # Try to approximate a quadrilateral
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)

        if len(approx) == 4:
            pts = approx.reshape(4, 2).astype("float32")
            cropped = _four_point_transform(img, pts)
        else:
            # Fall back to axis-aligned bounding rectangle
            x, y, rw, rh = cv2.boundingRect(cnt)
            cropped = img[y : y + rh, x : x + rw]

        out_path = output_dir / f"{page_label}_slip_{slip_idx}.jpg"
        cv2.imwrite(str(out_path), cropped, [cv2.IMWRITE_JPEG_QUALITY, 95])
        saved.append(out_path)
        slip_idx += 1

    # If no contour was big enough, save the whole page as a single slip
    if not saved:
        out_path = output_dir / f"{page_label}_slip_0.jpg"
        cv2.imwrite(str(out_path), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        saved.append(out_path)

    return saved
