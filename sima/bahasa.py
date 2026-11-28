"""Perbaikan bahasa Indonesia baku untuk notulen — berjalan sepenuhnya di server (tanpa AI eksternal).

Transkrip dari pengenal suara biasanya berupa bahasa lisan: tanpa tanda baca, penuh kata pengisi
("eh", "apa namanya"), ragam cakapan ("nggak", "udah", "gimana"), angka diucapkan ("tanggal lima"),
dan ejaan tidak baku ("praktek", "dirubah"). Modul ini menerapkan serangkaian aturan berbasis
kamus dan pola sesuai kaidah PUEBI/KBBI untuk mengubahnya menjadi bahasa tulis resmi, lalu
memilah kalimat ke bagian notulen (Pembukaan, Pembahasan, Kesimpulan/Penutup).

Semua aturan deterministik dan dapat diperluas dengan menambah entri pada kamus di bawah.
"""
from __future__ import annotations

import re
from datetime import datetime

# ----------------------------------------------------------------------
#  Kamus
# ----------------------------------------------------------------------
# Kata/ungkapan pengisi lisan yang dibuang.
PENGISI = [
    "apa namanya", "apa ya", "gimana ya", "bagaimana ya", "ya kan", "kan gitu", "gitu ya", "seperti itu ya",
    "eh", "ehm", "em", "emm", "hmm", "hm", "anu", "sih", "deh", "dong", "lho", "loh", "kok", "nah", "yah",
    "nih", "tuh", "toh", "lah", "kek", "wah", "aduh", "oh", "ah",
]
# Kata di awal kalimat yang hanya berfungsi sebagai jeda lisan.
PEMBUKA_LISAN = ["oke", "ok", "okay", "baik", "baiklah", "jadi", "nah", "ya", "terus", "trus", "lalu ya", "begini", "kemudian", "selanjutnya", "lalu", "cukup"]

