// Product form color rows: keep the swatch dot in step with the preset dropdown, and pick the
// matching preset when a color name is typed (the server does the same on save).
(() => {
  const rowOf = (el) => el.closest("[data-line-row]");

  function showDot(select) {
    const dot = rowOf(select)?.querySelector("[data-swatch-dot]");
    if (!dot) return;
    dot.style.background = select.value || "";
    dot.classList.toggle("border-dashed", !select.value);
  }

  function matchPreset(nameInput) {
    const select = rowOf(nameInput)?.querySelector("[data-swatch-select]");
    if (!select) return;
    const name = nameInput.value.trim().toLowerCase();
    const option = [...select.options].find((o) => o.value && o.text.toLowerCase() === name);
    // Only fill an empty choice, or replace one this script filled: never undo a manual pick.
    if (option && (!select.value || select.dataset.auto === "1")) {
      select.value = option.value;
      select.dataset.auto = "1";
      showDot(select);
    }
  }

  document.addEventListener("change", (event) => {
    if (event.target.matches("[data-swatch-select]")) {
      delete event.target.dataset.auto;
      showDot(event.target);
    }
  });

  document.addEventListener("input", (event) => {
    if (event.target.matches("[data-color-name]")) matchPreset(event.target);
  });
})();
