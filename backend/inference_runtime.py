"""有界CPU推理池与精确像素缓存；不合并近似帧，不改变采样和判定阈值。"""
from collections import OrderedDict,deque
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import logging
import os
import queue
import threading
import numpy as np

CPU_COUNT = os.cpu_count() or 1
DEFAULT_WORKERS = min(4, max(1, CPU_COUNT // 4))


def thread_setting(name, default, limit):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        logging.getLogger(__name__).warning('%s 需要整数，使用默认值 %d', name, default)
        value = default
    return max(1, min(limit, value))


WORKERS = thread_setting('OCR_WORKERS', DEFAULT_WORKERS, min(4, CPU_COUNT))
CPU_THREADS = thread_setting('OCR_INTRA_THREADS', 2, CPU_COUNT // WORKERS)

class ExactCache:
    def __init__(self,size):
        self.size=size;self.items=OrderedDict();self.lock=threading.Lock();self.hits=0;self.misses=0
    def get(self,key):
        with self.lock:
            if key not in self.items:self.misses+=1;return None
            self.hits+=1;value=self.items.pop(key);self.items[key]=value
            return copy.deepcopy(value)
    def put(self,key,value):
        with self.lock:
            self.items[key]=copy.deepcopy(value);self.items.move_to_end(key)
            while len(self.items)>self.size:self.items.popitem(last=False)
    def clear(self):
        with self.lock:self.items.clear();self.hits=0;self.misses=0
    def info(self):
        with self.lock:return {'entries':len(self.items),'hits':self.hits,'misses':self.misses,'limit':self.size}

def image_key(image,revision):
    image=np.ascontiguousarray(image)
    return (revision,image.shape,image.dtype.str,hashlib.sha256(memoryview(image)).digest())

_engines=None
_init_lock=threading.Lock()
def engine_call(image,**kwargs):
    global _engines
    if _engines is None:
        with _init_lock:
            if _engines is None:
                # 优先复用最近空闲的实例，单帧预览只加载一个模型；并发时按需扩充。
                engines=queue.LifoQueue(maxsize=WORKERS)
                for _ in range(WORKERS):engines.put(None)
                _engines=engines
    engine=_engines.get()
    try:
        if engine is None:
            from rapidocr_onnxruntime import RapidOCR
            engine = RapidOCR(
                intra_op_num_threads=CPU_THREADS, inter_op_num_threads=1,
                det_use_cuda=False, cls_use_cuda=False, rec_use_cuda=False,
                det_use_dml=False, cls_use_dml=False, rec_use_dml=False,
            )
        return engine(image,**kwargs)
    finally:_engines.put(engine)

def ordered_map(function,items,workers=WORKERS,*,prefetch=None):
    """按输入顺序输出，默认最多预取 2×workers 个任务。"""
    if workers==1:
        for item in items:yield function(item)
        return
    iterator=iter(items)
    with ThreadPoolExecutor(max_workers=workers,thread_name_prefix='balance-ocr') as executor:
        pending=deque()
        for _ in range(prefetch if prefetch is not None else workers*2):
            try:pending.append(executor.submit(function,next(iterator)))
            except StopIteration:break
        while pending:
            yield pending.popleft().result()
            try:pending.append(executor.submit(function,next(iterator)))
            except StopIteration:pass