# Ragam cakapan / singkatan → bentuk baku.
BAKU = {
    "gak": "tidak", "ga": "tidak", "nggak": "tidak", "ngga": "tidak", "enggak": "tidak", "engga": "tidak",
    "ndak": "tidak", "tak": "tidak", "kagak": "tidak",
    "udah": "sudah", "udh": "sudah", "dah": "sudah", "blm": "belum", "belom": "belum",
    "aja": "saja", "doang": "saja", "cuma": "hanya", "cuman": "hanya",
    "gimana": "bagaimana", "gmn": "bagaimana", "kenapa": "mengapa", "napa": "mengapa",
    "kayak": "seperti", "kaya": "seperti", "kayaknya": "sepertinya", "kek": "seperti",
    "gitu": "begitu", "gini": "begini", "segitu": "sebanyak itu", "segini": "sebanyak ini",
    "bikin": "membuat", "dibikin": "dibuat", "dikasih": "diberikan", "ngasih": "memberikan",
    "pake": "menggunakan", "dipake": "digunakan", "kasih tahu": "memberi tahu", "dikasih tahu": "diberi tahu",
    "tapi": "tetapi", "tp": "tetapi", "soalnya": "karena", "makanya": "oleh karena itu",
    "trus": "kemudian", "terus": "kemudian", "abis": "setelah", "habis itu": "setelah itu", "abis itu": "setelah itu",
    "emang": "memang", "mau": "akan", "pengen": "ingin", "pingin": "ingin", "pengin": "ingin",
    "tau": "tahu", "ngerti": "mengerti", "dapet": "mendapat", "dapat": "dapat", "liat": "lihat", "ngeliat": "melihat",
    "ketemu": "bertemu", "nyampe": "sampai", "sampe": "sampai", "nyampein": "menyampaikan",
    "ngomong": "berbicara", "ngobrol": "berdiskusi", "ngurus": "mengurus", "ngecek": "memeriksa", "dicek": "diperiksa",
    "cek": "periksa", "ngirim": "mengirim", "dikirimin": "dikirimkan", "kirimin": "kirimkan",
    "ngajuin": "mengajukan", "diajuin": "diajukan", "nyiapin": "menyiapkan", "disiapin": "disiapkan",
    "nanya": "bertanya", "nanyain": "menanyakan", "ngebahas": "membahas", "bahas": "membahas",
    "ngumpulin": "mengumpulkan", "dikumpulin": "dikumpulkan", "kumpulin": "kumpulkan",
    "nyelesaiin": "menyelesaikan", "diselesaiin": "diselesaikan", "beresin": "selesaikan", "beres": "selesai",
    "bener": "benar", "pas": "tepat", "banyakan": "lebih banyak", "gede": "besar", "dikit": "sedikit",
    "makasih": "terima kasih", "trims": "terima kasih", "thanks": "terima kasih",
    "ok": "baik", "oke": "baik", "okay": "baik", "sip": "baik",
    "yg": "yang", "dgn": "dengan", "dg": "dengan", "utk": "untuk", "krn": "karena", "karna": "karena",
    "tsb": "tersebut", "sdh": "sudah", "tdk": "tidak", "jg": "juga", "sy": "saya", "kmi": "kami",
    "tgl": "tanggal", "thn": "tahun", "bln": "bulan", "spt": "seperti", "pd": "pada", "dr": "dari", "sbg": "sebagai",
    "kalo": "apabila", "klo": "apabila", "kalau": "apabila", "misalnya": "misalnya", "contohnya": "misalnya",
    "sama sama": "bersama-sama", "sama-sama": "bersama-sama", "sama": "dengan", "barengan": "bersamaan", "bareng": "bersama",
    "bisa": "dapat", "nggak bisa": "tidak dapat", "gak bisa": "tidak dapat",
    "kemarin": "kemarin", "kemaren": "kemarin", "besok": "besok", "nanti": "nanti",
    "dll": "dan lain-lain", "dsb": "dan sebagainya", "dst": "dan seterusnya",
}
# Ejaan tidak baku (KBBI) → baku.
EJAAN = {
    "praktek": "praktik", "analisa": "analisis", "menganalisa": "menganalisis", "resiko": "risiko", "ijin": "izin",
    "perijinan": "perizinan", "nasehat": "nasihat", "apotik": "apotek", "sistim": "sistem", "kwalitas": "kualitas",
    "kwantitas": "kuantitas", "merubah": "mengubah", "rubah": "ubah", "dirubah": "diubah", "perubah": "pengubah",
    "aktifitas": "aktivitas", "kreatifitas": "kreativitas", "efektifitas": "efektivitas", "produktifitas": "produktivitas",
    "sensitifitas": "sensitivitas", "jaman": "zaman", "hutang": "utang", "himbau": "imbau", "menghimbau": "mengimbau",
    "himbauan": "imbauan", "silahkan": "silakan", "sekedar": "sekadar", "antri": "antre", "nopember": "November",
    "pebruari": "Februari", "propinsi": "provinsi", "obyek": "objek", "subyek": "subjek", "tehnik": "teknik",
    "tehnis": "teknis", "frekwensi": "frekuensi", "kwitansi": "kuitansi", "jadual": "jadwal", "karir": "karier",
    "ambulan": "ambulans", "legalisir": "legalisasi", "standarisasi": "standardisasi", "mempengaruhi": "memengaruhi",
    "mentaati": "menaati", "mensukseskan": "menyukseskan", "menterjemahkan": "menerjemahkan", "pengrusakan": "perusakan",
    "trampil": "terampil", "ketrampilan": "keterampilan", "kadaluarsa": "kedaluwarsa", "kadaluwarsa": "kedaluwarsa",
    "nampak": "tampak", "nampaknya": "tampaknya", "rejeki": "rezeki", "do'a": "doa", "sholat": "salat",
    "terlanjur": "telanjur", "ketinggalan": "tertinggal", "familiar": "familier", "fikir": "pikir", "berfikir": "berpikir",
    "faham": "paham", "memfasilitasi": "memfasilitasi", "atlit": "atlet", "konkrit": "konkret", "metoda": "metode",
    "mengkoordinasikan": "mengoordinasikan", "mengkonfirmasi": "mengonfirmasi", "dikordinasikan": "dikoordinasikan",
    "kordinasi": "koordinasi", "koordinir": "koordinasi", "dikoordinir": "dikoordinasikan", "mengkoordinir": "mengoordinasikan",
    "merekomendasikan": "merekomendasikan", "rekomendasi": "rekomendasi", "manajemen": "manajemen", "managemen": "manajemen",
    "menejemen": "manajemen", "imel": "email", "e-mail": "email", "website": "laman", "web": "laman", "online": "daring",
    "offline": "luring", "meeting": "rapat", "zoom meeting": "rapat daring Zoom", "deadline": "tenggat",
    "follow up": "tindak lanjut", "di follow up": "ditindaklanjuti", "difollow up": "ditindaklanjuti", "update": "pembaruan",
    "upload": "unggah", "diupload": "diunggah", "download": "unduh", "didownload": "diunduh", "share": "bagikan",
    "dishare": "dibagikan", "list": "daftar", "draft": "draf", "draf": "draf", "budget": "anggaran", "schedule": "jadwal",
    "briefing": "pengarahan", "feedback": "umpan balik", "progress": "kemajuan", "progres": "kemajuan", "event": "acara",
    "fix": "pasti", "narasumbernya": "narasumber", "urgent": "mendesak", "target": "sasaran", "team": "tim", "staff": "staf", "standart": "standar",
}
# Kata yang ditulis kapital.
KAPITAL = {
    "senin": "Senin", "selasa": "Selasa", "rabu": "Rabu", "kamis": "Kamis", "jumat": "Jumat", "jum'at": "Jumat",
    "sabtu": "Sabtu", "hari minggu": "hari Minggu", "januari": "Januari", "februari": "Februari", "maret": "Maret",
    "april": "April", "mei": "Mei", "juni": "Juni", "juli": "Juli", "agustus": "Agustus", "september": "September",
    "oktober": "Oktober", "november": "November", "desember": "Desember", "indonesia": "Indonesia",
    "bapak": "Bapak", "ibu": "Ibu", "saudara": "Saudara", "saudari": "Saudari", "tuhan": "Tuhan", "allah": "Allah",
    "zoom": "Zoom", "whatsapp": "WhatsApp", "excel": "Excel", "word": "Word", "google": "Google",
    "wib": "WIB", "wita": "WITA", "wit": "WIT",
}
AKRONIM = {"apbn", "apbd", "dipa", "rkakl", "rka", "sk", "sop", "asn", "pns", "pppk", "opd", "upt", "uptd", "bpk", "bpkp",
           "kpk", "nip", "ppk", "pptk", "spj", "lpj", "rab", "tor", "kak", "sppd", "spt", "ttd", "ri", "nkri", "bkn", "lan",
           "ppn", "pph", "sdm", "tik", "pdf", "atk", "lkpp", "dpr", "dprd", "kemenkeu", "renstra", "renja", "iku", "lakip",
           "sakip", "rb", "zi", "wbk", "wbbm", "spip", "pnbp", "jp", "bimtek", "diklat", "pusdiklat", "ppid", "mou", "pks",
           "ba", "bast", "hps", "lpse", "rup", "sirup", "spm", "sp2d", "spp", "ls", "gu", "tu", "up"}
