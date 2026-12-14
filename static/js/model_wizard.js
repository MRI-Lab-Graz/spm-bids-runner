// model_wizard.js -- renders the wizard form and collects choices. All logic lives in lib/ (/api/wizard/scan,
// /api/transform/conditions, /api/wizard/build). Server strings go in via textContent/DOM nodes, never innerHTML.
const WIZ = window.SPM_BIDS_RUNNER_WIZARD_CONTEXT;
const STATE_KEY = 'bidspm.wizardState';  // the choices, kept while the Transformer Builder is open
const LAUNCH_KEY = 'bidspm.transformerLaunchContext';
const PENDING_KEY = 'bidspm.pendingTransformerModel';
const wiz = {step: 'task', scanError: false, buildError: false, contrastError: false, edit: 0, built: 0, scan: null, preview: null, model: null, checked: null, runSeq: 0,
             instructions: [], counts: null, ticks: {}, vanished: [], modulators: [], table: null, columns: null, colKey: null, timer: null, seq: 0, scanSeq: 0, countSeq: 0,
             countError: '', pathEdited: false, nameEdited: false};
const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...kids) {
    const {dataset, ...rest} = props;
    const node = Object.assign(document.createElement(tag), rest);
    Object.assign(node.dataset, dataset);
    node.append(...kids);
    return node;
}

function option(value, label) { return el('option', {value, textContent: label ?? value}); }

async function postJson(url, body) {
    const res = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    let data;
    try { data = await res.json(); } catch (e) { throw new Error(`HTTP ${res.status}`); }
    return {status: res.status, data};
}

function showError(msg) {
    $('wiz-error').textContent = msg || '';
    $('wiz-error').hidden = !msg;
}

// ---- choices ----------------------------------------------------------------------------------
// A condition the user never touched takes its default from the counts (lib/transform_preview.py).
function tickedRefs() {
    return (wiz.counts?.conditions || []).filter((c) => wiz.ticks[c.ref] ?? c.default).map((c) => c.ref);
}

function nuisanceChoice() {
    const v = document.querySelector('input[name=wiz-nuisance]:checked')?.value || 'none';
    if (v !== 'custom') return v;
    return [...new Set($('wiz-nuisance-custom').value.split(',').map((s) => s.trim()).filter(Boolean))];  // the server also rejects 1/0 and trial_type.*
}

// A row still being filled in (no name, no weight, a cell that is not a number) is not sent: problems() blocks the step.
function contrastRows() {
    return (wiz.table?.getContrasts() || [])
        .filter((c) => c.Name && c.Weights.length && c.Weights.every(Number.isFinite))
        .map(({Name, ConditionList, Weights}) => ({Name, ConditionList, Weights}));
}

function collectChoices() {
    return {
        task: $('wiz-task').value, name: $('wiz-name').value.trim(), transformations: wiz.instructions,
        regressors: wiz.counts ? tickedRefs() : undefined,  // no counts: the server ticks the defaults and names the problem
        modulators: wiz.modulators, nuisance: nuisanceChoice(),
        contrasts: {auto: $('wiz-auto-contrasts').checked, rows: contrastRows()},
    };
}

function requestBody(extra = {}) {
    return {choices: collectChoices(), bids_dir: WIZ.bidsDir, fmriprep_dir: WIZ.fmriprepDir, space: WIZ.space, ...extra};
}

// ---- build / preview ----------------------------------------------------------------------------
function setEnabled(on) {
    // the readiness panel's own Cancel/Retry stay usable
    document.querySelectorAll('#wiz-form input, #wiz-form select, #wiz-form button').forEach((n) => { if (!n.closest('#wiz-readiness')) n.disabled = !on; });
}

function scheduleBuild() {
    wiz.edit++;
    WizardSteps.render();  // gating reacts at once; the preview follows after the debounce
    clearTimeout(wiz.timer);
    wiz.timer = setTimeout(() => build(), 300);
}

function focusInside(id) {
    return $(id).contains(document.activeElement);
}

