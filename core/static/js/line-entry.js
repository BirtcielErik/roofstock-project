// Line-entry tables (supplier receipts and material orders).
// HTMX fetches type-ahead results and new rows; this script handles what happens inside a row:
// picking a result, changing or removing it, the negative-quantity hint ("Removes stock" on
// receipts, "Return" on orders), the "leaves stock at" hint (orders), and money totals.
(() => {
  const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  const DASH = '<span class="opacity-40">—</span>';
  const rowOf = (el) => el.closest("[data-line-row]");
  const variantInput = (row) => row.querySelector("input[type=hidden][name$='-variant']");
  // The row's own cells only: open result options carry the same data-* attributes.
  const cell = (row, name) => row.querySelector(`:scope > td[data-${name}]`);
  // Lines already saved on the order being edited, by variant id: {qty, price}. The on-hand
  // count already includes a saved quantity, and a saved line keeps its saved price.
  let savedLines;
  const saved = (variantId) => {
    savedLines ??= JSON.parse(document.getElementById("saved-lines")?.textContent || "{}");
    return savedLines[variantId];
  };

  function showPicked(row, picked) {
    row.querySelector("[data-picked]").classList.toggle("hidden", !picked);
    row.querySelector("[data-search]").classList.toggle("hidden", picked);
  }

  function closeResults(scope = document) {
    scope.querySelectorAll("[data-results]").forEach((box) => box.replaceChildren());
  }

  // Result lists are position: fixed so the table's scroll container can't clip them;
  // keep each open list pinned under its search input.
  function placeResults(box) {
    const input = box.closest("[data-search]")?.querySelector("input");
    if (!input || !box.hasChildNodes()) return;
    const rect = input.getBoundingClientRect();
    box.style.left = `${rect.left}px`;
    box.style.top = `${rect.bottom + 4}px`;
    box.style.width = `${Math.max(rect.width, 320)}px`;
    box.style.maxHeight = `${Math.max(window.innerHeight - rect.bottom - 12, 160)}px`;
  }

  const placeOpenResults = () => document.querySelectorAll("[data-results]").forEach(placeResults);
  window.addEventListener("resize", placeOpenResults);
  window.addEventListener("scroll", placeOpenResults, true); // capture: catches inner scrollers too

  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.target.matches?.("[data-results]")) placeResults(event.detail.target);
  });

  function pick(option) {
    const row = rowOf(option);
    variantInput(row).value = option.dataset.variantId;
    row.querySelector("[data-picked-label]").innerHTML =
      option.querySelector("[data-variant-label]").innerHTML;
    cell(row, "on-hand").textContent = option.dataset.onHand;
    const price = cell(row, "price");
    if (price) price.dataset.price = saved(option.dataset.variantId)?.price ?? option.dataset.price ?? "";
    showPicked(row, true);
    closeResults(row);
    row.querySelector("[data-line-qty]")?.focus();
    update(row);
  }

  function unpick(row) {
    variantInput(row).value = "";
    cell(row, "on-hand").innerHTML = DASH;
    const price = cell(row, "price");
    if (price) price.dataset.price = "";
    showPicked(row, false);
    const search = row.querySelector("[data-search] input");
    search.focus();
    search.select();
    update(row);
  }

  function update(row) {
    const qty = Number.parseInt(row.querySelector("[data-line-qty]")?.value, 10);
    row.querySelector("[data-negative-hint]")?.classList.toggle("hidden", !(qty < 0));
    updateStockHint(row, qty);

    const priceCell = cell(row, "price");
    const totalCell = cell(row, "line-total");
    if (priceCell) {
      const price = Number.parseFloat(priceCell.dataset.price);
      priceCell.innerHTML = Number.isNaN(price) ? DASH : usd.format(price);
      if (totalCell) {
        const known = !Number.isNaN(price) && !Number.isNaN(qty);
        totalCell.innerHTML = known ? usd.format(price * qty) : DASH;
        totalCell.dataset.amount = known ? price * qty : "";
      }
    }
    updateTotal(row.closest("[data-line-table]"));
  }

  // Warn before saving when a line would leave stock below zero. The table's data-sign says
  // which way a positive quantity moves stock (-1 on orders). Saving is still allowed.
  function updateStockHint(row, qty) {
    const hint = row.querySelector("[data-stock-hint]");
    if (!hint) return;
    const sign = Number.parseInt(row.closest("[data-line-table]")?.dataset.sign ?? "1", 10);
    const onHand = Number.parseInt(cell(row, "on-hand").textContent, 10);
    const already = saved(variantInput(row).value)?.qty ?? 0;
    const after = onHand + sign * (qty - already);
    const short = !Number.isNaN(onHand) && !Number.isNaN(qty) && after < 0;
    hint.textContent = short ? `⚠ Leaves stock at ${after}. You can still save.` : "";
    hint.classList.toggle("hidden", !short);
  }

  function updateTotal(table) {
    const out = table?.querySelector("[data-lines-total]");
    if (!out) return;
    let sum = 0;
    let any = false;
    table.querySelectorAll("[data-line-total]").forEach((cell) => {
      if (cell.dataset.amount) {
        sum += Number.parseFloat(cell.dataset.amount);
        any = true;
      }
    });
    out.innerHTML = any ? usd.format(sum) : DASH;
  }

  document.addEventListener("click", (event) => {
    const option = event.target.closest("[data-variant-option]");
    if (option) return pick(option);

    const change = event.target.closest("[data-change-variant]");
    if (change) return unpick(rowOf(change));

    const remove = event.target.closest("[data-remove-line]");
    if (remove) {
      const table = remove.closest("[data-line-table]");
      rowOf(remove).remove();
      return updateTotal(table);
    }

    // A click anywhere else closes open result lists.
    if (!event.target.closest("[data-search]")) closeResults();
  });

  document.addEventListener("input", (event) => {
    if (event.target.matches("[data-line-qty]")) update(rowOf(event.target));
  });

  document.addEventListener("keydown", (event) => {
    const search = event.target.closest("[data-search] input");
    if (!search) return;
    if (event.key === "Escape") closeResults(rowOf(search));
    if (event.key === "Enter") {
      // Enter picks the first match instead of submitting the whole form.
      event.preventDefault();
      const first = rowOf(search).querySelector("[data-variant-option]");
      if (first) pick(first);
    }
  });

  // Fill in hints and totals for server-rendered rows (initial page, re-shown after errors,
  // and rows added by "Add line").
  document.addEventListener("htmx:load", (event) => {
    const root = event.detail.elt;
    const rows = root.matches?.("[data-line-row]")
      ? [root]
      : [...(root.querySelectorAll?.("[data-line-row]") ?? [])];
    rows.forEach(update);
  });
})();
