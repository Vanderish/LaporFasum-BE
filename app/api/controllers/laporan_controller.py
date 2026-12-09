from fastapi import HTTPException, UploadFile, File, Form, BackgroundTasks
from app.core.database import get_db_connection
from app.core.security import get_password_hash
from app.services.ai_service import klasifikasi_dan_teruskan_laporan
import cloudinary.uploader
from typing import Optional, List
import os
import logging

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 20 * 1024 * 1024

def create_laporan(
    background_tasks: BackgroundTasks,
    judul_laporan: str = Form(...),
    deskripsi: str = Form(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    id_kecamatan_kejadian: Optional[int] = Form(None),
    id_fasilitas_umum: Optional[int] = Form(None),
    kewenangan_penanganan: Optional[str] = Form(None),
    foto_bukti: UploadFile = File(...),
    current_user: dict = None
):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)

    try:
        # Validasi file size
        foto_bukti.file.seek(0, 2)
        file_size = foto_bukti.file.tell()
        foto_bukti.file.seek(0)
        
        if file_size > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail=f"Ukuran file terlalu besar. Maksimal {MAX_FILE_SIZE // (1024*1024)}MB")
        
        # Validasi content type
        allowed_types = ["image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"]
        if foto_bukti.content_type not in allowed_types:
            raise HTTPException(status_code=400, detail="Format file tidak didukung. Gunakan JPG, PNG, WEBP, atau HEIC")
        
        logger.info(f"Uploading foto for laporan: {judul_laporan}, size: {file_size} bytes, type: {foto_bukti.content_type}")
        
        # Upload foto ke Cloudinary dengan timeout dan auto-convert HEIC
        upload_result = cloudinary.uploader.upload(
            foto_bukti.file, 
            folder="laporan_fasilitas",
            timeout=60,
            resource_type="image",
            format="jpg",
            quality="auto:good"
        )
        foto_url = upload_result.get("secure_url")
        
        if not foto_url:
            raise HTTPException(status_code=500, detail="Gagal upload foto ke Cloudinary")
        
        logger.info(f"Foto uploaded successfully: {foto_url}")
        
        id_user = current_user.get("id_user")
        if not id_kecamatan_kejadian:
            id_kecamatan_kejadian = current_user.get("id_kecamatan")
        
        # Derive kewenangan_penanganan from fasilitas if not provided
        if not kewenangan_penanganan and id_fasilitas_umum:
            cursor.execute("SELECT status_kepemilikan FROM fasilitas_umum WHERE id_fasilitas_umum = %s", (id_fasilitas_umum,))
            fasilitas = cursor.fetchone()
            if fasilitas:
                kewenangan_penanganan = fasilitas.get("status_kepemilikan")
        
        # Validate kewenangan_penanganan against enum (None => null is allowed)
        valid_kewenangan = ["Desa", "Kecamatan", "Kabupaten", "Provinsi", "Nasional"]
        if kewenangan_penanganan and kewenangan_penanganan not in valid_kewenangan:
            kewenangan_penanganan = None
        
        cursor.execute("""
            INSERT INTO laporan (judul_laporan, deskripsi_laporan, foto_bukti, latitude, longitude, status_terkini, id_kategori, id_kecamatan_kejadian, id_fasilitas_umum, id_pelapor, kewenangan_penanganan, created_at)
            VALUES (%s, %s, %s, %s, %s, 'Menunggu Verifikasi', NULL, %s, %s, %s, %s, CONVERT_TZ(NOW(), 'UTC', 'Asia/Jakarta'))
        """, (judul_laporan, deskripsi, foto_url, latitude, longitude, id_kecamatan_kejadian, id_fasilitas_umum, id_user, kewenangan_penanganan))
        db.commit()
        
        id_laporan = cursor.lastrowid
        id_kecamatan = id_kecamatan_kejadian

        # Insert ke riwayat_status_laporan
        cursor.execute("""
            INSERT INTO riwayat_status_laporan (id_laporan, id_admin_pemroses, status_update, tanggapan_admin)
            VALUES (%s, %s, 'Menunggu Verifikasi', 'Laporan baru dibuat')
        """, (id_laporan, id_user))
        db.commit()

        background_tasks.add_task(
            klasifikasi_dan_teruskan_laporan,
            id_laporan=id_laporan,
            judul=judul_laporan,
            deskripsi=deskripsi,
            foto_url=foto_url,
            id_kecamatan=id_kecamatan
        )

        return {"message": "Laporan berhasil disubmit", "id_laporan": id_laporan, "id_kategori": None, "status": "Menunggu Verifikasi"}
    finally:
        cursor.close()
        db.close()