// The contrast table's columns: never replace them while the user is typing in it (retried on focusout). A header
// reads "congruent" for trial_type.congruent unless another column would read the same; the cells keep the full ref.
function refreshColumns() {
    if (wiz.table && wiz.columns && JSON.stringify(wiz.columns) !== wiz.colKey && !focusInside('wiz-contrast-table')) {
        wiz.colKey = JSON.stringify(wiz.columns);
        const short = (id) => id.replace(/^trial_type\./, '');
        const ids = wiz.columns;
        wiz.table.setColumns(ids.map((id) => ({id, label: ids.filter((o) => o === short(id) || short(o) === short(id)).length > 1 ? id : short(id)})));
    }
}

// The live preview skips the readiness check (about 30 s on a real study); "Check readiness" runs it as a live job.
async function build() {
    if (!wiz.scan) return;
    const seq = ++wiz.seq;
    const edit = wiz.edit;
    try {
        const {status, data} = await postJson('/api/wizard/build', requestBody({preflight: false}));
        if (seq !== wiz.seq) return;  // a newer request is in flight
        wiz.built = edit;
        wiz.buildError = status !== 200;
        wiz.contrastError = /^contrast |no contrasts|duplicate contrast/.test(data.error || '');  // lib/model_wizard.py _run_contrasts
        wiz.columns = (status === 200 ? data.preview.columns : data.columns) || wiz.columns;  // a contrast error still names them
        if (status !== 200) { refreshColumns(); WizardSteps.render(); return showError(data.error || `HTTP ${status}`); }
        showError(wiz.counts ? '' : wiz.countError);  // without counts the ticks are defaults: keep saying why
        wiz.preview = data.preview;
        wiz.model = data.model;
        renderReview(data.preview);
        refreshColumns();
        WizardSteps.render();
    } catch (e) {
        if (seq !== wiz.seq) return;
        wiz.built = edit;
        wiz.buildError = true;
        wiz.contrastError = false;
        WizardSteps.render();
        showError(`Preview failed: ${e.message}`);
    }
}

function renderReview(preview) {
    const section = (title, items, cls) => {
        const ul = el('ul', {className: 'mb-2 ps-3 ' + (cls || '')}, ...items.map((t) => el('li', {textContent: t})));
        return [el('div', {className: 'fw-bold', textContent: title}), ul];
    };
    const parts = [
        ...section(`Regressors (${preview.regressors.length})`, preview.regressors, 'wiz-regressors'),
        ...section('Nuisance', [preview.nuisance.length ? `${preview.nuisance.length} columns` : 'none']),
        ...section(`Contrasts (${preview.contrasts.length})`, preview.contrasts),
    ];
    // class hooks used by the tests: one .wiz-regressor per regressor, warnings in .wiz-warnings
    parts[1].querySelectorAll('li').forEach((li) => li.classList.add('wiz-regressor'));
    if (preview.warnings.length) {
        const w = section('Warnings', preview.warnings, 'text-warning wiz-warnings');
        parts.push(...w);
    }
    $('wiz-review').replaceChildren(...parts);
}

// ---- transform, regressors, modulators -----------------------------------------------------------------
function stepText(s) {
    const list = (v) => [].concat(v ?? []).join(', ');
    const out = s.Output === undefined ? '' : ` \u2192 ${list(s.Output)}`;
    return s.Name === 'Filter' ? `Filter: ${list(s.Input)} where ${s.Query ?? ''}${out}` : `${s.Name}: ${list(s.Input)}${out}`;
}

function renderSteps() {
    $('wiz-steps-list').replaceChildren(...wiz.instructions.map((s) => el('li', {textContent: stepText(s)})));
}

