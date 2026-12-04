import os


def load_config() -> dict[str, object]:
    return {
        "base_url": os.getenv("VDI_API_BASE_URL", "").strip(),
        "api_key": os.getenv("VDI_API_KEY", "").strip(),
        "timeout": _read_timeout(),
        "verify_tls": os.getenv("VDI_VERIFY_TLS", "true").lower()
        not in {"0", "false", "no"},
    }


def _read_timeout() -> float:
    try:
        return min(300.0, max(1.0, float(os.getenv("VDI_TIMEOUT", "30"))))
    except ValueError:
        return 30.0
