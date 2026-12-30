# AlfaVet — Sistema Local de Gestión Veterinaria y POS

Sistema web local **Offline-First** desarrollado con **Django 5.2 LTS**, **Bootstrap 5.3 + HTMX + FullCalendar + Chart.js** (estáticos 100% locales en `static/`) y **MariaDB 11.5 (WampServer)** con motor **InnoDB**. Diseñado para operar en una clínica veterinaria y *pet shop* en El Salvador (`$` USD, **IVA 13%** y formato de ticket ajustable).

---

## 1. Requisitos del Sistema
- **Windows 10 / 11**
- **Python 3.14+** (entorno virtual `.venv` incluido)
- **WampServer** con **MariaDB** activo (puerto `3307` en esta instalación; configurable en `.env`)

---

## 2. Arranque para el Personal de la Clínica (1 Clic en Modo App)
1. Asegúrate de que **WampServer** esté iniciado (icono verde).
2. Haz doble clic en **`Iniciar_AlfaVet.vbs`** (en la raíz del proyecto).
   - Si el servidor local no está encendido, lo inicia en segundo plano sin ventana negra usando **Waitress WSGI**.
   - Abre AlfaVet en ventana limpia tipo aplicación (`--app=http://127.0.0.1:8000`).
3. Para crear el acceso directo en el Escritorio de Windows, ejecuta una vez:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\create_desktop_shortcut.ps1
   ```

---

## 3. Tareas Automáticas en Windows (Servidor + Backup Diario)
Ejecuta PowerShell **como Administrador** dentro de `AlfaVet_Proyect` para dejar programado el arranque automático y el respaldo diario de MariaDB (por defecto a las `19:00`):
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_scheduled_tasks.ps1 -BackupTime "19:00"
```
Si más adelante desean abrir AlfaVet desde otro equipo o teléfono en la misma red Wi-Fi local (LAN):
1. En `.env`, cambia `ALFAVET_HOST=0.0.0.0` y agrega la IP local de la PC a `ALLOWED_HOSTS` (ej. `ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.15`).
2. Ejecuta `powershell -ExecutionPolicy Bypass -File .\scripts\install_scheduled_tasks.ps1 -BackupTime "19:00" -EnableLAN`.

---

## 4. Roles Operativos
| Rol | Permisos |
| :--- | :--- |
| **Administrador / Dueño (`ADMIN`)** | Acceso total: costos, márgenes, ajustes de stock, importación Excel, reportes financieros, anulación auditada de ventas, respaldos, usuarios y configuración fiscal. |
| **Veterinario (`VET`)** | Clientes, mascotas, alertas médicas, sala de espera/citas, consultas SOAP, recetas, vacunas/carnet, adjuntos y envío de órdenes clínicas al POS (sin acceso a caja ni costos). |
| **Recepción / Cajero (`CASHIER`)** | Clientes, mascotas, citas/peluquería, sala de espera, terminal POS, apertura/cierre de caja y recordatorios WhatsApp (no ve costos, no modifica historial médico ni anula ventas pasadas). |

---

## 5. Respaldos Locales y Cómo Restaurar MariaDB
- **Respaldo manual desde la web:** *Administración → Respaldos Locales → Generar Respaldo Ahora*.
- **Respaldo automático programado:** `.\scripts\backup_db.ps1` exporta y comprime `.sql.zip` en la carpeta local configurada en `.env` (`BACKUP_LOCAL_DIR`, ej. `C:\Backups_AlfaVet`, memoria USB o carpeta sincronizada de Drive/OneDrive) conservando los últimos 30 archivos.
- **Cómo restaurar un respaldo `.sql.zip`:**
  1. Descomprime el archivo `alfavet_YYYY-MM-DD_HHMMSS.sql.zip` para obtener el `.sql`.
  2. Desde la consola de MariaDB de WampServer (`C:\wamp64\bin\mariadb\mariadb11.5.2\bin\mariadb.exe`):
     ```powershell
     & "C:\wamp64\bin\mariadb\mariadb11.5.2\bin\mariadb.exe" --host=127.0.0.1 --port=3307 -u root alfavet_db -e "SOURCE C:\ruta\al\archivo.sql;"
     ```

---

## 6. Checklist Previo a Puesta en Producción (31 de Diciembre)
1. En `.env`: cambia `DEBUG=False` y genera una nueva `SECRET_KEY` única.
2. Inicia sesión como `admin` (`alfavet2026` en desarrollo) y **cambia la contraseña** desde *Usuarios y Roles*, creando además cuentas reales para el veterinario y cajero.
3. Configura nombre de clínica, NIT, NRC, dirección, formato de ticket (`58mm` / `80mm` / `Carta`) y ruta local de respaldos en *Config. Clínica e IVA*.
4. Carga tu catálogo inicial de productos y servicios con la plantilla Excel desde *Catálogo e Inventario → Excel*.
5. Ejecuta `.\.venv\Scripts\python.exe manage.py collectstatic --noinput` tras cualquier actualización de archivos estáticos.

---

## 7. Verificación Automatizada
```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test apps.accounts apps.clients apps.inventory apps.appointments apps.clinical apps.pos apps.reports -v 2
```
