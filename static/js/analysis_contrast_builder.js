// The Analysis page's Contrasts modal: a node selector over the shared weight table (contrast_table.js).
(function () {
    function createContrastBuilder(config = {}) {
        const bootstrapImpl = config.bootstrapImpl || window.bootstrap;
        const getElement = config.getElement || ((id) => document.getElementById(id));
        const alertImpl = config.alertImpl || window.alert.bind(window);
        const nuisanceRegressorRx = config.nuisanceRegressorRx || /$^/;
        const getParticipantsInfo = config.getParticipantsInfo || (() => ({}));
        const normalizeStringArray = config.normalizeStringArray || ((value) => (Array.isArray(value) ? value.map(String) : []));

        let cbNodeIdx = 0;
        let table = null;
        let columns = [];

        const modal = getElement('contrastBuilderModal');
        const nodeTabs = getElement('cb-node-tabs');
        const noNodesMsg = getElement('cb-no-nodes-msg');
        const contrastList = getElement('cb-contrast-list');
        const cbStatus = getElement('cb-status');
        const applyBtn = getElement('cb-apply-btn');
        const addConditionInput = getElement('cb-add-condition');

        function getNodes() {
            const draft = config.getModelDraft?.();
            return draft && Array.isArray(draft.Nodes) ? draft.Nodes : [];
        }

        function currentNode() {
            return getNodes()[cbNodeIdx] || null;
        }

        // 'condition:pmodName^order' addresses a parametric modulation term rather than a
        // condition's main effect -- see getRegressorIdx.m for the matching SPM-side syntax.
        function pmodTermId(condition, pmodName, order) {
            return `${condition}:${pmodName}^${order}`;
        }

        function buildParametricModulationTerms(node) {
            const terms = [];
            const modulations = node?.Model?.Software?.SPM?.ParametricModulations;
            if (!Array.isArray(modulations)) return terms;
            modulations.forEach((entry) => {
                const name = String(entry?.Name || '').trim();
                if (!name) return;
                const conditions = Array.isArray(entry?.Conditions) ? entry.Conditions : [];
                const maxOrder = Number(entry?.PolynomialExpansion) > 0 ? Math.round(Number(entry.PolynomialExpansion)) : 1;
                conditions.forEach((condition) => {
                    if (typeof condition !== 'string' || !condition.trim()) return;
                    for (let order = 1; order <= maxOrder; order += 1) {
                        terms.push(pmodTermId(condition.trim(), name, order));
                    }
                });
            });
            return terms;
        }

        // A categorical Model.X entry (e.g. "group", matching a participants.tsv column)
        // is dummy-coded by bidspm into one column per level -- "group.blind", "group.control"
        // -- so those expanded levels, not the bare column name, are what a Contrast can weight.
        function expandFactorLevels(term) {
            const participantsInfo = getParticipantsInfo() || {};
            const categoricalColumns = normalizeStringArray(participantsInfo.categorical_columns);
            if (!categoricalColumns.includes(term)) return [term];
            const sampleValues = (participantsInfo.sample_values && typeof participantsInfo.sample_values === 'object')
                ? participantsInfo.sample_values
                : {};
            const levels = normalizeStringArray(sampleValues[term]);
            return levels.length ? levels.map((level) => `${term}.${level}`) : [term];
        }

        // Contrasts can only weight columns that actually exist in this node's design
        // matrix, so the columns come strictly from Model.X (plus its factor-level and
        // pmod expansions). Conditions only an existing contrast uses get a marked column from the table.
        function buildConditions() {
            const pool = new Set();
            const node = currentNode();
            if (node) {
                (node.Model?.X || []).forEach((value) => {
                    if (typeof value === 'string' && !nuisanceRegressorRx.test(value.trim())) {
                        expandFactorLevels(value.trim()).forEach((term) => pool.add(term));
                    }
                });
                buildParametricModulationTerms(node).forEach((term) => pool.add(term));
            }
            const conditions = Array.from(pool).filter(Boolean).sort((left, right) => left.localeCompare(right));
            return conditions.length ? conditions : ['1'];  // intercept-only node: the constant is all there is
        }

        function conditionLabel(condition) {
            if (condition === '1') return 'constant (intercept)';
            const pmodMatch = /^(.+):(.+)\^(\d+)$/.exec(condition);
            if (pmodMatch) {
                const [, baseCondition, pmodName, order] = pmodMatch;
                const orderLabel = order === '1' ? 'linear' : order === '2' ? 'quadratic' : `order ${order}`;
                return `${baseCondition} × ${pmodName} (${orderLabel} pmod)`;
            }
            return condition;
        }

        function renderNodeTabs() {
            if (!nodeTabs || !noNodesMsg) return;
            nodeTabs.replaceChildren();
            const nodes = getNodes();
            noNodesMsg.classList.toggle('d-none', nodes.length > 0);
            nodes.forEach((node, index) => {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = `cb-node-tab ${index === cbNodeIdx ? 'active' : ''}`;
                button.textContent = `${node.Level || 'Node'} – ${node.Name || `#${index + 1}`}`;
                button.addEventListener('click', () => {
                    cbNodeIdx = index;
                    reloadForNode();
                });
                nodeTabs.appendChild(button);
            });
        }

        function showStatus(message, className = '') {
            if (!cbStatus) return;
            cbStatus.className = `small ${className}`;
            cbStatus.textContent = message;
        }

        function reloadForNode() {
            const node = currentNode();
            renderNodeTabs();
            showStatus('');
            if (!contrastList) return;
            columns = buildConditions().map((id) => ({id, label: conditionLabel(id)}));
            table = window.ContrastTable.mount(contrastList, {
                columns,
                contrasts: Array.isArray(node?.Contrasts) ? node.Contrasts : [],
                onChange: () => showStatus(''),
            });
        }

        async function openContrastBuilder(targetNodeIdx = 0) {
            if (!config.getModelDraft?.()) {
                const modelPath = config.getModelPath?.();
                if (!modelPath) {
                    alertImpl('Select a Model File first.');
                    return;
                }

                try {
                    await config.loadBidsTasksForModelEditor?.();
                    const modelContent = await config.getModelContentFromPath?.(modelPath);
                    await config.loadInterestRegressorsForModelEditor?.(modelContent);
                    await config.loadGroupByOptionsForModelEditor?.();
                    config.setModelDraft?.(structuredClone(modelContent));
                } catch (error) {
                    alertImpl(`Could not load model: ${error.message}`);
                    return;
                }
            }

            const nodes = getNodes();
            if (!nodes.length) {
                alertImpl('No nodes found in this model. Add a node first.');
                return;
            }

            const requestedIndex = Number(targetNodeIdx);
            cbNodeIdx = Number.isInteger(requestedIndex)
                ? Math.max(0, Math.min(requestedIndex, nodes.length - 1))
                : 0;
            reloadForNode();
            bootstrapImpl?.Modal?.getOrCreateInstance(modal)?.show();
        }

        function applyToModel() {
            const node = currentNode();
            if (!node || !table) {
                showStatus('No node to apply to.', 'text-danger');
                return;
            }
            if (node.Contrasts !== undefined && !Array.isArray(node.Contrasts)) {
                showStatus('This node\'s Contrasts is not a list; fix it in the JSON editor first.', 'text-danger');
                return;
            }
            const problems = table.problems();
            if (problems.length) {
                showStatus(problems.join(' '), 'text-danger');
                return;
            }
            const before = node.Contrasts || [];
            const contrasts = table.getContrasts();
            const unchanged = contrasts.length === before.length && contrasts.every((c, i) => c === before[i]);
            if (!unchanged) {  // with no change the node stays exactly as it was, an empty Contrasts list included
                if (contrasts.length) node.Contrasts = contrasts;
                else delete node.Contrasts;
            }
            config.renderModelAccordionEditor?.();
            showStatus('Applied. Use Model Workspace → Save Model to persist.', 'text-success');
        }

        getElement('btn-open-contrast-builder')?.addEventListener('click', () => openContrastBuilder());
        applyBtn?.addEventListener('click', applyToModel);
        // A condition the pool does not list (Model.X holds a glob like trial_type.*, or an upstream contrast name).
        getElement('cb-add-condition-btn')?.addEventListener('click', () => {
            const id = addConditionInput?.value.trim();
            if (!id || !table) return;
            if (!columns.some((c) => c.id === id)) {
                columns = [...columns, {id, label: conditionLabel(id)}];
                table.setColumns(columns);
            }
            addConditionInput.value = '';
        });

        return {
            openContrastBuilder
        };
    }

    window.BidspmAnalysisContrastBuilder = {
        createContrastBuilder
    };
})();