def get_laporan_list(
    current_user: dict,
    status: Optional[str] = None,
    kategori: Optional[int] = None,
    search: Optional[str] = None,
    page: int = 1,
    limit: int = 10
):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        id_role = current_user.get("id_role")
        id_kecamatan = current_user.get("id_kecamatan")
        id_user = current_user.get("id_user")
        
        query = """
            SELECT l.*, k.nama_kategori, kec.nama_kecamatan, u.nama_lengkap
            FROM laporan l
            LEFT JOIN kategori_fasilitas k ON l.id_kategori = k.id_kategori
            JOIN kecamatan kec ON l.id_kecamatan_kejadian = kec.id_kecamatan
            JOIN users u ON l.id_pelapor = u.id_user
            WHERE 1=1
        """
        params = []
        
        if id_role == 1:
            query += " AND l.id_pelapor = %s"
            params.append(id_user)
        elif id_role == 2:
            query += " AND l.id_kecamatan_kejadian = %s"
            params.append(id_kecamatan)
        elif id_role == 3:
            # Admin kabupaten lihat laporan yang sedang ditanganinya:
            # Diterima (menunggu), Diproses, dan tetap melihat yang sudah Selesai
            query += " AND l.status_terkini IN (%s, %s, %s)"
            params.extend(["Diterima", "Diproses", "Selesai"])
        else:
            raise HTTPException(status_code=403, detail="Akses ditolak")
        
        # Optional status filter (override default for role 3 if explicitly provided)
        if status:
            # Remove the auto-added status filter for role 3 if user specifies different
            if id_role == 3:
                query = query.replace(" AND l.status_terkini IN (%s, %s, %s)", "", 1)
                params.remove("Diterima")
                params.remove("Diproses")
                params.remove("Selesai")
            query += " AND l.status_terkini = %s"
            params.append(status)
        
        if kategori:
            query += " AND l.id_kategori = %s"
            params.append(kategori)
        
        if search:
            query += " AND (l.judul_laporan LIKE %s OR l.deskripsi_laporan LIKE %s)"
            params.extend([f"%{search}%", f"%{search}%"])
        
        count_query = query.replace("SELECT l.*, k.nama_kategori, kec.nama_kecamatan, u.nama_lengkap", "SELECT COUNT(*) as total")
        cursor.execute(count_query, tuple(params))
        total = cursor.fetchone()["total"]
        
        offset = (page - 1) * limit
        query += " ORDER BY l.created_at DESC LIMIT %s OFFSET %s"
        params.extend([limit, offset])
        
        cursor.execute(query, tuple(params))
        laporan_list = cursor.fetchall()
        
        return {
            "data": laporan_list,
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": (total + limit - 1) // limit
            }
        }
    finally:
        cursor.close()
        db.close()

def get_laporan_saya(
    current_user: dict,
    page: int = 1,
    limit: int = 10
):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        id_user = current_user.get("id_user")
        offset = (page - 1) * limit
        
        query = """
            SELECT l.*, k.nama_kategori, kec.nama_kecamatan
            FROM laporan l
            LEFT JOIN kategori_fasilitas k ON l.id_kategori = k.id_kategori
            JOIN kecamatan kec ON l.id_kecamatan_kejadian = kec.id_kecamatan
            WHERE l.id_pelapor = %s
            ORDER BY l.created_at DESC
            LIMIT %s OFFSET %s
        """
        cursor.execute(query, (id_user, limit, offset))
        laporan_list = cursor.fetchall()
        
        # Get count for pagination
        count_query = """
            SELECT COUNT(*) as total
            FROM laporan
            WHERE id_pelapor = %s
        """
        cursor.execute(count_query, (id_user,))
        total = cursor.fetchone()["total"]
        
        return {
            "data": laporan_list,
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": (total + limit - 1) // limit
            }
        }
    finally:
        cursor.close()
        db.close()

