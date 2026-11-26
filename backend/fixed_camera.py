"""固定机位的短时参考框。每组独立，按时间顺序向推理池分发。"""
import os
from dataclasses import dataclass
from itertools import batched

import cv2
import numpy as np
from backend.inference_runtime import ordered_map, WORKERS


@dataclass
class FrameReference:
    frame: np.ndarray
    display_roi: list | None = None
    lines: list | None = None
    region: tuple | None = None
    card_seconds: float = 0.
    detection_seconds: float = 0.


def enabled():
    return os.getenv('OCR_FIXED_CAMERA', '0') == '1'


def inspect_pairs(frames, locate, inspect):
    """相邻两帧共用参考框。每组在同一工作线程完成，待处理原图最多 2×WORKERS 帧。"""
    def inspect_pair(pair):
        reference = None
        observations = []
        for n, timestamp, frame in pair:
            if frame is None:
                reference = None
            elif reference is None or reference.frame.shape != frame.shape:
                reference = locate(frame, timestamp)
            observations.append(inspect((n, timestamp, frame, reference)))
        return observations

    for observations in ordered_map(inspect_pair, batched(frames, 2), prefetch=WORKERS):
        yield from observations


def stable_patch(reference, current):
    # 以局部亮度变化检查机位、遮挡及反光；比较对象始终为最近一次定位的原图。
    def thumbnail(image):
        return cv2.resize(image, (64, 32), interpolation=cv2.INTER_AREA)

    if reference.size == 0 or reference.shape != current.shape:
        return False
    delta = cv2.absdiff(thumbnail(reference), thumbnail(current))
    return delta.mean() <= 1.5 and delta.max() <= 12


def card_region(lines, width, height):
    # 只对包含清晰大字的单一卡片区域尝试局部识别。
    boxes = [np.asarray(line['box']) for line in lines
             if line['confidence'] >= .85 and any(c.isdigit() for c in line['text'])
             and np.ptp(np.asarray(line['box'])[:, 1]) >= width * .06]
    if not boxes:
        return None
    points = np.concatenate(boxes)
    pad = int(max(np.ptp(box[:, 1]) for box in boxes))
    x1, y1 = np.floor(points.min(axis=0)).astype(int) - pad
    x2, y2 = np.ceil(points.max(axis=0)).astype(int) + pad + 1
    bounds = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
    x1, y1, x2, y2 = bounds
    return bounds if (x2-x1)*(y2-y1) < width*height/2 else None


def card_lines(frame, reference, ocr):
    anchor, lines, region = reference.frame, reference.lines, reference.region
    if frame is anchor:
        return lines
    if region is None:
        return ocr(frame)
    x1, y1, x2, y2 = region
    # 框外逐像素一致才复用背景文字，避免跳过短暂出现的第二张编号卡。
    outside = (np.s_[:y1], np.s_[y2:], np.s_[y1:y2, :x1], np.s_[y1:y2, x2:])
    if any(not np.array_equal(frame[s], anchor[s]) for s in outside):
        return ocr(frame)
    patch = frame[y1:y2, x1:x2]
    if np.array_equal(patch, anchor[y1:y2, x1:x2]):
        return lines

    inside = []
    for index, line in enumerate(lines):
        box = np.asarray(line['box'])
        left, top = box.min(axis=0)
        right, bottom = box.max(axis=0)
        if right < x1 or left >= x2 or bottom < y1 or top >= y2:
            continue
        elif x1 < left and right < x2-1 and y1 < top and bottom < y2-1:
            inside.append(index)
        else:
            return ocr(frame)

    local = ocr(patch)
    if not local or [line['text'] for line in local] != [lines[i]['text'] for i in inside]:
        return ocr(frame)
    projected = list(lines)
    min_height = frame.shape[1] * .06
    for index, line in zip(inside, local):
        old_height = np.ptp(np.asarray(lines[index]['box'])[:, 1])
        new_height = np.ptp(np.asarray(line['box'])[:, 1])
        if (old_height >= min_height) != (new_height >= min_height):
            return ocr(frame)
        if line['confidence'] < .85 or any(
                not (1 < x < x2-x1-2 and 1 < y < y2-y1-2) for x, y in line['box']):
            return ocr(frame)
        box = [[float(x + x1), float(y + y1)] for x, y in line['box']]
        projected[index] = dict(line, box=box)
    return projected
