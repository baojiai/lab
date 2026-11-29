"""Use spoken calls to find video evidence without scanning the full recording."""
from collections import defaultdict
from time import perf_counter

import cv2

from backend.domain import grams, stability_mode, stable_indicator_status

MIN_CONFIDENCE = .90


def weighing_windows(record):
    rules = record['balance']['rules']
    masses = {grams(rule['nominal'], 'g'): index for index, rule in enumerate(rules)}
    groups = []
    for call in sorted(record.get('speech', {}).get('weighing_calls', []), key=lambda c: c['timestamp']):
        if not groups or call['repeat'] <= groups[-1][-1]['repeat']:
            groups.append([])
        groups[-1].append(call)

    windows = []
    used = set()
    for group in groups:
        explicit = {grams(call['mass_g'], 'g') for call in group if call.get('mass_g') is not None}
        if len(explicit) != 1:
            return []
        rule_index = masses.get(explicit.pop())
        if rule_index is None or rule_index in used:
            return []
        used.add(rule_index)
        repeats = rules[rule_index].get('repeats', 3)
        times = {call['repeat']: call['timestamp'] for call in group}
        if any(not 1 <= repeat <= repeats for repeat in times):
            return []
        # Infer omitted calls only between two spoken calls in the same group.
        for repeat in range(1, repeats + 1):
            if repeat in times:
                timestamp = times[repeat]
                radius = 5
            else:
                before = max((n for n in times if n < repeat), default=None)
                after = min((n for n in times if n > repeat), default=None)
                if before is None or after is None:
                    continue
                gap = (times[after] - times[before]) / (after - before)
                timestamp = times[before] + gap * (repeat - before)
                radius = min(15, gap / 2)
            windows.append((timestamp, radius, rule_index, repeat))
    return sorted(windows)


def guided_candidates(record, path, windows, inspect_sample, progress):
    from backend.range_video import supported
    mode = stability_mode(record['balance'])
    stable_status = stable_indicator_status(mode)
    rules = record['balance']['rules']
    nominal = [grams(rule['nominal'], 'g') for rule in rules]
    sartorius = supported(record['balance'])
    counts = defaultdict(int)
    candidates = []
    started = perf_counter()
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError('视频无法解码')
        for index, (center, radius, rule_index, repeat) in enumerate(windows):
            left = (center + windows[index-1][0])/2 if index else 0
            right = (center + windows[index+1][0])/2 if index+1<len(windows) else record['duration']
            offsets = [0] + [sign*step/2 for step in range(1, int(radius*2)+1) for sign in (1,-1)]
            progress(record['id'], progress=round(95*index/len(windows)),
                     stage=f'按语音时间定位称量 {index+1}/{len(windows)}')
            for offset in offsets:
                timestamp = round(center*2)/2+offset
                if not left <= timestamp < right:
                    continue
                if candidates and timestamp - candidates[-1]['timestamp'] < 2:
                    continue
                cap.set(cv2.CAP_PROP_POS_MSEC,timestamp*1000)
                ok, frame = cap.read()
                if not ok:
                    continue
                counts['attempted'] += 1
                item = inspect_sample((round(timestamp*2),timestamp,frame),record.get('roi'),0,mode,
                                      sartorius=sartorius,maximum=record['balance'].get('maximum'))
                display = item.get('display') or {}
                if item.get('roi'):
                    counts['sampled'] += 1
                parsed = display.get('parsed')
                if not parsed:
                    continue
                counts['parsed_frames'] += 1
                if (not item['readable'] or display['confidence'] < MIN_CONFIDENCE
                        or display['indicator']['status'] != stable_status):
                    continue
                value, unit = parsed
                mass = grams(value,unit)
                distances = [abs(mass-weight)/weight for weight in nominal]
                if distances[rule_index] > .1 or distances.count(min(distances)) != 1 or distances.index(min(distances)) != rule_index:
                    continue
                candidates.append({
                    'id':f'auto-{len(candidates)+1}', 'value':value, 'unit':unit, 'timestamp':timestamp,
                    'confidence':display['confidence'], 'roi':item['roi'], 'guided_slot':[rule_index,repeat],
                    'source':'按语音窗口定位，单帧核验稳定标志与示值',
                    'stability_evidence':{'mode':mode,'status':'verified','method':'guided_frame',
                                          'window_start':timestamp,'window_end':timestamp,
                                          'window_seconds':0,'indicator':stable_status},
                })
                break
    finally:
        cap.release()
    return {'candidates':candidates,'card_observations':[],
            'diagnostics':{'sampled':counts['sampled'],'parsed_frames':counts['parsed_frames'],
                           'performance':{'method':'speech_guided','attempted_frames':counts['attempted'],
                                          'elapsed_seconds':round(perf_counter()-started,3)}}}
