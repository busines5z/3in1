# Konstruksi 3in1

Prototype full-stack untuk satu tim. Akun, undangan, harga material, dan RAB disimpan pada database SQLite yang sama, bukan di `localStorage`. Perubahan RAB dari anggota tim lain diperiksa otomatis setiap lima detik.

## Jalankan lokal dengan Docker

```sh
docker compose up --build -d
docker compose logs app
```

Buka `http://localhost:8080`. Pada start pertama, log menampilkan kode setup acak. Gunakan kode itu untuk membuat akun owner dan ruang kerja; simpan dengan aman. Owner dapat membuat kode undangan satu kali dari **Pengaturan**.

## Hosting internet melalui Render

Repository yang disiapkan adalah [busines5z/3in1](https://github.com/busines5z/3in1). Setelah kode masuk ke sana, mulai deploy lewat tombol ini atau buka Render dan pilih **New > Blueprint**:

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/busines5z/3in1)

1. Masuk/buat akun Render, lalu sambungkan repository `busines5z/3in1`.
2. Blueprint membuat layanan web di Singapura, disk persisten 1 GB, serta kode setup rahasia yang dibuat otomatis. Disk persisten adalah bagian berbayar Render.
3. Buka URL HTTPS yang diberikan Render. Kode setup ada pada Environment service sebagai `K3I_SETUP_TOKEN`; gunakan sekali untuk membuat owner dan tim.
4. Buat undangan dari aplikasi lalu bagikan kode tersebut secara pribadi kepada anggota tim.

Jangan publikasikan repository karena berisi kode setup environment untuk konfigurasi server. Jangan bagikan kode setup atau undangan di tempat umum. Jangan mengandalkan filesystem sementara untuk database; hosting harus mempertahankan mount `/var/data` saat restart dan deploy.

## Catatan cakupan

Login menggunakan email dan kata sandi; tidak ada OTP SMS atau login Google. Harga dan RAB adalah fitur yang tersambung ke backend bersama. Laporan lapangan, tugas, pesanan, stok, absensi, dan progres proyek masih data prototipe dan belum disimpan bersama.

## Pemeriksaan

```sh
python3 -m unittest -v
```