def get_laporan_by_id(id_laporan: int, current_user: dict):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        query = """
            SELECT l.*, k.nama_kategori, kec.nama_kecamatan, u.nama_lengkap
            FROM laporan l
            LEFT JOIN kategori_fasilitas k ON l.id_kategori = k.id_kategori
            JOIN kecamatan kec ON l.id_kecamatan_kejadian = kec.id_kecamatan
            JOIN users u ON l.id_pelapor = u.id_user
            WHERE l.id_laporan = %s
        """
        cursor.execute(query, (id_laporan,))
        laporan = cursor.fetchone()
        
        if not laporan:
            raise HTTPException(status_code=404, detail="Laporan tidak ditemukan")
        
        # RBAC check
        id_role = current_user.get("id_role")
        id_kecamatan = current_user.get("id_kecamatan")
        id_user = current_user.get("id_user")
        
        if id_role == 1 and laporan["id_pelapor"] != id_user:
            # Warga hanya bisa lihat laporan sendiri kalau bukan publik
            if laporan["status_terkini"] == "Ditolak":
                raise HTTPException(status_code=403, detail="Akses ditolak")
        elif id_role == 2 and laporan["id_kecamatan_kejadian"] != id_kecamatan:
            raise HTTPException(status_code=403, detail="Akses ditolak: Bukan wilayah Anda")
        
        return {"data": laporan}
    finally:
        cursor.close()
        db.close()

def update_laporan_status(id_laporan: int, status_terkini: str, kewenangan_penanganan: Optional[str] = None, tanggapan_admin: Optional[str] = None, pesan: Optional[str] = None, current_user: dict = None):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        # Validasi role admin
        id_role = current_user.get("id_role")
        id_kecamatan = current_user.get("id_kecamatan")
        
        if id_role not in [2, 3]:
            raise HTTPException(status_code=403, detail="Hanya admin yang bisa mengubah status")
        
        # Validasi pemilik laporan (role 2 hanya liat kecamatan sendiri)
        cursor.execute("SELECT status_terkini, id_pelapor, judul_laporan, id_kecamatan_kejadian, kewenangan_penanganan FROM laporan WHERE id_laporan = %s", (id_laporan,))
        laporan = cursor.fetchone()
        
        if not laporan:
            raise HTTPException(status_code=404, detail="Laporan tidak ditemukan")
        
        # Role 2 (admin kecamatan) hanya boleh update laporan di kecamatan dia
        if id_role == 2:
            if laporan["id_kecamatan_kejadian"] != id_kecamatan:
                raise HTTPException(status_code=403, detail="Akses ditolak: Laporan tidak di wilayah Anda")
        
        # Validasi status
        valid_status = ["Menunggu Verifikasi", "Diterima", "Ditolak", "Diproses", "Selesai"]
        if status_terkini not in valid_status:
            raise HTTPException(status_code=400, detail="Status tidak valid")
        
        valid_kewenangan_enum = ["Desa", "Kecamatan", "Kabupaten", "Provinsi", "Nasional"]
        if kewenangan_penanganan and kewenangan_penanganan.strip():
            if kewenangan_penanganan not in valid_kewenangan_enum:
                raise HTTPException(
                    status_code=400, 
                    detail=f"Kewenangan penanganan '{kewenangan_penanganan}' tidak valid. Pilihan yang tersedia: {', '.join(valid_kewenangan_enum)}"
                )
        else:
            kewenangan_penanganan = None
        
        # Ambil data laporan (sudah di-fetch di atas untuk validasi akses)
        status_lama = laporan["status_terkini"]
        id_pelapor = laporan["id_pelapor"]
        judul_laporan = laporan["judul_laporan"]
        
        # Validasi transisi status berdasarkan role
        # Admin Kecamatan (role 2): hanya "Menunggu Verifikasi" → "Diterima"/"Ditolak"
        # Admin Kabupaten (role 3): "Diterima" → "Diproses"/"Selesai", "Diproses" → "Selesai"
        if status_terkini == "Ditolak":
            if status_lama != "Menunggu Verifikasi":
                raise HTTPException(status_code=400, detail="Hanya bisa menolak dari status 'Menunggu Verifikasi'")
        
        if id_role == 2:  # Admin Kecamatan
            allowed_for_kec = ["Diproses", "Selesai"]
            is_lower_kewenangan = laporan.get("kewenangan_penanganan") in["Kecamatan", "Desa"]
            
            if status_lama == "Menunggu Verifikasi" and status_terkini in ["Diterima", "Ditolak"]:
                pass
            elif status_lama == "Diterima" and status_terkini in allowed_for_kec and is_lower_kewenangan:
                pass
            elif status_lama == "Diproses" and status_terkini == "Selesai" and is_lower_kewenangan:
                pass
            else:
                if is_lower_kewenangan:
                    raise HTTPException(
                        status_code=400, 
                        detail="Admin kecamatan hanya bisa Diproses/Selesai jika kewenangan kecamatan/desa"
                    )
                else:
                    raise HTTPException(status_code=400, detail="Admin Kecamatan hanya bisa verifikasi: Menunggu Verifikasi → Diterima/Ditolak")
        
        elif id_role == 3:  # Admin Kabupaten
            # Admin kabupaten TIDAK bisa mengubah laporan dengan kewenangan kecamatan/desa
            is_lower_kewenangan = laporan.get("kewenangan_penanganan") in ["Kecamatan", "Desa"]
            if is_lower_kewenangan:
                raise HTTPException(
                    status_code=400,
                    detail="Laporan ini kewenangan kecamatan/desa, tidak bisa diubah oleh admin kabupaten"
                )
            
            # Boleh: Diterima → Diproses, Diproses → Selesai
            # Diterima → Selesai HARUS lewat Diproses dulu
            if status_lama == "Diterima" and status_terkini == "Diproses":
                pass
            elif status_lama == "Diproses" and status_terkini == "Selesai":
                pass
            else:
                raise HTTPException(
                    status_code=400, 
                    detail="Admin Kabupaten harus melewati status 'Diproses' terlebih dahulu. Urutan: Diterima → Diproses → Selesai"
                )
        
