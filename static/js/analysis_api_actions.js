// analysis_api_actions.js
// Extracted from templates/analysis.html: API-backed actions: refresh tasks/spaces, validate/create/open/save model, transformer-builder launch, load latest study.
// Classic script (shared globals); loaded before the inline bootstrap script in analysis.html.

// A task checkbox; `missing` marks one that is saved in the project but not found in the BIDS folder.
function appendTaskCheckbox(container, task, missing = false) {
    const div = document.createElement('div');
    div.className = 'form-check form-check-inline mb-0';
    const box = document.createElement('input');
    box.className = 'form-check-input task-checkbox';
    box.type = 'checkbox';
    box.value = task;
    box.id = `task-${task}`;
    box.addEventListener('change', () => { updateInternalState(); refreshSpaces(); });
    const label = document.createElement('label');
    label.className = 'form-check-label x-small';
    label.htmlFor = box.id;
    label.textContent = task;
    div.append(box, ' ', label);
    if (missing) {
        const badge = document.createElement('span');
        badge.className = 'badge bg-warning text-dark x-small ms-1';
        badge.textContent = 'not found in BIDS';
        div.appendChild(badge);
    }
    container.appendChild(div);
    return box;
}

// --- API CALLS ---
// One request per BIDS folder: concurrent callers share the promise, later ones reuse the answer;
// `force` re-reads a settled answer (explicit refresh) and a failed request is not remembered.
const bidsTasksRequests = new Map();
function fetchBidsTasks(bidsDir, force = false) {
    const known = bidsTasksRequests.get(bidsDir);
    if (known && !(force && known.settled)) return known.promise;
    const entry = {settled: false};
    entry.promise = fetch(`/get_bids_tasks?path=${encodeURIComponent(bidsDir)}`).then(res => res.json());
    entry.promise.then(() => { entry.settled = true; }, () => bidsTasksRequests.delete(bidsDir));
    bidsTasksRequests.set(bidsDir, entry);
    return entry.promise;
}

// False when the last refreshTasks() failed: saved tasks must not then be called missing (the detection broke, not the task).
let tasksDetected = true;

async function refreshTasks() {
    const bidsDir = document.getElementById('input-BIDS_DIR')?.value;
    if (!bidsDir) return;
    const container = document.getElementById('tasks-container');
    try {
        const tasks = await fetchBidsTasks(bidsDir, true);
        tasksDetected = true;
        // a ticked task the dataset does not have stays visible (and saved) until the user unticks it
        const keep = Array.from(container.querySelectorAll('.task-checkbox:checked')).map(cb => cb.value).filter(t => !tasks.includes(t));
        container.innerHTML = '';
        if (tasks.length === 0 && keep.length === 0) container.innerHTML = '<span class="text-muted x-small">No tasks found.</span>';
        tasks.forEach(t => appendTaskCheckbox(container, t));
        keep.forEach(t => { appendTaskCheckbox(container, t, true).checked = true; });
        const modelVal = document.getElementById('input-MODELS_FILE')?.value;
        if (modelVal) refreshModelTasks();
    } catch (e) {
        tasksDetected = false;
        container.innerHTML = '<span class="text-danger x-small">Error detecting tasks.</span>';
    }
}

async function getModelContentFromPath(modelPath) {
    if (!modelPath) throw new Error('No model path specified');
    const response = await fetch(`/file_content?path=${encodeURIComponent(modelPath)}`);
    if (!response.ok) throw new Error('Model file not found');
    const modelText = await response.text();
    return JSON.parse(modelText);
}