AKRONIM_TAMPIL = {"bimtek": "Bimtek", "diklat": "Diklat", "pusdiklat": "Pusdiklat", "kemenkeu": "Kemenkeu",
                  "renstra": "Renstra", "renja": "Renja", "sirup": "SiRUP"}
JABATAN = ["kepala", "ketua", "wakil", "sekretaris", "direktur", "deputi", "asisten", "menteri", "kabag", "kasubbag",
           "kabid", "kasi", "kasubdit", "pusat", "bidang", "bagian", "subbagian", "seksi", "sekretariat", "umum",
           "keuangan", "kepegawaian", "perencanaan", "jenderal", "badan", "dinas", "balai", "biro", "inspektur",
           "pelaksana", "panitia", "pejabat", "pembuat", "komitmen", "bendahara"]
# Kata tugas: bila terulang berurutan ("yang yang") cukup ditulis sekali.
KATA_TUGAS = {"yang", "dan", "di", "ke", "dari", "ini", "itu", "untuk", "dengan", "saya", "kita", "kami", "akan", "sudah",
              "tidak", "adalah", "pada", "ada", "juga", "dapat", "karena", "jadi", "atau", "dalam", "oleh", "bahwa",
              "agar", "supaya", "tetapi", "namun", "maka", "sebagai", "telah", "masih", "harus", "perlu", "the", "kemudian",
              "selanjutnya", "baik", "ya", "sangat", "lebih", "sebelum", "setelah", "apabila", "jika", "seperti", "begitu"}

