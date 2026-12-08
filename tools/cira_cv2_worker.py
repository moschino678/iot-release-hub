"""Real RGB JPEG conveyor image renderer & vision detector using Pillow + NumPy."""

from __future__ import annotations

import base64
import collections
import http.server
import io
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


def render_conveyor_dataset(
    target_dir: Path,
    specs: list[dict[str, Any]],
) -> None:
    """Render real 640x480 RGB JPEG conveyor frames and CiRA .gt ground-truth labels."""
    if target_dir.exists():
        shutil.rmtree(target_dir)
    img_dir = target_dir / "images"
    lbl_dir = target_dir / "labels"
    img_dir.mkdir(parents=True, exist_ok=True)
    lbl_dir.mkdir(parents=True, exist_ok=True)

    gt_records: list[dict[str, Any]] = []
    for item in specs:
        filename = str(item["filename"])
        seed = int(item["seed"])
        objects = item["objects"]

        rng = np.random.default_rng(seed)
        canvas = rng.integers(32, 48, size=(480, 640, 3), dtype=np.uint8)
        canvas[0:18, :] = (24, 28, 32)
        canvas[462:480, :] = (24, 28, 32)

        pil_img = Image.fromarray(canvas, mode="RGB")
        draw = ImageDraw.Draw(pil_img)

        obj_array: list[dict[str, Any]] = []
        for cls_name, x, y, w, h in objects:
            if cls_name == "box":
                draw.rectangle([x, y, x + w - 1, y + h - 1], fill=(225, 175, 110))
                obj_array.append({"bbox": f"{x},{y},{w},{h}", "label": "box", "label_index": 1})
            elif cls_name == "part":
                draw.ellipse([x, y, x + w - 1, y + h - 1], fill=(215, 220, 225))
                obj_array.append({"bbox": f"{x},{y},{w},{h}", "label": "part", "label_index": 2})

        pil_img.save(img_dir / filename, format="JPEG", quality=95)
        gt_records.append({"filename": filename, "obj_array": obj_array})

    (lbl_dir / "annotations.gt").write_text(
        json.dumps(gt_records, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def detect_objects_vision(image_bytes: bytes) -> dict[str, Any]:
    """Decode real JPEG bytes and detect/classify 'box' vs 'part' via connected components."""
    with Image.open(io.BytesIO(image_bytes)) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.float32)

    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    # Subsample 2x2 for fast noise-free connected-component labeling (320x240)
    sub = (gray[::2, ::2] >= 95.0).astype(np.uint8)
    visited = np.zeros_like(sub, dtype=bool)
    ys, xs = np.nonzero(sub)

    counts: dict[str, int] = {}
    detected: list[dict[str, Any]] = []
    h_sub, w_sub = sub.shape

    for sy, sx in zip(ys.tolist(), xs.tolist(), strict=False):
        if visited[sy, sx]:
            continue
        queue = collections.deque([(sy, sx)])
        visited[sy, sx] = True
        min_x = max_x = sx
        min_y = max_y = sy
        area_cells = 0

        while queue:
            cy, cx = queue.popleft()
            area_cells += 1
            if cx < min_x:
                min_x = cx
            if cx > max_x:
                max_x = cx
            if cy < min_y:
                min_y = cy
            if cy > max_y:
                max_y = cy

            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < h_sub and 0 <= nx < w_sub and not visited[ny, nx] and sub[ny, nx]:
                    visited[ny, nx] = True
                    queue.append((ny, nx))

        if area_cells < 200:
            continue

        bw = max_x - min_x + 1
        bh = max_y - min_y + 1
        fill_ratio = area_cells / float(bw * bh)
        # Rectangle fills ~1.00 of its bounding box; circle fills pi/4 (~0.785)
        cls_name = "part" if fill_ratio < 0.89 else "box"
        counts[cls_name] = counts.get(cls_name, 0) + 1
        detected.append(
            {
                "label": cls_name,
                "bbox": [min_x * 2, min_y * 2, bw * 2, bh * 2],
                "fill_ratio": round(fill_ratio, 4),
            }
        )

    return {"counts": counts, "objects": detected}


class _EvalHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or "0")
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        img_bytes = base64.b64decode(body["image_base64"])
        det = detect_objects_vision(img_bytes)
        resp = json.dumps({"payload": {"DeepDetect": det}}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)


def main() -> int:
    mode = sys.argv[1]
    if mode == "render":
        spec_file = Path(sys.argv[2])
        target_dir = Path(sys.argv[3])
        specs = json.loads(spec_file.read_text(encoding="utf-8"))
        render_conveyor_dataset(target_dir, specs)
        return 0
    if mode == "serve":
        port_file = Path(sys.argv[2])
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _EvalHandler)
        port_file.write_text(str(server.server_address[1]), encoding="utf-8")
        server.serve_forever()
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
