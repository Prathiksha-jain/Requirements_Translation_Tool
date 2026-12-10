(() => {
  "use strict";

  // These details enhance the workspace without owning translation or job state.
  const source = document.getElementById("source-text");
  const count = document.getElementById("source-count");
  const clear = document.getElementById("clear");
  const number = new Intl.NumberFormat(document.documentElement.lang || "en");

  const updateCount = () => {
    if (source && count) {
      count.textContent = `${number.format(source.value.length)} characters`;
    }
  };

  source?.addEventListener("input", updateCount);
  source?.addEventListener("change", updateCount);
  // The original clear handler owns the fields; read their value after it runs.
  clear?.addEventListener("click", () => queueMicrotask(updateCount));
  source?.form?.addEventListener("reset", () => queueMicrotask(updateCount));

  const fileInput = document.getElementById("pdf-file");
  const fileName = document.getElementById("pdf-file-name");
  const fileMeta = document.getElementById("pdf-file-meta");
  const defaultFileName = fileName?.textContent || "Choose a PDF document";
  const defaultFileMeta = fileMeta?.textContent || "No file selected";

  const formatSize = bytes => {
    if (bytes < 1024) return `${number.format(bytes)} B`;
    const units = ["KB", "MB", "GB"];
    let size = bytes / 1024;
    let unit = 0;
    while (size >= 1024 && unit < units.length - 1) {
      size /= 1024;
      unit += 1;
    }
    return `${new Intl.NumberFormat(document.documentElement.lang || "en", {
      maximumFractionDigits: 1,
    }).format(size)} ${units[unit]}`;
  };

  const updateFile = () => {
    const file = fileInput?.files?.[0];
    if (fileName) fileName.textContent = file ? file.name : defaultFileName;
    if (fileMeta) fileMeta.textContent = file ? formatSize(file.size) : defaultFileMeta;
  };

  fileInput?.addEventListener("change", updateFile);
  fileInput?.form?.addEventListener("reset", () => queueMicrotask(updateFile));

  const links = [...document.querySelectorAll(".workspace-nav a")]
    .filter(link => ["#translation-form", "#pdf-workflow"].includes(link.getAttribute("href")));
  const sections = links.map(link => document.getElementById(link.hash.slice(1))).filter(Boolean);

  const activate = id => {
    links.forEach(link => {
      const active = link.hash === `#${id}`;
      link.classList.toggle("is-active", active);
      if (active) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  };

  const activateHash = () => {
    const matching = links.find(link => link.hash === window.location.hash);
    if (matching) activate(matching.hash.slice(1));
  };

  links.forEach(link => link.addEventListener("click", () => activate(link.hash.slice(1))));
  window.addEventListener("hashchange", activateHash);

  if (sections.length && "IntersectionObserver" in window) {
    const visible = new Set();
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) visible.add(entry.target);
        else visible.delete(entry.target);
      });
      const nearest = [...visible].sort((a, b) =>
        Math.abs(a.getBoundingClientRect().top) - Math.abs(b.getBoundingClientRect().top)
      )[0];
      if (nearest) activate(nearest.id);
    }, { rootMargin: "-15% 0px -55% 0px", threshold: 0 });
    sections.forEach(section => observer.observe(section));
  }

  if (links.length) activate(links[0].hash.slice(1));
  activateHash();
  updateCount();
  updateFile();
  window.addEventListener("pageshow", () => {
    updateCount();
    updateFile();
    activateHash();
  });
})();
