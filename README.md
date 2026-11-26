# si-APIK SDN Nongkodono (Flask + Firebase Firestore)

Aplikasi web "Sahabat Anti Perundungan & Iklim Kondusif" — dibangun dengan Flask,
**Cloud Firestore** (Firebase) sebagai database, login admin (Flask-Login), dan
notifikasi WhatsApp otomatis untuk laporan **Aduan Bully** memakai **Fonnte API**.

## Fitur

- **Beranda** — menu utama
- **Perasaanku Hari Ini** — siswa mencatat mood harian (per kelas & nama)
- **Aduan Bully** — form laporan perundungan → tersimpan ke Firestore **dan**
  mengirim notifikasi WhatsApp otomatis ke nomor admin lewat Fonnte
- **Edukasi Anti Bullying** — materi edukasi singkat
- **Games Anti Bullying** — 3 kuis skenario interaktif (persahabatan, empati, keberanian)
- **Bank Praktik Baik** — siswa mencatat kebaikan yang dilakukan
- **Student of the Month** — apresiasi siswa (dikelola admin)
- **Admin Dashboard** (butuh login) — lihat, filter, ubah status, dan hapus semua data;
  kelola data master siswa

## 1. Setup Firebase

1. Buka [Firebase Console](https://console.firebase.google.com), buat project baru
   (atau pakai project yang sudah ada).
2. Di menu kiri: **Build > Firestore Database > Create database**. Pilih mode
   *Production* atau *Test* (untuk development boleh Test mode dulu), pilih lokasi
   server terdekat (mis. `asia-southeast2` untuk Indonesia).
3. Klik ikon gerigi ⚙️ di sebelah "Project Overview" > **Project settings**.
4. Buka tab **Service accounts** > klik **Generate new private key** > akan
   terunduh file JSON.
5. Simpan file itu ke folder project ini, misalnya dengan nama
   `firebase-credentials.json` (jangan pernah di-upload ke git/publik — file ini
   sudah masuk `.gitignore`).

## 2. Instalasi

```bash
cd si_apik
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 3. Konfigurasi

```bash
cp .env.example .env
```

Buka `.env` dan isi minimal:

- `SECRET_KEY` — string acak bebas
- `FIREBASE_CREDENTIALS_PATH` — path ke file service account JSON dari langkah 1
  (default: `firebase-credentials.json` di root folder project)
- `FONNTE_TOKEN` — token device WhatsApp dari dashboard [fonnte.com](https://fonnte.com)
  (daftar gratis → scan QR untuk hubungkan nomor WA yang akan mengirim notifikasi)
- `ADMIN_WA_NUMBER` — nomor WhatsApp admin/guru BK penerima notifikasi (format `62812...`)

> Selama `FONNTE_TOKEN`/`ADMIN_WA_NUMBER` belum diisi, laporan Aduan Bully tetap
> tersimpan ke Firestore, hanya notifikasi WA yang tidak terkirim (aplikasi tidak error).

## 4. Siapkan akun admin & data contoh

Firestore tidak butuh migrasi skema seperti SQL, tapi kamu tetap perlu buat akun
admin pertama:

```bash
export FLASK_APP=app.py          # Windows PowerShell: $env:FLASK_APP="app.py"
flask create-admin               # buat akun login admin (username & password)
flask seed-data                  # opsional: isi contoh data siswa kelas 1-6
```

## 5. Jalankan

```bash
flask run
# atau
python app.py
```

Buka `http://127.0.0.1:5000`.

- Halaman siswa: langsung dari beranda
- Login admin: `http://127.0.0.1:5000/admin/login`

## Struktur Proyek

```
si_apik/
├── app.py                  # routing & logic utama
├── config.py                # konfigurasi (baca dari .env)
├── firebase_db.py            # inisialisasi Firebase Admin SDK / Firestore client
├── firestore_service.py      # semua operasi baca/tulis ke Firestore (CRUD)
├── admin_model.py             # wrapper user admin untuk Flask-Login
├── requirements.txt
├── .env.example
├── firebase-credentials.json  # (kamu tambahkan sendiri, TIDAK ikut di zip ini)
├── templates/                # semua halaman HTML (Jinja2)
└── static/
    ├── css/style.css
    └── js/main.js
```

## Struktur data di Firestore

Semua data disimpan sebagai koleksi (collection) top-level, ID dokumen dibuat
otomatis oleh Firestore:

| Collection          | Isi field utama                                                        |
|----------------------|-------------------------------------------------------------------------|
| `admins`             | `username`, `password_hash`, `nama`                                    |
| `siswa`               | `nama`, `kelas`                                                        |
| `perasaan`            | `kelas`, `nama_siswa`, `perasaan`, `tanggal`, `created_at`              |
| `aduan`               | `tanggal_kejadian`, `nama_pelaku`, `nama_korban`, `detail`, `status`, `wa_terkirim`, `created_at` |
| `praktik_baik`        | `kelas`, `nama_siswa`, `praktik`, `created_at`                          |
| `student_of_month`    | `kelas`, `nama_siswa`, `bulan`, `tahun`, `alasan`, `created_at`         |

## Mengelola dropdown Kelas & Nama Siswa

Dropdown "Kelas" dan "Nama Siswa" di menu Perasaanku Hari Ini & Bank Praktik Baik diambil
dari koleksi `siswa`. Tambah/hapus siswa lewat **Admin Dashboard → Kelola Data Siswa**
(setelah login), atau lewat perintah `flask seed-data` untuk data contoh.

## Catatan tentang notifikasi WhatsApp (Fonnte)

Setiap kali ada laporan baru di **Aduan Bully**, aplikasi memanggil endpoint
`https://api.fonnte.com/send` dengan isi pesan berisi tanggal kejadian, nama pelaku,
nama korban, dan detail kejadian, dikirim ke nomor `ADMIN_WA_NUMBER`. Kalau ingin
mengirim ke lebih dari satu admin, Fonnte mendukung banyak nomor dipisah koma pada
parameter `target` — ubah baris pengiriman di `kirim_notifikasi_wa()` pada `app.py`
sesuai kebutuhan.

## Keamanan

- Password admin di-hash (tidak disimpan plain text)
- Ganti `SECRET_KEY` sebelum dipakai di server publik/production
- Jangan commit file `.env` maupun `firebase-credentials.json` (sudah ada di `.gitignore`)
- Untuk production, atur **Firestore Security Rules** di Firebase Console agar akses
  langsung dari client (bukan lewat aplikasi Flask ini) dibatasi/ditutup, karena semua
  akses di aplikasi ini dilakukan lewat Admin SDK di server (bukan dari browser).

## Deploy

Karena kredensial Firebase dan token Fonnte sensitif, saat deploy (mis. ke Railway,
Render, Google Cloud Run, dsb) simpan isi file JSON kredensial dan variabel di `.env`
sebagai **environment variables**/secret di platform hosting-mu, jangan hardcode di kode.
