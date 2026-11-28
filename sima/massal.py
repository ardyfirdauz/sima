"""Sertifikat massal: unggah Excel → nomor otomatis → PDF per baris.

Modul ini sengaja terpisah dari impor peserta. Data sertifikat massal tidak
membuat akun/user atau kegiatan semu; setiap baris Excel menjadi satu
SertifikatItem lengkap dengan nomor Tata Naskah Dinas dan kode verifikasi.
Adapter di bawah membuat render PDF yang sudah ada bisa dipakai kembali
tanpa mengubah sima/sertifikat.py.
"""
from __future__ import annotations

import io
import re
import time
import zipfile
from datetime import date, datetime
from pathlib import Path

from flask import current_app
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import select

from .models import KATEGORI, Pengaturan, SertifikatItem, db
from .penomoran import nomor_baru
from .sertifikat import berkas_pdf

BATAS_BARIS = 5000
BATAS_BERKAS = 10 * 1024 * 1024

KOLOM = ["No", "Nama", "NIP", "Jabatan", "Instansi", "Email", "Judul Kegiatan",
         "Kategori", "Tanggal", "Tempat", "JP", "Materi"]
ALIAS = {
    "nama": "nama", "nama lengkap": "nama", "nama peserta": "nama",
    "nip": "nip",
    "jabatan": "jabatan",
    "instansi": "instansi", "unit kerja": "instansi", "opd": "instansi", "skpd": "instansi",
    "email": "email", "e-mail": "email", "surel": "email",
    "judul kegiatan": "judul", "judul": "judul", "kegiatan": "judul", "nama kegiatan": "judul",
    "kategori": "kategori", "jenis": "kategori",
    "tanggal": "tanggal", "tgl": "tanggal", "tanggal kegiatan": "tanggal",
    "tempat": "tempat", "lokasi": "tempat",
    "jp": "jp", "jam pelajaran": "jp",
    "materi": "materi", "materi pelatihan": "materi",
}
RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ------------------------------------------------------------------ Excel
def templat_xlsx() -> bytes:
    """Templat Excel untuk ratusan sertifikat sekali unggah."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sertifikat"
    ws.append(KOLOM)
    ws.append([1, "BUDI SANTOSO, S.Kom.", "198801012010011001", "Pranata Komputer Ahli Muda",
               "Instansi Anda", "budi@contoh.go.id", "Diklat Kepemimpinan Pengawas",
               "Diklat", "2026-11-18", "Ruang Pertemuan Utama", 30,
               "Wawasan Kebangsaan; Kepemimpinan Pelayanan; Manajemen Kinerja"])
    ws.append([2, "SITI AMINAH, S.E.", "199002022015032002", "Analis Keuangan",
               "Instansi Anda", "siti@contoh.go.id", "Diklat Kepemimpinan Pengawas",
               "Diklat", "2026-11-18", "Ruang Pertemuan Utama", 30,
               "Wawasan Kebangsaan; Kepemimpinan Pelayanan; Manajemen Kinerja"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="006B3C")
        c.alignment = Alignment(horizontal="center")
    lebar = (5, 32, 22, 30, 30, 28, 38, 14, 14, 32, 8, 55)
    for kol, w in zip("ABCDEFGHIJKL", lebar):
        ws.column_dimensions[kol].width = w
    for baris in range(2, BATAS_BARIS + 2):
        ws[f"C{baris}"].number_format = "@"  # NIP 18 digit harus teks
    dv = DataValidation(type="list", formula1='"' + ",".join(KATEGORI) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"H2:H{BATAS_BARIS + 1}")
    ws.freeze_panes = "A2"

    info = wb.create_sheet("Petunjuk")
    for teks in [
        "PETUNJUK SERTIFIKAT MASSAL",
        f"1. Isi mulai baris 2 pada sheet 'Sertifikat'. Maksimal {BATAS_BARIS} baris per unggahan.",
        "2. WAJIB: Nama. Kolom lain opsional; kosongkan untuk memakai nilai dari form batch.",
        "3. NIP 18 digit (kosongkan bila non-ASN). Kolom NIP sudah berformat Teks.",
        "4. Tanggal: 2026-11-18, 18-11-2026, atau 18/11/2026. Kosongkan untuk memakai tanggal batch.",
        "5. Kategori: rapat, diklat, bimtek, seminar, webinar, workshop, sosialisasi.",
        "6. JP diisi angka. Materi dipisah dengan titik koma (;) — muncul di halaman 2 bila kategori ber-JP.",
        "7. Setiap baris mendapat nomor sertifikat SF otomatis (Tata Naskah Dinas) dan kode verifikasi QR.",
        "8. Desain sertifikat dipilih di form sebelum unggah. Template kosong memakai layout bawaan Instansi.",
        "9. Gunakan email yang sama bila ingin menggabungkan dengan data peserta lain (tidak wajib).",
    ]:
        info.append([teks])
    info["A1"].font = Font(bold=True, size=13)
    info.column_dimensions["A"].width = 105
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _teks(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split())


def _tanggal(v, cadangan: datetime) -> datetime:
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime.combine(v, datetime.min.time())
    s = _teks(v)
    if not s:
        return cadangan
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return cadangan


def impor_sertifikat(batch, berkas: bytes) -> dict:
    """Buat SertifikatItem dari Excel. Nomor & kode verifikasi langsung terisi."""
    hasil = {"ditambahkan": 0, "dilewati": []}
    wb = load_workbook(io.BytesIO(berkas), read_only=True, data_only=True)
    ws = wb["Sertifikat"] if "Sertifikat" in wb.sheetnames else wb.worksheets[0]
    baris = list(ws.iter_rows(values_only=True, max_row=BATAS_BARIS + 6))
    wb.close()

    peta, mulai = {}, None
    for i, row in enumerate(baris[:5]):
        cand = {ALIAS[_teks(v).lower()]: j for j, v in enumerate(row) if _teks(v).lower() in ALIAS}
        if "nama" in cand:
            peta, mulai = cand, i + 1
            break
    if mulai is None:
        raise ValueError("Judul kolom tidak ditemukan. Gunakan templat dari aplikasi (minimal ada kolom Nama).")

    def ambil(row, kol):
        j = peta.get(kol)
        return row[j] if j is not None and j < len(row) else None

    for no, row in enumerate(baris[mulai:mulai + BATAS_BARIS], start=mulai + 1):
        nama = _teks(ambil(row, "nama"))
        if not nama:
            continue
        nip_mentah = ambil(row, "nip")
        if isinstance(nip_mentah, (int, float)) and len(str(int(nip_mentah))) > 15:
            hasil["dilewati"].append(f"baris {no}: NIP tersimpan sebagai angka (digit rusak) — ubah ke format Teks")
            continue
        nip = "".join(ch for ch in _teks(nip_mentah) if ch.isdigit()) or None
        if nip and len(nip) != 18:
            hasil["dilewati"].append(f"baris {no}: NIP {nip} bukan 18 digit")
            continue
        email = _teks(ambil(row, "email")).lower()
        if email and not RE_EMAIL.match(email):
            hasil["dilewati"].append(f"baris {no}: email '{email}' tidak valid")
            continue

        kategori = _teks(ambil(row, "kategori")).lower()
        if kategori not in KATEGORI:
            kategori = batch.kategori
        jp = _teks(ambil(row, "jp"))
        tgl = _tanggal(ambil(row, "tanggal"), batch.tanggal)
        urut = hasil["ditambahkan"] + 1

        item = SertifikatItem(
            batch_id=batch.id,
            nama=nama[:150],
            nip=nip,
            jabatan=_teks(ambil(row, "jabatan"))[:150] or None,
            instansi=_teks(ambil(row, "instansi"))[:150] or None,
            email=email or None,
            judul=_teks(ambil(row, "judul"))[:255] or None,
            kategori=kategori,
            tanggal=tgl,
            tempat=_teks(ambil(row, "tempat"))[:255] or batch.tempat,
            jp=int(jp) if jp.isdigit() else batch.jp,
            materi=_teks(ambil(row, "materi")) or None,
        )
        item.nomor_sertifikat = nomor_baru("sertifikat", tgl, urut)
        item.kode_verifikasi = SertifikatItem.kode_baru()
        item.terbit = datetime.now()
        db.session.add(item)
        hasil["ditambahkan"] += 1
    return hasil


# ------------------------------------------------------------------ Adapter PDF
class _MateriAdapter:
    def __init__(self, judul: str, urutan: int):
        self.judul = judul
        self.narasumber = "-"
        self.jp = 0
        self.urutan = urutan


class _UserAdapter:
    def __init__(self, item: SertifikatItem):
        self.nama = item.nama
        self.nip = item.nip
        self.instansi = item.instansi or ""
        self.jabatan = item.jabatan or ""


class _KegiatanAdapter:
    """Menyerupai Kegiatan secukupnya untuk dipakai sertifikat.render_pdf()."""

    def __init__(self, item: SertifikatItem, batch):
        self.judul = item.judul or batch.nama
        self.kategori = item.kategori or batch.kategori or "diklat"
        self.info_kategori = KATEGORI.get(self.kategori, KATEGORI["diklat"])
        self.mode = "offline"
        self.mulai = item.tanggal or batch.tanggal
        self.selesai = self.mulai
        self.tempat = item.tempat or batch.tempat or ""
        self.tautan = None
        self.deskripsi = ""
        self.ber_jp = bool(self.info_kategori["jp"])
        self.total_jp = item.jp if item.jp is not None else (batch.jp or 0)
        self.materi = []
        if item.materi:
            bagian = re.split(r"[\n;]+", item.materi)
            if len(bagian) == 1:
                bagian = [x for x in item.materi.split(",") if x.strip()]
            self.materi = [_MateriAdapter(x.strip(), i) for i, x in enumerate(bagian, 1) if x.strip()]
        self.ttd_nama = batch.ttd_nama or ""
        self.ttd_jabatan = batch.ttd_jabatan or ""
        self.ttd_nip = batch.ttd_nip or ""
        self.penyelenggara = batch.penyelenggara or Pengaturan.ambil("unit_kerja")
        self.template = batch.template
        self.diperbarui = batch.diperbarui
        self.dibuat = batch.dibuat


class _PendaftaranAdapter:
    """Menyerupai Pendaftaran secukupnya untuk berkas_pdf()/render_pdf()."""

    def __init__(self, item: SertifikatItem, batch):
        self.user = _UserAdapter(item)
        self.kegiatan = _KegiatanAdapter(item, batch)
        self.nomor_sertifikat = item.nomor_sertifikat
        self.kode_verifikasi = item.kode_verifikasi
        self.terbit = item.terbit


def adapter(item: SertifikatItem, batch):
    return _PendaftaranAdapter(item, batch)


def berkas_item(item: SertifikatItem, batch) -> Path:
    return berkas_pdf(adapter(item, batch))


def _nama_berkas(item: SertifikatItem) -> str:
    nama = re.sub(r"[^A-Za-z0-9]+", "_", item.nama).strip("_") or "peserta"
    nomor = re.sub(r"[^A-Za-z0-9]+", "_", item.nomor_sertifikat or "").strip("_")
    return f"{item.id:04d}_{nama}_{nomor}.pdf"[:150]


def zip_massal(batch) -> Path:
    """Kumpulkan seluruh PDF batch ke satu ZIP di disk (hemat memori untuk ratusan berkas)."""
    folder = Path(current_app.instance_path) / "sertifikat" / "massal"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"batch_{batch.id}_{int(time.time())}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        items = db.session.scalars(select(SertifikatItem).where(SertifikatItem.batch_id == batch.id)
                                   .order_by(SertifikatItem.id))
        for item in items:
            pdf = berkas_item(item, batch)
            zf.write(pdf, _nama_berkas(item))
    return path
