# Sistem Agenda & Sertifikat (SIMA)

Aplikasi web (Python · Flask) untuk **agenda kegiatan, presensi, dan sertifikat otomatis** yang dapat dipakai oleh
kementerian, lembaga, daerah, atau organisasi mana pun. Tidak ada identitas instansi yang ditanamkan di dalam kode:
nama, logo, alamat, kode penomoran, dan penandatangan semuanya diatur dari menu **Pengaturan**.

Berjalan offline setelah dipasang, dengan database SQLite bawaan.

## Memasang (Windows)

1. Klik dua kali **`setup.bat`** (sekali saja). Lingkungan Python dan paket dipasang, lalu database dibuat.
2. Klik dua kali **`jalankan.bat`**, lalu buka <http://localhost:5000>.
3. Buat akun administrator:
   ```
   .venv\Scripts\python -m flask --app sima buat-admin email@instansi.go.id "Nama Admin"
   ```
4. Masuk, lalu isi **Pengaturan → Aplikasi** (nama, logo, instansi, kota) dan **Pengaturan → Penomoran**
   sesuai Tata Naskah Dinas instansi Anda.

Kebutuhan: Python 3.10+ (diuji dengan 3.12).

## Yang bisa diatur tanpa mengubah kode

| Bagian | Tempat | Keterangan |
|---|---|---|
| Nama aplikasi & instansi | Pengaturan → Aplikasi | Tampil di sidebar, halaman publik, dan sertifikat |
| **Logo instansi** | Pengaturan → Aplikasi | PNG/JPG. Tampil di sidebar, halaman publik, dan kop sertifikat/surat. Tanpa unggahan, dipakai logo bawaan netral |
| Penomoran naskah | Pengaturan → Penomoran | Formula, kode jabatan, unit pengolah, klasifikasi arsip, kode keamanan |
| Desain sertifikat | Desainer | Kanvas visual, 22 font, placeholder data otomatis |
| Notifikasi email | Pengaturan → Aplikasi | SMTP dapat diisi lewat menu atau variabel lingkungan |
| Tampilan halaman publik | Pengaturan → Aplikasi | Pilihan tampilan: **Bawaan**, **Acara** (kartu agenda + ilustrasi), **Ringkas** (hanya agenda) |
| **Mode tampilan** | Pengaturan → Aplikasi | **Terang** atau **Gelap**, bergaya SB Admin 2. Berlaku untuk halaman admin, publik, autentikasi, dan formulir absensi |
| **Warna aksen** | Pengaturan → Aplikasi | **Biru (#4e73df, bawaan)**, Netral, Hijau, Teal, Ungu, Oranye, Merah. Satu warna dipakai tombol, sidebar, kalender, banner publik, dan kartu secara konsisten |

## Dashboard, absensi, dan tema

- **Satu pintu dashboard:** `/dashboard` menampilkan isi berbeda menurut peran. Administrator melihat panel
  pengelolaan (statistik, kalender, agenda berlangsung, grafik kategori, dan tombol **Tambah Kegiatan Baru**),
  sedangkan peserta melihat ringkasan kehadiran, sertifikat terbaru, riwayat, dan agenda mendatang.
  Alamat lama `/dashboard-saya` tetap ada dan otomatis dialihkan ke `/dashboard`.
- **Absensi mandiri:** tautan absensi (`/hadir/<kode>`) tampil sebagai halaman tersendiri tanpa header dan footer
  situs, hanya dengan tombol **Kembali**. Halaman ini mengikuti tema dan warna aksen yang dipilih.
- **Tema:** mode terang/gelap dan warna aksen diatur sekali di **Pengaturan → Aplikasi**, lalu dipakai seluruh
  halaman. Nilai yang tidak dikenal otomatis kembali ke `terang` dan `biru`. Tab lain yang sedang dibuka ikut
  segar setelah tema disimpan.
- **Dashboard berwarna:** sambutan bergelombang dengan foto/ruang rapat resmi instansi
  (`static/img/rapat-resmi.png`), empat kartu statistik dengan aksen biru/ungu/hijau/teal, dan grafik
  kategori berwarna. Warna kartu dan grafik diambil dari palet tema, jadi tetap selaras bila aksen diubah.
- **Dashboard gaya CRM:** empat kartu statistik penuh warna, grafik "Tampilan Bulanan", umpan aktivitas,
  tiga kartu metrik dengan grafik mini, tabel kegiatan terbaru, dan timeline pembaruan — semuanya memakai
  data nyata aplikasi (bukan angka contoh). Gaya ini diadaptasi dari dashboard CRM Adminty; panel chat
  dan data demo tidak dipakai karena tidak relevan untuk layanan sertifikat.
- **Dashboard 3D interaktif:** kartu "Peta Kegiatan 3D" memakai three.js yang dibundel lokal
  (`static/vendor/three/three.min.js`) — bisa diputar dengan geser, batang bisa disorot dan diklik untuk
  detail, serta mengikuti warna tema. Otomatis diam bila pengguna memilih "kurangi gerakan".

## Penomoran

Formula bawaan `{J}.{N}/{JAB}/{UP}/{K}/{B}/{BL}/{Y}` dengan contoh `SF.27/UMUM/DIK.1.1/B/11/2026`.
Setiap instansi wajib menyesuaikan formula, kode, dan klasifikasi arsip dengan **Tata Naskah Dinas dan
Klasifikasi Arsip masing-masing**. Nilai bawaan hanyalah contoh, bukan standar resmi Srikandi.

## Fitur utama

- Agenda kegiatan dengan kategori, materi, dan jam pelajaran (JP), termasuk tampilan kalender.
- Presensi peserta dengan kode absensi, tanpa perlu login, pada halaman absensi mandiri.
- Dashboard tunggal dengan tampilan terpisah untuk administrator dan peserta; topbar admin memuat pencarian
  kegiatan yang benar-benar berfungsi dan tombol layar penuh.
- Sertifikat otomatis bagi peserta hadir setelah kegiatan selesai, dengan nomor dan kode verifikasi QR.
- Halaman verifikasi publik untuk setiap sertifikat.
- Sertifikat massal dari Excel, hingga 5.000 baris per batch, dengan unduhan ZIP.
- Surat pengantar dalam format DOCX, dengan dua mode nomor: otomatis di Srikandi atau nomor aplikasi.

## Catatan untuk pemasangan lintas instansi

- **Data pribadi:** peserta menyimpan nama, NIP, dan email. Pastikan pemasangan sesuai ketentuan pelindungan data pribadi yang berlaku.
- **Sampel data:** `seed` membuat data contoh (nama, instansi, penandatangan). Hapus atau ganti data tersebut sebelum dipakai secara resmi.
- **Gambar & ilustrasi:** halaman absensi memakai flyer raster `static/img/flyer-rapat.png` pada kartu
  informasi kegiatan, tepat di bawah keterangan jam pelajaran; formulirnya memakai lebar penuh. Banner
  dashboard dan halaman masuk memakai `static/img/rapat-resmi.png`. Halaman publik masih memakai
  ilustrasi vektor netral (`static/img/agenda-vektor.svg` dan komponen `_vektor.html`). Ganti berkas-berkas
  tersebut dengan asli instansi Anda bila tersedia.
- **Font:** Figtree (SIL OFL) dan font Windows dipakai sesuai lisensinya masing-masing.

## Struktur singkat

```
sima/            paket aplikasi (rute, model, PDF, DOCX, desainer)
sima/logo.py     logo instansi (unggahan atau bawaan)
sima/desain_bawaan/  desain sertifikat bawaan yang netral
instance/        data runtime: database, desain, sertifikat, logo (jangan dibagikan)
run.py           server produksi (Waitress)
```

## Pembaruan tampilan & fitur (November 2026)

- **Tampilan "Resmi" (navy–emas)** gaya aplikasi Pusdiklat kementerian: kartu datar, font 15px, tombol min. 40px,
  sidebar navy dengan penanda emas. Dashboard admin diringkas tanpa grafik 3D/CRM. Gaya ada di `static/css/resmi.css`.
- **Mode terang/gelap** kini tombol <i>bulan/matahari</i> di toolbar kanan atas (admin, publik, masuk, absensi),
  disimpan per perangkat. Pilihan mode di Pengaturan dihapus; warna aksen tetap di Pengaturan → Aplikasi.
- **Tombol Masuk** di halaman publik berada di pojok kanan atas.
- **Flyer kegiatan:** unggah poster/flyer webinar di form Tambah/Ubah Kegiatan; tampil di halaman absensi (`/hadir/<id>`).
- **Notulen Rapat format baku** (menu Admin → Notulen Rapat), mengikuti berkas FORMAT NOTULEN RAPAT instansi
  (`sima/format_notulen/notulen_baku.docx`): kolom Nomor Undangan/Tanggal, Tanggal/Waktu, Tempat, Agenda, Notulis,
  Peserta Rapat, Pembukaan, Pembahasan, Kesimpulan/Penutup, dan tanda tangan notulis. Semua kolom dapat disunting
  langsung di halaman dan tersimpan otomatis. Rekaman rapat diubah menjadi teks oleh pengenal suara peramban
  (Chrome/Edge), lalu **dirapikan ke bahasa Indonesia baku oleh modul `sima/bahasa.py`** — kamus ragam cakapan,
  ejaan KBBI, angka/jam/rupiah, kapitalisasi, kata ulang, dan pemilahan Pembukaan/Pembahasan/Kesimpulan — yang
  berjalan di server sendiri tanpa AI eksternal. Kamus dapat diperluas langsung di berkas tersebut. Cetak dan DOCX
  memakai format asli; logo instansi dari Pengaturan otomatis menggantikan logo kiri format.
- **Masuk dengan Google** (`sima/google.py`): aktifkan di Pengaturan → Aplikasi → *Masuk dengan Google* dengan
  Client ID & Secret dari Google Cloud Console (jenis *Web application*; daftarkan URI pengalihan yang ditampilkan,
  default `/masuk/google/callback`). Opsi: batasi domain email (mis. `instansi.go.id`) dan buat akun peserta otomatis
  untuk email baru. Akun tamu dari absensi yang masuk via Google langsung aktif. Tanpa paket tambahan; kredensial
  juga dapat diisi lewat `SIMA_GOOGLE_CLIENT_ID` / `SIMA_GOOGLE_CLIENT_SECRET`.
- **Database PostgreSQL** (Vercel + Neon): bila `DATABASE_URL` / `POSTGRES_URL` / `SIMA_DATABASE_URL` diisi, aplikasi
  memakai PostgreSQL (driver `pg8000`); tanpa itu tetap SQLite lokal. Berkas unggahan (desain, logo, flyer, font,
  surat, rekaman notulen) ikut disimpan di tabel `berkas` dan dipulihkan otomatis setiap instance serverless menyala
  (`sima/penyimpanan.py`). Salin data SQLite lokal ke Postgres:
  `.venv\Scripts\python -m flask --app sima salin-ke-postgres "postgresql://…" [--timpa]`.
