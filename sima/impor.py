"""Impor peserta kegiatan dari Excel (.xlsx)."""
from __future__ import annotations

import io
import re

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from .models import Kegiatan, Pendaftaran, User, db

KOLOM = ["No", "Nama", "NIP", "Jabatan", "Instansi", "No HP", "Email", "Hadir"]
ALIAS = {
    "nama": "nama", "nama lengkap": "nama",
    "nip": "nip",
    "jabatan": "jabatan",
    "instansi": "instansi", "unit kerja": "instansi", "opd": "instansi",
    "no hp": "no_hp", "no. hp": "no_hp", "hp": "no_hp", "nomor hp": "no_hp", "telepon": "no_hp", "no telp": "no_hp", "whatsapp": "no_hp",
    "email": "email", "e-mail": "email", "surel": "email",
    "hadir": "hadir", "kehadiran": "hadir",
}
YA = {"ya", "y", "hadir", "1", "true", "v", "✓", "x"}
RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def templat_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Peserta"
    ws.append(KOLOM)
    ws.append([1, "BUDI SANTOSO, S.Kom.", "198801012010011001", "Pranata Komputer Ahli Muda",
               "Dinas Komunikasi dan Informatika", "081234567890", "budi@contoh.go.id", "Ya"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="4E73DF")
        c.alignment = Alignment(horizontal="center")
    for kol, lebar in zip("ABCDEFGH", (5, 32, 22, 30, 32, 16, 28, 9)):
        ws.column_dimensions[kol].width = lebar
    for baris in range(2, 1002):  # NIP & No HP sebagai TEKS agar 18 digit tidak rusak
        ws[f"C{baris}"].number_format = "@"
        ws[f"F{baris}"].number_format = "@"
    dv = DataValidation(type="list", formula1='"Ya,Tidak"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add("H2:H1001")
    ws.freeze_panes = "A2"

    info = wb.create_sheet("Petunjuk")
    for teks in [
        "PETUNJUK IMPOR PESERTA",
        "1. Isi data mulai baris 2 pada sheet 'Peserta'. Hapus baris contoh.",
        "2. Wajib: Nama dan Email. NIP 18 digit (kosongkan bila non-ASN).",
        "3. Kolom NIP dan No HP harus berformat TEKS (sudah diatur di templat).",
        "4. Kolom Hadir: Ya = langsung ditandai hadir; kosong/Tidak = hanya terdaftar.",
        "5. Peserta yang sudah ada (email/NIP sama) tidak diduplikasi.",
        "6. Peserta mengaktifkan akun dengan email + NIP/No HP untuk mengunduh sertifikat.",
    ]:
        info.append([teks])
    info["A1"].font = Font(bold=True, size=13)
    info.column_dimensions["A"].width = 90
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _teks(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split())


def impor_peserta(k: Kegiatan, berkas: bytes) -> dict:
    """Kembalikan ringkasan: akun_baru, ditambahkan, sudah_ada, hadir, dilewati[]."""
    hasil = {"akun_baru": 0, "ditambahkan": 0, "sudah_ada": 0, "hadir": 0, "dilewati": []}
    wb = load_workbook(io.BytesIO(berkas), read_only=True, data_only=True)
    ws = wb["Peserta"] if "Peserta" in wb.sheetnames else wb.worksheets[0]
    baris = list(ws.iter_rows(values_only=True, max_row=3005))
    wb.close()

    # Cari baris judul dalam 5 baris pertama
    peta, mulai = {}, None
    for i, row in enumerate(baris[:5]):
        cand = {ALIAS[_teks(v).lower()]: j for j, v in enumerate(row) if _teks(v).lower() in ALIAS}
        if "nama" in cand and ("email" in cand or "nip" in cand):
            peta, mulai = cand, i + 1
            break
    if mulai is None:
        raise ValueError("Judul kolom tidak ditemukan. Gunakan templat Excel dari aplikasi (kolom Nama, NIP, Jabatan, Instansi, No HP, Email, Hadir).")

    def ambil(row, kol):
        j = peta.get(kol)
        return row[j] if j is not None and j < len(row) else None

    for no, row in enumerate(baris[mulai:mulai + 3000], start=mulai + 1):
        nama = _teks(ambil(row, "nama"))
        if not nama:
            continue
        nip_raw = ambil(row, "nip")
        if isinstance(nip_raw, (int, float)) and len(str(int(nip_raw))) > 15:
            hasil["dilewati"].append(f"baris {no}: NIP tersimpan sebagai angka (digit rusak) — ubah kolom NIP ke format Teks")
            continue
        nip = "".join(ch for ch in _teks(nip_raw) if ch.isdigit()) or None
        email = _teks(ambil(row, "email")).lower()
        hp = "".join(ch for ch in _teks(ambil(row, "no_hp")) if ch.isdigit() or ch == "+") or None
        if nip and len(nip) != 18:
            hasil["dilewati"].append(f"baris {no}: NIP {nip} bukan 18 digit")
            continue
        if email and not RE_EMAIL.match(email):
            hasil["dilewati"].append(f"baris {no}: email '{email}' tidak valid")
            continue

        u = User.query.filter_by(email=email).first() if email else None
        u_nip = User.query.filter_by(nip=nip).first() if nip else None
        if u and u_nip and u.id != u_nip.id:
            hasil["dilewati"].append(f"baris {no}: email & NIP milik dua akun berbeda")
            continue
        u = u or u_nip
        if not u:
            if not email:
                hasil["dilewati"].append(f"baris {no}: {nama} — email wajib untuk peserta baru")
                continue
            u = User.tamu(nama=nama, email=email, nip=nip, no_hp=hp,
                          jabatan=_teks(ambil(row, "jabatan")) or None, instansi=_teks(ambil(row, "instansi")) or None)
            db.session.add(u)
            db.session.flush()
            hasil["akun_baru"] += 1
        else:
            u.nip = u.nip or nip
            u.no_hp = u.no_hp or hp
            u.jabatan = u.jabatan or _teks(ambil(row, "jabatan")) or None
            u.instansi = u.instansi or _teks(ambil(row, "instansi")) or None

        p = Pendaftaran.query.filter_by(user_id=u.id, kegiatan_id=k.id).first()
        if p:
            hasil["sudah_ada"] += 1
        else:
            p = Pendaftaran(user_id=u.id, kegiatan_id=k.id, sumber="excel")
            db.session.add(p)
            hasil["ditambahkan"] += 1
        if _teks(ambil(row, "hadir")).lower() in YA and not p.hadir:
            p.tandai_hadir()
            hasil["hadir"] += 1
    db.session.commit()
    return hasil
