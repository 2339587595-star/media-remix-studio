"""把文件/文件夹送进 Windows 回收站（可还原）。禁止用 Remove-Item / rm / del 删除废稿（那是永久删除）。
用法：python to_recycle.py [--dry-run] <路径1> [路径2 ...]
--dry-run：只打印将送进回收站的路径，不动任何文件。--help 显示本说明。
只处理你自己 owner 的文件；认可版、参考原片、他人文件不要传进来。不清空回收站。
制作路径的关键文本先自动留档，再回收原件。"""
import sys, os, subprocess, pathlib
from version_records import preserve_before_recycle

def main():
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    args = sys.argv[1:]
    if not args or args[0] in ('-h', '--help'): print(__doc__); sys.exit(0 if args else 2)
    dry = '--dry-run' in args
    args = [x for x in args if x != '--dry-run']
    bad = 0
    for p in args:
        q = pathlib.Path(p).resolve()
        if not q.exists(): print("SKIP 不存在", q); bad += 1; continue
        if dry: print('DRY-RUN 将送进回收站（未执行）', q); continue
        try:
            saved = preserve_before_recycle(q)
        except (OSError, ValueError) as e:
            print('FAIL 关键文本留档未完成', q, e); bad += 1; continue
        if saved:
            print('已留档关键文本', len(saved), '项')
        meth = "DeleteDirectory" if q.is_dir() else "DeleteFile"
        ps = ("Add-Type -AssemblyName Microsoft.VisualBasic;"
              f"[Microsoft.VisualBasic.FileIO.FileSystem]::{meth}($env:RC_PATH,'OnlyErrorDialogs','SendToRecycleBin')")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], env={**os.environ, "RC_PATH": str(q)}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode or q.exists(): print("FAIL", q, r.stderr.decode("utf-8", "ignore")[:200]); bad += 1
        else: print("OK 已进回收站", q)
    sys.exit(1 if bad else 0)

if __name__ == "__main__": main()
