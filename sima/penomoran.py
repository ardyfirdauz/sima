"""Penomoran naskah dinas Instansi Anda.

Mengikuti Tata Naskah Dinas Instansi Anda (Tata Naskah Dinas):

    {J}.{N}/{JAB}/{UP}/{K}/{B}/{MM}/{Y}

Parameter:
    {J}   kode jenis naskah        SF = Sertifikat, SP = Surat Pengantar
    {N}   nomor urut (per tahun)
    {JAB} kode jabatan/unit kerja  (mis. UMUM)
    {UP}  kode unit pengolah       (mis. SEKRET)
    {K}   kode klasifikasi arsip   (mis. DIK.1.1)
    {B}   kode keamanan/akses      (B = Biasa)
    {BL}  bulan angka tanpa nol (1–12) — seperti contoh: .../B/10/2024
    {MM}  bulan dua digit (01–12)    {M} bulan romawi (XI)    {Y} tahun
    {S}   urut peserta dalam kegiatan (khusus sertifikat)
    {V1}  alias lama untuk kode unit kerja (kompatibilitas database lama)

Pasal 47 ayat (3): naskah yang ditandatangani pejabat administrator lingkup pusat
TIDAK memuat kode unit pengolah — kosongkan "Kode unit pengolah" di Pengaturan,
segmen {UP} otomatis dihapus (tidak menyisakan "//").

Contoh: SF.27/UMUM/SEKRET/DIK.1.1/B/11/2026
"""
from __future__ import annotations

import re
from datetime import date, datetime

from .models import Pendaftaran, Pengaturan, SertifikatItem, SuratPengantar

ROMAWI = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
TOKEN = ("{J}", "{N}", "{JAB}", "{UP}", "{K}", "{B}", "{BL}", "{M}", "{MM}", "{Y}", "{S}", "{V1}")


def _nilai(kunci: str, cadangan: str = "") -> str:
    return (Pengaturan.ambil(kunci) or cadangan).strip()


def bentuk(pola: str, k: str, n: int, tgl: date | datetime, s: int | None = None,
           jenis: str | None = None) -> str:
    """Isi formula penomoran dengan nilai aktual."""
    if jenis is None:
        jenis = _nilai("jenis_sertifikat", "SF")
    hasil = (pola.replace("{J}", jenis)
             .replace("{JAB}", _nilai("kode_jabatan", "UMUM"))
             .replace("{UP}", Pengaturan.ambil("kode_unit").strip())  # boleh kosong (Pasal 47 ayat 3)
             .replace("{V1}", _nilai("kode_instansi", "UMUM"))
             .replace("{K}", k)
             .replace("{BL}", str(tgl.month))
             .replace("{B}", _nilai("kode_keamanan", "B"))
             .replace("{N}", str(n))
             .replace("{MM}", f"{tgl.month:02d}")
             .replace("{M}", ROMAWI[tgl.month - 1])
             .replace("{Y}", str(tgl.year))
             .replace("{S}", str(s or 1)))
    return re.sub(r"/{2,}", "/", hasil)  # segmen kosong tidak menyisakan "//"


def contoh(pola: str, k: str, jenis: str | None = None) -> str:
    return bentuk(pola, k, 27, datetime.now(), 3, jenis)


def pesan_pola(pola: str) -> str | None:
    """Pesan kesalahan formula, atau None bila valid."""
    sisa = re.findall(r"\{[A-Z0-9]+\}", pola)
    if "{N}" not in pola:
        return "Formula wajib memuat {N} (nomor urut)."
    if "{J}" not in pola:
        return "Formula wajib memuat {J} (kode jenis naskah, mis. SF/SP)."
    asing = [t for t in sisa if t not in TOKEN]
    if asing:
        return "Parameter tidak dikenal: " + ", ".join(sorted(set(asing))) + "."
    if pola.find("{J}") > pola.find("{N}"):
        return "Kode jenis {J} harus berada sebelum nomor {N}."
    return None


def pola_valid(pola: str) -> bool:
    return pesan_pola(pola) is None


