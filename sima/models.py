"""Model data Sistem Agenda & Sertifikat (SQLite via SQLAlchemy)."""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()

# Kategori kegiatan. Kategori ber-JP menampilkan pilihan materi & Jam Pelajaran.
KATEGORI = {
    "rapat": {"label": "Rapat", "warna": "primary", "ikon": "fa-users", "jp": False},
    "diklat": {"label": "Diklat", "warna": "success", "ikon": "fa-graduation-cap", "jp": True},
    "bimtek": {"label": "Bimtek", "warna": "info", "ikon": "fa-chalkboard-teacher", "jp": True},
    "seminar": {"label": "Seminar", "warna": "warning", "ikon": "fa-microphone", "jp": True},
    "webinar": {"label": "Webinar", "warna": "danger", "ikon": "fa-video", "jp": True},
    "workshop": {"label": "Workshop", "warna": "secondary", "ikon": "fa-tools", "jp": True},
    "sosialisasi": {"label": "Sosialisasi", "warna": "dark", "ikon": "fa-bullhorn", "jp": True},
}


def _kode_presensi() -> str:
    alfabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alfabet) for _ in range(6))


# Pilihan tampilan halaman publik (link langsung ke template Flask):
# kunci simpan di Pengaturan.DEFAULT["tampil_template"] → nama template.
TAMPIL_PUBLIK = {
    "bawaan": "landing.html",
    "acara": "landing_acara.html",
    "ringkas": "landing_ringkas.html",
}

# Pilihan tema tampilan (dipakai sebagai atribut data-* pada <html>):
# tema_mode → terang / gelap, tema_warna → warna aksen utama.
TEMA_MODE = ("terang", "gelap")
TEMA_WARNA = ("resmi", "netral", "biru", "hijau", "teal", "ungu", "oranye", "merah")


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    nip = db.Column(db.String(18), unique=True)
    instansi = db.Column(db.String(150))
    jabatan = db.Column(db.String(150))
    no_hp = db.Column(db.String(20))
    role = db.Column(db.String(10), nullable=False, default="peserta")  # admin | panitia | peserta
    password_hash = db.Column(db.String(255), nullable=False)
    # False = akun tamu (dibuat dari absensi publik / impor Excel), belum punya kata sandi.
    aktif = db.Column(db.Boolean, nullable=False, default=True)
    dibuat = db.Column(db.DateTime, default=datetime.now)
    notifikasi_dibaca = db.Column(db.DateTime)  # terakhir kali lonceng sertifikat dibuka

    pendaftaran = db.relationship("Pendaftaran", back_populates="user", cascade="all, delete-orphan")

    @classmethod
    def tamu(cls, **data) -> "User":
        """Akun peserta tanpa kata sandi; diaktifkan sendiri saat ingin mengunduh sertifikat."""
        u = cls(role="peserta", aktif=False, **data)
        u.password_hash = generate_password_hash(secrets.token_urlsafe(32))
        return u

    def set_password(self, pw: str) -> None:
        self.password_hash = generate_password_hash(pw)

    def cek_password(self, pw: str) -> bool:
        return check_password_hash(self.password_hash, pw)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_panitia(self) -> bool:
        return self.role == "panitia"

class Template(db.Model):
    """Desain sertifikat dari desainer kanvas (Fabric.js)."""

    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(120), nullable=False)
    orientasi = db.Column(db.String(10), default="landscape")
    design_json = db.Column(db.Text)  # untuk diedit ulang di desainer
    fields_json = db.Column(db.Text)  # teks dinamis (placeholder) + posisi QR
    background = db.Column(db.String(255))  # PNG lapisan statis (instance/desain/)
    thumbnail = db.Column(db.Text)  # data URI kecil untuk galeri
    diperbarui = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)


