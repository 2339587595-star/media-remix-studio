"""Local credentials never leave this Windows user's DPAPI vault."""
import ctypes
import json
import os
import threading
from ctypes import wintypes
from pathlib import Path


class Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def protect(value, decrypt=False):
    if os.name != 'nt':
        raise RuntimeError('凭证库需要 Windows DPAPI')
    buf = ctypes.create_string_buffer(value)
    src = Blob(len(value), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    dst = Blob()
    fn = ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise RuntimeError('Windows 凭证加解密失败')
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.data)


class Vault:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def all(self):
        with self.lock:
            return json.loads(protect(self.path.read_bytes(), True)) if self.path.exists() else {}

    def get(self, key):
        return self.all().get(key, {})

    def set(self, key, value):
        with self.lock:
            data = self.all()
            data[key] = value
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_bytes(protect(json.dumps(data).encode()))
            tmp.replace(self.path)
