"""Membuat Petunjuk Penggunaan SIMA (PDF) lengkap dengan tangkapan layar.

    .venv\\Scripts\\python alat\\buat_petunjuk.py

Gambar diambil dari alat/petunjuk_gambar/*.png (tangkapan layar 1440×900).
Hasil: sima/static/petunjuk/Petunjuk_Penggunaan_SIMA.pdf — dilayani oleh menu
Petunjuk di toolbar (route main.petunjuk_pdf).
"""
from __future__ import annotations

import io
import shutil
import tempfile
from datetime import date
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, Image, KeepTogether,
                                ListFlowable, ListItem, NextPageTemplate, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

AKAR = Path(__file__).resolve().parent.parent
GAMBAR = AKAR / "alat" / "petunjuk_gambar"
FONT = AKAR / "sima" / "static" / "fonts"
KELUAR = AKAR / "sima" / "static" / "petunjuk" / "Petunjuk_Penggunaan_SIMA.pdf"
LOGO = AKAR / "sima" / "static" / "img" / "logo-sima.png"

# ---------- Huruf & warna ----------
pdfmetrics.registerFont(TTFont("Figtree", str(FONT / "Figtree-Regular.ttf")))
pdfmetrics.registerFont(TTFont("Figtree-SemiBold", str(FONT / "Figtree-SemiBold.ttf")))
pdfmetrics.registerFont(TTFont("Figtree-Bold", str(FONT / "Figtree-Bold.ttf")))
pdfmetrics.registerFont(TTFont("Figtree-Italic", str(FONT / "Figtree-Italic.ttf")))
pdfmetrics.registerFontFamily("Figtree", normal="Figtree", bold="Figtree-SemiBold",
                              italic="Figtree-Italic", boldItalic="Figtree-Bold")

TEKS = colors.HexColor("#1f2937")
TEKS2 = colors.HexColor("#4b5563")
REDUP = colors.HexColor("#6b7280")
GARIS = colors.HexColor("#e5e7eb")
LATAR = colors.HexColor("#f5f7fa")
AKSEN = colors.HexColor("#12355b")
BIRU = colors.HexColor("#1d4ed8")

gaya = {
    "sampul_judul": ParagraphStyle("sj", fontName="Figtree-SemiBold", fontSize=30, leading=36, textColor=TEKS),
    "sampul_sub": ParagraphStyle("ss", fontName="Figtree", fontSize=14, leading=20, textColor=TEKS2),
    "sampul_kecil": ParagraphStyle("sk", fontName="Figtree", fontSize=10, leading=14, textColor=REDUP),
    "h1": ParagraphStyle("h1", fontName="Figtree-SemiBold", fontSize=20, leading=26, textColor=TEKS, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="Figtree-SemiBold", fontSize=13.5, leading=18, textColor=TEKS,
                         spaceBefore=14, spaceAfter=4),
    "isi": ParagraphStyle("isi", fontName="Figtree", fontSize=10.5, leading=15.5, textColor=TEKS, spaceAfter=6),
    "butir": ParagraphStyle("butir", fontName="Figtree", fontSize=10.5, leading=15, textColor=TEKS),
    "keterangan": ParagraphStyle("ket", fontName="Figtree", fontSize=9, leading=12, textColor=REDUP,
                                 alignment=TA_CENTER, spaceBefore=4, spaceAfter=10),
    "catatan": ParagraphStyle("cat", fontName="Figtree", fontSize=9.5, leading=14, textColor=TEKS2),
    "daftar_isi_1": ParagraphStyle("t1", fontName="Figtree-SemiBold", fontSize=10.5, leading=15, textColor=TEKS),
    "daftar_isi_2": ParagraphStyle("t2", fontName="Figtree", fontSize=9.5, leading=12.5, textColor=TEKS2,
                                   leftIndent=14),
    "bab_label": ParagraphStyle("bl", fontName="Figtree-SemiBold", fontSize=10, leading=14, textColor=BIRU),
}

LEBAR_ISI = A4[0] - 4.2 * cm