# ----------------------------------------------------------------------
#  Angka terucap → angka tulis
# ----------------------------------------------------------------------
_SATUAN = {"nol": 0, "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7,
           "delapan": 8, "sembilan": 9, "sepuluh": 10, "sebelas": 11, "seratus": 100, "seribu": 1000,
           "sejuta": 10**6}
_PENGALI = {"belas", "puluh", "ratus", "ribu", "juta", "miliar", "triliun"}
_KATA_ANGKA = set(_SATUAN) | _PENGALI
_KONTEKS_ANGKA = {"tanggal", "pukul", "jam", "nomor", "no", "tahun", "pasal", "ayat", "lantai", "ruang", "bab", "angka",
                  "sebanyak", "sejumlah", "rp", "rupiah", "persen", "halaman", "lampiran", "angkatan", "kelas", "gelombang",
                  "periode", "termin", "tahap", "paket", "jilid", "butir", "poin", "nilai", "skor", "lewat"}


def _nilai_angka(kata: list[str]) -> int | None:
    if not kata or kata[0] in _PENGALI:
        return None
    total, kini, ratus = 0, 0, 0
    for k in kata:
        if k in _SATUAN:
            v = _SATUAN[k]
            if v == 100:
                ratus += 100
            elif v >= 1000:
                total += (ratus + kini or 1) * v if (ratus or kini) else v
                ratus = kini = 0
            else:
                if kini and kini % 10 and v < 10:
                    return None  # "dua tiga" bukan satu bilangan
                kini += v
        elif k == "belas":
            if not 0 < kini < 10:
                return None
            kini += 10
        elif k == "puluh":
            if not 0 < kini < 10:
                return None
            kini *= 10
        elif k == "ratus":
            if not 0 < kini < 10:
                return None
            ratus, kini = ratus + kini * 100, 0
        elif k in ("ribu", "juta", "miliar", "triliun"):
            kali = {"ribu": 1000, "juta": 10**6, "miliar": 10**9, "triliun": 10**12}[k]
            total += ((ratus + kini) or 1) * kali
            ratus = kini = 0
        else:
            return None
    return total + ratus + kini


