"""OS credential storage adapter (Linux libsecret/GNOME Keyring + Windows Credential Manager)."""

from __future__ import annotations

from jcc.platform.paths import is_linux, is_windows

KEYRING_SCHEMA_NAME = "dev.javad.CommandCenter.Credentials"
WINDOWS_SERVICE_NAME = "JavadAndAmir"


def _windows_keyring():
    if not is_windows():
        return None
    try:
        import keyring

        return keyring
    except Exception:
        return None


def _secret_module():
    if not is_linux():
        return None
    try:
        import gi

        gi.require_version("Secret", "1")
        from gi.repository import Secret

        return Secret
    except Exception:
        return None


def _get_schema():
    Secret = _secret_module()
    if Secret is None:
        return None
    return Secret.Schema.new(
        KEYRING_SCHEMA_NAME,
        Secret.SchemaFlags.NONE,
        {"service": Secret.SchemaAttributeType.STRING},
    )


def has_keyring_support() -> bool:
    return _secret_module() is not None or _windows_keyring() is not None


def store_secret(service: str, value: str, label: str = "Javad & Amir Secret") -> tuple[bool, str]:
    if is_windows():
        kr = _windows_keyring()
        if kr is None:
            return False, "Windows Credential Manager (keyring package) is unavailable."
        try:
            kr.set_password(WINDOWS_SERVICE_NAME, service, value)
            return True, "Stored securely in Windows Credential Manager."
        except Exception as exc:
            return False, str(exc)
    Secret = _secret_module()
    schema = _get_schema()
    if Secret is None or schema is None:
        return False, "OS keyring (libsecret) is unavailable."
    try:
        Secret.password_store_sync(
            schema,
            {"service": service},
            Secret.COLLECTION_DEFAULT,
            label,
            value,
            None,
        )
        return True, "Stored securely in OS keyring."
    except Exception as exc:
        return False, str(exc)


def load_secret(service: str) -> str | None:
    if is_windows():
        kr = _windows_keyring()
        if kr is None:
            return None
        try:
            return kr.get_password(WINDOWS_SERVICE_NAME, service)
        except Exception:
            return None
    Secret = _secret_module()
    schema = _get_schema()
    if Secret is None or schema is None:
        return None
    try:
        return Secret.password_lookup_sync(schema, {"service": service}, None)
    except Exception:
        return None


def clear_secret(service: str) -> bool:
    if is_windows():
        kr = _windows_keyring()
        if kr is None:
            return False
        try:
            kr.delete_password(WINDOWS_SERVICE_NAME, service)
            return True
        except Exception:
            return False
    Secret = _secret_module()
    schema = _get_schema()
    if Secret is None or schema is None:
        return False
    try:
        return bool(Secret.password_clear_sync(schema, {"service": service}, None))
    except Exception:
        return False
