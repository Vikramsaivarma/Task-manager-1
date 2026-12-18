// Task Manager — UI behaviour: toast dismissal + kanban drag & drop.

document.addEventListener("click", (event) => {
  const close = event.target.closest(".flash-close");
  if (close) {
    close.parentElement.remove();
  }
});

document.querySelectorAll(".flash").forEach((flash, index) => {
  window.setTimeout(() => {
    flash.style.transition = "opacity 0.35s ease, transform 0.35s ease";
    flash.style.opacity = "0";
    flash.style.transform = "translateX(24px)";
    window.setTimeout(() => flash.remove(), 400);
  }, 6000 + index * 400);
});

// Kanban: native HTML5 drag & drop. The arrow buttons remain the no-JS
// (and touch) fallback — dropping just submits the same move form.
const board = document.querySelector(".kb-board");
if (board) {
  document.querySelectorAll(".kb-card").forEach((card) => {
    card.addEventListener("dragstart", (event) => {
      event.dataTransfer.setData("text/plain", card.dataset.taskId);
      event.dataTransfer.effectAllowed = "move";
      card.classList.add("dragging");
    });
    card.addEventListener("dragend", () => {
      card.classList.remove("dragging");
      document.querySelectorAll(".kb-column").forEach((col) => col.classList.remove("drop-hover"));
    });
  });

  document.querySelectorAll(".kb-column").forEach((column) => {
    column.addEventListener("dragover", (event) => {
      event.preventDefault();
      column.classList.add("drop-hover");
    });
    column.addEventListener("dragleave", (event) => {
      // Ignore transitions into child elements of the same column.
      if (!column.contains(event.relatedTarget)) {
        column.classList.remove("drop-hover");
      }
    });
    column.addEventListener("drop", (event) => {
      event.preventDefault();
      column.classList.remove("drop-hover");
      const id = event.dataTransfer.getData("text/plain");
      const card = document.querySelector(`.kb-card[data-task-id="${id}"]`);
      if (!card) {
        return;
      }
      const fromColumn = card.closest(".kb-column");
      if (fromColumn && fromColumn.dataset.status === column.dataset.status) {
        return; // Dropped back in the same column: nothing to update.
      }
      const form = document.createElement("form");
      form.method = "post";
      form.action = card.dataset.moveAction;
      const status = document.createElement("input");
      status.type = "hidden";
      status.name = "status";
      status.value = column.dataset.status;
      const next = document.createElement("input");
      next.type = "hidden";
      next.name = "next";
      next.value = column.dataset.next;
      form.append(status, next);
      document.body.append(form);
      form.submit();
    });
  });
}
