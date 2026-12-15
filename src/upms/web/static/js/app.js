(() => {
  "use strict";

  const root = document.documentElement;

  document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const next = root.dataset.theme === "dark" ? "light" : "dark";
      root.dataset.theme = next;
      document.cookie = `theme=${next}; path=/; max-age=31536000; samesite=strict`;
      button.setAttribute("aria-pressed", String(next === "dark"));
      button.textContent = next === "dark" ? "Tema terang" : "Tema gelap";
    });
  });

  const menuButton = document.querySelector("[data-menu-toggle]");
  const sidebar = document.getElementById("sidebar");
  if (menuButton && sidebar) {
    menuButton.addEventListener("click", () => {
      const open = sidebar.classList.toggle("is-open");
      menuButton.setAttribute("aria-expanded", String(open));
    });
  }

  const clock = document.querySelector("[data-clock]");
  if (clock) {
    const offset = Date.parse(clock.dataset.clock) - Date.now();
    const pad = (n) => String(n).padStart(2, "0");
    const tick = () => {
      const now = new Date(Date.now() + offset);
      clock.textContent = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
    };
    tick();
    setInterval(tick, 1000);
  }

  const markChanged = (before, container) => {
    container.querySelectorAll("[data-readout]").forEach((readout) => {
      const key = readout.dataset.readout;
      if (before.has(key) && before.get(key) !== readout.dataset.value) {
        readout.classList.add("is-changed");
        setTimeout(() => readout.classList.remove("is-changed"), 600);
      }
    });
  };

  const refresh = async (container) => {
    const before = new Map(
      [...container.querySelectorAll("[data-readout]")].map((el) => [el.dataset.readout, el.dataset.value])
    );
    try {
      const response = await fetch(container.dataset.refreshUrl, { headers: { "X-Fragment": "1" } });
      if (response.status === 401) {
        window.location.assign("/login");
        return;
      }
      if (!response.ok) throw new Error(String(response.status));
      container.innerHTML = await response.text();
      markChanged(before, container);
    } catch {
      const failed = container.querySelector("[data-refresh-failed]");
      if (failed) failed.hidden = false;
    }
  };

  document.querySelectorAll("[data-refresh-url]").forEach((container) => {
    const seconds = Number(container.dataset.refreshSeconds || "10");
    setInterval(() => refresh(container), seconds * 1000);
    container.addEventListener("click", (event) => {
      if (event.target.closest("[data-refresh-now]")) refresh(container);
    });
  });

  document.querySelectorAll("form[data-track-changes]").forEach((form) => {
    const initial = new FormData(form);
    const snapshot = () => JSON.stringify([...new FormData(form).entries()]);
    const start = JSON.stringify([...initial.entries()]);
    form.addEventListener("input", () => form.classList.toggle("is-dirty", snapshot() !== start));
    form.addEventListener("reset", () => setTimeout(() => form.classList.remove("is-dirty"), 0));
  });

  document.querySelectorAll("[data-dialog-open]").forEach((button) => {
    const dialog = document.getElementById(button.dataset.dialogOpen);
    if (!dialog) return;
    button.addEventListener("click", () => {
      dialog.showModal();
      const cancel = dialog.querySelector("[data-dialog-close]");
      if (cancel) cancel.focus();
    });
    dialog.querySelectorAll("[data-dialog-close]").forEach((close) =>
      close.addEventListener("click", () => dialog.close())
    );
  });
})();
