/**
 * AlfaVet Clínica Veterinaria — Sidebar Persistente & Tooltips (100% Offline)
 * - Guarda estado expandido/colapsado en localStorage ("alfavet_sidebar_collapsed").
 * - Activa tooltips de Bootstrap únicamente cuando el sidebar está colapsado en escritorio.
 * - Móvil usa Offcanvas nativo de Bootstrap (sin tapar contenido).
 */
(function () {
  "use strict";

  const STORAGE_KEY = "alfavet_sidebar_collapsed";
  const DESKTOP_MQ = window.matchMedia("(min-width: 992px)");

  function getSavedCollapsed() {
    try {
      return window.localStorage.getItem(STORAGE_KEY) === "1";
    } catch (err) {
      return false;
    }
  }

  function saveCollapsed(isCollapsed) {
    try {
      window.localStorage.setItem(STORAGE_KEY, isCollapsed ? "1" : "0");
    } catch (err) {
      // Ignore storage quota or private mode restrictions
    }
  }

  function initTooltips(sidebar, enable) {
    if (!sidebar || !window.bootstrap || !window.bootstrap.Tooltip) return;
    const links = sidebar.querySelectorAll('[data-av-tooltip="true"]');
    links.forEach(function (el) {
      const existing = window.bootstrap.Tooltip.getInstance(el);
      if (enable && DESKTOP_MQ.matches) {
        if (!existing) {
          new window.bootstrap.Tooltip(el, {
            trigger: "hover focus",
            placement: "right",
            container: "body"
          });
        } else {
          existing.enable();
        }
      } else if (existing) {
        existing.hide();
        existing.disable();
      }
    });
  }

  function updateToggleButton(btn, isCollapsed) {
    if (!btn) return;
    const icon = btn.querySelector("i");
    btn.setAttribute("aria-expanded", String(!isCollapsed));
    const label = isCollapsed ? "Expandir menú lateral" : "Contraer menú lateral";
    btn.setAttribute("aria-label", label);
    btn.setAttribute("title", label);
    if (icon) {
      icon.className = isCollapsed
        ? "bi bi-layout-sidebar-inset"
        : "bi bi-layout-sidebar-inset-reverse";
    }
  }

  function applyState(shell, sidebar, toggleBtns, isCollapsed) {
    if (!shell) return;
    shell.classList.toggle("sidebar-collapsed", isCollapsed);
    toggleBtns.forEach(function (btn) {
      updateToggleButton(btn, isCollapsed);
    });
    initTooltips(sidebar, isCollapsed);
  }

  document.addEventListener("DOMContentLoaded", function () {
    const shell = document.getElementById("alfavetShell");
    const sidebar = document.getElementById("alfavetSidebar");
    const toggleBtns = document.querySelectorAll("[data-av-sidebar-toggle]");

    if (!shell || !sidebar) return;

    let collapsed = getSavedCollapsed();
    applyState(shell, sidebar, toggleBtns, collapsed);

    toggleBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        collapsed = !shell.classList.contains("sidebar-collapsed");
        saveCollapsed(collapsed);
        applyState(shell, sidebar, toggleBtns, collapsed);
      });
    });

    const handleResize = function () {
      initTooltips(sidebar, shell.classList.contains("sidebar-collapsed"));
    };

    if (DESKTOP_MQ.addEventListener) {
      DESKTOP_MQ.addEventListener("change", handleResize);
    } else if (DESKTOP_MQ.addListener) {
      DESKTOP_MQ.addListener(handleResize);
    }
  });
})();
