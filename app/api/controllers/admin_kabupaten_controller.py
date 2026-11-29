from fastapi import HTTPException, UploadFile
from app.core.database import get_db_connection
from app.core.security import get_password_hash, verify_password
from typing import Optional
import cloudinary.uploader

def get_admin_kecamatan_list(current_user: dict) -> dict:
    """Get all admin kecamatan accounts (role 2)"""
    if current_user.get("id_role") != 3:
        raise HTTPException(status_code=403, detail="Hanya admin kabupaten yang diizinkan")
    
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        query = """
            SELECT u.id_user, u.nik, u.email, u.nama_lengkap, u.alamat_domisili, 
                   u.id_kecamatan, u.foto_profile,
                   k.nama_kecamatan
            FROM users u
            LEFT JOIN kecamatan k ON u.id_kecamatan = k.id_kecamatan
            WHERE u.id_role = 2
            ORDER BY k.nama_kecamatan
        """
        cursor.execute(query)
        admins = cursor.fetchall()
        
        # Format response
        for admin in admins:
            if not admin.get("foto_profile"):
                admin["foto_profile"] = f"https://api.dicebear.com/7.x/avataaars/svg?seed={admin['email']}"
        
        return {"data": admins}
    finally:
        cursor.close()
        db.close()

def get_admin_kecamatan_by_id(current_user: dict, id_user: int) -> dict:
    """Get single admin kecamatan by id"""
    if current_user.get("id_role") != 3:
        raise HTTPException(status_code=403, detail="Hanya admin kabupaten yang diizinkan")
    
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        query = """
            SELECT u.id_user, u.nik, u.email, u.nama_lengkap, u.alamat_domisili, 
                   u.id_kecamatan, u.foto_profile,
                   k.nama_kecamatan
            FROM users u
            LEFT JOIN kecamatan k ON u.id_kecamatan = k.id_kecamatan
            WHERE u.id_user = %s AND u.id_role = 2
        """
        cursor.execute(query, (id_user,))
        admin = cursor.fetchone()
        
        if not admin:
            raise HTTPException(status_code=404, detail="Admin kecamatan tidak ditemukan")
        
        if not admin.get("foto_profile"):
            admin["foto_profile"] = f"https://api.dicebear.com/7.x/avataaars/svg?seed={admin['email']}"
        
        return {"data": admin}
    finally:
        cursor.close()
        db.close()