class Kegiatan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    judul = db.Column(db.String(255), nullable=False)
    slug = db.Column(db.String(120), unique=True, index=True)  # URL absensi yang mudah dibaca
    kategori = db.Column(db.String(20), nullable=False, default="rapat")
    mode = db.Column(db.String(10), nullable=False, default="offline")  # offline | online | hybrid
    mulai = db.Column(db.DateTime, nullable=False)
    selesai = db.Column(db.DateTime, nullable=False)
    tempat = db.Column(db.String(255))
    tautan = db.Column(db.String(255))
    deskripsi = db.Column(db.Text)
    kode_presensi = db.Column(db.String(10), default=_kode_presensi)
    jp_manual = db.Column(db.Integer)  # JP bila tanpa rincian materi
    template_id = db.Column(db.Integer, db.ForeignKey("template.id"))
    ttd_nama = db.Column(db.String(150))
    ttd_jabatan = db.Column(db.String(200))
    ttd_nip = db.Column(db.String(18))
    penyelenggara = db.Column(db.String(200))  # "yang diselenggarakan oleh …"
    tampil_publik = db.Column(db.Boolean, nullable=False, default=True)  # muncul di halaman publik
    flyer = db.Column(db.String(255))  # nama berkas flyer/poster (instance/flyer/), tampil di halaman absensi
    dibuat = db.Column(db.DateTime, default=datetime.now)
    diperbarui = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    template = db.relationship("Template")
    materi = db.relationship("Materi", back_populates="kegiatan", cascade="all, delete-orphan", order_by="Materi.urutan")
    pendaftaran = db.relationship("Pendaftaran", back_populates="kegiatan", cascade="all, delete-orphan")

    @staticmethod
    def buat_slug(judul: str, kode: str | None = None) -> str:
        """Slug pendek dari judul + kode presensi, aman untuk URL."""
        import re
        import unicodedata
        dasar = unicodedata.normalize("NFKD", judul or "").encode("ascii", "ignore").decode().lower()
        kata = [x for x in re.split(r"[^a-z0-9]+", dasar) if x][:3]
        slug = "-".join(kata)[:72] or "kegiatan"
        if kode:
            slug += "-" + re.sub(r"[^a-z0-9]", "", kode.lower())
        return slug[:120]

    @property
    def info_kategori(self) -> dict:
        return KATEGORI.get(self.kategori, KATEGORI["rapat"])

    @property
    def judul_berkategori(self) -> str:
        """'Diklat X' — tanpa mengulang kategori bila judul sudah diawali kategori."""
        label = self.info_kategori["label"]
        return self.judul if self.judul.lower().startswith(label.lower()) else f"{label} {self.judul}"

    @property
    def ber_jp(self) -> bool:
        return self.info_kategori["jp"]

    @property
    def total_jp(self) -> int:
        if not self.ber_jp:
            return 0
        dari_materi = sum(m.jp or 0 for m in self.materi)
        return dari_materi or (self.jp_manual or 0)

    @property
    def status(self) -> str:
        now = datetime.now()
        if now < self.mulai:
            return "mendatang"
        if now > self.selesai:
            return "selesai"
        return "berlangsung"

    @property
    def presensi_dibuka(self) -> bool:
        from datetime import timedelta
        now = datetime.now()
        return self.mulai - timedelta(minutes=30) <= now <= self.selesai + timedelta(minutes=60)

    @property
    def jumlah_hadir(self) -> int:
        return sum(1 for p in self.pendaftaran if p.hadir)


@event.listens_for(Kegiatan, "before_insert")
def _kegiatan_slug(mapper, koneksi, target):
    if target.slug:
        return
    slug = Kegiatan.buat_slug(target.judul, target.kode_presensi)
    ada = koneksi.execute(
        mapper.columns.slug.table.select().where(mapper.columns.slug == slug)
    ).first()
    if ada:
        slug = f"{slug[:100]}-{secrets.token_hex(2)}"
    target.slug = slug