# ---------- Dokumen dengan daftar isi ----------
class Dok(BaseDocTemplate):
    def __init__(self, keluaran, **kw):
        super().__init__(keluaran, pagesize=A4, leftMargin=2.1 * cm, rightMargin=2.1 * cm,
                         topMargin=2.2 * cm, bottomMargin=2 * cm, title="Petunjuk Penggunaan SIMA",
                         author="Sistem Agenda & Sertifikat", subject="Petunjuk penggunaan aplikasi", **kw)
        bingkai = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="isi")
        self.addPageTemplates([
            PageTemplate("sampul", frames=[bingkai], onPage=lambda c, d: None),
            PageTemplate("isi", frames=[bingkai], onPage=_kepala_kaki),
        ])

    def afterFlowable(self, f):
        if isinstance(f, Paragraph) and f.style.name in ("h1", "h2"):
            tingkat = 0 if f.style.name == "h1" else 1
            teks = f.getPlainText()
            kunci = f"bm{id(f)}"
            self.canv.bookmarkPage(kunci)
            self.canv.addOutlineEntry(teks, kunci, level=tingkat, closed=tingkat > 0)
            self.notify("TOCEntry", (tingkat, teks, self.page, kunci))


def _kepala_kaki(c, d):
    c.saveState()
    c.setStrokeColor(GARIS)
    c.setLineWidth(0.6)
    y = A4[1] - 1.45 * cm
    c.line(d.leftMargin, y, A4[0] - d.rightMargin, y)
    c.setFont("Figtree", 8.5)
    c.setFillColor(REDUP)
    c.drawString(d.leftMargin, y + 5, "Petunjuk Penggunaan · Sistem Agenda & Sertifikat (SIMA)")
    c.drawRightString(A4[0] - d.rightMargin, 1.2 * cm, f"Halaman {d.page}")
    c.restoreState()


# ---------- Unsur isi ----------
isi: list = []
nomor_gambar = [0]


def h1(teks, label=None):
    isi.append(NextPageTemplate("isi"))
    isi.append(PageBreak())
    if label:
        isi.append(Paragraph(label, gaya["bab_label"]))
    isi.append(Paragraph(teks, gaya["h1"]))
    isi.append(Spacer(1, 4))


def h2(teks):
    isi.append(CondPageBreak(5 * cm))
    isi.append(Paragraph(teks, gaya["h2"]))


def p(teks):
    isi.append(Paragraph(teks, gaya["isi"]))


def butir(daftar, angka=False):
    item = [ListItem(Paragraph(t, gaya["butir"]), leftIndent=16, value=None) for t in daftar]
    isi.append(ListFlowable(item, bulletType="1" if angka else "bullet", start=None if angka else "•",
                            bulletFontName="Figtree-SemiBold" if angka else "Figtree", bulletFontSize=10,
                            bulletColor=BIRU if angka else REDUP, leftIndent=16, spaceAfter=6))
    isi.append(Spacer(1, 4))


def langkah(daftar):
    butir(daftar, angka=True)


def catatan(teks):
    t = Table([[Paragraph(teks, gaya["catatan"])]], colWidths=[LEBAR_ISI])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LATAR), ("BOX", (0, 0), (-1, -1), 0.6, GARIS),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    isi.append(Spacer(1, 2))
    isi.append(t)
    isi.append(Spacer(1, 8))


SEMENTARA = Path(tempfile.mkdtemp(prefix="sima-petunjuk-"))


def _jpeg(nama: str, potong_bawah: float = 1.0) -> tuple[str, int, int]:
    im = PILImage.open(GAMBAR / f"{nama}.png").convert("RGB")
    if potong_bawah < 1:
        im = im.crop((0, 0, im.width, int(im.height * potong_bawah)))
    tujuan = SEMENTARA / f"{nama}-{int(potong_bawah * 100)}.jpg"
    im.save(tujuan, "JPEG", quality=85, optimize=True)
    return str(tujuan), im.width, im.height


def gambar(nama: str, keterangan: str, lebar: float = 15 * cm, potong_bawah: float = 1.0):
    buf, w, h = _jpeg(nama, potong_bawah)
    tinggi = lebar * h / w
    img = Image(buf, width=lebar, height=tinggi)
    nomor_gambar[0] += 1
    bingkai = Table([[img]], colWidths=[lebar + 2], hAlign="CENTER")
    bingkai.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, GARIS),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                 ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    isi.append(KeepTogether([Spacer(1, 4), bingkai,
                             Paragraph(f"Gambar {nomor_gambar[0]}. {keterangan}", gaya["keterangan"])]))