# Update laporan
        # Only update kewenangan_penanganan if provided (not None)
        if kewenangan_penanganan is not None:
            cursor.execute("""
                UPDATE laporan 
                SET status_terkini = %s, kewenangan_penanganan = %s, pesan = %s
                WHERE id_laporan = %s
            """, (status_terkini, kewenangan_penanganan, pesan, id_laporan))
        else:
            cursor.execute("""
                UPDATE laporan 
                SET status_terkini = %s, pesan = %s
                WHERE id_laporan = %s
            """, (status_terkini, pesan, id_laporan))
        
        # Insert ke riwayat
        cursor.execute("""
            INSERT INTO riwayat_status_laporan (id_laporan, id_admin_pemroses, status_update, tanggapan_admin)
            VALUES (%s, %s, %s, %s)
        """, (id_laporan, current_user.get("id_user"), status_terkini, tanggapan_admin or f"Status diubah dari {status_lama} ke {status_terkini}"))
        
        # Notifikasi logic
        is_lower_kewenangan = laporan.get("kewenangan_penanganan") in ["Kecamatan", "Desa"]
        
        if status_terkini == "Diterima" and id_role == 2:
            # Admin kecamatan verifikasi -> notify admin kabupaten
            cursor.execute("SELECT id_user FROM users WHERE id_role = 3 AND id_kabupaten = 1")
            admin_kab = cursor.fetchall()
            for admin in admin_kab:
                cursor.execute("""
                    INSERT INTO notifikasi (id_user, id_laporan, judul, pesan, tipe_notifikasi)
                    VALUES (%s, %s, %s, %s, %s)
                """, (admin["id_user"], id_laporan, "Laporan Diterima Admin Kecamatan", f"Laporan '{judul_laporan}' telah diverifikasi oleh admin kecamatan.", 'status_laporan'))
        
        elif status_terkini == "Diproses" and id_role == 3:
            # Admin kabupaten mulai proses -> notify pelapor
            pesan_notif = f"Laporan '{judul_laporan}' sedang diproses."
            if pesan:
                pesan_notif += f" Catatan admin: {pesan}"
            cursor.execute("""
                INSERT INTO notifikasi (id_user, id_laporan, judul, pesan, tipe_notifikasi)
                VALUES (%s, %s, %s, %s, %s)
            """, (id_pelapor, id_laporan, "Laporan Sedang Diproses", pesan_notif, 'status_laporan'))
        
        elif status_terkini == "Selesai" and id_role == 3:
            # Admin kabupaten selesaikan -> notify pelapor
            pesan_notif = f"Laporan '{judul_laporan}' telah selesai ditangani."
            if pesan:
                pesan_notif += f" Catatan admin: {pesan}"
            cursor.execute("""
                INSERT INTO notifikasi (id_user, id_laporan, judul, pesan, tipe_notifikasi)
                VALUES (%s, %s, %s, %s, %s)
            """, (id_pelapor, id_laporan, "Laporan Selesai", pesan_notif, 'status_laporan'))
        
        elif status_terkini in ["Diproses", "Selesai"] and id_role == 2 and is_lower_kewenangan:
            # Admin kecamatan memproses/menyelesaikan laporan kewenangan kecamatan/desa
            # Notify pelapor
            if status_terkini == "Diproses":
                judul_notif = "Laporan Sedang Diproses"
                pesan_notif = f"Laporan '{judul_laporan}' sedang diproses oleh admin kecamatan."
            else:
                judul_notif = "Laporan Selesai"
                pesan_notif = f"Laporan '{judul_laporan}' telah selesai ditangani oleh admin kecamatan."
            
            if pesan:
                pesan_notif += f" Catatan admin: {pesan}"
            
            cursor.execute("""
                INSERT INTO notifikasi (id_user, id_laporan, judul, pesan, tipe_notifikasi)
                VALUES (%s, %s, %s, %s, %s)
            """, (id_pelapor, id_laporan, judul_notif, pesan_notif, 'status_laporan'))
            
            # Notify admin kabupaten juga
            cursor.execute("SELECT id_user FROM users WHERE id_role = 3 AND id_kabupaten = 1")
            admin_kab = cursor.fetchall()
            for admin in admin_kab:
                cursor.execute("""
                    INSERT INTO notifikasi (id_user, id_laporan, judul, pesan, tipe_notifikasi)
                    VALUES (%s, %s, %s, %s, %s)
                """, (admin["id_user"], id_laporan, f"Laporan {judul_notif} (Kewenangan Kecamatan)", f"Laporan '{judul_laporan}' status diubah ke {status_terkini} oleh admin kecamatan.", 'status_laporan'))
        
        elif status_terkini in ["Diterima", "Ditolak"]:
            # Existing notification to pelapor
            if status_terkini == "Diterima":
                judul_notif = "Laporan Diterima"
                pesan_notif = f"Laporan '{judul_laporan}' telah diverifikasi dan diterima."
                if tanggapan_admin:
                    pesan_notif += f" Catatan admin: {tanggapan_admin}"
            else:
                judul_notif = "Laporan Ditolak"
                alasan = tanggapan_admin or "Tidak ada alasan yang diberikan."
                pesan_notif = f"Laporan '{judul_laporan}' ditolak. Alasan: {alasan}"
            
            cursor.execute("""
                INSERT INTO notifikasi (id_user, id_laporan, judul, pesan, tipe_notifikasi)
                VALUES (%s, %s, %s, %s, %s)
            """, (id_pelapor, id_laporan, judul_notif, pesan_notif, 'status_laporan'))
        
        db.commit()
        return {"message": "Status laporan berhasil diperbarui"}
    finally:
        cursor.close()
        db.close()

