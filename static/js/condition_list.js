// condition_list.js: the conditions the events give after the transformer steps (lib/transform_preview.condition_counts),
// one tick each with its trial counts. Refs come from events files: text only, never HTML.
(function () {
    'use strict';

    // conditions: {runs, conditions: [{ref, total, min, max, zero_runs, zero_examples, default}]}; ticks: ref -> bool
    // (a ref without a tick takes its default); onChange(ref, checked).
    function render(container, {runs, conditions}, ticks, onChange) {
        container.replaceChildren(...conditions.map((c) => {
            const box = document.createElement('input');
            Object.assign(box, {type: 'checkbox', className: 'form-check-input', value: c.ref, checked: ticks[c.ref] ?? c.default});
            box.addEventListener('change', () => onChange(c.ref, box.checked));
            const counts = document.createElement('span');
            counts.className = 'text-muted ms-2';
            counts.textContent = `${c.total} trials · ${c.min}–${c.max} per run`;
            const row = document.createElement('label');
            row.className = 'cond-row form-check small d-block';
            row.append(box, ' ', c.ref, counts);
            if (c.zero_runs > 0) {
                row.classList.add('cond-empty');
                const empty = document.createElement('span');
                empty.className = 'ms-1';
                empty.textContent = `· none in ${c.zero_runs} of ${runs} runs`;
                empty.title = c.zero_examples.join(', ');
                row.append(empty);
            }
            return row;
        }));
    }

    window.ConditionList = {render};
})();