def tabel(baris, lebar_kolom):
    data = [[Paragraph(str(sel), gaya["butir"] if i else ParagraphStyle(
        "th", parent=gaya["butir"], fontName="Figtree-SemiBold", textColor=TEKS2)) for sel in b]
        for i, b in enumerate(baris)]
    t = Table(data, colWidths=lebar_kolom, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), LATAR), ("LINEBELOW", (0, 0), (-1, -1), 0.5, GARIS),
        ("BOX", (0, 0), (-1, -1), 0.6, GARIS), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    isi.append(t)
    isi.append(Spacer(1, 10))


class GarisAksen(Flowable):
    def __init__(self, lebar=48, tebal=3):
        super().__init__()
        self.lebar, self.tebal = lebar, tebal

    def wrap(self, *a):
        return self.lebar, self.tebal

    def draw(self):
        self.canv.setFillColor(AKSEN)
        self.canv.roundRect(0, 0, self.lebar, self.tebal, 1.5, stroke=0, fill=1)


# =====================================================================
#   SAMPUL
# =====================================================================
isi.append(Spacer(1, 3.2 * cm))
if LOGO.exists():
    isi.append(Image(str(LOGO), width=2.6 * cm, height=2.6 * cm, hAlign="LEFT"))
    isi.append(Spacer(1, 1 * cm))
isi.append(Paragraph("Petunjuk Penggunaan", gaya["sampul_judul"]))
isi.append(Paragraph("Sistem Agenda &amp; Sertifikat (SIMA)", gaya["sampul_judul"]))
isi.append(Spacer(1, 10))
isi.append(GarisAksen())
isi.append(Spacer(1, 14))
isi.append(Paragraph("Agenda kegiatan, presensi, sertifikat otomatis, surat pengantar, notulen rapat, "
                     "dan sertifikat massal dalam satu aplikasi.", gaya["sampul_sub"]))
isi.append(Spacer(1, 7 * cm))
isi.append(Paragraph("Untuk administrator, panitia, dan peserta", gaya["sampul_kecil"]))
bulan = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
         "Oktober", "November", "Desember"]
hari_ini = date.today()
isi.append(Paragraph(f"Edisi {bulan[hari_ini.month - 1]} {hari_ini.year}", gaya["sampul_kecil"]))

# ---------- Daftar isi ----------
isi.append(NextPageTemplate("isi"))
isi.append(PageBreak())
isi.append(Paragraph("Daftar isi", ParagraphStyle("dj", parent=gaya["h1"])))
isi.append(Spacer(1, 6))
toc = TableOfContents()
toc.levelStyles = [gaya["daftar_isi_1"], gaya["daftar_isi_2"]]
toc.dotsMinLevel = 0
isi.append(toc)

# =====================================================================
#   1. PENGENALAN
# =====================================================================
h1("Pengenalan", "Bab 1")
p("SIMA (Sistem Agenda &amp; Sertifikat) adalah aplikasi web untuk mengelola agenda kegiatan instansi dari awal "
  "sampai akhir: membuat kegiatan, mengumpulkan presensi peserta lewat kode atau QR, menerbitkan sertifikat "
  "bernomor resmi secara otomatis, lalu menyusun surat pengantar, notulen rapat, dan sertifikat massal.")
h2("Peran pengguna")
tabel([
    ["Peran", "Yang bisa dilakukan"],
    ["Administrator", "Semua fitur panitia, ditambah Pengaturan aplikasi, penomoran surat, dan pengelolaan pengguna."],
    ["Panitia", "Mengelola kegiatan, peserta, kode presensi, sertifikat, surat pengantar, notulen, desain "
                "sertifikat, dan sertifikat massal."],
    ["Peserta", "Melihat agenda, mengisi absensi, melihat riwayat kehadiran, dan mengunduh sertifikat miliknya."],
], [3.4 * cm, LEBAR_ISI - 3.4 * cm])
h2("Alur kerja singkat")
langkah([
    "Panitia membuat kegiatan di <b>Kelola Kegiatan</b> atau lewat <b>Quick Absen</b>.",
    "Panitia membagikan <b>kode presensi</b> atau <b>QR</b> kepada peserta.",
    "Peserta mengisi form absensi pada waktu kegiatan, tanpa harus masuk.",
    "Setelah kegiatan selesai, sertifikat bernomor terbit untuk setiap peserta yang hadir.",
    "Peserta mengunduh sertifikat di <b>Sertifikat Saya</b>; keaslian sertifikat bisa dicek lewat QR.",
    "Bila perlu, panitia membuat <b>Surat Pengantar</b> untuk Srikandi dan <b>Notulen Rapat</b>.",
])
h2("Bagian layar")
p("Setelah masuk, layar terdiri atas tiga bagian:")
butir([
    "<b>Sidebar</b> di kiri: logo SIMA dan menu utama. Menu Admin/Panitia hanya muncul untuk peran tersebut. Tombol bulat di "
    "bawah sidebar menciutkan menu menjadi ikon.",
    "<b>Toolbar</b> di atas: kolom <b>Cari kegiatan</b>, tanggal hari ini, tombol mode terang/gelap, menu "
    "<b>Petunjuk</b> (ikon buku), notifikasi sertifikat (ikon lonceng), menu profil, dan tombol layar penuh.",
    "<b>Area kerja</b> di tengah: isi halaman yang sedang dibuka.",
])
gambar("01-dashboard", "Tampilan utama setelah masuk sebagai administrator")

