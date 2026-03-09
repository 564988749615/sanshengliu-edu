"""文件锁 —— 防多 Agent 并发写入"""
import fcntl, json, os, tempfile, pathlib

def atomic_json_read(path):
    p = pathlib.Path(path)
    if not p.exists():
        return None
    lock_path = str(p) + '.lock'
    with open(lock_path, 'a+') as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)
        try:
            return json.loads(p.read_text(encoding='utf-8'))
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)

def atomic_json_write(path, data):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lock_path = str(p) + '.lock'
    with open(lock_path, 'a+') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            fd, tmp = tempfile.mkstemp(dir=str(p.parent), suffix='.tmp')
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, str(p))
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)

def atomic_json_update(path, fn):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lock_path = str(p) + '.lock'
    with open(lock_path, 'a+') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            if p.exists():
                data = json.loads(p.read_text(encoding='utf-8'))
            else:
                data = None
            result = fn(data)
            fd, tmp = tempfile.mkstemp(dir=str(p.parent), suffix='.tmp')
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            os.replace(tmp, str(p))
            return result
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)