def get_riwayat_laporan(id_laporan: int, current_user: dict):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        # Cek laporan exists
        cursor.execute("SELECT id_laporan FROM laporan WHERE id_laporan = %s", (id_laporan,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Laporan tidak ditemukan")
        
        query = """
            SELECT * FROM riwayat_status_laporan 
            WHERE id_laporan = %s 
            ORDER BY created_at ASC
        """
        cursor.execute(query, (id_laporan,))
        riwayat = cursor.fetchall()
        return {"data": riwayat}
    finally:
        cursor.close()
        db.close()

def delete_laporan(id_laporan: int, current_user: dict):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        # Cek laporan exists
        cursor.execute("SELECT id_pelapor, status_terkini FROM laporan WHERE id_laporan = %s", (id_laporan,))
        laporan = cursor.fetchone()
        
        if not laporan:
            raise HTTPException(status_code=404, detail="Laporan tidak ditemukan")
        
        id_user = current_user.get("id_user")
        id_role = current_user.get("id_role")
        
        if id_role == 1 and laporan["id_pelapor"] != id_user:
            raise HTTPException(status_code=403, detail="Hanya pelapor yang bisa menghapus laporan")
        
        if laporan["status_terkini"] not in ["Menunggu Verifikasi"]:
            raise HTTPException(status_code=400, detail="Hanya laporan Menunggu Verifikasi yang bisa dihapus")
        
        cursor.execute("DELETE FROM laporan WHERE id_laporan = %s", (id_laporan,))
        db.commit()
        
        return {"message": "Laporan berhasil dihapus"}
    finally:
        cursor.close()
        db.close()