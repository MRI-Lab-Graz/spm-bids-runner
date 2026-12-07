// contrast_table.js: one row per contrast, one weight cell per design column (BIDS {Name, ConditionList, Weights, Test}).
// A contrast nobody touched is handed back as the very object it came in as; an edited one keeps its other keys,
// and a cell whose text was not changed keeps its original value (e.g. the string "1").
(function () {
    'use strict';
    const NAME_RX = /^[A-Za-z0-9_]+$/;
    const WEIGHT_RX = /^([+-]?(?:\d+\.?\d*|\.\d+))(?:\/(\d+\.?\d*|\.\d+))?$/;

    // '' is 0; '1', '-0.5', '1/3' are numbers; anything else (and division by 0, overflow) is null.
    function parseWeight(text) {
        const s = String(text ?? '').trim();
        if (!s) return 0;
        const m = WEIGHT_RX.exec(s);
        if (!m) return null;
        const value = m[2] === undefined ? Number(m[1]) : Number(m[1]) / Number(m[2]);
        return Number.isFinite(value) ? value : null;
    }

    // Matrix weights (F tests) and lists the table cannot hold one-to-one are shown but not editable.
    function isReadOnly(c) {
        if (!c || typeof c !== 'object') return true;
        const list = c.ConditionList, weights = c.Weights;
        return !Array.isArray(list) || !Array.isArray(weights) || list.length !== weights.length
            || new Set(list).size !== list.length || list.some((cond) => typeof cond !== 'string')
            || weights.some((w) => typeof w !== 'number' && typeof w !== 'string');
    }

    function rowFrom(c) {
        const readOnly = isReadOnly(c);
        const orig = new Map(readOnly ? [] : c.ConditionList.map((cond, i) => [cond, c.Weights[i]]));
        return {orig: c, name: String(c?.Name ?? ''), test: String(c?.Test ?? ''), readOnly, dirty: false,
                origWeights: orig, cells: new Map([...orig].map(([cond, w]) => [cond, String(w)]))};
    }

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function mount(container, {columns = [], contrasts = [], onChange = () => {}} = {}) {
        let cols = columns;
        const rows = contrasts.map(rowFrom);

        function used(row) {
            if (row.readOnly) return Array.isArray(row.orig?.ConditionList) ? row.orig.ConditionList.map(String) : [];
            return [...row.cells].filter(([, text]) => text.trim() !== '').map(([cond]) => cond);
        }

        function allColumns() {
            const ids = new Set(cols.map((c) => c.id));
            const extra = [];
            rows.forEach((row) => used(row).forEach((cond) => {
                if (!ids.has(cond)) { ids.add(cond); extra.push({id: cond, label: cond, extra: true}); }
            }));
            return [...cols, ...extra];
        }

        function changed(row) {
            row.dirty = true;
            onChange();
        }

        function render() {
            const shown = allColumns();
            const table = el('table', 'ct-table table table-sm');
            const head = table.createTHead().insertRow();
            head.appendChild(el('th', 'ct-name-col', 'Name'));
            shown.forEach((c) => {
                const th = el('th', c.extra ? 'ct-extra' : '', c.label);
                th.title = c.id;
                head.appendChild(th);
            });
            head.appendChild(el('th', '', 'Test'));
            head.appendChild(el('th'));
            const body = table.createTBody();
            rows.forEach((row) => {
                const tr = body.insertRow();
                tr.className = 'ct-row';
                if (row.readOnly) tr.title = 'This contrast cannot be edited in the table; it is kept as it is.';
                const name = el('input', 'ct-name form-control form-control-sm');
                name.value = row.name;
                name.disabled = row.readOnly;
                if (!row.orig || typeof row.orig !== 'object' || Array.isArray(row.orig)) name.placeholder = JSON.stringify(row.orig ?? null);
                name.addEventListener('input', () => { row.name = name.value; changed(row); });
                const nameCell = tr.insertCell();
                nameCell.className = 'ct-name-col';
                nameCell.append(name);
                shown.forEach((c) => {
                    const input = el('input', 'ct-weight form-control form-control-sm');
                    input.dataset.condition = c.id;
                    if (row.readOnly) {
                        // F matrix: show this condition's column of weights, e.g. "1 0".
                        const i = Array.isArray(row.orig?.ConditionList) ? row.orig.ConditionList.indexOf(c.id) : -1;
                        const w = row.orig?.Weights;
                        if (i >= 0 && Array.isArray(w)) {
                            input.value = w.every(Array.isArray) ? w.map((r) => r[i]).join(' ') : String(w[i] ?? '');
                        }
                        input.disabled = true;
                    } else {
                        input.value = row.cells.get(c.id) ?? '';
                        input.classList.toggle('is-invalid', parseWeight(input.value) === null);
                        input.addEventListener('input', () => {
                            row.cells.set(c.id, input.value);
                            input.classList.toggle('is-invalid', parseWeight(input.value) === null);
                            changed(row);
                        });
                    }
                    const td = tr.insertCell();
                    if (c.extra) td.className = 'ct-extra';
                    td.append(input);
                });
                tr.insertCell().textContent = row.test;
                const remove = el('button', 'ct-remove btn btn-sm btn-outline-danger', '×');
                remove.type = 'button';
                remove.title = 'Remove contrast';
                remove.addEventListener('click', () => { rows.splice(rows.indexOf(row), 1); render(); onChange(); });
                tr.insertCell().append(remove);
            });
            const wrap = el('div', 'ct-wrap');
            wrap.append(table);
            const add = el('button', 'ct-add btn btn-sm btn-outline-primary', 'Add contrast');
            add.type = 'button';
            add.addEventListener('click', () => {
                rows.push({orig: null, name: '', test: 't', readOnly: false, dirty: true,
                           origWeights: new Map(), cells: new Map()});
                render();
                onChange();
            });
            container.replaceChildren(wrap, add);
        }

        // Cells left as they came keep their value; typed ones are parsed, and typed zeros are left out.
        function weightsOf(row) {
            const order = [...row.origWeights.keys(), ...allColumns().map((c) => c.id)];
            const out = new Map();
            order.forEach((cond) => {
                if (out.has(cond) || !row.cells.has(cond)) return;
                const text = row.cells.get(cond);
                if (row.origWeights.has(cond) && text === String(row.origWeights.get(cond))) {
                    out.set(cond, row.origWeights.get(cond));
                } else if (parseWeight(text) !== 0) {
                    out.set(cond, parseWeight(text));
                }
            });
            return out;
        }

        function getContrasts() {
            return rows.map((row) => {
                if (!row.dirty) return row.orig;
                const weights = weightsOf(row);
                // A Name that is not a string (e.g. 5) stays as it was unless the name field was changed.
                const name = row.orig && row.name === String(row.orig.Name ?? '') ? row.orig.Name : row.name;
                return {...(row.orig || {Test: 't'}), Name: name,
                        ConditionList: [...weights.keys()], Weights: [...weights.values()]};
            });
        }

        function problems() {
            const counts = new Map();
            rows.forEach((row) => counts.set(row.name, (counts.get(row.name) || 0) + 1));
            const out = [];
            rows.forEach((row, i) => {
                if (!row.dirty) return;
                const at = `Row ${i + 1} "${row.name}"`;
                if (!row.orig || row.name !== row.orig.Name) {
                    if (!row.name) out.push(`Row ${i + 1}: give the contrast a name.`);
                    else if (!NAME_RX.test(row.name)) out.push(`${at}: use only letters, digits and _ in the name.`);
                    else if (counts.get(row.name) > 1) out.push(`${at}: another contrast has the same name.`);
                }
                const bad = [...row.cells].filter(([, text]) => parseWeight(text) === null).map(([cond]) => cond);
                if (bad.length) out.push(`${at}: not a number under ${bad.join(', ')} (use e.g. 1, -0.5 or 1/3).`);
                else if ([...weightsOf(row).values()].every((w) => parseWeight(w) === 0)) {
                    out.push(`${at}: every weight is 0.`);
                }
            });
            return out;
        }

        render();
        return {
            getContrasts,
            problems,
            setColumns(next) { cols = next; render(); },
        };
    }

    window.ContrastTable = {mount, parseWeight};
})();
