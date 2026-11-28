/* Kalender kegiatan publik/dashboard — dipakai oleh _kalender.html */
(function () {
    var panelList = document.querySelectorAll('.kalender-panel');
    if (!panelList.length) return;

    var namaBulan = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli',
                     'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    var namaHari = ['Minggu', 'Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu'];
    var hariIni = new Date();

    function init(panel) {
        var grid = panel.querySelector('.kal-grid');
        var daftar = panel.querySelector('.kal-agenda-list');
        var labelBulan = panel.querySelector('.kal-bulan');
        var labelAgenda = panel.querySelector('.kal-agenda-bulan');
        var cariWrap = panel.querySelector('.kal-cari-wrap');
        var cariInput = panel.querySelector('.kal-cari');
        var modal = document.getElementById(panel.id + '-modal');
        if (modal) {
            modal.addEventListener('click', function (e) {
                var penutup = e.target.closest('[data-dismiss="modal"]');
                if (!penutup) return;
                e.preventDefault();
                if (window.jQuery && window.jQuery.fn.modal) {
                    window.jQuery(modal).modal('hide');
                } else {
                    modal.classList.remove('show');
                    modal.style.display = 'none';
                    var bd = document.querySelector('.modal-backdrop');
                    if (bd) bd.remove();
                    document.body.classList.remove('modal-open');
                }
            });
        }
        var semua = panel.getAttribute('data-semua') === '1';
        var bulan = hariIni.getMonth() + 1;
        var tahun = hariIni.getFullYear();
        var dipilih = null;
        var dataAgenda = [];
        var cariTeks = '';

        function tanggalPenuh(k) {
            var bagian = k.tanggal.split('-');
            return parseInt(bagian[2], 10) + ' ' + namaBulan[parseInt(bagian[1], 10) - 1] + ' ' + bagian[0];
        }

        function bukaInfo(k) {
            if (!modal) { window.location.href = k.url; return; }
            fetch('/agenda/' + k.id + '/info.json')
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (!data.ok) { window.location.href = k.url; return; }
                    modal.querySelector('.kal-modal-judul').textContent = data.judul;
                    var isi = modal.querySelector('.kal-modal-isi');
                    isi.innerHTML = '';
                    var tabel = document.createElement('table');
                    tabel.className = 'table table-sm mb-2';
                    function baris(label, nilai) {
                        var tr = document.createElement('tr');
                        var th = document.createElement('th');
                        th.style.width = '110px';
                        th.textContent = label;
                        var td = document.createElement('td');
                        td.textContent = nilai == null ? '-' : nilai;
                        tr.appendChild(th);
                        tr.appendChild(td);
                        return tr;
                    }
                    var trKat = document.createElement('tr');
                    var thKat = document.createElement('th');
                    thKat.style.width = '110px';
                    thKat.textContent = 'Kategori';
                    var tdKat = document.createElement('td');
                    var badgeKat = document.createElement('span');
                    badgeKat.className = 'badge badge-kat';
                    badgeKat.textContent = data.kategori || '-';
                    tdKat.appendChild(badgeKat);
                    trKat.appendChild(thKat);
                    trKat.appendChild(tdKat);
                    tabel.appendChild(trKat);
                    tabel.appendChild(baris('Tanggal', data.tanggal));
                    tabel.appendChild(baris('Waktu', data.jam));
                    tabel.appendChild(baris('Tempat', data.tempat));
                    tabel.appendChild(baris('Mode', data.mode));
                    if (data.jp) tabel.appendChild(baris('JP', data.jp + ' JP'));
                    var status = data.status || '';
                    tabel.appendChild(baris('Status', status.charAt(0).toUpperCase() + status.slice(1)));
                    isi.appendChild(tabel);
                    if (data.deskripsi) {
                        var p = document.createElement('p');
                        p.className = 'small text-dark mb-0';
                        p.textContent = data.deskripsi;
                        isi.appendChild(p);
                    }

                    var kaki = modal.querySelector('.kal-modal-kaki');
                    kaki.innerHTML = '';
                    if (data.absensi_url) {
                        var absen = document.createElement('a');
                        absen.className = 'btn btn-success';
                        absen.href = data.absensi_url;
                        absen.innerHTML = '<i class="fas fa-fingerprint mr-1"></i> Isi Absensi';
                        kaki.appendChild(absen);
                    } else {
                        var petunjuk = document.createElement('span');
                        petunjuk.className = 'small text-muted mr-auto';
                        petunjuk.textContent = status === 'selesai'
                            ? 'Kegiatan telah selesai; sertifikat terbit otomatis bagi yang hadir.'
                            : 'Absensi dibuka 30 menit sebelum kegiatan dimulai.';
                        kaki.appendChild(petunjuk);
                    }
                    var tutup = document.createElement('button');
                    tutup.type = 'button';
                    tutup.className = 'btn btn-light border';
                    tutup.textContent = 'Tutup';
                    tutup.setAttribute('data-dismiss', 'modal');
                    kaki.appendChild(tutup);

                    // Pindahkan modal ke body agar tidak terjebak stacking context hero (backdrop menutupi isi).
                    if (modal.parentElement !== document.body) document.body.appendChild(modal);
                    if (window.jQuery && window.jQuery.fn.modal) {
                        window.jQuery(modal).modal('show');
                    } else {
                        modal.classList.add('show');
                        modal.style.display = 'block';
                    }
                })
                .catch(function () { window.location.href = k.url; });
        }

        function gambarAgenda() {
            daftar.innerHTML = '';
            var teks = cariTeks.trim().toLowerCase();
            var tampil = dataAgenda.filter(function (k) {
                if (dipilih && !(dipilih >= k.tanggal && dipilih <= (k.tanggal_akhir || k.tanggal))) return false;
                if (!teks) return true;
                return (k.judul + ' ' + k.tanggal + ' ' + (k.kategori || '')).toLowerCase().indexOf(teks) >= 0;
            });
            if (!tampil.length) {
                var kosong = document.createElement('div');
                kosong.className = 'kal-agenda-kosong';
                kosong.textContent = 'Tidak ada agenda yang cocok.';
                daftar.appendChild(kosong);
                return;
            }
            var warnaCerah = { primary: '#3b82f6', success: '#22c55e', info: '#06b6d4', warning: '#f59e0b', danger: '#ef4444', secondary: '#94a3b8', dark: '#1f2937' };
            tampil.forEach(function (k) {
                var kartu = document.createElement('a');
                kartu.className = 'kal-agenda-kartu kal-agenda-link';
                kartu.setAttribute('data-kategori', k.warna || 'secondary');
                kartu.href = (semua && k.url_admin) ? k.url_admin : '#';
                kartu.title = 'Lihat informasi: ' + k.judul;
                var isi = document.createElement('div');
                var judul = document.createElement('div');
                judul.className = 'kal-agenda-nama';
                judul.textContent = k.judul;
                var tgl = document.createElement('div');
                tgl.className = 'kal-agenda-tgl';
                tgl.textContent = tanggalPenuh(k) + (k.jam ? ' · ' + k.jam + ' WIB' : '');
                isi.appendChild(judul);
                isi.appendChild(tgl);
                var ikon = document.createElement('i');
                ikon.className = 'fas fa-calendar-day kal-agenda-ikon';
                kartu.appendChild(isi);
                kartu.appendChild(ikon);
                if (semua) {
                    kartu.href = k.url_admin;
                } else {
                    kartu.addEventListener('click', function (e) {
                        e.preventDefault();
                        bukaInfo(k);
                    });
                }
                daftar.appendChild(kartu);
            });
        }

        function gambarGrid() {
            grid.innerHTML = '';
            namaHari.forEach(function (h) {
                var el = document.createElement('div');
                el.className = 'kal-nama-hari';
                el.textContent = h;
                grid.appendChild(el);
            });
            var offset = new Date(tahun, bulan - 1, 1).getDay();
            var jumlah = new Date(tahun, bulan, 0).getDate();
            var peta = {};
            dataAgenda.forEach(function (k) { peta[k.tanggal] = true; });

            for (var i = 0; i < offset; i++) {
                var kosong = document.createElement('div');
                kosong.className = 'kal-sel-kosong';
                grid.appendChild(kosong);
            }
            for (var n = 1; n <= jumlah; n++) {
                var kunci = tahun + '-' + String(bulan).padStart(2, '0') + '-' + String(n).padStart(2, '0');
                var tombol = document.createElement('button');
                tombol.type = 'button';
                tombol.className = 'kal-tanggal';
                if (peta[kunci]) tombol.classList.add('kal-ada-agenda');
                if (n === hariIni.getDate() && bulan === hariIni.getMonth() + 1 && tahun === hariIni.getFullYear()) {
                    tombol.classList.add('kal-hari-ini');
                }
                if (dipilih === kunci) tombol.classList.add('kal-dipilih');
                tombol.textContent = n;
                tombol.setAttribute('aria-label', tanggalPenuh({ tanggal: kunci }));
                tombol.setAttribute('data-tanggal', kunci);
                tombol.addEventListener('click', function () {
                    var tanggalDipilih = this.getAttribute('data-tanggal');
                    dipilih = (dipilih === tanggalDipilih) ? null : tanggalDipilih;
                    gambarGrid();
                    gambarAgenda();
                });
                grid.appendChild(tombol);
            }
            var sisa = (7 - ((offset + jumlah) % 7)) % 7;
            for (var j = 0; j < sisa; j++) {
                var ekor = document.createElement('div');
                ekor.className = 'kal-sel-kosong';
                grid.appendChild(ekor);
            }
        }

        function muat() {
            var teks = namaBulan[bulan - 1] + ' ' + tahun;
            labelBulan.textContent = teks;
            labelAgenda.textContent = teks;
            fetch('/kalender.json?bulan=' + bulan + '&tahun=' + tahun + (semua ? '&semua=1' : ''))
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    dataAgenda = data.kegiatan || [];
                    cariWrap.hidden = dataAgenda.length <= 5;
                    gambarGrid();
                    gambarAgenda();
                })
                .catch(function () {
                    daftar.innerHTML = '<div class="kal-agenda-kosong">Gagal memuat agenda.</div>';
                });
        }

        if (cariInput) {
            cariInput.addEventListener('input', function () {
                cariTeks = cariInput.value;
                gambarAgenda();
            });
        }
        panel.querySelector('.kal-sebelumnya').addEventListener('click', function () {
            bulan -= 1;
            if (bulan < 1) { bulan = 12; tahun -= 1; }
            dipilih = null;
            muat();
        });
        panel.querySelector('.kal-berikutnya').addEventListener('click', function () {
            bulan += 1;
            if (bulan > 12) { bulan = 1; tahun += 1; }
            dipilih = null;
            muat();
        });
        muat();
    }

    Array.prototype.forEach.call(panelList, init);
})();
