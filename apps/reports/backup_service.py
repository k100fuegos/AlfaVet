import os
import shutil
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from apps.accounts.audit import log_audit
from apps.accounts.models import ClinicConfig


class BackupError(RuntimeError):
    """Error al generar o listar respaldos locales de MariaDB."""


def find_mariadb_dump_binary() -> str | None:
    wamp_base = Path(r"C:\wamp64\bin\mariadb")
    if wamp_base.exists():
        for exe_name in ("mariadb-dump.exe", "mysqldump.exe"):
            matches = sorted(wamp_base.glob(f"*/bin/{exe_name}"), reverse=True)
            if matches:
                return str(matches[0])

    for name in ("mariadb-dump", "mysqldump"):
        found = shutil.which(name)
        if found:
            return found
    return None


def get_backup_directory(override_dir: str | None = None) -> Path:
    if override_dir:
        return Path(override_dir)
    config = ClinicConfig.get_solo()
    configured = (config.backup_local_path or "").strip()
    if configured:
        return Path(configured)
    return Path(getattr(settings, "BACKUP_LOCAL_DIR", r"C:\Backups_AlfaVet"))


def list_local_backups(target_dir: str | None = None) -> list[dict]:
    folder = get_backup_directory(target_dir)
    if not folder.exists():
        return []

    files = sorted(folder.glob("alfavet_*.sql.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    result = []
    for f in files:
        stat = f.stat()
        result.append(
            {
                "filename": f.name,
                "path": str(f),
                "size_kb": round(stat.st_size / 1024, 1),
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.get_current_timezone()),
            }
        )
    return result


def create_local_backup(
    target_dir: str | None = None,
    user=None,
    request=None,
    keep_last: int = 30,
) -> dict:
    db_cfg = settings.DATABASES["default"]
    if "mysql" not in db_cfg.get("ENGINE", ""):
        raise BackupError("El respaldo automático actual requiere MariaDB / MySQL.")

    dump_bin = find_mariadb_dump_binary()
    if not dump_bin:
        raise BackupError(
            "No se encontró mariadb-dump.exe ni mysqldump.exe (verifica C:\\wamp64\\bin\\mariadb)."
        )

    dest_dir = get_backup_directory(target_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    timestamp = timezone.localtime(timezone.now()).strftime("%Y-%m-%d_%H%M%S")
    sql_filename = f"alfavet_{timestamp}.sql"
    zip_filename = f"{sql_filename}.zip"
    sql_path = dest_dir / sql_filename
    zip_path = dest_dir / zip_filename

    cmd = [
        dump_bin,
        f"--host={db_cfg.get('HOST', '127.0.0.1')}",
        f"--port={db_cfg.get('PORT', 3307)}",
        f"--user={db_cfg.get('USER', 'root')}",
        "--single-transaction",
        "--routines",
        "--triggers",
        "--default-character-set=utf8mb4",
        str(db_cfg["NAME"]),
    ]

    env = os.environ.copy()
    db_pass = db_cfg.get("PASSWORD") or ""
    if db_pass:
        env["MYSQL_PWD"] = str(db_pass)

    try:
        with open(sql_path, "wb") as sql_file:
            proc = subprocess.run(
                cmd,
                stdout=sql_file,
                stderr=subprocess.PIPE,
                env=env,
                check=False,
            )
        if proc.returncode != 0:
            err_msg = proc.stderr.decode("utf-8", errors="ignore").strip()
            raise BackupError(f"Error al exportar MariaDB: {err_msg or 'código ' + str(proc.returncode)}")

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(sql_path, arcname=sql_filename)
    finally:
        if sql_path.exists():
            sql_path.unlink(missing_ok=True)

    # Retener solo los últimos N respaldos
    all_zips = sorted(dest_dir.glob("alfavet_*.sql.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old_file in all_zips[keep_last:]:
        old_file.unlink(missing_ok=True)

    size_bytes = zip_path.stat().st_size
    actor = request if request is not None else user
    if actor is not None:
        log_audit(
            actor,
            action="CREATE_DB_BACKUP",
            model_name="Backup",
            object_id=zip_filename,
            detail=f"Respaldo local generado en '{zip_path}' ({round(size_bytes / 1024, 1)} KB)",
        )

    return {
        "filename": zip_filename,
        "path": str(zip_path),
        "size_bytes": size_bytes,
        "created_at": timezone.now(),
    }

