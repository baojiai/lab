"""Video evidence for the Sartorius 120 g / 41 g display."""
from decimal import Decimal
import re

import cv2
import numpy as np

from backend.stability import number_line


def supported(balance):
    ranges = {re.sub(r'\s+', '', rule.get('range', '')).lower()
              for rule in balance.get('rules', [])}
    return (bool(balance.get('dual')) and balance.get('stability_indicator') == 'unit_visible'
            and balance.get('brand', '').strip().casefold() == 'sartorius'
            and ranges == {'120g量程', '41g量程'})


def recover_decimal(image, line):
    """Check for the LCD's physical decimal point when OCR drops it."""
    text = line['text'].strip()
    if not re.fullmatch(r'[+-]?\d{5,7}', text):
        return None
    box = np.asarray(line['box'])
    left, top = np.floor(box.min(axis=0)).astype(int)
    right, bottom = np.ceil(box.max(axis=0)).astype(int)
    height = bottom - top
    if height < 20:
        return None
    x1, y1 = max(0, left - 2), max(0, top - 2)
    patch = image[y1:bottom + 3, x1:right + 4]
    if not patch.size:
        return None
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    _, dark = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    _, _, components, _ = cv2.connectedComponentsWithStats(dark)
    dots = [x + w / 2 + x1 for x, y, w, h, area in components[1:]
            if .045 * height <= w <= .13 * height and .035 * height <= h <= .12 * height
            and y + y1 >= top + .68 * height and .48 <= area / (w * h)]
    if len(dots) == 1 and 2.05 * height <= right - dots[0] <= 2.65 * height:
        return text[:-4] + '.' + text[-4:]
    return None


def recover_display_decimal(image, line):
    """Locate a physical dot and count the digit columns on either side."""
    text = line['text'].strip()
    digits = text.lstrip('+-')
    box = np.asarray(line['box'])
    left, top = np.maximum(0, np.floor(box.min(axis=0)).astype(int))
    right, bottom = np.ceil(box.max(axis=0)).astype(int)
    patch = image[top:bottom, left:right]
    height = patch.shape[0]
    if height < 20 or not patch.size:
        return None
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    polarity = cv2.THRESH_BINARY if np.median(gray) < 128 else cv2.THRESH_BINARY_INV
    threshold, mask = cv2.threshold(gray, 0, 255, polarity | cv2.THRESH_OTSU)
    # A shallow bridge of anti-aliased pixels can join the dot to a segment.
    foreground = np.percentile(gray, 95 if polarity == cv2.THRESH_BINARY else 5)
    _, dot_mask = cv2.threshold(gray, threshold + .3 * (foreground - threshold), 255, polarity)
    stats = cv2.connectedComponentsWithStats(dot_mask)[2][1:]
    dots = [x + w / 2 for x, y, w, h, area in stats
            if .035 * height <= w <= .13 * height and .035 * height <= h <= .12 * height
            and .68 * height <= y and .65 <= w / h <= 1.7 and area >= .48 * w * h]
    if len(dots) != 1:
        return None
    band = mask[int(.22 * height):int(.84 * height)]
    occupied = (band > 0).sum(axis=0) > .035 * height
    spans = np.flatnonzero(np.diff(np.r_[False, occupied, False])).reshape(-1, 2)
    # Thin outlines on a digit can be separated from it by a few pixels.
    groups = []
    for start, end in spans:
        if groups and start - groups[-1][1] <= .016 * height:
            groups[-1][1] = end
        else:
            groups.append([start, end])
    if len(groups) != len(digits):
        return None
    centers = [(start + end) / 2 for start, end in groups]
    places = sum(center > dots[0] for center in centers)
    if not 0 < places < len(digits):
        return None
    if not groups[-places-1][1] - .10 * height <= dots[0] <= groups[-places][0] + .10 * height:
        return None
    return text[:-places] + '.' + text[-places:]


