"""Results page: read-only views of a project's SPM analyses (the work is in lib/results_viewer.py)."""
from pathlib import Path

from flask import jsonify, render_template, request

from lib import results_viewer


def register_results_routes(app, *, get_project_manager):
    def context(project_id):
        """(project, output folder) or (None, None)."""
        project = get_project_manager().load_project(project_id)
        if not project:
            return None, None
        folder = project.config.derivatives_folder or project.config.output_folder
        return project, Path(folder).expanduser() if folder else None

    def analyses_of(project_id):
        project, folder = context(project_id)
        return project, folder, results_viewer.find_analyses(folder) if folder else []

    def fail(message, status):
        return jsonify({'error': message}), status

    def with_analysis(project_id, answer):
        """Run ``answer(project, folder, analysis)`` for an analysis the server itself found, never any other path."""
        project, folder, found = analyses_of(project_id)
        analysis = request.args.get('analysis', '')
        if analysis not in found:
            return fail('No such analysis in this project.', 404)
        try:
            return jsonify(answer(project, folder, analysis))
        except (ValueError, OSError) as exc:
            return fail(str(exc), 400)

    @app.route('/results/<project_id>')
    def results_page(project_id):
        project, _ = context(project_id)
        if not project:
            return 'No such project.', 404
        return render_template('results.html', current_project=project, current_project_id=project_id)

    @app.route('/api/results/<project_id>/analyses')
    def results_analyses(project_id):
        project, _, found = analyses_of(project_id)
        return jsonify({'analyses': found}) if project else fail('No such project.', 404)

    @app.route('/api/results/<project_id>/analysis')
    def results_analysis(project_id):
        return with_analysis(project_id, lambda project, folder, a: {
            'tfce': (folder / a / 'tfce.json').is_file(),
            'cluster_perm': (folder / a / 'logp_cluster.nii.gz').is_file(),
            'contrasts': results_viewer.list_contrasts(folder / a),
            'design': results_viewer.design_matrix(folder / a)})

    @app.route('/api/results/<project_id>/map')
    def results_map(project_id):
        def answer(project, folder, a):
            at = [request.args.get(axis) for axis in 'xyz']
            return results_viewer.show(
                folder / a, int(request.args.get('contrast', '')), float(request.args.get('p', '')),
                int(request.args.get('k', '')),
                background=results_viewer.find_background(project.config.fmriprep_folder, project.config.space, a),
                at=[float(v) for v in at] if all(at) else None, correction=request.args.get('correction', 'none'),
                cluster_alpha=float(request.args.get('cluster_p') or 0.05))
        return with_analysis(project_id, answer)
