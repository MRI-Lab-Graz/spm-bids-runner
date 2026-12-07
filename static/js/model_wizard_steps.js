// model_wizard_steps.js -- the stepper of the model wizard (strip, Next gating, summaries). Classic script loaded
// before model_wizard.js; it uses that file's globals (wiz, $, tickedRefs, nuisanceChoice) only when called, and
// exposes just window.WizardSteps.
// ---- steps --------------------------------------------------------------------------------------
// Same conventions as the analysis page strip (static/js/analysis_stages.js): done/current/upcoming buttons with a
// one-line summary, aria-current="step", Next with aria-disabled and a visible reason, focus to the heading.
(function () {
const STEPS = ['task', 'transform', 'regressors', 'nuisance', 'contrasts', 'review'];
    const TITLES = {task: 'Task', transform: 'Transform', regressors: 'Regressors', nuisance: 'Nuisance regressors', contrasts: 'Contrasts', review: 'Review and save'};
    const stepIndex = (name) => STEPS.indexOf(name);

    // Why a step cannot be left yet, or null.
    const UPDATING = 'Updating the preview\u2026';
    // strict is used when the user tries to move on: the preview must also match the current choices.
    function blocker(name, strict = false) {
        if (!wiz.scan) return wiz.scanError ? 'The study scan failed. Fix the problem or pick another task to continue.' : 'Scanning the study...';
        // Nothing ticked: the build fails for that reason alone, which is the Regressors step's business, not the earlier ones'.
        if (wiz.counts && !tickedRefs().length) {
            return stepIndex(name) < stepIndex('regressors') ? null : 'No regressor left. Tick at least one condition to continue.';
        }
        // A contrast row still being filled in is not sent to the build; its problem blocks leaving the step instead.
        const rowProblems = name === 'contrasts' ? wiz.table?.problems() || [] : [];
        if (rowProblems.length) return rowProblems[0];
        // A build error is about the choices from Regressors on, so Task and Transform can always be left (a new step
        // can untick a modulated condition). A contrast error (e.g. a comparison whose condition was unticked) is fixed on
        // the Contrasts step, so it only blocks leaving that step.
        if (wiz.buildError && stepIndex(name) >= stepIndex('regressors') && (name === 'contrasts' || !wiz.contrastError)) {
            return 'The current choices do not build. See the message above.';
        }
        if (strict && wiz.edit !== wiz.built) return UPDATING;
        return null;
    }

    function summary(name) {
        const n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
        if (name === 'task') return $('wiz-task').value;
        if (name === 'transform') return wiz.instructions.length ? n(wiz.instructions.length, 'step', 'steps') : 'none';
        if (name === 'regressors') return n(tickedRefs().length, 'regressor', 'regressors');
        if (name === 'nuisance') {
            const v = nuisanceChoice();
            const label = typeof v === 'string' ? v : 'custom';
            return label === 'none' ? 'none' : `${label} (${wiz.preview ? wiz.preview.nuisance.length : '?'})`;
        }
        if (name === 'contrasts') return wiz.preview ? n(wiz.preview.contrasts.length, 'contrast', 'contrasts') : '';
        return '';
    }

    // A step is ticked whenever it is filled in, before or after the current one (as on the analysis page strip).
    function renderStage() {
        const cur = stepIndex(wiz.step);
        document.querySelectorAll('[data-wiz-step]').forEach((s) => s.classList.toggle('stage-hidden', s.dataset.wizStep !== wiz.step));
        document.querySelectorAll('[data-wiz-btn]').forEach((btn) => {
            const name = btn.dataset.wizBtn;
            const done = name !== wiz.step && name !== 'review' && !blocker(name);
            btn.classList.toggle('current', name === wiz.step);
            btn.classList.toggle('done', done);
            btn.classList.toggle('upcoming', name !== wiz.step && !done);
            if (name === wiz.step) btn.setAttribute('aria-current', 'step'); else btn.removeAttribute('aria-current');
            btn.querySelector('.stage-btn-summary').textContent = done ? summary(name) : '';
        });
        $('wiz-heading').textContent = `Step ${cur + 1} of ${STEPS.length}: ${TITLES[wiz.step]}`;
        const block = blocker(wiz.step);
        $('wiz-back').hidden = cur === 0;
        $('wiz-next').hidden = cur === STEPS.length - 1;
        $('wiz-next').setAttribute('aria-disabled', block ? 'true' : 'false');
        $('wiz-hint').textContent = block || '';
        updateCheck();
    }

    function goTo(name) {
        wiz.step = name;
        renderStage();
        $('wiz-heading').focus();
    }

    // Forward needs every earlier step complete; otherwise say why instead of moving.
    function tryGoTo(name) {
        const stuck = STEPS.slice(0, stepIndex(name)).find((s) => blocker(s, true));
        if (!stuck) return goTo(name);
        const why = blocker(stuck, true);
        $('wiz-hint').textContent = why === UPDATING ? why : `Finish "${TITLES[stuck]}" first. ${why}`;
    }

    function initStages() {
        document.querySelectorAll('[data-wiz-btn]').forEach((btn) => btn.addEventListener('click', () => {
            const name = btn.dataset.wizBtn;
            if (stepIndex(name) <= stepIndex(wiz.step)) goTo(name); else tryGoTo(name);
        }));
        $('wiz-back').addEventListener('click', () => goTo(STEPS[stepIndex(wiz.step) - 1]));
        $('wiz-next').addEventListener('click', async () => {
            let why = blocker(wiz.step, true);
            if (why === UPDATING) {  // the edit's blur just started a rebuild: wait for it, then move on if it is fine
                $('wiz-hint').textContent = why;
                await whenBuilt();
                why = blocker(wiz.step, true);
            }
            if (!why) goTo(STEPS[stepIndex(wiz.step) + 1]); else $('wiz-hint').textContent = why;
        });
        renderStage();
    }

    window.WizardSteps = {init: initStages, render: renderStage};
})();
