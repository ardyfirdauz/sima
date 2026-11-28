"""Logo instansi: unggahan sendiri (instance/logo/logo.<ext>) atau logo bawaan netral."""
from __future__ import annotations

from pathlib import Path

from flask import current_app, url_for

EKSTENSI = ("png", "jpg", "jpeg")


def logo_berkas() -> Path | None:
    """Berkas logo unggahan, atau None bila belum diunggah."""
    folder = Path(current_app.instance_path) / "logo"
    for ext in EKSTENSI:
        p = folder / f"logo.{ext}"
        if p.is_file():
            return p
    return None


def logo_url() -> str:
    if logo_berkas() is not None:
        return url_for("logo_instansi")
    return url_for("static", filename="img/logo-default.png")


def simpan_logo(berkas) -> bool:
    """Simpan unggahan logo. False bila format tidak didukung."""
    ext = berkas.filename.rsplit(".", 1)[-1].lower() if "." in berkas.filename else ""
    if ext not in EKSTENSI:
        return False
    hapus_logo()
    folder = Path(current_app.instance_path) / "logo"
    folder.mkdir(parents=True, exist_ok=True)
    berkas.save(folder / f"logo.{ext}")
    return True


def hapus_logo() -> None:
    for p in (Path(current_app.instance_path) / "logo").glob("logo.*"):
        p.unlink()
