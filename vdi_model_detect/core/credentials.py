import base64
import binascii
import ctypes
import logging
from ctypes import wintypes


logger = logging.getLogger(__name__)
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(wintypes.BYTE)),
    ]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_protect_data = _crypt32.CryptProtectData
_unprotect_data = _crypt32.CryptUnprotectData
_local_free = _kernel32.LocalFree

_protect_data.argtypes = [
    ctypes.POINTER(_DataBlob),
    wintypes.LPCWSTR,
    ctypes.POINTER(_DataBlob),
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(_DataBlob),
]
_protect_data.restype = wintypes.BOOL
_unprotect_data.argtypes = [
    ctypes.POINTER(_DataBlob),
    ctypes.POINTER(wintypes.LPWSTR),
    ctypes.POINTER(_DataBlob),
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(_DataBlob),
]
_unprotect_data.restype = wintypes.BOOL
_local_free.argtypes = [wintypes.HLOCAL]
_local_free.restype = wintypes.HLOCAL


def protect_secret(secret: str) -> str:
    if not secret:
        return ""
    source, buffer = _make_blob(secret.encode("utf-8"))
    output = _DataBlob()
    if not _protect_data(
        ctypes.byref(source),
        "VDI Model Detect API Key",
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(output),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        protected = ctypes.string_at(output.pbData, output.cbData)
    finally:
        _free_blob(output)
    return base64.b64encode(protected).decode("ascii")


def unprotect_secret(protected: str) -> str:
    if not protected:
        return ""
    try:
        encrypted = base64.b64decode(protected.encode("ascii"), validate=True)
        source, buffer = _make_blob(encrypted)
        output = _DataBlob()
        if not _unprotect_data(
            ctypes.byref(source),
            None,
            None,
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(output),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            secret = ctypes.string_at(output.pbData, output.cbData)
        finally:
            _free_blob(output)
        return secret.decode("utf-8")
    except (binascii.Error, UnicodeError, ValueError, OSError):
        logger.warning("无法解密已保存的 API Key，将忽略该凭据", exc_info=True)
        return ""


def _make_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = _DataBlob(
        len(data), ctypes.cast(buffer, ctypes.POINTER(wintypes.BYTE))
    )
    return blob, buffer


def _free_blob(blob: _DataBlob) -> None:
    if blob.pbData:
        _local_free(ctypes.cast(blob.pbData, wintypes.HLOCAL))