# =====================================================================
#   2. MEMULAI
# =====================================================================
h1("Memulai", "Bab 2")
h2("Masuk ke aplikasi")
langkah([
    "Buka alamat aplikasi, lalu klik <b>Masuk</b> di kanan atas halaman publik.",
    "Isi <b>Email atau NIP</b> dan <b>Kata sandi</b>, lalu klik <b>Masuk</b>. Centang <b>Ingat saya di perangkat "
    "ini</b> bila memakai perangkat pribadi.",
    "Atau klik <b>Masuk dengan Google</b> bila administrator sudah mengaktifkannya.",
])
gambar("24-masuk", "Halaman masuk: ilustrasi di kiri, formulir masuk di kanan")
catatan("Percobaan masuk dibatasi demi keamanan akun. Bila terlalu sering gagal, tunggu beberapa saat lalu coba lagi.")
h2("Membuat akun peserta")
p("Klik <b>Daftar di sini</b> di halaman masuk. Isi nama lengkap dan gelar, NIP (opsional), jabatan, "
  "instansi atau unit kerja, email, dan kata sandi, lalu klik <b>Daftar</b>. Nama dan gelar dicetak pada "
  "sertifikat, jadi tulis sesuai ejaan yang benar.")
gambar("25-daftar", "Halaman pendaftaran akun peserta")
h2("Aktivasi akun setelah absen tanpa login")
p("Peserta yang pernah mengisi absensi tanpa akun bisa mengaktifkan akunnya lewat tautan <b>Aktivasi akun</b> di "
  "halaman masuk. Masukkan email yang dipakai saat absen beserta NIP atau nomor HP, lalu buat kata sandi. Semua "
  "sertifikat dengan email yang sama langsung terkumpul di akun tersebut.")
gambar("28-aktivasi", "Halaman aktivasi akun")
catatan("Bila notifikasi email aktif, akun peserta langsung aktif setelah absensi dan kata sandinya dikirim ke email.")

# =====================================================================
#   3. UNTUK PESERTA
# =====================================================================
h1("Panduan peserta", "Bab 3")
h2("Halaman publik")
p("Halaman depan aplikasi menampilkan agenda hari ini dan besok serta kalender kegiatan. Klik nama kegiatan "
  "untuk membuka form absensinya, atau gunakan <b>Lihat Agenda</b> dan <b>Sertifikat Saya</b>.")
gambar("23-halaman-publik", "Halaman publik dengan agenda hari ini, besok, dan kalender")
h2("Mengisi absensi")
p("Form absensi dibuka mulai <b>30 menit sebelum</b> kegiatan dimulai sampai <b>60 menit setelah</b> kegiatan "
  "selesai. Peserta bisa membukanya dari halaman publik, dari tautan yang dibagikan panitia, atau dengan memindai "
  "QR kegiatan.")
langkah([
    "Isi <b>Nama lengkap &amp; gelar</b>, <b>Instansi / unit kerja</b>, <b>Jabatan</b>, <b>NIP</b> (opsional), "
    "<b>No. HP</b>, dan <b>Email</b>.",
    "Isi <b>Kode absensi</b> yang diberikan panitia. Bila membuka lewat QR, kode sudah terisi otomatis.",
    "Klik <b>Kirim Absensi</b>. Waktu kehadiran tercatat dan sertifikat terbit otomatis setelah kegiatan selesai.",
])
gambar("26-absensi", "Form absensi peserta; informasi kegiatan dan materi tampil di kanan")
catatan("Gunakan email dan NIP yang sama setiap kali absen agar seluruh sertifikat terkumpul di satu akun. Data "
        "diri diingat di perangkat, jadi absen berikutnya cukup memasukkan kode.")
