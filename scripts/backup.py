"""停服后运行；复制SQLite一致性快照及原视频、签名、报告，不删除源数据。"""
import argparse
from datetime import datetime
from pathlib import Path
import shutil
import sqlite3
import zipfile

root=Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser(description='校验系统离线备份（请先停止服务）')
parser.add_argument('--destination',default=str(root/'backups'))
args=parser.parse_args()
data=root/'data'
out=Path(args.destination).resolve()/datetime.now().strftime('%Y%m%d-%H%M%S')
out.mkdir(parents=True,exist_ok=False)
with sqlite3.connect(data/'lab.sqlite3') as source, sqlite3.connect(out/'lab.sqlite3') as target:
    source.backup(target)
for name in ('videos','evidence','reports','signatures'):
    shutil.copytree(data/name,out/name)
print(f'备份完成：{out}')
print('恢复：停止服务，将当前data目录改名留存，再复制此备份为data目录。首次登录文件不纳入备份。')
