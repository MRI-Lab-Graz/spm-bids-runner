// analysis_buttons.js
// Extracted from templates/analysis.html: toolbar/button event wiring (load config, save/start/stop runs, checks, bms list, participants).
// Classic script (shared globals); loaded before the inline bootstrap script in analysis.html.

// POST JSON; a refusal (4xx/5xx, or {success: false}) becomes an Error carrying the server's message.
async function postJsonOrThrow(url, body) {
    const res = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const result = await res.json().catch(() => ({}));
    if (!res.ok || result.success === false || result.error) throw new Error(result.error || `the server answered ${res.status}`);
    return result;
}

// --- BUTTON EVENTS ---
document.getElementById('btn-validate').onclick = async () => {
    updateInternalState();
    validationResult.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Validating...';
    const res = await fetch('/validate_config', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({content: unifiedStudyConfig})
    });
    const result = await res.json();
    if (result.valid) {
        validationResult.innerHTML = '<div class="alert alert-success py-1 x-small shadow-sm border-0"><i class="fas fa-check me-2"></i> Valid JSON configuration</div>';
    } else {
        validationResult.innerHTML = `<div class="alert alert-danger py-1 x-small shadow-sm border-0"><i class="fas fa-times me-2"></i> ${escapeHtml(result.error)}</div>`;
    }
    revealResult(validationResult);
};

document.getElementById('btn-check-paths').onclick = async () => {
    updateInternalState();
    const res = await fetch('/check_paths', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(unifiedStudyConfig)
    });
    const results = await res.json();
    pathAlerts.innerHTML = '';
    for (const [k, exists] of Object.entries(results)) {
        const div = document.createElement('div');
        div.className = `alert alert-${exists ? 'success' : 'danger'} py-1 x-small mb-1 shadow-sm border-0`;
        div.innerHTML = `<i class="fas fa-${exists ? 'check' : 'times'} me-1"></i> ${escapeHtml(k)}: ${exists ? 'Path found' : 'Path not found'}`;
        pathAlerts.appendChild(div);
    }
    revealResult(pathAlerts);
};

document.getElementById('btn-save-only').onclick = async () => {
    updateInternalState();

    const selectedContainer = document.querySelector('input[name="container_type"]:checked');
    if (selectedContainer) {
        unifiedStudyConfig.container_type = selectedContainer.value;
    }

    try {
        if (hasProject && currentProjectId) {
            await saveProjectConfig();
            validationResult.innerHTML = '<div class="alert alert-success py-1 x-small shadow-sm border-0"><i class="fas fa-check me-2"></i>Project configuration saved.</div>';
        } else {
            const folder = document.getElementById('config-folder')?.value;
            const filename = document.getElementById('study-filename')?.value;
            const studyPath = `${folder}${filename}`;

            await postJsonOrThrow('/save_settings', {filepath: studyPath, content: unifiedStudyConfig});

            validationResult.innerHTML = `<div class="alert alert-success py-1 x-small shadow-sm border-0"><i class="fas fa-check me-2"></i>Configuration saved to ${escapeHtml(studyPath)}</div>`;
        }
    } catch (err) {
        validationResult.innerHTML = `<div class="alert alert-danger py-1 x-small shadow-sm border-0"><i class="fas fa-times me-2"></i>Save failed: ${escapeHtml(err.message)}</div>`;
    }
    revealResult(validationResult);
};

document.getElementById('btn-save-start').onclick = async () => {
    updateInternalState();
    
    const selectedContainer = document.querySelector('input[name="container_type"]:checked');
    if (selectedContainer) {
        unifiedStudyConfig.container_type = selectedContainer.value;
    }

    const coverageDecision = await runStatsCoverageGate();
    if (!coverageDecision.allow) return;
    
    const data = getFullFormData();
    if (selectedParticipants) {
        data.subjects_override = Array.from(selectedParticipants);
    } else if (coverageDecision.subjectsOverride.length > 0) {
        data.subjects_override = coverageDecision.subjectsOverride;
    }

    if (hasProject && currentProjectId) {
        // Save to project
        try {
            await saveProjectConfig();
        } catch (err) {
            validationResult.innerHTML = `<div class="alert alert-danger py-1 x-small shadow-sm border-0"><i class="fas fa-times me-2"></i>Not started, saving the project failed: ${escapeHtml(err.message)}</div>`;
            revealResult(validationResult);
            return;
        }
        
        const runPayload = {
            ...data,
            project_id: currentProjectId,
            settings: null
        };
        delete runPayload.container;
        startExecution(runPayload);
    } else {
        // Legacy mode: save to file
        const folder = data.config_folder;
        const study_path = folder + data.study_filename;
        
        try {
            await postJsonOrThrow('/save_settings', {filepath: study_path, content: unifiedStudyConfig});
        } catch (err) {
            validationResult.innerHTML = `<div class="alert alert-danger py-1 x-small shadow-sm border-0"><i class="fas fa-times me-2"></i>Not started, saving the configuration failed: ${escapeHtml(err.message)}</div>`;
            revealResult(validationResult);
            return;
        }
        
        const runPayload = {
            ...data,
            settings: study_path
        };
        delete runPayload.container;
        
        try {
            await postJsonOrThrow('/save_config', {config: runPayload, folder: folder, filename: "study_run_meta.json"});
        } catch (err) {
            validationResult.innerHTML = `<div class="alert alert-danger py-1 x-small shadow-sm border-0"><i class="fas fa-times me-2"></i>Not started, saving the run settings failed: ${escapeHtml(err.message)}</div>`;
            revealResult(validationResult);
            return;
        }
        
        startExecution(runPayload);
    }
};

document.getElementById('btn-run-cached').onclick = () => {
    (async () => {
        updateInternalState();
        const coverageDecision = await runStatsCoverageGate();
        if (!coverageDecision.allow) return;

        const data = getFullFormData();
        if (selectedParticipants) {
            data.subjects_override = Array.from(selectedParticipants);
        } else if (coverageDecision.subjectsOverride.length > 0) {
            data.subjects_override = coverageDecision.subjectsOverride;
        }

        if (hasProject && currentProjectId) {
            const runPayload = {
                ...data,
                project_id: currentProjectId
            };
            delete runPayload.container;
            startExecution(runPayload);
        } else {
            const folder = data.config_folder;
            const study_path = folder + data.study_filename;
            const runPayload = {
                ...data,
                settings: study_path
            };
            delete runPayload.container;
            startExecution(runPayload);
        }
    })();
};

document.getElementById('btn-stop').onclick = async () => {
    const res = await fetch('/stop', {method: 'POST'});
    const result = await res.json();
    if (result.status === 'stopping') {
        terminal.innerText += '\n--- STOP REQUESTED ---\n';
        execStatus.innerText = 'STOPPING';
        execStatus.className = 'badge bg-warning text-dark';
    }
};
