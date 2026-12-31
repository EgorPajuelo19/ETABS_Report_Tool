"""
# win_process.py
Consulta de procesos de Windows (sin dependencias de UI ni de la API de ETABS).
"""
import os
from typing import Optional


def process_exe_name(pid: int) -> str:
    """Nombre del ejecutable (basename) asociado a un PID, o '' si no se puede leer."""
    try:
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return ""
        try:
            buf_len = ctypes.c_ulong(1024)
            buf = ctypes.create_unicode_buffer(buf_len.value)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
                return os.path.basename(buf.value or "")
            return ""
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return ""


def is_process_running(exe_name: str) -> Optional[bool]:
    """True/False según exista un proceso con ese ejecutable; None si no se puede consultar."""
    try:
        import win32process
        pids = win32process.EnumProcesses()
    except Exception:
        return None
    target = exe_name.lower()
    return any(process_exe_name(pid).lower() == target for pid in pids)