// The conditions the events give after the steps. prev: the refs ticked before; those the new steps no longer give are
// named (and their ticks forgotten). Returns false when a newer request took over.
async function loadConditions(prev = new Set([...tickedRefs(), ...Object.keys(wiz.ticks).filter((r) => wiz.ticks[r])])) {
    const seq = ++wiz.countSeq;
    let res;
    try {
        res = await postJson('/api/transform/conditions', {bids_dir: WIZ.bidsDir, task: $('wiz-task').value, instructions: wiz.instructions});
    } catch (e) {
        res = {status: 0, data: {error: e.message}};
    }
    if (seq !== wiz.countSeq) return false;
    wiz.counts = res.status === 200 ? res.data : null;
    wiz.countError = wiz.counts ? '' : `The conditions could not be counted: ${res.data.error || `HTTP ${res.status}`}`;
    if (!wiz.counts) showError(wiz.countError);
    const refs = new Set((wiz.counts?.conditions || []).map((c) => c.ref));
    wiz.vanished = wiz.counts ? [...prev].filter((r) => !refs.has(r)) : [];
    wiz.vanished.forEach((r) => delete wiz.ticks[r]);
    renderConditions();
    return true;
}

function renderConditions() {
    ConditionList.render($('wiz-conditions'), wiz.counts || {runs: 0, conditions: []}, wiz.ticks, (ref, on) => {
        wiz.ticks[ref] = on;
        renderModulators();
        scheduleBuild();
    });
    const warnings = [...(wiz.counts?.warnings || [])];
    if (wiz.vanished.length) warnings.unshift(`No longer among the conditions after the steps changed: ${wiz.vanished.join(', ')}`);
    $('wiz-cond-warnings').replaceChildren(...warnings.map((w) => el('li', {textContent: w})));
    renderModulators();
}

// One row per parametric modulator: a ticked regressor, a numeric column of the events (the ones lib accepts), order 1-3.
function renderModulators() {
    const ticked = tickedRefs();
    const numeric = wiz.scan?.numeric || [];
    const select = (field, label, opts, m) => {
        const s = el('select', {className: 'form-select form-select-sm', dataset: {field}},
            ...[...new Set([...opts, m[field]].map(String))].map((o) => option(o)));
        s.value = String(m[field]);
        s.setAttribute('aria-label', label);
        s.addEventListener('change', () => { m[field] = field === 'polynomial' ? Number(s.value) : s.value; scheduleBuild(); });
        return s;
    };
    $('wiz-modulators').replaceChildren(...wiz.modulators.map((m, i) => {
        const remove = el('button', {type: 'button', className: 'btn btn-sm btn-outline-secondary', textContent: '\u00d7', title: 'Remove modulator'});
        remove.setAttribute('aria-label', 'Remove modulator');
        remove.addEventListener('click', () => { wiz.modulators.splice(i, 1); renderModulators(); scheduleBuild(); });
        return el('div', {className: 'wiz-modulator d-flex gap-1 mb-1'},
            select('regressor', 'Regressor', ticked, m), select('column', 'Numeric column', numeric, m),
            select('polynomial', 'Polynomial order', [1, 2, 3], m), remove);
    }));
    $('wiz-add-modulator').disabled = !(ticked.length && numeric.length);
    // a modulator stays when its regressor is unticked (by the user or by changed steps): it is named, never dropped
    const orphans = [...new Set(wiz.modulators.map((m) => m.regressor).filter((r) => !ticked.includes(r)))];
    $('wiz-modulator-note').textContent = orphans.length
        ? `Not ticked, so its modulator cannot be built: ${orphans.join(', ')}. Tick it again or remove the modulator.`
        : numeric.length ? '' : 'The events have no numeric column.';
}

function addModulator() {
    wiz.modulators.push({regressor: tickedRefs()[0], column: wiz.scan.numeric[0], polynomial: 1});
    renderModulators();
    scheduleBuild();
}