h2("Dashboard peserta")
p("Setelah masuk, peserta melihat ringkasan kegiatan yang diikuti, kehadiran tercatat, sertifikat tersedia, dan "
  "total jam pelajaran. Kegiatan yang sedang berlangsung tampil paling atas dengan tombol <b>Presensi</b>.")
gambar("20-dashboard-peserta", "Dashboard peserta")
h2("Agenda kegiatan")
p("Menu <b>Agenda Kegiatan</b> menampilkan seluruh kegiatan. Gunakan tab status, filter kategori, dan kolom "
  "pencarian untuk menemukan kegiatan. Klik kegiatan untuk melihat detail, materi, dan jam pelajaran.")
gambar("18-agenda", "Daftar agenda kegiatan")
gambar("19-agenda-detail", "Detail kegiatan dengan rincian materi dan jam pelajaran")
h2("Sertifikat Saya")
p("Menu <b>Sertifikat Saya</b> berisi semua sertifikat milik peserta. Saring berdasarkan status, tahun, atau "
  "judul, lalu klik ikon unduh untuk menyimpan PDF sertifikat.")
gambar("21-sertifikat-saya", "Daftar sertifikat milik peserta")
h2("Verifikasi keaslian sertifikat")
p("Setiap sertifikat memuat QR. Siapa pun yang memindainya diarahkan ke halaman verifikasi berisi nama pemilik, "
  "nomor sertifikat, kegiatan, dan pratinjau dokumen, tanpa perlu masuk.")
gambar("27-verifikasi", "Halaman verifikasi hasil pindai QR sertifikat")
h2("Profil")
p("Klik nama Anda di kanan atas, lalu <b>Profil</b>, untuk memperbarui nama, NIP, jabatan, instansi, dan kata "
  "sandi. Lengkapi data diri agar sertifikat tercetak dengan benar.")
gambar("22-profil", "Halaman profil pengguna")

# =====================================================================
#   4. UNTUK ADMIN & PANITIA
# =====================================================================
h1("Panduan administrator dan panitia", "Bab 4")
h2("Dashboard")
p("Dashboard menampilkan jumlah kegiatan berlangsung, agenda mendatang, kegiatan selesai bulan ini, dan "
  "sertifikat terbit; kalender kegiatan; persentase kehadiran bulan ini; dan daftar kegiatan yang baru selesai. "
  "Tombol <b>Tambah Kegiatan</b> dan <b>Buat Notulen</b> tersedia di kanan atas.")
h2("Kelola Kegiatan")
p("Menu <b>Kelola Kegiatan</b> berisi semua kegiatan dengan jumlah JP, peserta, dan yang hadir. Gunakan tab "
  "<b>Semua / Berlangsung / Mendatang / Selesai</b>, kolom cari, dan filter kategori. Setiap baris punya tombol "
  "<b>Detail</b>, <b>Ubah</b>, dan hapus.")
gambar("02-kelola-kegiatan", "Daftar kegiatan di menu Kelola Kegiatan")
h2("Membuat kegiatan baru")
langkah([
    "Klik <b>Kegiatan Baru</b> (atau <b>Tambah Kegiatan</b> di dashboard).",
    "Isi <b>Informasi Kegiatan</b>: judul, kategori (Rapat, Diklat, Bimtek, Seminar, Webinar, Workshop, "
    "Sosialisasi), mode (luring, daring, hybrid), waktu mulai dan selesai, tempat atau platform, tautan "
    "pertemuan daring, dan deskripsi.",
    "Untuk kategori ber-JP, isi <b>Jumlah JP</b> bila tidak merinci materi. Rincian materi bisa ditambahkan "
    "setelah kegiatan disimpan; total JP dihitung otomatis.",
    "Di bagian <b>Sertifikat</b>, pilih desain sertifikat lalu isi nama, jabatan, dan NIP penandatangan serta "
    "penyelenggara.",
    "Unggah <b>Flyer / Poster</b> (PNG/JPG/WEBP) bila ada; flyer tampil di halaman absensi.",
    "Centang <b>Tampil di halaman publik</b> agar kegiatan muncul di halaman depan pada hari H dan sehari "
    "sebelumnya, lalu klik <b>Simpan Kegiatan</b>.",
])
gambar("03-buat-kegiatan", "Form pembuatan kegiatan")
h2("Detail kegiatan")
p("Halaman detail adalah pusat pengelolaan satu kegiatan. Di bagian atas tampil kategori, status, judul, waktu, "
  "dan tempat, diikuti tombol <b>Form absensi</b>, <b>Notulen</b>, <b>Surat pengantar</b>, <b>Ubah</b>, dan "
  "<b>Terbitkan sertifikat</b> (muncul setelah kegiatan selesai). Ringkasan <b>Terdaftar</b>, <b>Hadir</b>, "
  "dan <b>Total JP</b> tampil di bawahnya.")
