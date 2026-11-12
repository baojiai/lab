"""Create a verified online backup or restore to a new directory."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from backend.backup import create_backup,verify_backup,restore_backup

def main():
    root=Path(__file__).resolve().parent.parent
    parser=argparse.ArgumentParser(description='在线一致性备份、完整性验证和停服恢复')
    parser.add_argument('--destination',type=Path,default=root/'backups')
    parser.add_argument('--source',type=Path,default=root/'data')
    parser.add_argument('--verify',type=Path)
    parser.add_argument('--restore',type=Path,help='备份目录；恢复目标必须为不存在的新数据目录')
    args=parser.parse_args()
    if args.verify:
        manifest=verify_backup(args.verify);print(f"验证通过：{len(manifest['files'])} 个文件")
    elif args.restore:print('恢复完成：',restore_backup(args.restore,args.destination))
    else:print('备份并验证完成：',create_backup(args.source,args.destination))

if __name__=='__main__':main()
