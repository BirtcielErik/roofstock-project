// Job type-ahead on the material order form. HTMX fetches matching active jobs into
// [data-job-results]; this script copies the picked job into the hidden field.
(() => {
  const picker = () => document.querySelector("[data-job-picker]");
  const results = (root) => root.querySelector("[data-job-results]");

  function show(root, picked) {
    root.querySelector("[data-job-picked]").classList.toggle("hidden", !picked);
    root.querySelector("[data-job-search]").classList.toggle("hidden", picked);
  }

  function pick(option) {
    const root = option.closest("[data-job-picker]");
    root.querySelector("input[type=hidden][name=job]").value = option.dataset.jobId;
    root.querySelector("[data-job-picked-name]").textContent = option.dataset.jobName;
    root.querySelector("[data-job-picked-customer]").textContent = option.dataset.jobCustomer ?? "";
    root.querySelector("[data-testid=job-closed-badge]")?.remove();
    results(root).replaceChildren();
    show(root, true);
    document.querySelector("[data-line-row] [data-search]:not(.hidden) input")?.focus();
  }

  function unpick(root) {
    root.querySelector("input[type=hidden][name=job]").value = "";
    show(root, false);
    const search = root.querySelector("[data-job-search] input");
    search.focus();
    search.select();
  }

  document.addEventListener("click", (event) => {
    const option = event.target.closest("[data-job-option]");
    if (option) return pick(option);
    const change = event.target.closest("[data-change-job]");
    if (change) return unpick(change.closest("[data-job-picker]"));
    const root = picker();
    if (root && !event.target.closest("[data-job-search]")) results(root).replaceChildren();
  });

  document.addEventListener("keydown", (event) => {
    const search = event.target.closest("[data-job-search] input");
    if (!search) return;
    const root = search.closest("[data-job-picker]");
    if (event.key === "Escape") results(root).replaceChildren();
    if (event.key === "Enter") {
      // Enter picks the first match instead of submitting the whole form.
      event.preventDefault();
      const first = root.querySelector("[data-job-option]");
      if (first) pick(first);
    }
  });
})();