def create_admin_kecamatan(
    current_user: dict,
    nik: str,
    email: str,
    password: str,
    nama_lengkap: str,
    alamat_domisili: str,
    id_kecamatan: int,
    foto_profil: Optional[UploadFile] = None
) -> dict:
    """Create new admin kecamatan account"""
    if current_user.get("id_role") != 3:
        raise HTTPException(status_code=403, detail="Hanya admin kabupaten yang bisa membuat admin kecamatan")
    
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
    
    cursor = db.cursor(dictionary=True)
    
    try:
        # Cek apakah kecamatan sudah punya admin
        cursor.execute("SELECT id_user FROM users WHERE id_role = 2 AND id_kecamatan = %s", (id_kecamatan,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="Kecamatan ini sudah memiliki admin")
        
        # Validasi kecamatan ada
        cursor.execute("SELECT id_kecamatan FROM kecamatan WHERE id_kecamatan = %s", (id_kecamatan,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Kecamatan tidak ditemukan")
        
        # Validasi email/NIK unik
        cursor.execute("SELECT id_user FROM users WHERE email = %s OR nik = %s", (email, nik))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="Email atau NIK sudah terdaftar")
        
        # Upload foto profil jika ada
        foto_url = None
        if foto_profil:
            allowed_types = ["image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"]
            if foto_profil.content_type not in allowed_types:
                raise HTTPException(status_code=400, detail="Format file tidak didukung. Gunakan JPG, PNG, WEBP, atau HEIC")
            
            try:
                upload_result = cloudinary.uploader.upload(
                    foto_profil.file,
                    folder="profile_photos",
                    timeout=60,
                    resource_type="image",
                    format="jpg",
                    quality="auto:good"
                )
                foto_url = upload_result.get("secure_url")
                if not foto_url:
                    raise HTTPException(status_code=500, detail="Gagal upload foto ke Cloudinary")
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Error upload Cloudinary: {str(e)}")
        
        hashed_password = get_password_hash(password)
        
        cursor.execute(
            "INSERT INTO users (nama_lengkap, nik, email, password, alamat_domisili, id_role, id_kecamatan, id_kabupaten, foto_profile) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (nama_lengkap, nik, email, hashed_password, alamat_domisili, 2, id_kecamatan, 1, foto_url)
        )
        db.commit()
        
        return {"message": "Admin kecamatan berhasil dibuat"}
    finally:
        cursor.close()
        db.close()

def update_admin_kecamatan(
    current_user: dict,
    id_user: int,
    nama_lengkap: Optional[str] = None,
    alamat_domisili: Optional[str] = None,
    password_lama: Optional[str] = None,
    password_baru: Optional[str] = None,
    id_kecamatan: Optional[int] = None,
    foto_profil: Optional[UploadFile] = None
) -> dict:
    """Update admin kecamatan account"""
    if current_user.get("id_role") != 3:
        raise HTTPException(status_code=403, detail="Hanya admin kabupaten yang bisa mengedit admin kecamatan")
    
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
    
    cursor = db.cursor(dictionary=True)
    
    try:
        # Cek admin exists
        cursor.execute("SELECT id_user, id_kecamatan, password FROM users WHERE id_user = %s AND id_role = 2", (id_user,))
        admin = cursor.fetchone()
        
        if not admin:
            raise HTTPException(status_code=404, detail="Admin kecamatan tidak ditemukan")
        
        # Validasi kecamatan baru jika diubah
        if id_kecamatan is not None and id_kecamatan != admin["id_kecamatan"]:
            cursor.execute("SELECT id_user FROM users WHERE id_role = 2 AND id_kecamatan = %s AND id_user != %s", (id_kecamatan, id_user))
            if cursor.fetchone():
                raise HTTPException(status_code=400, detail="Kecamatan ini sudah memiliki admin lain")
            
            cursor.execute("SELECT id_kecamatan FROM kecamatan WHERE id_kecamatan = %s", (id_kecamatan,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Kecamatan tidak ditemukan")
        
        # Handle password change if both old and new provided
        if password_lama or password_baru:
            if not password_lama or not password_baru:
                raise HTTPException(status_code=400, detail="Password lama dan baru harus diisi keduanya")
            if not verify_password(password_lama, admin["password"]):
                raise HTTPException(status_code=400, detail="Password lama tidak sesuai")
        
        # Upload foto profil jika ada
        foto_url = None
        if foto_profil:
            allowed_types = ["image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"]
            if foto_profil.content_type not in allowed_types:
                raise HTTPException(status_code=400, detail="Format file tidak didukung. Gunakan JPG, PNG, WEBP, atau HEIC")
            
            try:
                upload_result = cloudinary.uploader.upload(
                    foto_profil.file,
                    folder="profile_photos",
                    timeout=60,
                    resource_type="image",
                    format="jpg",
                    quality="auto:good"
                )
                foto_url = upload_result.get("secure_url")
                if not foto_url:
                    raise HTTPException(status_code=500, detail="Gagal upload foto ke Cloudinary")
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Error upload Cloudinary: {str(e)}")
        
        # Build update query
        update_fields = []
        params = []
        
        if nama_lengkap:
            update_fields.append("nama_lengkap = %s")
            params.append(nama_lengkap)
        
        if alamat_domisili:
            update_fields.append("alamat_domisili = %s")
            params.append(alamat_domisili)
        
        if password_baru:
            update_fields.append("password = %s")
            params.append(get_password_hash(password_baru))
        
        if id_kecamatan is not None:
            update_fields.append("id_kecamatan = %s")
            params.append(id_kecamatan)
        
        if foto_profil is not None:
            update_fields.append("foto_profile = %s")
            params.append(foto_url)
        
        if not update_fields:
            raise HTTPException(status_code=400, detail="Tidak ada data yang diupdate")
        
        params.append(id_user)
        query = f"UPDATE users SET {', '.join(update_fields)} WHERE id_user = %s"
        cursor.execute(query, tuple(params))
        db.commit()
        
        return {"message": "Admin kecamatan berhasil diperbarui"}
    finally:
        cursor.close()
        db.close()

def delete_admin_kecamatan(current_user: dict, id_user: int) -> dict:
    """Delete admin kecamatan account"""
    if current_user.get("id_role") != 3:
        raise HTTPException(status_code=403, detail="Hanya admin kabupaten yang bisa menghapus admin kecamatan")
    
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
    
    cursor = db.cursor(dictionary=True)
    
    try:
        # Cek admin exists
        cursor.execute("SELECT id_user FROM users WHERE id_user = %s AND id_role = 2", (id_user,))
        admin = cursor.fetchone()
        
        if not admin:
            raise HTTPException(status_code=404, detail="Admin kecamatan tidak ditemukan")
        
        cursor.execute("DELETE FROM users WHERE id_user = %s", (id_user,))
        db.commit()
        
        return {"message": "Admin kecamatan berhasil dihapus"}
    finally:
        cursor.close()
        db.close()

def get_available_kecamatan(current_user: dict) -> dict:
    """Get list of kecamatan that don't have admin yet"""
    if current_user.get("id_role") != 3:
        raise HTTPException(status_code=403, detail="Hanya admin kabupaten yang diizinkan")
    
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        query = """
            SELECT k.id_kecamatan, k.nama_kecamatan
            FROM kecamatan k
            WHERE NOT EXISTS (
                SELECT 1 FROM users u WHERE u.id_role = 2 AND u.id_kecamatan = k.id_kecamatan
            )
            ORDER BY k.nama_kecamatan
        """
        cursor.execute(query)
        kecamatan_list = cursor.fetchall()
        
        return {"data": kecamatan_list}
    finally:
        cursor.close()
        db.close()