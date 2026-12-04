// Keeps GET filter forms (form[data-url-state]) in step with the address bar.
//
// After Back/Forward, HTMX restores the page either from a sessionStorage snapshot (which holds
// HTML attributes, not what the user had typed, picked or ticked) or from the server. Either way
// the URL is the source of truth, so every named control is reset from the query string.
(function () {
  function syncForms() {
    const params = new URLSearchParams(location.search);
    document.querySelectorAll("form[data-url-state]").forEach((form) => {
      for (const el of form.elements) {
        if (!el.name) continue;
        const value = params.get(el.name);
        if (el.type === "checkbox" || el.type === "radio") {
          el.checked = value === el.value;
        } else if (el.tagName === "SELECT") {
          // Missing or unknown value: the first option is the default, as on the server.
          const match = [...el.options].find((o) => o.value === value);
          el.value = (match || el.options[0] || { value: "" }).value;
        } else if (el.type !== "submit" && el.type !== "button") {
          el.value = value ?? "";
        }
      }
    });
  }

  document.addEventListener("htmx:historyRestore", syncForms);
  // Back/Forward from another page can come from the browser's own page cache.
  window.addEventListener("pageshow", syncForms);
})();