gambar("04-detail-kegiatan", "Detail kegiatan: peserta, kehadiran, dan kode presensi")
h2("Menambah peserta dan mencatat kehadiran")
butir([
    "<b>Impor Excel</b>: klik <b>Unduh templat</b>, isi daftar peserta, pilih berkasnya, lalu klik "
    "<b>Impor Excel</b>.",
    "<b>Tambah satu peserta</b>: ketik email atau NIP akun peserta, centang <b>Tandai hadir</b> bila perlu, "
    "lalu klik <b>Tambah</b>.",
    "<b>Ubah kehadiran</b>: klik tombol di kolom Kehadiran untuk beralih antara <b>Hadir</b> dan <b>Belum</b>. "
    "Tombol terkunci setelah sertifikat peserta terbit.",
    "<b>Cari peserta</b> berdasarkan nama, NIP, atau instansi. Asal pendaftaran tercatat di bawah nama: daftar "
    "sendiri, absensi publik, impor Excel, atau manual.",
    "Kolom <b>Sertifikat</b> menampilkan nomor sertifikat dan tautan <b>Kirim notifikasi</b> untuk mengirim "
    "ulang email pemberitahuan.",
])
h2("Kode presensi dan QR")
p("Kartu <b>Kode presensi</b> berisi kode enam karakter dan QR kegiatan. Bagikan salah satunya kepada peserta.")
butir([
    "Klik tombol <b>salin</b> di samping kode untuk menyalin kode ke clipboard, lalu tempel di pesan atau "
    "grup peserta.",
    "Klik QR untuk membuka ukuran penuh, misalnya untuk ditampilkan di layar ruang rapat. QR membuka form absensi "
    "dengan kode sudah terisi.",
    "<b>Buka halaman absensi</b> membuka form absensi publik kegiatan ini.",
    "<b>Buat kode baru</b> mengganti kode dan QR, misalnya bila kode lama tersebar di luar peserta.",
])
gambar("05b-kode-presensi", "Kartu kode presensi dengan tombol salin dan QR", lebar=8.5 * cm)
h2("Materi, jam pelajaran, dan kehadiran")
p("Untuk kategori ber-JP (Diklat, Bimtek, Seminar, Webinar, Workshop, Sosialisasi), tambahkan materi beserta "
  "narasumber dan jumlah JP di kartu <b>Materi &amp; jam pelajaran</b>; totalnya dihitung otomatis dan dicetak "
  "pada sertifikat. Kartu <b>Kehadiran</b> menampilkan persentase hadir dan satu titik untuk setiap peserta.")
gambar("05-detail-kegiatan-bawah", "Materi dan jam pelajaran, kehadiran, dan hapus kegiatan")
h2("Menerbitkan sertifikat")
p("Sertifikat terbit otomatis bagi peserta yang hadir setelah kegiatan selesai. Panitia juga dapat menekan "
  "<b>Terbitkan sertifikat</b> di detail kegiatan untuk menerbitkan semuanya sekaligus. Nomor sertifikat "
  "mengikuti formula di <b>Pengaturan → Penomoran Surat</b>.")
catatan("Kegiatan hanya bisa dihapus selama belum ada sertifikat yang terbit.")

h2("Quick Absen")
p("<b>Quick Absen</b> membuat halaman absensi lewat lima pertanyaan singkat, cocok untuk rapat mendadak:")
langkah([
    "Nama kegiatan.",
    "Kategori dan mode pelaksanaan.",
    "Waktu mulai dan selesai.",
    "Tempat, dengan catatan singkat bila perlu.",
    "Kode absensi dan pilihan tampil di halaman publik.",
])
p("Kegiatan langsung tersimpan di Kelola Kegiatan lengkap dengan kode dan QR absensi.")
gambar("06-quick-absen", "Quick Absen: membuat halaman absensi dalam lima langkah")

