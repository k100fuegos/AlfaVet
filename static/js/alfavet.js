document.addEventListener("DOMContentLoaded", function () {
  // Inyectar CSRF en peticiones HTMX
  document.body.addEventListener("htmx:configRequest", function (event) {
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content");
    if (csrfToken) {
      event.detail.headers["X-CSRFToken"] = csrfToken;
    }
  });

  // Toggle de barra lateral en pantallas pequeñas
  const sidebarToggle = document.getElementById("sidebarToggleBtn");
  const sidebar = document.getElementById("alfavetSidebar");
  if (sidebarToggle && sidebar) {
    sidebarToggle.addEventListener("click", function () {
      sidebar.classList.toggle("show");
    });
  }
});

