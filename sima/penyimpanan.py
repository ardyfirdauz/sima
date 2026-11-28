"""Penyimpanan berkas unggahan di database (untuk hosting serverless seperti Vercel).

Di Vercel, disk hanya /tmp yang sementara: hilang setiap kali instance baru dinyalakan. Saat database
memakai PostgreSQL, berkas unggahan (desain sertifikat, logo, flyer, font, templat surat, rekaman notulen)
ikut disimpan di tabel `berkas` sehingga permanen:

  * saat aplikasi menyala  → berkas dari database ditulis kembali ke folder instance;
  * setelah setiap request → berkas baru/berubah di folder instance diunggah ke database,
                              berkas yang dihapus ikut dihapus dari database.

Kode lain tetap membaca/menulis berkas biasa di folder instance — tidak perlu diubah.
Berkas hasil yang dapat dibuat ulang (PDF sertifikat, ZIP massal) tidak disimpan.
Pada SQLite (pemasangan lokal) lapisan ini tidak aktif karena disk sudah permanen.
"""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from .models import db

FOLDER_PERMANEN = ("desain", "logo", "flyer", "fonts", "surat", "notulen")
BATAS_UKURAN = 40 * 1024 * 1024  # berkas lebih besar tidak disimpan (batas wajar baris bytea)


class Berkas(db.Model):
    __tablename__ = "berkas"

    jalur = db.Column(db.String(500), primary_key=True)  # relatif terhadap folder instance, mis. "desain/a.png"
    isi = db.Column(db.LargeBinary, nullable=False)
    ukuran = db.Column(db.Integer)
    diperbarui = db.Column(db.DateTime, default=datetime.now)


def aktif() -> bool:
    return db.engine.dialect.name != "sqlite"


def _daftar_lokal(inst: Path) -> dict[str, float]:
    hasil = {}
    for folder in FOLDER_PERMANEN:
        akar = inst / folder
        if not akar.is_dir():
            continue
        for p in akar.rglob("*"):
            if p.is_file():
                hasil[p.relative_to(inst).as_posix()] = p.stat().st_mtime
    return hasil


class Sinkron:
    def __init__(self, inst: Path):
        self.inst = inst
        self.terakhir: dict[str, float] = {}

    def pulihkan(self) -> int:
        """Tulis berkas dari database ke disk (dipanggil saat aplikasi menyala)."""
        n = 0
        for (jalur,) in db.session.query(Berkas.jalur).all():
            tujuan = self.inst / jalur
            if tujuan.is_file():
                continue
            row = db.session.get(Berkas, jalur)
            tujuan.parent.mkdir(parents=True, exist_ok=True)
            tujuan.write_bytes(row.isi)
            n += 1
        db.session.expunge_all()
        self.terakhir = _daftar_lokal(self.inst)
        self.patokan = time.time()
        return n

    def simpan_perubahan(self) -> None:
        """Unggah berkas baru/berubah; hapus dari database berkas yang dihapus selama instance ini hidup."""
        kini = _daftar_lokal(self.inst)
        ubah = [j for j, t in kini.items() if j not in self.terakhir or t > self.terakhir[j]]
        hapus = [j for j in self.terakhir if j not in kini]
        if not ubah and not hapus:
            return
        for jalur in ubah:
            p = self.inst / jalur
            if p.stat().st_size > BATAS_UKURAN:
                continue
            data = p.read_bytes()
            row = db.session.get(Berkas, jalur)
            if row is None:
                db.session.add(Berkas(jalur=jalur, isi=data, ukuran=len(data), diperbarui=datetime.now()))
            else:
                row.isi, row.ukuran, row.diperbarui = data, len(data), datetime.now()
        if hapus:
            db.session.query(Berkas).filter(Berkas.jalur.in_(hapus)).delete(synchronize_session=False)
        db.session.commit()
        self.terakhir = kini


def pasang(app) -> None:
    """Aktifkan sinkronisasi berkas untuk aplikasi yang memakai PostgreSQL."""
    if not aktif():
        return
    sinkron = Sinkron(Path(app.instance_path))
    try:
        n = sinkron.pulihkan()
        app.logger.info("Penyimpanan: %d berkas dipulihkan dari database", n)
    except Exception:
        db.session.rollback()
        app.logger.exception("Gagal memulihkan berkas dari database")

    @app.teardown_request
    def _simpan_berkas(exc):
        if exc is not None:
            return
        try:
            sinkron.simpan_perubahan()
        except Exception:
            db.session.rollback()
            app.logger.exception("Gagal menyimpan berkas ke database")