def _format_ribuan(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _ambil_bilangan(kata: list[str], i: int, maks: int | None = None) -> tuple[int | None, int]:
    """Bilangan terpanjang mulai indeks i (opsional ≤ maks). Kembalikan (nilai, indeks sesudahnya)."""
    j = i
    while j < len(kata) and kata[j] in _KATA_ANGKA:
        j += 1
    for akhir in range(j, i, -1):
        v = _nilai_angka(kata[i:akhir])
        if v is not None and (maks is None or v <= maks):
            return v, akhir
    return None, i


def _angka(teks: str) -> str:
    asli = teks.split()
    kata = [w.lower().strip(",.") for w in asli]
    hasil: list[str] = []
    i = 0
    while i < len(asli):
        w = kata[i]
        sebelum = kata[i - 1] if i else ""
        if w == "setengah" and i + 1 < len(kata) and sebelum in ("pukul", "jam"):
            jam, j = _ambil_bilangan(kata, i + 1, 24)
            if jam:
                if hasil and hasil[-1].lower() == "jam":
                    hasil[-1] = "pukul"
                hasil.append(f"{(jam - 1) % 24:02d}.30")
                i = j
                continue
        if w in _KATA_ANGKA:
            if sebelum in ("pukul", "jam"):
                jam, j = _ambil_bilangan(kata, i, 24)
                if jam is not None:
                    menit = 0
                    k = j
                    if k < len(kata) and kata[k] == "lewat":
                        k += 1
                    m, k2 = _ambil_bilangan(kata, k, 59)
                    if m is not None and k2 > k:
                        menit, j = m, k2
                        if j < len(kata) and kata[j] == "menit":
                            j += 1
                    if hasil and hasil[-1].lower() == "jam":
                        hasil[-1] = "pukul"
                    hasil.append(f"{jam:02d}.{menit:02d}" + (asli[j - 1][-1] if asli[j - 1][-1] in ",." else ""))
                    i = j
                    continue
            nilai, j = _ambil_bilangan(kata, i)
            if nilai is not None:
                sesudah = kata[j] if j < len(kata) else ""
                tanda = asli[j - 1][-1] if asli[j - 1][-1] in ",." else ""
                if sesudah == "persen":
                    hasil.append(f"{nilai}%" + (asli[j][-1] if asli[j][-1] in ",." else ""))
                    i = j + 1
                    continue
                if sesudah == "rupiah":
                    hasil.append(f"Rp{_format_ribuan(nilai)},00" + (asli[j][-1] if asli[j][-1] in ",." else ""))
                    i = j + 1
                    continue
                if nilai >= 10 or sebelum in _KONTEKS_ANGKA:
                    tampil = str(nilai) if (1900 <= nilai <= 2100 or nilai < 10000) else _format_ribuan(nilai)
                    hasil.append(tampil + tanda)
                    i = j
                    continue
        hasil.append(asli[i])
        i += 1
    return " ".join(hasil)


# ----------------------------------------------------------------------
#  Perbaikan kalimat
# ----------------------------------------------------------------------
def _pola_kata(daftar, akhiran: bool = False) -> re.Pattern:
    urut = sorted(daftar, key=len, reverse=True)
    ujung = "(nya|lah|kah)?" if akhiran else "()"
    return re.compile("(?<![\\w-])(" + "|".join(re.escape(k) for k in urut) + ")" + ujung + "(?![\\w-])", re.IGNORECASE)


_P_PENGISI = _pola_kata(PENGISI)
_P_BAKU = _pola_kata(BAKU, akhiran=True)
_P_EJAAN = _pola_kata(EJAAN, akhiran=True)
_P_KAPITAL = _pola_kata(KAPITAL)
_P_AKRONIM = _pola_kata(AKRONIM)
_P_PEMBUKA = re.compile("^(?:(?:" + "|".join(re.escape(k) for k in sorted(PEMBUKA_LISAN, key=len, reverse=True))
                        + ")\\b[\\s,]*)+", re.IGNORECASE)


def _ganti_kamus(pola: re.Pattern, kamus: dict, teks: str) -> str:
    def ganti(m):
        asli, ujung = m.group(1), m.group(2) or ""
        baru = kamus[asli.lower()]
        if asli[0].isupper() and baru[:1].islower():
            baru = baru[0].upper() + baru[1:]
        return baru + ujung.lower()
    return pola.sub(ganti, teks)


def _ulang(teks: str) -> str:
    """'yang yang' → 'yang'; 'ibu ibu' → 'ibu-ibu' (kata ulang ditulis dengan tanda hubung)."""
    def ganti(m):
        k = m.group(1)
        return k if k.lower() in KATA_TUGAS or k.isdigit() else f"{k}-{m.group(2).lower()}"
    for _ in range(3):
        teks = re.sub(r"\b([^\W\d]+)\s+(\1)\b", ganti, teks, flags=re.IGNORECASE)
    return teks


# Gaya lisan → gaya laporan notulen (pola, pengganti)
GAYA_LAPORAN = [
    (r"^(rapat|pertemuan)\s+(hari ini|kali ini|ini)\s+(kita|kami)\s+(akan\s+)?membahas", r"\1 \2 membahas"),
    (r"^(kita|kami)\s+(akan\s+)?membahas", "akan dibahas"),
    (r"^(soal|masalah|urusan|untuk)\s+", "terkait "),
    (r"\b(kita|kami)\s+punya\b", "tersedia"),
    (r"\b(kita|kami)\s+(sudah|telah)\s+punya\b", "telah tersedia"),
    (r"^tolong\b", "mohon"),
    (r"(?<=\w)\s+tolong\b", " diminta"),
    (r"\bdengan\s+demikian\s+begitu\b", "dengan demikian"),
    (r"\s+begitu\s*$", ""),
    (r"\bapabila\s+begitu\b", "dengan demikian"),
    (r"\bsudah\s+pasti\b", "telah ditetapkan"),
    (r"\bbagaimana\s+(apabila|jika|kalau)\b", "diusulkan"),
    # kalimat pasif: "dibuka dengan/sama Bapak …" → "dibuka oleh Bapak …"
    (r"\b(di[a-z]+(?:\s+\S+){0,3}?)\s+(?:dengan|sama)\s+(bapak|ibu|saudara|pimpinan|kepala|ketua|sekretaris|direktur)\b",
     r"\1 oleh \2"),
    (r"^terkait\s+(\w+)nya\b", r"terkait \1,"),
]


def rapikan_kalimat(k: str) -> str:
    k = " " + k.strip() + " "
    k = _P_PENGISI.sub(" ", k)
    k = re.sub("(?<![\\w-])ya(?![\\w-])", " ", k, flags=re.IGNORECASE)  # "ya" penegas lisan
    k = re.sub(r"\s+", " ", k).strip(" ,")
    k = _P_PEMBUKA.sub("", k).strip(" ,")
    if not k:
        return ""
    k = _ganti_kamus(_P_EJAAN, EJAAN, k)
    k = _ganti_kamus(_P_BAKU, BAKU, k)
    k = re.sub(r"\b(\w+)\s+banget\b", r"sangat \1", k, flags=re.IGNORECASE)
    k = re.sub(r"\bsangat\s+sangat\b", "sangat", k, flags=re.IGNORECASE)
    for pola, ganti in GAYA_LAPORAN:
        k = re.sub(pola, ganti, k, flags=re.IGNORECASE)
    k = _ulang(k)
    k = _angka(k)
    k = _P_KAPITAL.sub(lambda m: KAPITAL[m.group(1).lower()], k)
    k = re.sub(r"\bIbu kota\b", "ibu kota", k)
    # Jabatan sesudah sapaan ditulis kapital: "Bapak kepala pusat" → "Bapak Kepala Pusat"
    k = re.sub(r"\b(Bapak|Ibu|Saudara|Saudari)((?:\s+(?:" + "|".join(JABATAN) + r"))+)\b",
               lambda m: m.group(1) + m.group(2).title(), k, flags=re.IGNORECASE)
    k = _P_AKRONIM.sub(lambda m: AKRONIM_TAMPIL.get(m.group(1).lower(), m.group(1).upper()), k)
    # Tanda baca & spasi (PUEBI): tanpa spasi sebelum tanda baca, satu spasi sesudahnya (kecuali di dalam angka).
    k = re.sub(r"\s+([,.;:?!%])", r"\1", k)
    k = re.sub(r"([,;:])(?=[^\s\d])", r"\1 ", k)
    k = re.sub(r"\s+(tetapi|sehingga|padahal)\b", r", \1", k)
    k = re.sub(r",(\s*,)+", ",", k)
    k = re.sub(r"\s{2,}", " ", k).strip(" ,")
    if not k:
        return ""
    k = k[0].upper() + k[1:]
    if k[-1] not in ".?!":
        k += "."
    return k


# Penanda awal kalimat pada ujaran lisan (transkrip pengenal suara jarang bertitik).
_AWAL_LISAN = {"oke", "ok", "okay", "nah", "terus", "trus", "jadi", "baik", "baiklah", "kemudian", "selanjutnya", "lalu",
               "berikutnya", "sekarang", "pertama", "kedua", "ketiga", "keempat", "kelima", "terakhir", "demikian",
               "sekian", "namun", "selain", "untuk", "soal"}
_AWAL_FRASA = ("setelah itu", "oleh karena itu", "untuk itu", "dengan demikian", "kalau begitu", "selain itu",
               "cukup sekian", "maka dari itu", "terima kasih")
_SUBJEK = {"saya", "kami", "tolong", "mohon", "bapak", "ibu", "bagian", "bidang", "tim", "panitia", "sekretariat",
           "narasumber", "peserta"}
_PENGHUBUNG = KATA_TUGAS | {"para", "bersama", "sama", "bagi", "terhadap", "kepada", "ada", "akan", "bisa", "sudah", "belum",
                            "harus", "biar", "tidak", "sangat", "lebih", "cukup", "kurang", "paling", "dengan", "nya",
                            "seluruh", "semua", "rekan", "pak", "bu", "the", "tim", "bagian", "dari"}
_SALAM_AKHIR = {"wabarakatuh", "wb", "sekalian", "hadirin", "semuanya", "swastiastu", "sejahtera", "shalom"}


def pecah_kalimat(teks: str) -> list[str]:
    teks = re.sub(r"\s+", " ", teks or "").strip()
    if not teks:
        return []
    hasil = []
    for bagian in re.split(r"(?<=[.!?])\s+", teks):
        kata = bagian.split(" ")
        seg: list[str] = []
        for i, w in enumerate(kata):
            r = w.lower().strip(",.")
            sebelumnya = seg[-1].lower().strip(",.") if seg else ""
            dua = (r + " " + kata[i + 1].lower().strip(",.")) if i + 1 < len(kata) else r
            pisah = False
            if len(seg) >= 3 and sebelumnya not in _PENGHUBUNG:
                if r in _AWAL_LISAN or any(dua.startswith(f) for f in _AWAL_FRASA):
                    pisah = not (r == "untuk" and len(seg) < 8)
                elif r in _SUBJEK and len(seg) >= 6:
                    pisah = True
            if seg and sebelumnya in _SALAM_AKHIR and r not in _SALAM_AKHIR and r not in ("dan", "yang"):
                pisah = True
            if len(seg) >= 35:
                pisah = True
            if pisah and seg:
                hasil.append(" ".join(seg))
                seg = []
            seg.append(w)
        if seg:
            hasil.append(" ".join(seg))
    return [h for h in hasil if h.strip(" ,.")]


def rapikan(teks: str) -> str:
    """Perbaiki teks bebas; struktur baris (daftar bernomor, paragraf) dipertahankan."""
    keluaran = []
    for baris in (teks or "").splitlines():
        m = re.match(r"^(\s*(?:\d+[.)]|[a-z][.)]|[-•*])\s+)(.*)$", baris)
        awalan, isi = (m.group(1), m.group(2)) if m else ("", baris)
        if not isi.strip() or isi.strip().endswith(":") and len(isi.split()) <= 3:
            keluaran.append(baris.rstrip())
            continue
        kalimat = [rapikan_kalimat(k) for k in pecah_kalimat(isi)]
        keluaran.append(awalan + " ".join(k for k in kalimat if k))
    return "\n".join(keluaran).strip()

# ----------------------------------------------------------------------
#  Penyusun notulen dari transkrip
# ----------------------------------------------------------------------
SALAM = ("assalamualaikum", "assalamu'alaikum", "waalaikumsalam", "selamat pagi", "selamat siang", "selamat sore",
         "selamat malam", "salam sejahtera", "shalom", "om swastiastu", "namo buddhaya", "salam kebajikan",
         "salam sehat", "yang terhormat", "yth", "wassalamualaikum", "wassalamu'alaikum", "salam hormat",
         "warahmatullahi", "wabarakatuh")
TANDA_PEMBUKAAN = ("membuka rapat", "rapat dibuka", "kami buka", "saya buka", "puji syukur", "terima kasih atas kehadiran",
                   "terima kasih telah hadir", "terima kasih sudah hadir", "tujuan rapat", "maksud rapat", "rapat ini",
                   "rapat hari ini", "pertemuan hari ini", "agenda kita", "agenda rapat")
TANDA_PENUTUP = ("ditutup", "menutup rapat", "kami tutup", "saya tutup", "rapat berakhir", "sekian", "demikian rapat",
                 "cukup sekian", "demikian yang dapat")
TANDA_KESIMPULAN = ("disepakati", "sepakat", "diputuskan", "memutuskan", "ditetapkan", "menetapkan", "kesimpulan",
                    "disimpulkan", "disetujui", "menyetujui", "keputusan", "hasil rapat")
TANDA_TINDAK = ("akan ", "segera", "ditindaklanjuti", "tindak lanjut", "paling lambat", "batas waktu", "tenggat",
                "menyiapkan", "disiapkan", "mengirimkan", "dikirimkan", "berkoordinasi", "melaporkan", "dilaporkan",
                "menyusun", "disusun", "diminta", "ditugaskan", "agar ")
KATA_UMUM = KATA_TUGAS | {"rapat", "bahwa", "hal", "terkait", "mengenai", "tentang", "kegiatan", "yaitu", "para"}


def _salam_saja(k: str) -> bool:
    rendah = k.lower()
    if not any(s in rendah for s in SALAM):
        return False
    sisa = rendah
    for s in SALAM + ("bapak", "ibu", "sekalian", "semua", "dan", "rekan-rekan", "hadirin", "yang", "kita", "saya",
                      "hormati", "terhormat", "ta'ala", "subhanahu", "wa", "wr", "wb"):
        sisa = sisa.replace(s, " ")
    return len([w for w in re.findall(r"\w+", sisa) if len(w) > 1]) <= 2


def _kata_isi(teks: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", teks.lower()) if len(w) > 3 and w not in KATA_UMUM}


def susun_notulen(transkrip: str, pimpinan: str = "", waktu: datetime | None = None, agenda: str = "") -> dict:
    """Pilah transkrip yang sudah dirapikan ke Pembukaan, Pembahasan, dan Kesimpulan/Penutup."""
    kalimat = [rapikan_kalimat(k) for k in pecah_kalimat(transkrip)]
    kalimat = [k for k in kalimat if k and len(k.split()) >= 3 and not _salam_saja(k)]
    n = len(kalimat)
    pembukaan, pembahasan, kesimpulan, tindak, penutup = [], [], [], [], []
    for i, k in enumerate(kalimat):
        r = k.lower()
        awal, akhir = i < max(3, n // 8), i >= n - max(3, n // 8)
        if any(t in r for t in TANDA_PENUTUP) and (akhir or "ditutup" in r):
            penutup.append(k)
        elif any(t in r for t in TANDA_KESIMPULAN):
            kesimpulan.append(k)
        elif awal and any(t in r for t in TANDA_PEMBUKAAN):
            pembukaan.append(k)
        elif any(t in r for t in TANDA_TINDAK):
            tindak.append(k)
        else:
            pembahasan.append(k)

    jam = f" pada pukul {waktu:%H.%M} WIB" if waktu else ""
    oleh = f" oleh {pimpinan}" if pimpinan else " oleh pimpinan rapat"
    teks_buka = [f"Rapat dibuka{jam}{oleh}."]
    for k in pembukaan:
        if not re.search(r"\b(membuka|dibuka|kami buka|saya buka)\b", k, re.IGNORECASE):
            teks_buka.append(k)

    # Pembahasan dikelompokkan menurut agenda bila agenda diisi.
    butir_agenda = [a.strip(" -•\t") for a in (agenda or "").splitlines() if a.strip(" -•\t")]
    isi_bahas = pembahasan + tindak
    isi_bahas.sort(key=lambda k: kalimat.index(k))
    baris_bahas = []
    if butir_agenda and isi_bahas:
        kelompok = {i: [] for i in range(len(butir_agenda))}
        kunci = [_kata_isi(a) for a in butir_agenda]
        kini = 0
        for k in isi_bahas:
            kata = _kata_isi(k)
            skor = [len(kata & kk) for kk in kunci]
            if max(skor) > 0:
                kini = skor.index(max(skor))
            kelompok[kini].append(k)
        for i, a in enumerate(butir_agenda):
            baris_bahas.append(f"{i + 1}. {a}")
            for j, k in enumerate(kelompok[i]):
                baris_bahas.append(f"   {chr(97 + j % 26)}. {k}")
            if not kelompok[i]:
                baris_bahas.append("   a. …")
    else:
        baris_bahas = [f"{i}. {k}" for i, k in enumerate(isi_bahas, 1)]

    baris_simpul = []
    if kesimpulan:
        baris_simpul.append("Kesimpulan:")
        baris_simpul += [f"{i}. {k}" for i, k in enumerate(kesimpulan, 1)]
    if tindak:
        baris_simpul.append("Tindak lanjut:")
        baris_simpul += [f"{i}. {k}" for i, k in enumerate(tindak, 1)]
    jam_tutup = next((m.group(1) for k in reversed(penutup) for m in [re.search(r"pukul (\d{2}\.\d{2})", k)] if m), None)
    baris_simpul.append(f"Rapat ditutup pada pukul {jam_tutup or '…'} WIB.")

    return {
        "pembukaan": " ".join(teks_buka),
        "pembahasan": "\n".join(baris_bahas),
        "kesimpulan": "\n".join(baris_simpul),
        "transkrip_rapi": " ".join(kalimat),
    }
