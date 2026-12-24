# Konstruksi 3in1

Prototype full-stack untuk satu tim. Akun, undangan, katalog material, harga, RAB, posting Feed, foto/video, suka, dan komentar disimpan pada database SQLite yang sama, bukan di `localStorage`. Perubahan bersama diperiksa otomatis saat Feed atau RAB dibuka.

Feed menerima JPG, PNG, WebP, MP4, dan WebM hingga 20 MB per postingan. Foto dan video hanya dapat dilihat oleh anggota tim yang sudah masuk.

## Jalankan lokal dengan Docker

```sh
docker compose up --build -d
docker compose logs app
```

Buka `http://localhost:8080`. Pada start pertama, log menampilkan kode setup acak. Gunakan kode itu untuk membuat akun owner dan ruang kerja; simpan dengan aman. Owner dapat membuat kode undangan satu kali dari **Pengaturan**.

## Jalankan langsung di Termux

Pastikan Python tersedia (`pkg install python` bila belum ada), lalu dari direktori proyek jalankan:

```sh
cd ~/3in1
git pull
HOST=0.0.0.0 PORT=8081 python server.py
```

Buka `http://127.0.0.1:8081` pada browser di HP yang sama. Untuk perangkat lain di Wi-Fi yang sama, buka alamat IP lokal HP Termux, misalnya `http://192.168.1.20:8081` (cek IP HP di detail jaringan Wi-Fi). Kode setup tampil di terminal saat server mulai. Jika port 8081 juga sedang dipakai, pilih port lain, misalnya `PORT=8082`. Berhenti dengan `Ctrl+C`. Data tim tersimpan di folder `data`; jangan hapus folder itu saat memperbarui aplikasi. Ini hanya untuk jaringan lokal tepercaya; jangan buka port router atau gunakan HTTP ini melalui internet. Untuk anggota tim jarak jauh, gunakan hosting HTTPS.

## Hosting internet melalui Render

Repository yang disiapkan adalah [busines5z/3in1](https://github.com/busines5z/3in1). Setelah kode masuk ke sana, mulai deploy lewat tombol ini atau buka Render dan pilih **New > Blueprint**:

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/busines5z/3in1)

1. Masuk/buat akun Render, lalu sambungkan repository `busines5z/3in1`.
2. Blueprint membuat layanan web di Singapura, disk persisten 1 GB, serta kode setup rahasia yang dibuat otomatis. Disk persisten adalah bagian berbayar Render.
3. Buka URL HTTPS yang diberikan Render. Kode setup ada pada Environment service sebagai `K3I_SETUP_TOKEN`; gunakan sekali untuk membuat owner dan tim.
4. Buat undangan dari aplikasi lalu bagikan kode tersebut secara pribadi kepada anggota tim.

Jangan publikasikan repository karena berisi kode setup environment untuk konfigurasi server. Jangan bagikan kode setup atau undangan di tempat umum. Jangan mengandalkan filesystem sementara untuk database; hosting harus mempertahankan mount `/var/data` saat restart dan deploy.

## Catatan cakupan

Login menggunakan email dan kata sandi; tidak ada OTP SMS atau login Google. Katalog material, harga, RAB, dan Feed tersambung ke backend bersama. Laporan kerja lainnya, tugas, pesanan, stok, absensi, dan progres proyek masih berupa prototipe dan belum disimpan bersama.

## Pemeriksaan

```sh
python3 -m unittest -v
```