// ---- round trip to the Transformer Builder ---------------------------------------------------------------
// The choices wait in sessionStorage; the builder loads the steps from the snapshot and its Apply comes back here.
function openBuilder() {
    // A row still being filled in is never sent; it would come back as an untouched row nothing checks.
    const unfinished = wiz.table?.problems() || [];
    if (unfinished.length) return showError(`Finish or remove the unfinished contrast first: ${unfinished[0]}`);
    const task = $('wiz-task').value;
    const launchId = `wizard-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    try {
        sessionStorage.setItem(STATE_KEY, JSON.stringify({
            projectId: WIZ.projectId, task, name: $('wiz-name').value, savePath: $('wiz-save-path').value,
            nameEdited: wiz.nameEdited, pathEdited: wiz.pathEdited, instructions: wiz.instructions, ticks: wiz.ticks,
            modulators: wiz.modulators, nuisance: document.querySelector('input[name=wiz-nuisance]:checked')?.value || 'none',
            nuisanceCustom: $('wiz-nuisance-custom').value, auto: $('wiz-auto-contrasts').checked, rows: wiz.table.getContrasts(), launchId}));
        sessionStorage.setItem(LAUNCH_KEY, JSON.stringify({
            launchId, returnTo: 'wizard', projectId: WIZ.projectId, bidsDir: WIZ.bidsDir, fmriprepDir: WIZ.fmriprepDir,
            taskFilter: task, inputTasks: [task], nodeLevel: 'Run', sourceScope: 'events',
            modelSnapshot: {Nodes: [{Level: 'Run', Name: 'run_level', Transformations: {Instructions: wiz.instructions}}]}}));
    } catch (e) {
        return showError(`Could not open the Transformer Builder: ${e.message}`);
    }
    window.location.href = WIZ.projectId ? `/transformer-builder/${encodeURIComponent(WIZ.projectId)}` : '/transformer-builder';
}

// The saved choices plus the builder's steps, or null. Only a return to this project's wizard from the launch that saved
// them counts; any wizard return is consumed so it is never applied twice. Without a return (browser Back), the saved
// choices of this project come back with their old steps.
function takeBuilderReturn() {
    try {
        const read = (k) => { try { return JSON.parse(sessionStorage.getItem(k)); } catch (e) { return null; } };
        const back = read(PENDING_KEY);
        const state = read(STATE_KEY);
        const list = (v) => (Array.isArray(v) ? v : []);
        let steps;
        if (back?.returnTo === 'wizard') {
            [STATE_KEY, LAUNCH_KEY, PENDING_KEY].forEach((k) => sessionStorage.removeItem(k));
            steps = back.transformations?.Instructions;
            if (back.projectId !== WIZ.projectId || !state?.launchId || state.launchId !== back.launchId || !Array.isArray(steps)) return null;
        } else {  // browser Back from the builder: no Apply, so the old steps
            if (state?.projectId !== WIZ.projectId) return null;
            if (read(LAUNCH_KEY)?.launchId === state.launchId) sessionStorage.removeItem(LAUNCH_KEY);
            sessionStorage.removeItem(STATE_KEY);
        }
        const old = list(state.instructions);
        return {...state, ticks: state.ticks && typeof state.ticks === 'object' ? state.ticks : {}, modulators: list(state.modulators),
                rows: list(state.rows), oldInstructions: old, instructions: steps || old};  // Back: the same list, counted once
    } catch (e) {
        return null;
    }
}

// ---- scan / setup -------------------------------------------------------------------------------
// The model name may be anything (it is only a label inside the model); the FILE stem is letters, digits, _ - . only, never
// starting with - or . and never containing a separator or '..'.
function fileStem(name) {
    return name.trim().replace(/[^A-Za-z0-9_.-]+/g, '_').replace(/\.{2,}/g, '.').replace(/^[-.]+/, '') || 'model';
}

// WIZ.modelsDir is <derivatives>/models, the folder a relative MODELS_FILE is resolved against (lib/model_path.py)
function defaultSavePath() {
    const dir = (WIZ.modelsDir || 'studies').replace(/\/$/, '');
    return `${dir}/${fileStem($('wiz-name').value)}.json`;
}

// restored: what takeBuilderReturn gave; otherwise the steps, ticks, modulators and contrasts start empty.
async function loadScan(task, restored = null) {
    const seq = ++wiz.scanSeq;
    let data;
    try {
        const res = await postJson('/api/wizard/scan', {bids_dir: WIZ.bidsDir, fmriprep_dir: WIZ.fmriprepDir, task});
        if (seq !== wiz.scanSeq) return;  // a newer scan was requested
        if (res.status !== 200) throw new Error(res.data.error || `HTTP ${res.status}`);
        data = res.data;
    } catch (e) {
        if (seq !== wiz.scanSeq) return;
        wiz.scan = null;
        wiz.scanError = true;
        wiz.seq++;  // an in-flight build must not paint a stale preview
        showError(`Scan failed: ${e.message}`);
        setEnabled(false);
        $('wiz-task').disabled = false;  // allow retrying another task
        WizardSteps.render();
        return;
    }
    showError('');
    setEnabled(true);
    wiz.scanError = false;
    wiz.buildError = false;
    wiz.edit++;
    wiz.scan = data;
    wiz.columns = null;
    wiz.colKey = null;
    wiz.preview = null;
    wiz.model = null;
    const r = restored || {};
    wiz.instructions = r.oldInstructions || [];
    wiz.ticks = r.ticks || {};
    wiz.modulators = r.modulators || [];
    wiz.vanished = [];
    wiz.table = ContrastTable.mount($('wiz-contrast-table'), {contrasts: r.rows || [], onChange: scheduleBuild});
    $('wiz-task').replaceChildren(...data.tasks.map((t) => option(t)));
    $('wiz-task').value = data.task;
    if (restored) {
        Object.assign(wiz, {nameEdited: !!r.nameEdited, pathEdited: !!r.pathEdited});
        $('wiz-name').value = String(r.name ?? '');
        $('wiz-save-path').value = String(r.savePath ?? '');
        $('wiz-nuisance-custom').value = String(r.nuisanceCustom ?? '');
        $('wiz-auto-contrasts').checked = r.auto !== false;
    }
    if (!wiz.nameEdited) $('wiz-name').value = `${data.task}_model`;
    if (!wiz.pathEdited) $('wiz-save-path').value = defaultSavePath();
    const current = restored ? r.nuisance : document.querySelector('input[name=wiz-nuisance]:checked')?.value || 'none';
    const radio = (n, label) => {
        const input = el('input', {type: 'radio', name: 'wiz-nuisance', value: n, id: `wiz-nuisance-radio-${n}`, className: 'form-check-input'});
        return el('div', {className: 'form-check small'}, input, el('label', {className: 'form-check-label', htmlFor: input.id, textContent: label}));
    };
    $('wiz-nuisance').replaceChildren($('wiz-nuisance').querySelector('legend'),
        ...Object.keys(data.nuisance_presets).map((n) => radio(n, n)), radio('custom', 'Custom list'));
    const keep = [...$('wiz-nuisance').querySelectorAll('input')].find((i) => i.value === current) || $('wiz-nuisance').querySelector('input[value=none]');
    keep.checked = true;
    if (keep.value === 'custom') $('wiz-nuisance-details').open = true;
    renderSteps();
    WizardSteps.render();
    if (restored && r.instructions !== r.oldInstructions) {  // count the old steps first: the conditions the new ones no longer give are named
        if (!(await loadConditions(new Set())) || seq !== wiz.scanSeq) return;  // the user picked another task meanwhile
        wiz.instructions = r.instructions;
        renderSteps();
    }
    if (await loadConditions(restored ? undefined : new Set())) build();
}

// ---- live readiness check (shared panel) ------------------------------------------------------------
// The button needs a successful, current build: the job checks exactly the model shown in the summary.
function updateCheck() {
    // Not disabled while the preview is only out of date: the blur of the edited field rebuilds between mousedown and
    // click, which would drop that click. runCheck waits for the build instead.
    const ok = !!(wiz.scan && wiz.model && !wiz.buildError);
    $('wiz-check').disabled = !ok;
    $('wiz-check-hint').textContent = !ok ? 'Build a valid preview first' : wiz.edit !== wiz.built ? 'Updating the preview\u2026' : '';
    const target = $('wiz-readiness');
    const note = target.querySelector('.wiz-stale');
    const stale = wiz.checked !== null && wiz.checked !== wiz.edit;
    if (stale && !note) {
        const n = el('div', {className: 'small text-muted wiz-stale', textContent: 'Out of date: the choices changed after this check. Run it again.'});
        n.setAttribute('aria-live', 'off');  // the panel is a live region; this note must not announce
        target.append(n);
    } else if (!stale && note) note.remove();
}

// Resolves once the preview matches the choices (build() sets wiz.built on success and on failure).
async function whenBuilt() {
    for (let i = 0; i < 600 && wiz.edit !== wiz.built; i++) await new Promise((r) => setTimeout(r, 50));
}

async function runCheck() {
    if (wiz.edit !== wiz.built) {
        await whenBuilt();
        if ($('wiz-check').disabled || wiz.edit !== wiz.built) return;  // the build failed: the hint says so
    }
    const run = ++wiz.runSeq;
    const edit = wiz.edit;
    wiz.checked = null;
    updateCheck();
    ReadinessPanel.run({
        target: $('wiz-readiness'),
        body: {config: {BIDS_DIR: wiz.scan.bids_dir || WIZ.bidsDir, FMRIPREP_DIR: wiz.scan.fmriprep_dir || WIZ.fmriprepDir, SPACE: WIZ.space, TASKS: [$('wiz-task').value]},
               model_json: wiz.model, validator: 'off', actions: ['stats']},
        onDone: () => { if (run === wiz.runSeq) { wiz.checked = edit; updateCheck(); } },  // an older run must not mark a newer one
    });
}

async function save(overwrite = false) {
    const rowProblems = wiz.table?.problems() || [];
    if (rowProblems.length) return showError(`Fix the contrasts before saving: ${rowProblems[0]}`);
    $('wiz-save').disabled = true;
    try {
        const {status, data} = await postJson('/api/wizard/build', requestBody({save_path: $('wiz-save-path').value.trim(), overwrite}));
        if (status === 409 && !overwrite) {
            if (confirm(`File already exists:\n${$('wiz-save-path').value}\n\nOverwrite?\n\nIf the model changes, tick Force when you run it: subjects already computed would otherwise keep the old results.`)) return save(true);
            return;
        }
        if (status !== 200) return showError(data.error || `HTTP ${status}`);
        const put = await fetch(`/api/projects/${WIZ.projectId}`, {  // merges into the stored config (the /config endpoint replaces it)
            method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({config: {models_file: data.saved}})});
        if (!put.ok) return showError(`Model saved to ${data.saved} but the project could not be updated (HTTP ${put.status}).`);
        window.location.href = `/analysis/${WIZ.projectId}`;
    } catch (e) {
        showError(`Save failed: ${e.message}`);
    } finally {
        $('wiz-save').disabled = !wiz.scan;
    }
}

function init() {
    $('wiz-task').addEventListener('change', () => {
        const rows = wiz.table ? wiz.table.getContrasts().length : 0;
        if ((wiz.instructions.length || wiz.modulators.length || rows)
            && !confirm('Changing the task removes the transformer steps, the modulators and the contrasts. Continue?')) {
            $('wiz-task').value = wiz.scan?.task ?? $('wiz-task').value;
            return;
        }
        loadScan($('wiz-task').value);
    });
    $('wiz-form').addEventListener('change', (e) => { if (e.target.name === 'wiz-nuisance') scheduleBuild(); });
    $('wiz-nuisance-custom').addEventListener('input', () => { $('wiz-nuisance-radio-custom').checked = true; });  // typing means "use it"
    $('wiz-nuisance-custom').addEventListener('change', scheduleBuild);
    $('wiz-auto-contrasts').addEventListener('change', scheduleBuild);
    $('wiz-name').addEventListener('change', () => {
        wiz.nameEdited = true; if (!wiz.pathEdited) $('wiz-save-path').value = defaultSavePath(); scheduleBuild(); });
    $('wiz-save-path').addEventListener('input', () => { wiz.pathEdited = true; });
    $('wiz-save').addEventListener('click', () => save());
    $('wiz-check').addEventListener('click', runCheck);
    $('wiz-open-builder').addEventListener('click', openBuilder);
    $('wiz-add-modulator').addEventListener('click', addModulator);
    $('wiz-contrast-table').addEventListener('focusout', () => setTimeout(refreshColumns, 0));
    const back = takeBuilderReturn();
    if (back) wiz.step = 'transform';
    WizardSteps.init();
    loadScan(back?.task || '', back);
}

init();