async function validateModel() {
    const modelPath = document.getElementById('input-MODELS_FILE')?.value;
    const statusDiv = document.getElementById('model-validation-status');
    const icon = document.getElementById('model-validation-icon');
    const message = document.getElementById('model-validation-message');
    
    if (!modelPath) {
        statusDiv.style.display = 'none';
        return;
    }
    
    try {
        const modelContent = await getModelContentFromPath(modelPath);
        
        const validateResponse = await fetch('/validate_model', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content: modelContent })
        });
        
        const result = await validateResponse.json();
        statusDiv.style.display = 'block';
        
        if (result.valid) {
            icon.innerHTML = '<i class="fas fa-check-circle text-success"></i>';
            if (result.warning) {
                message.textContent = `✓ Valid (${result.warning})`;
                message.classList.add('text-warning');
            } else {
                message.textContent = '✓ Model is valid';
                message.classList.remove('text-warning');
                message.classList.add('text-success');
            }
        } else {
            icon.innerHTML = '<i class="fas fa-times-circle text-danger"></i>';
            message.textContent = `✗ ${result.error}`;
            message.classList.add('text-danger');
        }

        return { valid: !!result.valid, modelContent };
    } catch (e) {
        statusDiv.style.display = 'block';
        icon.innerHTML = '<i class="fas fa-exclamation-triangle text-warning"></i>';
        message.textContent = `Error validating model: ${e.message}`;
        message.classList.add('text-danger');
        return { valid: false, modelContent: null };
    }
}

async function createNewModel() {
    if (currentProjectId) {
        window.location.href = `/model-wizard/${currentProjectId}`;
        return;
    }
    // Suggest a default path based on the current project folder or studies/
    const configFolder = document.getElementById('config-folder')?.value?.trim() || 'studies/';
    const suggestedPath = configFolder.replace(/\/$/, '') + '/model.json';

    const userPath = prompt('Save new model file to:', suggestedPath);
    if (!userPath) return;

    const trimmed = userPath.trim();
    if (!trimmed.endsWith('.json')) {
        document.getElementById('model-validation-message').textContent = 'Path must end with .json';
        document.getElementById('model-validation-status').style.display = 'block';
        return;
    }

    // Pass BIDS dir so the backend can scan tasks + trial_types
    const bidsDir = document.getElementById('input-BIDS_DIR')?.value?.trim() || '';

    async function doCreate(overwrite) {
        const resp = await fetch('/api/model/create', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: trimmed, bids_dir: bidsDir, overwrite })
        });
        return { resp, result: await resp.json() };
    }

    try {
        let { resp, result } = await doCreate(false);

        if (resp.status === 409) {
            if (!confirm(`File already exists:\n${trimmed}\n\nOverwrite?`)) return;
            ({ resp, result } = await doCreate(true));
        }

        if (!result.success) {
            document.getElementById('model-validation-message').textContent = result.error;
            document.getElementById('model-validation-status').style.display = 'block';
            return;
        }

        const taskInfo = result.tasks?.length
            ? `Tasks found: ${result.tasks.join(', ')}`
            : 'No tasks detected – skeleton created.';

        // Set MODELS_FILE and open editor
        const modelInput = document.getElementById('input-MODELS_FILE');
        if (modelInput) {
            modelInput.value = trimmed;
            modelInput.dispatchEvent(new Event('input', { bubbles: true }));
            modelInput.dispatchEvent(new Event('change', { bubbles: true }));
        }

        console.info(`Model created (${result.source}): ${taskInfo}`);
        await openModelEditor();

    } catch (e) {
        document.getElementById('model-validation-message').textContent = 'Failed to create model: ' + e.message;
        document.getElementById('model-validation-status').style.display = 'block';
    }
}

