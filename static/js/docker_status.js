// Top-bar Docker badge: asks /api/docker-status on load and on click.
(() => {
    const badge = document.getElementById('docker-status');
    const colours = { ready: 'success', not_running: 'danger', image_missing: 'warning', not_installed: 'secondary' };
    const id = location.pathname.match(/^\/(?:analysis|model-wizard|transformer-builder|results)\/([^/]+)$/)?.[1];

    async function check() {
        badge.disabled = true; // one `docker image inspect` at a time: it can hang for 10 s
        let status = { state: 'hidden' };
        try {
            const response = await fetch('/api/docker-status' + (id ? `?project_id=${id}` : ''));
            if (response.ok) status = await response.json();
        } catch (error) {
            console.error('Docker status check failed:', error);
        }
        badge.className = `btn btn-sm align-self-center me-2 btn-outline-${colours[status.state]}`;
        badge.classList.toggle('d-none', !(status.state in colours));
        badge.textContent = status.label || '';
        badge.title = status.fix || '';
        badge.disabled = false;
    }

    badge.addEventListener('click', check);
    check();
})();