class Materi(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    kegiatan_id = db.Column(db.Integer, db.ForeignKey("kegiatan.id"), nullable=False)
    judul = db.Column(db.String(255), nullable=False)
    narasumber = db.Column(db.String(150))
    jp = db.Column(db.Integer, nullable=False, default=1)
    urutan = db.Column(db.Integer, default=0)

    kegiatan = db.relationship("Kegiatan", back_populates="materi")


class Pendaftaran(db.Model):
    """Peserta pada kegiatan + kehadiran + sertifikat."""

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    kegiatan_id = db.Column(db.Integer, db.ForeignKey("kegiatan.id"), nullable=False)
    hadir = db.Column(db.Boolean, default=False)
    waktu_hadir = db.Column(db.DateTime)
    sumber = db.Column(db.String(12), default="mandiri")  # mandiri | absensi | excel | manual
    nomor_sertifikat = db.Column(db.String(100), unique=True)
    kode_verifikasi = db.Column(db.String(36), unique=True)
    terbit = db.Column(db.DateTime)
    jumlah_unduh = db.Column(db.Integer, default=0)

    user = db.relationship("User", back_populates="pendaftaran")
    kegiatan = db.relationship("Kegiatan", back_populates="pendaftaran")

    __table_args__ = (db.UniqueConstraint("user_id", "kegiatan_id"),)

    def tandai_hadir(self) -> None:
        if not self.hadir:
            self.hadir = True
            self.waktu_hadir = datetime.now()

    @property
    def bisa_unduh(self) -> bool:
        return bool(self.hadir and self.nomor_sertifikat)

    @staticmethod
    def kode_baru() -> str:
        return str(uuid.uuid4())


class SuratPengantar(db.Model):
    """Surat pengantar akumulasi sertifikat (dibuat online atau dari templat Word)."""

    id = db.Column(db.Integer, primary_key=True)
    kegiatan_id = db.Column(db.Integer, db.ForeignKey("kegiatan.id"), nullable=False)
    sumber = db.Column(db.String(10), nullable=False, default="online")  # online | word
    # aplikasi = nomor dibuat aplikasi (Tata Naskah Dinas, pola SP.*);
    # srikandi = DOCX memuat ${nomor_naskah} yang diisi otomatis oleh Srikandi saat diunggah.
    mode_nomor = db.Column(db.String(10), nullable=False, default="srikandi")
    nomor = db.Column(db.String(120), unique=True)
    klasifikasi = db.Column(db.String(30))
    tanggal = db.Column(db.Date, nullable=False)
    sifat = db.Column(db.String(20), default="Biasa")
    hal = db.Column(db.String(255), nullable=False)
    tujuan = db.Column(db.String(255), nullable=False)
    isi = db.Column(db.Text)
    tembusan = db.Column(db.Text)
    ttd_nama = db.Column(db.String(150))
    ttd_jabatan = db.Column(db.String(200))
    ttd_nip = db.Column(db.String(18))
    berkas_templat = db.Column(db.String(255))  # DOCX unggahan (sumber = word)
    berkas_hasil = db.Column(db.String(255))    # DOCX siap unggah ke Srikandi
    dibuat = db.Column(db.DateTime, default=datetime.now)

    kegiatan = db.relationship("Kegiatan")


class SertifikatBatch(db.Model):
    """Satu unggahan Excel → ratusan sertifikat dengan nomor otomatis."""

    __tablename__ = "sertifikat_batch"

    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(255), nullable=False)
    template_id = db.Column(db.Integer, db.ForeignKey("template.id"))
    kategori = db.Column(db.String(20), nullable=False, default="diklat")
    tanggal = db.Column(db.DateTime, nullable=False, default=datetime.now)
    tempat = db.Column(db.String(255))
    penyelenggara = db.Column(db.String(200))
    ttd_nama = db.Column(db.String(150))
    ttd_jabatan = db.Column(db.String(200))
    ttd_nip = db.Column(db.String(18))
    jp = db.Column(db.Integer)
    keterangan = db.Column(db.Text)
    dibuat = db.Column(db.DateTime, default=datetime.now)
    diperbarui = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    template = db.relationship("Template")
    items = db.relationship("SertifikatItem", back_populates="batch", cascade="all, delete-orphan",
                            order_by="SertifikatItem.id")


class SertifikatItem(db.Model):
    """Satu baris sertifikat dalam batch massal."""

    __tablename__ = "sertifikat_item"

    id = db.Column(db.Integer, primary_key=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("sertifikat_batch.id"), nullable=False, index=True)
    nama = db.Column(db.String(150), nullable=False)
    nip = db.Column(db.String(18))
    jabatan = db.Column(db.String(150))
    instansi = db.Column(db.String(150))
    email = db.Column(db.String(150))
    judul = db.Column(db.String(255))
    kategori = db.Column(db.String(20))
    tanggal = db.Column(db.DateTime)
    tempat = db.Column(db.String(255))
    jp = db.Column(db.Integer)
    materi = db.Column(db.Text)
    nomor_sertifikat = db.Column(db.String(100), unique=True)
    kode_verifikasi = db.Column(db.String(36), unique=True)
    terbit = db.Column(db.DateTime)
    jumlah_unduh = db.Column(db.Integer, default=0)

    batch = db.relationship("SertifikatBatch", back_populates="items")

    @property
    def bisa_unduh(self) -> bool:
        return bool(self.nomor_sertifikat)

    @staticmethod
    def kode_baru() -> str:
        return str(uuid.uuid4())


class Notulen(db.Model):
    """Notulen rapat format baku: transkrip rekaman dirapikan ke bahasa baku lalu diisikan ke format."""

    id = db.Column(db.Integer, primary_key=True)
    kegiatan_id = db.Column(db.Integer, db.ForeignKey("kegiatan.id"))
    judul = db.Column(db.String(255), nullable=False)
    waktu = db.Column(db.DateTime, nullable=False, default=datetime.now)
    tempat = db.Column(db.String(255))
    pimpinan = db.Column(db.String(150))
    notulis = db.Column(db.String(150))
    notulis_nip = db.Column(db.String(30))
    nomor_undangan = db.Column(db.Text)   # "Nomor Undangan/Tanggal"
    tanggal_waktu = db.Column(db.Text)    # teks bebas kolom "Tanggal/Waktu"
    peserta = db.Column(db.Text)       # satu nama per baris
    agenda = db.Column(db.Text)        # agenda/pokok bahasan, satu per baris
    pembukaan = db.Column(db.Text)
    pembahasan = db.Column(db.Text)
    kesimpulan = db.Column(db.Text)    # "Kesimpulan/Penutup"
    transkrip = db.Column(db.Text)     # hasil rekaman/ketikan
    ringkasan = db.Column(db.Text)     # (versi lama) tidak dipakai lagi
    metode = db.Column(db.String(10))  # rapi = disusun dari transkrip dengan perbaikan bahasa baku
    audio = db.Column(db.String(255))  # berkas rekaman (instance/notulen/)
    dibuat = db.Column(db.DateTime, default=datetime.now)
    diperbarui = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    kegiatan = db.relationship("Kegiatan")