def validasi_nomor(nomor: str, pola: str, jenis: str | None = None) -> str | None:
    """Validasi nomor manual terhadap formula Tata Naskah Dinas.

    Mengembalikan pesan kesalahan, atau None bila nomor sah.
    """
    n = re.sub(r"/{2,}", "/", " ".join((nomor or "").split()))
    if not n:
        return "Nomor wajib diisi."
    if not pola:
        return "Formula penomoran belum diatur di menu Pengaturan."

    token = re.compile(r"\{([A-Z0-9]+)\}")
    regex, pos, nama = [], 0, []
    for m in token.finditer(pola):
        regex.append(re.escape(pola[pos:m.start()]))
        nama.append(m.group(1))
        regex.append(r"(?P<t%d>[^/\s]*)" % (len(nama) - 1) if m.group(1) == "UP"
                     else r"(?P<t%d>[^/\s]+)" % (len(nama) - 1))
        pos = m.end()
    regex.append(re.escape(pola[pos:]))
    cocok = re.fullmatch("".join(regex), n)
    if not cocok:
        contoh_nomor = re.sub(r"\{([A-Z0-9]+)\}", lambda m: {
            "J": jenis or "SP", "N": "27", "JAB": "UMUM", "UP": "SEKRET",
            "K": "DIK.1.1", "B": "B", "BL": "11", "MM": "11", "M": "XI",
            "Y": str(datetime.now().year), "S": "1", "V1": "UMUM",
        }.get(m.group(1), "X"), pola)
        return f"Nomor harus mengikuti format {pola}. Contoh: {contoh_nomor}"

    nilai = {k: cocok.group(f"t{i}") for i, k in enumerate(nama)}
    if "J" in nilai and jenis and nilai["J"].upper() != jenis.upper():
        return f"Kode jenis naskah harus {jenis.upper()} (Surat Pengantar)."
    if "B" in nilai and nilai["B"].upper() not in ("B", "T", "R", "SR"):
        return "Klasifikasi keamanan harus B, T, R, atau SR."
    if "N" in nilai and not nilai["N"].isdigit():
        return "Nomor urut {N} harus berupa angka."
    if "BL" in nilai and (not nilai["BL"].isdigit() or not 1 <= int(nilai["BL"]) <= 12):
        return "Bulan {BL} harus angka 1–12."
    if "MM" in nilai and (not nilai["MM"].isdigit() or not 1 <= int(nilai["MM"]) <= 12):
        return "Bulan {MM} harus angka 01–12."
    if "Y" in nilai and (not nilai["Y"].isdigit() or len(nilai["Y"]) != 4):
        return "Tahun {Y} harus empat digit."
    return None


def _terpakai(nomor: str) -> bool:
    return bool(Pendaftaran.query.filter_by(nomor_sertifikat=nomor).first()
                or SertifikatItem.query.filter_by(nomor_sertifikat=nomor).first()
                or SuratPengantar.query.filter_by(nomor=nomor).first())


def nomor_baru(seri: str, tgl: date | datetime, s: int | None = None, k: str | None = None) -> str:
    """Ambil nomor berikutnya dari buku agenda seri ('sertifikat' / 'surat').

    Nomor urut {N} direset tiap tahun. Nomor yang sudah dipakai dilewati
    sehingga nomor selalu unik walau formula/klasifikasi diubah.
    """
    if seri == "sertifikat":
        pola = Pengaturan.ambil("format_nomor")
        k = k or Pengaturan.ambil("klasifikasi_sertifikat")
        jenis = _nilai("jenis_sertifikat", "SF")
    else:
        pola = Pengaturan.ambil("format_nomor_surat")
        k = k or Pengaturan.ambil("klasifikasi_surat")
        jenis = _nilai("jenis_surat", "SP")
    kunci = f"counter_{seri}_{tgl.year}"
    n = int(Pengaturan.ambil(kunci) or 0)
    while True:
        n += 1
        nomor = bentuk(pola, k, n, tgl, s, jenis)
        if not _terpakai(nomor):
            break
    Pengaturan.simpan(kunci, str(n))
    return nomor
