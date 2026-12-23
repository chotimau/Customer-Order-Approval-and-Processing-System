(function () {
  "use strict";

  const tbody = document.getElementById("order-items-body");
  const template = document.getElementById("order-item-template");
  const addButton = document.getElementById("add-item-row");
  if (!tbody || !template || !addButton) {
    return;
  }

  function updateUnit(row) {
    const select = row.querySelector(".product-select");
    const display = row.querySelector(".unit-display");
    if (!select || !display) {
      return;
    }
    const option = select.options[select.selectedIndex];
    const unit = option && option.dataset ? option.dataset.unit : "";
    display.textContent = unit || "—";
  }

  function bindRow(row) {
    updateUnit(row);
    const select = row.querySelector(".product-select");
    if (select) {
      select.addEventListener("change", function () {
        updateUnit(row);
      });
    }
    const removeButton = row.querySelector(".remove-item-row");
    if (removeButton) {
      removeButton.addEventListener("click", function () {
        if (tbody.querySelectorAll("tr.item-row").length > 1) {
          row.remove();
        } else {
          if (select) {
            select.value = "";
          }
          const quantity = row.querySelector('input[name="quantity"]');
          if (quantity) {
            quantity.value = "";
          }
          updateUnit(row);
        }
      });
    }
  }

  function addRow() {
    const fragment = template.content.cloneNode(true);
    const row = fragment.querySelector("tr.item-row");
    if (!row) {
      return;
    }
    tbody.appendChild(fragment);
    bindRow(row);
  }

  tbody.querySelectorAll("tr.item-row").forEach(bindRow);
  addButton.addEventListener("click", addRow);
})();