class Pengaturan(db.Model):
    """Pengaturan sederhana kunci–nilai."""

    kunci = db.Column(db.String(50), primary_key=True)
    nilai = db.Column(db.Text)

    # Formula penomoran mengikuti Tata Naskah Dinas Instansi Anda
    # (Tata Naskah Dinas Pasal 47 ayat (2) & Lampiran D–E):
    #   {J}.{N}/{JAB}/{UP}/{K}/{B}/{BL}/{Y}      contoh resmi: SF.27/UMUM/DIK.1.1/B/11/2026
    #   {J}   kode jenis Naskah Dinas (Lampiran D.1: SF = Sertifikat, SP = Surat Pengantar)
    #   {N}   nomor urut (direset tiap tahun)
    #   {JAB} kode jabatan/unit kerja (Lampiran D.2, mis. UMUM; a.n. pejabat: "UMUM-SEKRET")
    #   {UP}  kode unit pengolah (Lampiran D.3, mis. SEKRET; kosongkan bila penanda tangan
    #         pejabat administrator — Pasal 47 ayat (3))
    #   {K}   kode klasifikasi arsip      {B} kode klasifikasi keamanan & akses (B/T/R/SR)
    #   {BL}  bulan angka (10)  · {MM} bulan dua digit · {M} bulan romawi · {Y} tahun
    #   {S}   urut peserta dalam kegiatan (khusus sertifikat)
    #   {V1}  alias lama untuk kode unit kerja (dipertahankan agar database lama tetap jalan)
    DEFAULT = {
        "nama_aplikasi": "Sistem Agenda & Sertifikat",
        "nama_instansi": "Instansi Anda",
        "unit_kerja": "",
        "alamat_instansi": "",
        "kota": "Jakarta",
        "kode_instansi": "UMUM",           # {V1} — alias lama
        "kode_jabatan": "UMUM",            # {JAB} kode jabatan / instansi
        "kode_unit": "",                    # {UP}  kosongkan bila tidak dipakai
        "kode_keamanan": "B",               # {B}   Biasa
        "jenis_sertifikat": "SF",           # {J}   Sertifikat
        "jenis_surat": "SP",                # {J}   Surat Pengantar
        "format_nomor": "{J}.{N}/{JAB}/{UP}/{K}/{B}/{BL}/{Y}",
        "klasifikasi_sertifikat": "DIK.1.1",  # contoh – sesuaikan dengan klasifikasi arsip instansi
        "format_nomor_surat": "{J}.{N}/{JAB}/{UP}/{K}/{B}/{BL}/{Y}",
        "klasifikasi_surat": "DIK.1.1",
        "skema": "umum-2",
        "publik_tampil_agenda": "1",   # 1 = agenda hari ini & besok tampil di halaman publik
        "tampil_template": "bawaan",   # pilihan tampilan halaman publik: bawaan / acara / ringkas
        "tema_mode": "terang",          # terang / gelap
        "tema_warna": "resmi",          # resmi (navy-emas) / netral / biru / hijau / teal / ungu / oranye / merah
        # Notifikasi email (diisi di menu Pengaturan; environment variable jadi cadangan)
        "email_notifikasi": "",       # "" = ikuti environment, 1 = aktif, 0 = mati
        "smtp_host": "", "smtp_port": "25", "smtp_user": "", "smtp_password": "",
        "smtp_from": "", "smtp_tls": "1",
        # Masuk dengan Google (OAuth). Kosong = nonaktif.
        "google_aktif": "0", "google_client_id": "", "google_client_secret": "", "google_domain": "",
        "google_daftar_baru": "1", "google_redirect_uri": "",
    }

    @classmethod
    def ambil(cls, kunci: str) -> str:
        row = db.session.get(cls, kunci)
        return row.nilai if row else cls.DEFAULT.get(kunci, "")

    @classmethod
    def simpan(cls, kunci: str, nilai: str) -> None:
        row = db.session.get(cls, kunci)
        if row:
            row.nilai = nilai
        else:
            db.session.add(cls(kunci=kunci, nilai=nilai))
