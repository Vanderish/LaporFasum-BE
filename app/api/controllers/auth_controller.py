from fastapi import HTTPException, status, UploadFile
from app.core.security import get_password_hash, verify_password, create_access_token, ACCESS_TOKEN_EXPIRE_DAYS
from datetime import timedelta
from app.core.database import get_db_connection
from typing import Optional
import cloudinary
import cloudinary.uploader

async def register_user(
    nik: str,
    email: str,
    password: str,
    nama_lengkap: str,
    alamat_domisili: str,
    role_id: int,
    id_kecamatan: Optional[int] = None,
    id_kabupaten: Optional[int] = None,
    foto_ktp: Optional[UploadFile] = None,
    foto_profil: Optional[UploadFile] = None
):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT id_user FROM users WHERE email = %s OR nik = %s", (email, nik))
        if cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email atau NIK sudah terdaftar"
            )
        
        # Validasi khusus admin kecamatan (role 2): 1 kecamatan hanya boleh punya 1 admin
        if role_id == 2:
            if not id_kecamatan:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Admin kecamatan wajib memiliki id_kecamatan"
                )
            
            cursor.execute("SELECT id_kecamatan FROM kecamatan WHERE id_kecamatan = %s", (id_kecamatan,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Kecamatan tidak ditemukan")
            
            cursor.execute("SELECT id_user FROM users WHERE id_role = 2 AND id_kecamatan = %s", (id_kecamatan,))
            if cursor.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Kecamatan ini sudah memiliki admin"
                )
        
        hashed_password = get_password_hash(password)
        
        cursor.execute(
            "INSERT INTO users (nama_lengkap, nik, email, password, alamat_domisili, id_role, id_kecamatan, id_kabupaten) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (nama_lengkap, nik, email, hashed_password, alamat_domisili, role_id, id_kecamatan, id_kabupaten)
        )
        db.commit()
    finally:
        cursor.close()
        db.close()
    
    return {"message": "User berhasil registrasi"}

def login_user(identifier: str, password: str):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT id_user, nik, email, password, nama_lengkap, alamat_domisili, id_role, id_kecamatan, id_kabupaten FROM users WHERE email = %s OR nik = %s", (identifier, identifier))
        user_dict = cursor.fetchone()
    finally:
        cursor.close()
        db.close()
    
    if not user_dict:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kredensial tidak valid",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    if not verify_password(password, user_dict["password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kredensial tidak valid",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    access_token_expires = timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    access_token = create_access_token(
        data={
            "id_user": user_dict["id_user"],
            "nik": user_dict["nik"],
            "email": user_dict["email"],
            "nama_lengkap": user_dict["nama_lengkap"],
            "alamat_domisili": user_dict["alamat_domisili"],
            "id_role": user_dict["id_role"],
            "id_kecamatan": user_dict["id_kecamatan"],
            "id_kabupaten": user_dict["id_kabupaten"]
        }, expires_delta=access_token_expires
    )
    
    return {"access_token": access_token, "token_type": "bearer"}

def login_admin(identifier: str, password: str):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
        
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT id_user, nik, email, password, nama_lengkap, alamat_domisili, id_role, id_kecamatan, id_kabupaten FROM users WHERE email = %s OR nik = %s", (identifier, identifier))
        user_dict = cursor.fetchone()
    finally:
        cursor.close()
        db.close()
    
    if not user_dict:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kredensial tidak valid",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    if not verify_password(password, user_dict["password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kredensial tidak valid",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Validate role - only admin kecamatan (2) or admin kabupaten (3)
    if user_dict["id_role"] not in [2, 3]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Hanya admin yang bisa login di sini"
        )
    
    access_token_expires = timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    access_token = create_access_token(
        data={
            "id_user": user_dict["id_user"],
            "nik": user_dict["nik"],
            "email": user_dict["email"],
            "nama_lengkap": user_dict["nama_lengkap"],
            "alamat_domisili": user_dict["alamat_domisili"],
            "id_role": user_dict["id_role"],
            "id_kecamatan": user_dict["id_kecamatan"],
            "id_kabupaten": user_dict["id_kabupaten"]
        }, expires_delta=access_token_expires
    )
    
    return {"access_token": access_token, "token_type": "bearer"}

def get_kecamatan_list():
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
    
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT id_kecamatan, nama_kecamatan FROM kecamatan ORDER BY nama_kecamatan")
        kecamatan_list = cursor.fetchall()
    finally:
        cursor.close()
        db.close()
    
    return kecamatan_list


def get_user_laporan_stats(id_user: int):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
    
    cursor = db.cursor(dictionary=True)
    
    try:
        query = """
            SELECT 
                COUNT(id_laporan) AS total_laporan_user,
                SUM(CASE WHEN status_terkini = 'Selesai' THEN 1 ELSE 0 END) AS laporan_user_selesai
            FROM laporan 
            WHERE id_pelapor = %s
        """
        cursor.execute(query, (id_user,))
        result = cursor.fetchone()
        
        return {
            "total_laporan_user": int(result["total_laporan_user"] or 0) if result else 0,
            "laporan_user_selesai": int(result["laporan_user_selesai"] or 0) if result else 0
        }
    finally:
        cursor.close()
        db.close()

def verify_reset_password(email: str, nik: str):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
    
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT id_user FROM users WHERE email = %s AND nik = %s", (email, nik))
        user = cursor.fetchone()
        
        if not user:
            raise HTTPException(status_code=404, detail="Email dan NIK tidak cocok")
        
        return {"id_user": user["id_user"], "message": "Verifikasi berhasil"}
    finally:
        cursor.close()
        db.close()

def reset_password(nik: str, email: str, new_password: str):
    db = get_db_connection()
    if not db:
        raise HTTPException(status_code=500, detail="Koneksi database gagal")
    
    cursor = db.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT id_user FROM users WHERE email = %s AND nik = %s", (email, nik))
        user = cursor.fetchone()
        
        if not user:
            raise HTTPException(status_code=404, detail="Email dan NIK tidak cocok")
        
        password_hash = get_password_hash(new_password)
        
        cursor.execute("UPDATE users SET password = %s WHERE id_user = %s", (password_hash, user["id_user"]))
        db.commit()
        
        return {"message": "Password berhasil direset"}
    finally:
        cursor.close()
        db.close()

def register_admin_kecamatan(
    current_user: dict,
    nik: str,
    email: str,
    password: str,
    nama_lengkap: str,
    alamat_domisili: str,
    id_kecamatan: int
):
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
        
        hashed_password = get_password_hash(password)
        
        cursor.execute(
            "INSERT INTO users (nama_lengkap, nik, email, password, alamat_domisili, id_role, id_kecamatan, id_kabupaten) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (nama_lengkap, nik, email, hashed_password, alamat_domisili, 2, id_kecamatan, 1)
        )
        db.commit()
        
        return {"message": "Admin kecamatan berhasil dibuat"}
    finally:
        cursor.close()
        db.close()