def recover_final_one(image, line):
    """The thin final 1 can fall outside OCR's detected text box."""
    text = line['text'].strip()
    if not re.fullmatch(r'[+-]?\d{1,3}\.\d{3}', text):
        return None
    box = np.asarray(line['box'])
    top = int(np.floor(box[:, 1].min()))
    right, bottom = np.ceil(box.max(axis=0)).astype(int)
    height = bottom - top
    if height < 20:
        return None
    patch = image[max(0, top):bottom + 2, right:right + round(.67 * height)]
    if patch.shape[1] < .55 * height:
        return None
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    _, dark = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    _, _, components, _ = cv2.connectedComponentsWithStats(dark)
    segments = sorted((y, x, w, h) for x, y, w, h, _ in components[1:] if h >= .1 * height)
    if len(segments) != 2:
        return None
    (y1, x1, w1, h1), (y2, x2, w2, h2) = segments
    if (all(.045 * height <= w <= .13 * height for w in (w1, w2))
            and all(.19 * height <= h <= .32 * height for h in (h1, h2))
            and .09 * height <= x1 <= .33 * height and abs(x1 - x2) <= .07 * height
            and .12 * height <= y1 <= .28 * height and .26 * height <= y2 - y1 <= .38 * height):
        return text + '1'
    return None


def low_range_marker(lines):
    """R1 is below the digit baseline, with a segmented 1 often read as a colon."""
    number = number_line(lines)
    if number is None:
        return False
    box = np.asarray(number['box'])
    height = np.ptp(box[:, 1])
    right, bottom = box.max(axis=0)
    for line in lines:
        label = re.sub(r'\s+', '', line['text']).upper()
        if label not in {'R1', 'R:', 'R：', 'R!', 'R！'} or line['confidence'] < .7:
            continue
        x, y = np.asarray(line['box']).mean(axis=0)
        if 2.35 * height <= right - x <= 3.25 * height and 0 <= y - bottom <= .48 * height:
            return True
    return False


def reread_unit(image, number, lines, expected_unit, recognize):
    """Read the small unit separately without filling in a blank LCD area."""
    box = np.asarray(number['box'])
    height = np.ptp(box[:, 1])
    right, bottom = box.max(axis=0)
    labels = [line for line in lines if line['text'].strip().lower() == expected_unit]
    if len(labels) == 1:
        unit_box = np.asarray(labels[0]['box'])
        left, top = unit_box.min(axis=0) - height * .13
        right, bottom = unit_box.max(axis=0) + height * .13
    else:
        left, top = right + height * .40, bottom - height * .65
        right, bottom = right + height * 1.6, bottom + height * .12
    x1, y1 = max(0, round(left)), max(0, round(top))
    x2, y2 = min(image.shape[1], round(right)), min(image.shape[0], round(bottom))
    if height < 20 or x2 - x1 < height * .25 or y2 - y1 < height * .3:
        return None
    patch = image[y1:y2, x1:x2]
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    votes = []
    for padding in (4, 10):
        enlarged = cv2.copyMakeBorder(gray, padding, padding, padding, padding, cv2.BORDER_REPLICATE)
        enlarged = cv2.resize(enlarged, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        result, _ = recognize(cv2.cvtColor(enlarged, cv2.COLOR_GRAY2BGR), use_det=False, use_cls=False, use_rec=True)
        if result:
            unit, score = result[0][0].strip().lower(), float(result[0][1])
            if unit in ('g', 'mg') and score >= .8:
                votes.append((unit, score))
                if expected_unit == unit:
                    break
    if not votes or (expected_unit and votes[0][0] != expected_unit):
        return None
    if not expected_unit and (len(votes) != 2 or votes[0][0] != votes[1][0]):
        return None
    return {'box': [[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 'text': votes[0][0],
            'confidence': min(score for _, score in votes), 'source': '单位局部画面复读'}


class RangeObserver:
    """Require consecutive frames in the initial range and in R1, in that order."""
    def __init__(self):
        self.high_at = None
        self.low_at = None
        self.run = []

    def observe(self, timestamp, display):
        if self.low_at is not None:
            return
        parsed = display.get('parsed')
        if parsed and display['confidence'] >= .8:
            value, unit = parsed
            if self.high_at is None and unit == 'g' and 41 < Decimal(value) <= 120:
                self._confirm(timestamp, 'high_at')
                return
            if self.high_at is not None and unit == 'mg' and abs(Decimal(value)) <= 41000:
                if low_range_marker(display['lines']):
                    self._confirm(timestamp, 'low_at')
                    return
        self.run.clear()

    def _confirm(self, timestamp, field):
        if self.run and timestamp - self.run[-1] > .75:
            self.run.clear()
        self.run.append(timestamp)
        if len(self.run) == 3:
            setattr(self, field, self.run[0])
            self.run.clear()

    def evidence(self):
        return {'status': 'verified' if self.low_at is not None else 'not_found',
                'high_timestamp': self.high_at, 'timestamp': self.low_at,
                'method': 'sartorius_r1'}