async function openModelEditor(options = {}) {
    const { scrollIntoView = true, showStatus = true } = options;
    const modelPath = document.getElementById('input-MODELS_FILE')?.value?.trim() || '';
    const status = document.getElementById('model-editor-status');
    const pathLabel = document.getElementById('model-editor-path');
    const workspace = document.getElementById('analysis-model-workspace-section');

    if (!modelPath) {
        modelEditorDraft = null;
        if (pathLabel) pathLabel.textContent = 'No model selected.';
        renderModelAccordionEditor();
        if (showStatus && status) {
            status.innerHTML = '<div class="alert alert-warning py-1 x-small mb-0">Set MODELS_FILE first.</div>';
        }
        if (scrollIntoView && workspace) {
            workspace.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
        return;
    }

    if (status && showStatus) {
        status.innerHTML = '<div class="text-muted x-small">Loading model workspace...</div>';
    }

    try {
        const modelContent = await getModelContentFromPath(modelPath);

        modelEditorDraft = structuredClone(modelContent);
        if (pathLabel) pathLabel.textContent = modelPath;
        modelEditorOpenPaths = new Set();
        modelEditorPendingOpenPaths = new Set();

        // Pick up a transformer pipeline built in /transformer-builder and applied
        // while this page was navigated away (see openTransformerBuilder()).
        const pendingTransformerResult = consumePendingTransformerPayload(modelPath);
        if (pendingTransformerResult) {
            if (pendingTransformerResult.appliedToTargetNodes || pendingTransformerResult.staleHandoff) {
                clearPendingTransformerPayload();
                clearTransformerLaunchContext();
            }
        }

        renderModelAccordionEditor();
        showNewConditions(pendingTransformerResult?.appliedToTargetNodes ? pendingTransformerResult : null);

        // Run heavier hint scans in the background to keep first paint fast.
        Promise.allSettled([
            loadBidsTasksForModelEditor().catch(() => {
                modelEditorBidsTasks = [];
            }),
            loadInterestRegressorsForModelEditor(modelContent),
            loadGroupByOptionsForModelEditor()
        ]).then(() => {
            const latestPath = document.getElementById('input-MODELS_FILE')?.value?.trim() || '';
            if (latestPath === modelPath && modelEditorDraft) {
                renderModelAccordionEditor();
            }
        });

        if (pendingTransformerResult && status) {
            const tone = pendingTransformerResult.tone === 'success' ? 'success'
                : pendingTransformerResult.tone === 'warning' ? 'warning'
                : 'info';
            status.innerHTML = `<div class="alert alert-${tone} py-1 x-small mb-0">${escapeHtml(pendingTransformerResult.message)}</div>`;
        } else if (status && showStatus) {
            status.innerHTML = '<div class="alert alert-success py-1 x-small mb-0">Model workspace loaded.</div>';
        } else if (status && !showStatus) {
            status.innerHTML = '';
        }

        if (scrollIntoView && workspace) {
            workspace.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    } catch (e) {
        modelEditorDraft = null;
        renderModelAccordionEditor();
        if (status) {
            status.innerHTML = `<div class="alert alert-danger py-1 x-small mb-0">Could not load model: ${escapeHtml(e.message)}</div>`;
        }
        if (pathLabel) pathLabel.textContent = modelPath;
    }
}

// ---- conditions the applied transformer makes: listed with trial counts, ticked ones added to the Run nodes ----
// The list is for one apply: a newer call (another apply, another model) makes an older response stale, and Add refuses
// when the task or the Run nodes' steps changed since the count.
let newConditionsSeq = 0;
let newConditionsCountedFor = null;

function newConditionsKey(instructions) {
    return JSON.stringify([[].concat(modelEditorDraft?.Input?.task ?? [])[0], runNodes().map(() => instructions)]);
}

function currentConditionsKey() {
    return JSON.stringify([[].concat(modelEditorDraft?.Input?.task ?? [])[0], runNodes().map(node => node.Transformations?.Instructions ?? [])]);
}

async function showNewConditions(result) {
    const seq = ++newConditionsSeq;
    const panel = document.getElementById('new-conditions-panel');
    const status = document.getElementById('new-conditions-status');
    const button = document.getElementById('btn-add-new-conditions');
    document.getElementById('new-conditions').replaceChildren();
    button.disabled = true;
    newConditionsCountedFor = null;
    panel.hidden = !result;
    status.textContent = '';
    if (!result) return;
    const tasks = [].concat(modelEditorDraft?.Input?.task ?? []);
    const key = newConditionsKey(result.instructions);
    let res, data;
    try {
        res = await fetch('/api/transform/conditions', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({bids_dir: document.getElementById('input-BIDS_DIR')?.value?.trim() || '', task: tasks[0], instructions: result.instructions})
        });
        data = await res.json();
    } catch (e) {
        data = {error: e.message};
    }
    if (seq !== newConditionsSeq) return;
    if (!res?.ok) {
        status.textContent = `The conditions could not be counted: ${data?.error || `HTTP ${res?.status}`}`;
        return;
    }
    // a ref's column is the part before the first "."; a true/false Factor column is a bare ref. A step without
    // Output (e.g. a Replace on trial_type) writes its Input in place.
    const made = new Set([...result.generatedColumns, ...result.instructions.flatMap(s => [].concat(s.Output ?? s.Input ?? []))]);
    const counts = {...data, conditions: data.conditions.filter(c => made.has(c.ref.split('.', 1)[0]))};
    const inX = new Set(runNodes().flatMap(node => node.Model?.X ?? []));
    const ticks = Object.fromEntries(counts.conditions.filter(c => inX.has(c.ref)).map(c => [c.ref, true]));
    ConditionList.render(document.getElementById('new-conditions'), counts, ticks, () => {});
    newConditionsCountedFor = key;
    button.disabled = false;
}

function runNodes() {
    return (modelEditorDraft?.Nodes ?? []).filter(node => String(node?.Level || '').toLowerCase() === 'run');
}

// Adds the ticked refs to Model.X (before the constant 1) and HRF.Variables of each Run node. Removes nothing: dropping
// an old regressor is the user's edit in the design-matrix panel. Refused when two regressors would share an SPM name.
function addNewConditionsToModel() {
    const status = document.getElementById('new-conditions-status');
    if (newConditionsCountedFor !== currentConditionsKey()) {
        status.textContent = 'The task or the transformer steps changed since the conditions were counted; apply the Transformer Builder again.';
        return;
    }
    const ticked = [...document.querySelectorAll('#new-conditions input:checked')].map(box => box.value);
    const spmName = (ref) => ref.slice(ref.indexOf('.') + 1);  // the part after the first "." (lib/model_wizard.py)
    for (const node of runNodes()) {
        const model = node.Model ??= {};
        const x = model.X ??= [];
        const adding = ticked.filter(ref => !x.includes(ref));
        const pattern = x.find(v => typeof v === 'string' && /[*?[]/.test(v));
        if (adding.length && pattern) {
            status.textContent = `The design matrix has the pattern '${pattern}', whose SPM names cannot be checked against new conditions; `
                + 'replace it with the conditions it stands for in the design-matrix panel, then add';
            return;
        }
        const seen = new Map(x.filter(v => typeof v === 'string').map(v => [spmName(v), v]));
        for (const ref of adding) {
            const other = seen.get(spmName(ref));
            if (other) {
                status.textContent = `'${other}' and '${ref}' would get the same name ('${spmName(ref)}') in SPM; untick one or remove the other from the design matrix, `
                    + 'or add a Replace step that gives the values of one of them another name';
                return;
            }
            seen.set(spmName(ref), ref);
        }
    }
    for (const node of runNodes()) {
        const x = node.Model.X;
        const adding = ticked.filter(ref => !x.includes(ref));
        const one = x.indexOf(1);
        x.splice(one < 0 ? x.length : one, 0, ...adding);
        const hrf = node.Model.HRF ??= {};
        const vars = hrf.Variables ??= [];
        vars.push(...ticked.filter(ref => !vars.includes(ref)));
    }
    renderModelAccordionEditor();
    status.textContent = ticked.length ? `In the design matrix: ${ticked.join(', ')}. Save Model to persist it.` : 'Nothing ticked.';
}

// Indices of the model nodes whose accordion panels are open, most recently opened first.
function openNodeIndices() {
    const collectNodePaths = (paths) => Array.from(paths || [])
        .map(path => String(path || '').trim())
        .filter(path => /^Nodes\[\d+\](?:\.|$)/.test(path));
    const domOpenPaths = Array.from(document.querySelectorAll('#model-editor-accordion .accordion-collapse.show'))
        .map(el => el.dataset.jsonPath);
    return [
        ...collectNodePaths(modelEditorPendingOpenPaths),
        ...collectNodePaths(modelEditorOpenPaths),
        ...collectNodePaths(domOpenPaths),
    ].reverse().map(path => Number(path.match(/^Nodes\[(\d+)\]/)[1]));
}

function inferTransformerLaunchNodeLevel() {
    const normalizeLevel = (value) => ['Run', 'Session', 'Subject', 'Dataset']
        .find(level => level.toLowerCase() === String(value || '').trim().toLowerCase()) || '';

    for (const nodeIdx of openNodeIndices()) {
        const node = Array.isArray(modelEditorDraft?.Nodes) ? modelEditorDraft.Nodes[nodeIdx] : null;
        const level = normalizeLevel(node?.Level);
        if (level) return level;
    }

    const configuredNodeName = String(document.getElementById('input-NODE_NAME')?.value || '').trim();
    if (configuredNodeName && Array.isArray(modelEditorDraft?.Nodes)) {
        const configuredNode = modelEditorDraft.Nodes.find(node => String(node?.Name || '').trim() === configuredNodeName);
        const level = normalizeLevel(configuredNode?.Level);
        if (level) return level;
    }

    return '';
}

function inferTransformerLaunchNodeIndex() {
    const [openIdx] = openNodeIndices();
    if (openIdx !== undefined) return openIdx;

    const configuredNodeName = String(document.getElementById('input-NODE_NAME')?.value || '').trim();
    if (configuredNodeName && Array.isArray(modelEditorDraft?.Nodes)) {
        const configuredNodeIdx = modelEditorDraft.Nodes.findIndex(node => String(node?.Name || '').trim() === configuredNodeName);
        if (configuredNodeIdx >= 0) return configuredNodeIdx;
    }

    return null;
}

function persistTransformerLaunchContext(nodeLevel = '') {
    try {
        const inferredNodeLevel = inferTransformerLaunchNodeLevel();
        const inferredNodeIndex = inferTransformerLaunchNodeIndex();
        const normalizedNodeLevel = ['Run', 'Session', 'Subject', 'Dataset']
            .find(level => level.toLowerCase() === String(nodeLevel || '').trim().toLowerCase()) || '';
        const effectiveNodeLevel = normalizedNodeLevel || inferredNodeLevel;
        const launchNode = Number.isInteger(inferredNodeIndex) && Array.isArray(modelEditorDraft?.Nodes)
            ? modelEditorDraft.Nodes[inferredNodeIndex]
            : null;
        const selectedTasks = Array.isArray(modelEditorDraft?.Input?.task)
            ? Array.from(new Set(modelEditorDraft.Input.task.map(task => String(task || '').trim()).filter(Boolean)))
            : [];
        const launchSnapshotSource = (modelEditorDraft && typeof modelEditorDraft === 'object' && !Array.isArray(modelEditorDraft))
            ? modelEditorDraft
            : null;
        const payload = {
            launchId: `transformer-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
            projectId: currentProjectId || '',
            modelPath: document.getElementById('input-MODELS_FILE')?.value?.trim() || '',
            bidsDir: document.getElementById('input-BIDS_DIR')?.value?.trim() || '',
            fmriprepDir: document.getElementById('input-FMRIPREP_DIR')?.value?.trim() || '',
            modelSnapshot: launchSnapshotSource ? structuredClone(launchSnapshotSource) : null,
            launchAt: Date.now(),
            nodeIndex: Number.isInteger(inferredNodeIndex) ? inferredNodeIndex : null,
            nodeName: String(launchNode?.Name || '').trim() || null,
            inputTasks: selectedTasks,
            taskFilter: selectedTasks.length === 1 ? selectedTasks[0] : '',
            nodeLevel: effectiveNodeLevel || null,
            sourceScope: effectiveNodeLevel
                ? (effectiveNodeLevel === 'Run' ? 'events' : 'participants')
                : 'auto'
        };
        try {
            sessionStorage.setItem(TRANSFORMER_LAUNCH_CONTEXT_KEY, JSON.stringify(payload));
        } catch (withSnapshotError) {
            const fallback = { ...payload };
            delete fallback.modelSnapshot;
            try {
                sessionStorage.setItem(TRANSFORMER_LAUNCH_CONTEXT_KEY, JSON.stringify(fallback));
            } catch (fallbackError) {
                try {
                    sessionStorage.removeItem(TRANSFORMER_LAUNCH_CONTEXT_KEY);
                } catch (cleanupError) {
                    // Ignore storage cleanup failures.
                }
                throw fallbackError;
            }
        }
    } catch (e) {
        console.warn('Could not persist transformer launch context:', e);
    }
}

function openTransformerBuilder(nodeLevel = '') {
    persistTransformerLaunchContext(nodeLevel);
    const baseUrl = currentProjectId
        ? `/transformer-builder/${encodeURIComponent(currentProjectId)}`
        : '/transformer-builder';
    window.location.href = baseUrl;
}

async function saveModelEditor() {
    const modelPath = document.getElementById('input-MODELS_FILE')?.value;
    const status = document.getElementById('model-editor-status');

    if (!modelPath) {
        status.innerHTML = '<div class="alert alert-danger py-1 x-small mb-0">Set MODELS_FILE first.</div>';
        return;
    }

    if (!modelEditorDraft || typeof modelEditorDraft !== 'object') {
        status.innerHTML = '<div class="alert alert-danger py-1 x-small mb-0">No editable model loaded.</div>';
        return;
    }

    syncAllModelXHrfVariables();

    const missing = REQUIRED_ROOT_KEYS.filter(k => !(k in modelEditorDraft));
    if (missing.length) {
        status.innerHTML = `<div class="alert alert-danger py-1 x-small mb-0">Missing required keys: ${escapeHtml(missing.join(', '))}</div>`;
        return;
    }

    if (!Array.isArray(modelEditorDraft.Input?.task) || modelEditorDraft.Input.task.length === 0) {
        status.innerHTML = '<div class="alert alert-danger py-1 x-small mb-0">Select at least one Input.task from detected BIDS tasks.</div>';
        return;
    }

    status.innerHTML = '<div class="text-muted x-small">Saving...</div>';

    try {
        const res = await fetch('/file_content', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                path: modelPath,
                content: JSON.stringify(stripLegacyGeneratedColumnsFromModel(modelEditorDraft), null, 2),
                validate_json: true
            })
        });
        const result = await res.json();
        if (!result.success) {
            status.innerHTML = `<div class="alert alert-danger py-1 x-small mb-0">${escapeHtml(result.error)}</div>`;
            return;
        }

        status.innerHTML = '<div class="alert alert-success py-1 x-small mb-0">Model saved.</div>';

        // Refresh task and hint state in the background (no await)
        refreshModelTasks();
    } catch (e) {
        status.innerHTML = `<div class="alert alert-danger py-1 x-small mb-0">Save failed: ${escapeHtml(e.message)}</div>`;
    }
}

async function refreshModelTasks() {
    const modelPath = document.getElementById('input-MODELS_FILE')?.value;
    if (!modelPath) return;
    
    await validateModel();
    
    try {
        const res = await fetch(`/get_model_tasks?path=${encodeURIComponent(modelPath)}`);
        const data = await res.json();
        
        if (data.tasks && Array.isArray(data.tasks)) {
            const checkboxes = document.querySelectorAll('.task-checkbox');
            if (checkboxes.length === 0) return;
            
            checkboxes.forEach(cb => cb.checked = false);
            
            let count = 0;
            data.tasks.forEach(t => {
                const cb = document.getElementById(`task-${t}`);
                if (cb) {
                    cb.checked = true;
                    count++;
                }
            });
            
            updateInternalState();
            refreshSpaces();

            if (count > 0) {
                 const container = document.getElementById('tasks-container');
                 const old = container.querySelector('.badge-model-sync');
                 if (old) old.remove();

                 const badge = document.createElement('span');
                 badge.className = 'badge bg-info text-dark x-small ms-2 badge-model-sync';
                 badge.innerText = 'Synced from Model';
                 container.appendChild(badge);
                 setTimeout(() => badge.remove(), 3000);
            }
        }
    } catch (e) { console.error('Error syncing model tasks:', e); }
}

async function refreshSpaces() {
    const prepDir = document.getElementById('input-FMRIPREP_DIR')?.value;
    if (!prepDir) return;
    
    const tasks = Array.from(document.querySelectorAll('.task-checkbox:checked')).map(cb => cb.value);
    let url = `/get_fmriprep_spaces?path=${encodeURIComponent(prepDir)}`;
    tasks.forEach(t => url += `&tasks=${encodeURIComponent(t)}`);
    
    try {
        const res = await fetch(url);
        const spaces = await res.json();
        const datalist = document.getElementById('spaces-list');
        datalist.innerHTML = '';
        spaces.forEach(s => {
            const opt = document.createElement('option');
            opt.value = s;
            datalist.appendChild(opt);
        });
    } catch (e) { console.error('Error detecting spaces:', e); }
}

async function loadLatestStudy() {
    if (hasProject) return;
    
    const folder = document.getElementById('config-folder')?.value;
    const filename = document.getElementById('study-filename')?.value;
    if (!folder || !filename) return;
    
    const path = folder + filename;
    try {
        const res = await fetch(`/load_config_file?path=${encodeURIComponent(path)}`);
        unifiedStudyConfig = await res.json();
        await syncInternalToForm();
    } catch (err) { console.error('Failed to load study file:', err); }
}

function normalizeSubjectLabel(value) {
    const token = String(value || '').trim();
    if (!token) return '';
    return token.toLowerCase().startsWith('sub-') ? token.slice(4) : token;
}

document.getElementById('btn-select-participants')?.addEventListener('click', async () => {
    const statusEl = document.getElementById('participants-modal-status');
    const missingList = document.getElementById('participants-missing-list');
    const computedList = document.getElementById('participants-computed-list');
    if (statusEl) statusEl.textContent = 'Checking participant status…';
    if (missingList) missingList.innerHTML = '';
    if (computedList) computedList.innerHTML = '';

    getParticipantsModalInstance()?.show();
    updateInternalState();

    try {
        const report = await fetchParticipantsStatus();
        if (report.error) throw new Error(report.error);
        renderParticipantsModal(report);
    } catch (e) {
        if (statusEl) statusEl.textContent = `Failed to check participant status: ${e.message}`;
    }
});

document.getElementById('participantsModal')?.addEventListener('change', (e) => {
    if (e.target.classList && e.target.classList.contains('participant-checkbox')) {
        updateParticipantsSelectionHint();
    }
});

document.getElementById('participants-select-all')?.addEventListener('click', () => {
    document.querySelectorAll('.participant-checkbox').forEach(cb => { cb.checked = true; });
    updateParticipantsSelectionHint();
});
document.getElementById('participants-select-none')?.addEventListener('click', () => {
    document.querySelectorAll('.participant-checkbox').forEach(cb => { cb.checked = false; });
    updateParticipantsSelectionHint();
});
document.getElementById('participants-select-missing')?.addEventListener('click', () => {
    document.querySelectorAll('.participant-checkbox').forEach(cb => {
        const entry = findParticipantEntry(cb.value);
        cb.checked = !entry || entry.status !== 'computed';
    });
    updateParticipantsSelectionHint();
});
document.getElementById('participants-select-computed')?.addEventListener('click', () => {
    document.querySelectorAll('.participant-checkbox').forEach(cb => {
        const entry = findParticipantEntry(cb.value);
        cb.checked = !!entry && entry.status === 'computed';
    });
    updateParticipantsSelectionHint();
});
document.getElementById('participants-run-selected')?.addEventListener('click', () => applyParticipantsSelection(false));
document.getElementById('participants-force-selected')?.addEventListener('click', () => applyParticipantsSelection(true));
