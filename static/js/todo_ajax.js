/**
 * Progressive-enhancement AJAX handler for task, subtask, and daily checklist
 * toggle/delete forms. Updates the UI immediately without a full-page reload
 * and falls back cleanly to normal form submission if anything fails.
 */
(function () {
    "use strict";

    function updateBoardCounters() {
        const boardTasks = document.querySelectorAll("[data-task-row]");
        if (boardTasks.length || document.getElementById("wl-board-task-counter")) {
            let total = 0;
            let completed = 0;
            boardTasks.forEach((row) => {
                total += 1;
                if (row.dataset.completed === "true") {
                    completed += 1;
                }
            });
            const pct = total ? Math.floor((completed / total) * 100) : 0;
            const counter = document.getElementById("wl-board-task-counter");
            const bar = document.getElementById("wl-board-task-bar");
            if (counter) {
                counter.textContent = `${completed} / ${total} (${pct}%)`;
            }
            if (bar) {
                bar.style.width = `${pct}%`;
            }
        }

        document.querySelectorAll("[data-phase-card]").forEach((card) => {
            const tasks = card.querySelectorAll("[data-task-row]");
            const total = tasks.length;
            let completed = 0;
            tasks.forEach((row) => {
                if (row.dataset.completed === "true") {
                    completed += 1;
                }
            });
            const phaseCounter = card.querySelector("[data-phase-task-counter]");
            if (phaseCounter) {
                const label = total === 1 ? "task" : "tasks";
                phaseCounter.textContent = `${completed} / ${total} ${label} completed`;
            }
        });

        document.querySelectorAll("[data-task-row]").forEach((taskRow) => {
            const subs = taskRow.querySelectorAll("[data-subtask-row]");
            const badge = taskRow.querySelector("[data-subtask-counter]");
            if (badge) {
                if (!subs.length) {
                    badge.classList.add("d-none");
                } else {
                    let subDone = 0;
                    subs.forEach((s) => {
                        if (s.dataset.completed === "true") {
                            subDone += 1;
                        }
                    });
                    badge.classList.remove("d-none");
                    badge.textContent = `${subDone}/${subs.length} subtasks`;
                }
            }
        });

        const checklistItems = document.querySelectorAll("[data-todo-row]");
        const checklistBar = document.getElementById("wl-daily-todo-bar");
        const checklistCounter = document.getElementById("wl-daily-todo-counter");
        const checklistSub = document.getElementById("wl-daily-todo-subcounter");
        if (checklistBar || checklistCounter) {
            const total = checklistItems.length;
            let done = 0;
            checklistItems.forEach((item) => {
                if (item.dataset.completed === "true") {
                    done += 1;
                }
            });
            const pct = total ? Math.floor((done / total) * 100) : 0;
            if (checklistCounter) {
                checklistCounter.textContent = `${done} / ${total} (${pct}%)`;
            }
            if (checklistSub) {
                checklistSub.textContent = `${done} / ${total}`;
            }
            if (checklistBar) {
                checklistBar.style.width = `${pct}%`;
                checklistBar.setAttribute("aria-valuenow", String(pct));
            }
        }
    }

    function applyToggleUI(form, kind, isCompleted) {
        const icon = form.querySelector("i.bi");
        const row = form.closest("[data-subtask-row], [data-task-row], [data-todo-row]");
        if (row) {
            row.dataset.completed = isCompleted ? "true" : "false";
        }
        if (icon) {
            if (kind === "subtask") {
                icon.className = isCompleted
                    ? "bi bi-check-square-fill text-success"
                    : "bi bi-square text-secondary";
            } else {
                icon.className = isCompleted
                    ? "bi bi-check-circle-fill text-success"
                    : "bi bi-circle text-secondary";
            }
        }
        const titleEl = row ? row.querySelector("[data-item-title]") : null;
        if (titleEl) {
            if (isCompleted) {
                titleEl.classList.add("text-decoration-line-through", "text-muted");
                titleEl.classList.remove("fw-semibold", "fw-medium", "text-dark");
            } else {
                titleEl.classList.remove("text-decoration-line-through", "text-muted");
                if (kind === "task") {
                    titleEl.classList.add("fw-semibold", "text-dark");
                } else if (kind === "subtask") {
                    titleEl.classList.add("text-dark");
                } else {
                    titleEl.classList.add("fw-medium");
                }
            }
        }
        updateBoardCounters();
    }

    document.addEventListener("submit", async function (event) {
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) {
            return;
        }

        const toggleKind = form.dataset.ajaxToggle;
        const deleteKind = form.dataset.ajaxDelete;
        if (!toggleKind && !deleteKind) {
            return;
        }

        event.preventDefault();
        const btn = form.querySelector("button[type='submit']");
        if (btn && btn.disabled) {
            return;
        }

        const row = form.closest("[data-subtask-row], [data-task-row], [data-todo-row]");
        const wasCompleted = row ? row.dataset.completed === "true" : false;

        if (toggleKind) {
            applyToggleUI(form, toggleKind, !wasCompleted);
        }
        if (btn) {
            btn.disabled = true;
        }

        try {
            const response = await fetch(form.action, {
                method: "POST",
                body: new FormData(form),
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                    Accept: "application/json",
                },
                credentials: "same-origin",
            });

            if (response.redirected) {
                window.location.href = response.url;
                return;
            }
            const data = await response.json();
            if (!response.ok || !data.ok) {
                throw new Error(data.error || "Request failed");
            }

            if (toggleKind) {
                applyToggleUI(form, toggleKind, Boolean(data.is_completed));
            } else if (deleteKind && row) {
                row.remove();
                updateBoardCounters();
            }
        } catch (_err) {
            if (toggleKind) {
                applyToggleUI(form, toggleKind, wasCompleted);
            }
        } finally {
            if (btn) {
                btn.disabled = false;
            }
        }
    });
})();
