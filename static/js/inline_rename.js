/**
 * Inline double-click rename helper.
 * Markup expected:
 *   <span class="wl-renameable" data-rename-target="rename-form-id" title="Double-click to rename">Label</span>
 *   <form id="rename-form-id" method="post" action="..." class="d-none">
 *       {% csrf_token %}
 *       <input type="text" name="title" value="..." class="form-control form-control-sm">
 *   </form>
 */
(function () {
    function activateRename(labelEl) {
        var formId = labelEl.getAttribute("data-rename-target");
        if (!formId) return;
        var form = document.getElementById(formId);
        if (!form) return;
        var input = form.querySelector('input[type="text"], input:not([type="hidden"])');
        if (!input) return;

        var originalValue = input.value;
        var finished = false;

        labelEl.classList.add("d-none");
        form.classList.remove("d-none");
        input.focus();
        input.select();

        function cancel() {
            if (finished) return;
            finished = true;
            input.value = originalValue;
            form.classList.add("d-none");
            labelEl.classList.remove("d-none");
        }

        function commit() {
            if (finished) return;
            var trimmed = input.value.trim();
            if (!trimmed || trimmed === originalValue.trim()) {
                cancel();
                return;
            }
            finished = true;
            input.value = trimmed;
            form.submit();
        }

        input.onkeydown = function (evt) {
            if (evt.key === "Enter") {
                evt.preventDefault();
                commit();
            } else if (evt.key === "Escape") {
                evt.preventDefault();
                cancel();
            }
        };

        input.onblur = function () {
            commit();
        };
    }

    document.addEventListener("dblclick", function (evt) {
        var target = evt.target.closest(".wl-renameable");
        if (!target) return;
        evt.preventDefault();
        if (window.getSelection) {
            window.getSelection().removeAllRanges();
        }
        activateRename(target);
    });
})();