h2("Surat Pengantar")
p("Menu <b>Surat Pengantar</b> menyusun surat pengantar akumulasi sertifikat dalam format DOCX yang siap "
  "diunggah ke Srikandi, dengan penomoran sesuai Tata Naskah Dinas.")
gambar("07-surat-daftar", "Daftar surat pengantar")
langkah([
    "Buka detail kegiatan, lalu klik <b>Surat pengantar</b>.",
    "Pilih cara membuat: <b>Buat online</b> (format naskah dinas dan lampiran daftar sertifikat) atau "
    "<b>Unggah templat Word</b> sesuai format Srikandi instansi.",
    "Isi tanggal surat, sifat, kode klasifikasi, hal, tujuan, keterangan, penandatangan, dan tembusan.",
    "Pilih penomoran: <b>Otomatis oleh Srikandi</b>, <b>Nomor dari aplikasi</b>, atau <b>Nomor manual</b>.",
    "Klik <b>Buat Surat Pengantar</b>, lalu unduh DOCX-nya.",
])
gambar("08-surat-buat", "Form pembuatan surat pengantar sertifikat")

h2("Notulen Rapat")
p("Menu <b>Notulen Rapat</b> membuat notulen dengan format baku. Klik <b>Notulen Baru</b>, isi data rapat dan "
  "kaitkan dengan kegiatan bila ada.")
butir([
    "Klik mikrofon untuk <b>merekam</b>; ucapan diketik otomatis menjadi transkrip. Transkrip TXT/VTT/SRT juga "
    "bisa diimpor.",
    "<b>Masukkan ke Notulen</b> merapikan transkrip ke bahasa tulis resmi dan mengisinya ke kolom notulen.",
    "Klik isian mana pun di format notulen untuk mengubahnya langsung; perubahan tersimpan otomatis.",
    "Gunakan <b>Cetak</b> atau <b>Unduh DOCX</b> untuk hasil akhir.",
])
catatan("Perbaikan bahasa diproses di server instansi sendiri dan tidak dikirim ke layanan AI eksternal.")
gambar("09-notulen-daftar", "Daftar notulen rapat")
gambar("10-notulen-buat", "Penyusunan notulen: data rapat, rekaman, dan format notulen")

h2("Template Desain Sertifikat")
p("Menu <b>Template Desain</b> mengelola desain sertifikat: buka desainer, pratinjau PDF, duplikat, ganti "
  "nama, hapus, atau <b>Jadikan default</b>. Kegiatan tanpa desain sendiri memakai desain default.")
gambar("11-template-desain", "Daftar template desain sertifikat")
p("Di desainer, pilih template siap pakai atau kanvas kosong, lalu tambahkan teks, elemen, gambar unggahan, dan "
  "latar. Teks yang memuat penanda seperti <b>{nama}</b> dan <b>{kegiatan}</b> diisi otomatis untuk setiap "
  "peserta. Klik <b>Data contoh</b> untuk melihat hasilnya, lalu <b>Simpan</b>.")
gambar("12-desainer", "Desainer sertifikat")

h2("Sertifikat Massal")
p("Menu <b>Sertifikat Massal</b> menerbitkan banyak sertifikat sekaligus dari berkas Excel, misalnya untuk "
  "kegiatan yang datanya tidak tercatat di SIMA.")
langkah([
    "Klik <b>Buat Batch</b>, lalu <b>Unduh Templat Excel</b>.",
    "Isi Excel. Kolom yang dikenali: Nama (wajib), NIP, Jabatan, Instansi, Email, Judul Kegiatan, Kategori, "
    "Tanggal, Tempat, JP, dan Materi (dipisah titik koma).",
    "Isi data batch dan pilih desain sertifikat. Nilai bawaan dipakai untuk kolom Excel yang kosong.",
    "Unggah berkas (maksimal 10 MB dan 5.000 baris), lalu klik <b>Proses &amp; Terbitkan</b>.",
    "Unduh sertifikat satu per satu atau sekaligus dalam ZIP.",
])
gambar("13-massal-daftar", "Daftar batch sertifikat massal")
gambar("14-massal-buat", "Form pembuatan batch sertifikat massal")

