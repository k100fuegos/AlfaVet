from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("recordatorios/", views.reminders_inbox_view, name="reminders"),
    path("recordatorios/imprimir/", views.reminders_print_view, name="reminders_print"),
    path("recordatorios/marcar/", views.mark_reminder_sent_view, name="mark_reminder_sent"),
    path("financiero/", views.financial_report_view, name="financial"),
    path("financiero/excel-ventas/", views.export_sales_excel_view, name="export_sales_excel"),
    path("financiero/excel-caja/", views.export_cash_excel_view, name="export_cash_excel"),
    path("respaldos/", views.backups_view, name="backups"),
    path("respaldos/ejecutar/", views.backup_run_view, name="backup_run"),
    path("respaldos/descargar/<str:filename>/", views.backup_download_view, name="backup_download"),
]

