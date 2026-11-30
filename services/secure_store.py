# -*- coding: utf-8 -*-
"""敏感配置加密存储

Windows 下使用 DPAPI（CryptProtectData / CryptUnprotectData）以当前用户身份
加密，密文只能在同一 Windows 用户下解密；备份文件拷到其他机器后 Key 会失效，
重新填写即可。非 Windows 平台退化为明文存储，保证功能可用。

旧版本以明文保存的 API Key 会在首次读取时自动加密回写。
"""
import base64
import ctypes
import os
from ctypes import wintypes

ENC_PREFIX = "dpapi:"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _to_blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    blob = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def _dpapi(data, protect):
    """调用 DPAPI 加/解密，返回处理后的字节"""
    if os.name != "nt":
        raise OSError("DPAPI 仅在 Windows 上可用")

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    src, _keep = _to_blob(data)
    out = _DataBlob()

    if protect:
        fn = crypt32.CryptProtectData
        fn.argtypes = [
            ctypes.POINTER(_DataBlob), wintypes.LPCWSTR,
            ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(_DataBlob),
        ]
    else:
        fn = crypt32.CryptUnprotectData
        fn.argtypes = [
            ctypes.POINTER(_DataBlob), ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(_DataBlob),
        ]
    fn.restype = wintypes.BOOL

    ok = fn(ctypes.byref(src), None, None, None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))

    if not ok:
        raise OSError("DPAPI 调用失败")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect(plain):
    """明文 -> 存储值（Windows 下为 dpapi: 前缀的 base64 密文）"""
    plain = plain or ""
    if not plain:
        return ""
    if os.name != "nt":
        return plain
    try:
        return ENC_PREFIX + base64.b64encode(_dpapi(plain.encode("utf-8"), True)).decode("ascii")
    except Exception:
        return plain


def unprotect(stored):
    """存储值 -> 明文；旧版明文原样返回，无法解密时返回空串"""
    stored = stored or ""
    if not stored:
        return ""
    if not stored.startswith(ENC_PREFIX):
        return stored
    if os.name != "nt":
        return ""
    try:
        raw = base64.b64decode(stored[len(ENC_PREFIX):])
        return _dpapi(raw, False).decode("utf-8")
    except Exception:
        return ""


def save_secret(key, plain):
    """加密后写入 settings 表"""
    from models.database import set_setting
    set_setting(key, protect((plain or "").strip()))


def load_secret(key):
    """读取 settings 表并解密；旧版明文自动加密回写"""
    from models.database import get_setting, set_setting
    raw = get_setting(key, "") or ""
    if not raw:
        return ""
    if raw.startswith(ENC_PREFIX):
        return unprotect(raw)
    try:
        set_setting(key, protect(raw))
    except Exception:
        pass
    return raw