# =====================================================================
#   5. PENGATURAN
# =====================================================================
h1("Pengaturan (administrator)", "Bab 5")
h2("Pengaturan Aplikasi")
butir([
    "<b>Nama &amp; identitas</b>: nama aplikasi, logo instansi, nama instansi, unit kerja, alamat kop surat, dan "
    "kota penerbitan.",
    "<b>Halaman publik</b>: tampilkan agenda dan pilih tampilan Bawaan, Acara, atau Ringkas.",
    "<b>Tema &amp; warna</b>: warna aksen aplikasi. Mode terang/gelap dipilih tiap pengguna lewat tombol di toolbar.",
    "<b>Masuk dengan Google</b>: Client ID, Client Secret, batas domain email, dan pembuatan akun peserta otomatis.",
    "<b>Notifikasi email</b>: server SMTP untuk mengirim kata sandi akun dan pemberitahuan sertifikat.",
])
gambar("15-pengaturan-aplikasi", "Pengaturan aplikasi")
h2("Penomoran Surat")
p("Atur formula nomor sertifikat dan surat pengantar sesuai Tata Naskah Dinas, misalnya "
  "<b>SF.27/UMUM/DIK.1.1/B/11/2026</b>.")
tabel([
    ["Parameter", "Arti"],
    ["{J}", "Kode jenis naskah: SF untuk sertifikat, SP untuk surat pengantar"],
    ["{N}", "Nomor urut, direset setiap tahun"],
    ["{JAB}", "Kode jabatan atau unit kerja"],
    ["{UP}", "Kode unit pengolah (boleh kosong)"],
    ["{K}", "Klasifikasi arsip"],
    ["{B}", "Klasifikasi keamanan: B, T, R, atau SR"],
    ["{BL} {MM} {M} {Y}", "Bulan angka, bulan dua digit, bulan romawi, dan tahun"],
    ["{S}", "Urutan peserta dalam kegiatan (sertifikat)"],
], [3.6 * cm, LEBAR_ISI - 3.6 * cm])
gambar("16-penomoran", "Pengaturan penomoran surat")
h2("Pengguna")
p("Menu <b>Pengguna</b> menampilkan seluruh akun beserta peran dan status aktivasi. Gunakan tombol di kolom aksi "
  "untuk <b>Reset</b> kata sandi atau mengubah peran (jadikan admin, panitia, atau peserta).")
gambar("17-pengguna", "Pengelolaan pengguna")

# =====================================================================
#   6. TANYA JAWAB
# =====================================================================
h1("Tanya jawab", "Bab 6")
tanya = [
    ("Peserta tidak bisa membuka form absensi.",
     "Form hanya dibuka 30 menit sebelum mulai sampai 60 menit setelah kegiatan selesai. Periksa waktu kegiatan "
     "di menu Ubah."),
    ("Kode absensi dianggap salah.",
     "Pastikan peserta memakai kode terbaru. Bila panitia menekan Buat kode baru, kode dan QR lama tidak berlaku."),
    ("Sertifikat peserta belum terbit.",
     "Sertifikat terbit setelah kegiatan selesai dan hanya untuk peserta berstatus Hadir. Panitia dapat menekan "
     "Terbitkan sertifikat di detail kegiatan."),
    ("Nama di sertifikat salah ketik.",
     "Peserta memperbaiki nama di Profil sebelum sertifikat terbit. Setelah terbit, hubungi panitia."),
    ("Sertifikat peserta tersebar di beberapa akun.",
     "Gunakan email dan NIP yang sama setiap kali absen, lalu aktifkan akun lewat Aktivasi akun."),
    ("Ingin mengunduh petunjuk ini lagi.",
     "Klik ikon buku di toolbar, lalu pilih Petunjuk penggunaan (PDF)."),
]
for t, j in tanya:
    isi.append(KeepTogether([Paragraph(t, ParagraphStyle("q", parent=gaya["isi"], fontName="Figtree-SemiBold",
                                                         spaceAfter=2)),
                             Paragraph(j, gaya["isi"]), Spacer(1, 4)]))
gambar("29-menu-petunjuk", "Menu Petunjuk di toolbar untuk membuka dokumen ini", potong_bawah=0.35)


def buat():
    KELUAR.parent.mkdir(parents=True, exist_ok=True)
    dok = Dok(str(KELUAR))
    try:
        dok.multiBuild(isi)
    finally:
        shutil.rmtree(SEMENTARA, ignore_errors=True)
    print(f"Selesai: {KELUAR}  ({KELUAR.stat().st_size / 1024:.0f} KB, {nomor_gambar[0]} gambar)")


if __name__ == "__main__":
    buat()
