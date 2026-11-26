import numpy as np

from backend.fixed_camera import FrameReference, card_lines, card_region, inspect_pairs


def test_reference_refresh_after_seek_failure_and_resolution_change():
    frame = np.zeros((20, 10, 3), np.uint8)
    frames = [frame, frame.copy(), None, frame.copy(), frame.copy(), frame[:8]]
    times = []
    def locate(image, timestamp):
        times.append(timestamp)
        return FrameReference(image)
    rows = list(inspect_pairs(((n, n/2, f) for n, f in enumerate(frames)), locate, lambda item:item))
    assert sorted(times) == [0, 1.5, 2, 2.5]
    assert rows[0][3] is rows[1][3] and rows[2][3] is None


def test_local_card_ocr_projects_boxes_and_rechecks_background_and_conflicts():
    frame = np.zeros((100, 150, 3), np.uint8)
    line = dict(box=[[50, 40], [80, 40], [80, 54], [50, 54]], text='JY001', confidence=.99)
    region = card_region([line], 150, 100)
    ref = FrameReference(frame, lines=[line], region=region)
    x1, y1, x2, y2 = region
    local = dict(line, box=[[x-x1, y-y1] for x,y in line['box']])
    current = frame.copy()
    current[45,55] = 200
    calls = []
    def scan(image):
        calls.append(image.shape[:2])
        return [line] if image.shape == frame.shape else [local]
    assert card_lines(current, ref, scan) == [line]
    assert calls == [(y2-y1,x2-x1)]
    # 局部识别的文字即便相同，跨过“大字卡片”高度阈值也须整帧复核。
    original_box = local['box']
    local['box'] = [[x, original_box[0][1] + min(5, y-original_box[0][1])] for x,y in original_box]
    assert card_lines(current, ref, scan) == [line] and calls[-1] == frame.shape[:2]
    local['box'] = original_box
    local['text'] = 'JY002'
    assert card_lines(current, ref, scan) == [line] and calls[-1] == frame.shape[:2]
    calls.clear()
    current[1,1] = 1
    assert card_lines(current, ref, scan) == [line] and calls == [frame.shape[:2]]


def test_display_rechecks_weak_read_and_camera_motion(monkeypatch):
    from backend import vision
    rng = np.random.default_rng(10)
    frame = rng.integers(0, 255, (120, 160, 3), dtype=np.uint8)
    box = [.1,.3,.9,.7]
    ref = FrameReference(frame, display_roi=box)
    calls = []
    def detect(image):
        calls.append(image)
        return None
    monkeypatch.setattr(vision, 'detect', detect)
    result = dict(parsed=('1.000','g'), confidence=.99, indicator={'status':'absent'})
    monkeypatch.setattr(vision, 'read_display', lambda *a, **kw: result)
    item = (1,.5,frame.copy(),ref)
    assert vision.inspect_sample(item,None,0)['display'] == result and not calls
    result['confidence'] = .4
    assert vision.inspect_sample(item,None,0)['roi'] is None and len(calls) == 1
    changed = frame.copy()
    changed[:30] = 0
    assert vision.inspect_sample((2,1,changed,ref),None,0)['roi'] is None and len(calls) == 2


def test_card_cutoff_applies_inside_reference_group(monkeypatch):
    from backend import vision
    monkeypatch.setenv('OCR_FIXED_CAMERA', '1')
    frame = np.zeros((50, 50, 3), np.uint8)
    lines = [dict(text='F001', confidence=.99, box=[[10,10],[30,10],[30,20],[10,20]])]
    monkeypatch.setattr(vision, 'ocr', lambda image: lines)
    monkeypatch.setattr(vision, 'sampled_frames',
                        lambda cap,duration: ((n,n/2,frame.copy()) for n in range(6)))
    box = [.1,.2,.8,.6]
    inspect = lambda sample: vision.inspect_sample(sample, box, 3)['card_lines']
    readings = list(vision.inspect_video(None, 3, box, 3, inspect))
    assert readings == [lines,lines,lines,[],[],[]]


def test_thread_configuration_obeys_cpu_budget(monkeypatch):
    from backend.inference_runtime import thread_setting
    monkeypatch.setenv('OCR_INTRA_THREADS', '4')
    assert thread_setting('OCR_INTRA_THREADS',2,6) == 4
    assert thread_setting('OCR_INTRA_THREADS',2,1) == 1
    monkeypatch.setenv('OCR_INTRA_THREADS', 'auto')
    assert thread_setting('OCR_INTRA_THREADS',2,6) == 2
