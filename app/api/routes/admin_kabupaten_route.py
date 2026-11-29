from fastapi import APIRouter, Depends, Form, File, UploadFile
from app.api.controllers import admin_kabupaten_controller
from app.api.deps import get_current_admin_kabupaten_role
from typing import Optional

router = APIRouter(prefix="/admin-kabupaten", tags=["Admin Kabupaten"])

@router.get("/kecamatan", description="Dapatkan semua admin kecamatan")
def get_admin_kecamatan_list(current_user: dict = Depends(get_current_admin_kabupaten_role)):
    return admin_kabupaten_controller.get_admin_kecamatan_list(current_user)

@router.get("/kecamatan/tersedia", description="Dapatkan kecamatan yang belum punya admin")
def get_available_kecamatan(current_user: dict = Depends(get_current_admin_kabupaten_role)):
    return admin_kabupaten_controller.get_available_kecamatan(current_user)

@router.get("/kecamatan/{id_user}", description="Dapatkan detail admin kecamatan tertentu")
def get_admin_kecamatan_by_id(id_user: int, current_user: dict = Depends(get_current_admin_kabupaten_role)):
    return admin_kabupaten_controller.get_admin_kecamatan_by_id(current_user, id_user)

@router.post("/kecamatan", description="Buat akun admin kecamatan baru")
def create_admin_kecamatan(
    nik: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    nama_lengkap: str = Form(...),
    alamat_domisili: str = Form(...),
    id_kecamatan: int = Form(...),
    foto_profil: Optional[UploadFile] = File(None),
    current_user: dict = Depends(get_current_admin_kabupaten_role)
):
    return admin_kabupaten_controller.create_admin_kecamatan(
        current_user=current_user,
        nik=nik,
        email=email,
        password=password,
        nama_lengkap=nama_lengkap,
        alamat_domisili=alamat_domisili,
        id_kecamatan=id_kecamatan,
        foto_profil=foto_profil
    )

@router.put("/kecamatan/{id_user}", description="Update akun admin kecamatan")
def update_admin_kecamatan(
    id_user: int,
    nama_lengkap: Optional[str] = Form(None),
    alamat_domisili: Optional[str] = Form(None),
    password_lama: Optional[str] = Form(None),
    password_baru: Optional[str] = Form(None),
    id_kecamatan: Optional[int] = Form(None),
    foto_profil: Optional[UploadFile] = File(None),
    current_user: dict = Depends(get_current_admin_kabupaten_role)
):
    return admin_kabupaten_controller.update_admin_kecamatan(
        current_user=current_user,
        id_user=id_user,
        nama_lengkap=nama_lengkap,
        alamat_domisili=alamat_domisili,
        password_lama=password_lama,
        password_baru=password_baru,
        id_kecamatan=id_kecamatan,
        foto_profil=foto_profil
    )

@router.delete("/kecamatan/{id_user}", description="Hapus akun admin kecamatan")
def delete_admin_kecamatan(id_user: int, current_user: dict = Depends(get_current_admin_kabupaten_role)):
    return admin_kabupaten_controller.delete_admin_kecamatan(current_user, id_user)