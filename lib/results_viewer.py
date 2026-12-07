"""Read-only view of first- and group-level T contrasts: threshold, peak table, brain slices, design matrix.

For exploring and teaching. Voxel p is one-sided, either uncorrected or FWE-corrected as SPM does it (random field
theory with SPM.xVol, capped by Bonferroni). Clusters are 18-connected with one peak each, so the table is shorter than
SPM's own Results table, and there are no cluster-level p values.
"""
import base64
import io
import math
import re
import threading
from pathlib import Path

import nibabel as nib
import numpy as np
from scipy import ndimage
from scipy.optimize import brentq
from scipy.special import gammaln
from scipy.stats import t as tdist

from .report_generator import _design_matrix_data_uri, _ensure_list, _load_spm_struct

_DRAW = threading.Lock()  # matplotlib is not thread-safe and the web server answers requests in threads


def _expected_clusters(t: float, df: float, resels) -> float:
    """Expected Euler characteristic of a thresholded t field (Worsley 1996), as in SPM's spm_P_RF."""
    a = 4 * math.log(2)
    tail = (1 + t * t / df) ** (-(df - 1) / 2)
    b = math.exp(gammaln((df + 1) / 2) - gammaln(df / 2))
    densities = (float(tdist.sf(t, df)),
                 a ** 0.5 / (2 * math.pi) * tail,
                 a / (2 * math.pi) ** 1.5 * tail * t / (df / 2) ** 0.5 * b,
                 a ** 1.5 / (2 * math.pi) ** 2 * tail * ((df - 1) * t * t / df - 1))
    return sum(r * rho for r, rho in zip(resels, densities))


def fwe_p(t: float, df: float, resels, voxels: float) -> float:
    """FWE-corrected p of a peak of height ``t``: random field theory or Bonferroni, whichever is smaller."""
    bonferroni = min(1.0, voxels * float(tdist.sf(t, df)))
    expected = _expected_clusters(t, df, resels)
    return min(bonferroni, -math.expm1(-expected)) if expected > 0 else bonferroni


def fwe_threshold(alpha: float, df: float, resels, voxels: float) -> float:
    """The t value with FWE-corrected p = ``alpha`` (SPM's spm_uc)."""
    bonferroni = float(tdist.isf(alpha / voxels, df))

    def excess(t):
        return -math.expm1(-max(_expected_clusters(t, df, resels), 0.0)) - alpha

    # the random field approximation is only meaningful on the high tail, so search there
    if excess(2.0) <= 0 or excess(bonferroni) >= 0:
        return bonferroni
    return min(bonferroni, float(brentq(excess, 2.0, bonferroni, xtol=1e-10)))


def find_analyses(derivatives: Path) -> list:
    """Folders below <derivatives>/bidspm-stats that hold an SPM.mat, as paths relative to <derivatives>."""
    root = Path(derivatives) / "bidspm-stats"
    return sorted(p.parent.relative_to(derivatives).as_posix() for p in root.rglob("SPM.mat"))


def _spm(analysis_dir: Path):
    spm = _load_spm_struct(Path(analysis_dir) / "SPM.mat")
    if spm is None:
        raise ValueError("SPM.mat cannot be read")
    return spm


def _t_contrasts(spm) -> dict:
    """{number: (name, map file name)} for the T contrasts; the number is SPM's (spmT_000N)."""
    return {i: (str(c.name), Path(str(c.Vspm.fname)).name)
            for i, c in enumerate(_ensure_list(getattr(spm, "xCon", None)), start=1) if str(c.STAT) == "T"}


def list_contrasts(analysis_dir: Path) -> list:
    return [{"index": i, "name": name} for i, (name, _) in _t_contrasts(_spm(analysis_dir)).items()]


def design_matrix(analysis_dir: Path):
    spm = _spm(analysis_dir)
    with _DRAW:
        return _design_matrix_data_uri(spm)


def find_background(fmriprep_dir, space: str, analysis: str):
    """The subject's fMRIPrep T1w in the analysis space, or None (group analyses, other layouts)."""
    sub = re.search(r"(?:^|/)sub-([A-Za-z0-9]+)(?:/|$)", analysis)
    if not (sub and fmriprep_dir and re.fullmatch(r"[A-Za-z0-9]+", space or "")):
        return None
    folder = Path(fmriprep_dir) / f"sub-{sub.group(1)}"
    return next(iter(sorted(folder.rglob(f"*_space-{space}_*desc-preproc_T1w.nii*"))), None)


def _on_grid(path: Path, like) -> np.ndarray:
    """The image at ``path`` resampled onto the voxel grid of ``like``."""
    img = nib.load(path)
    m = np.linalg.inv(img.affine) @ like.affine
    return ndimage.affine_transform(np.nan_to_num(img.get_fdata()), m[:3, :3], m[:3, 3],
                                    output_shape=like.shape, order=1)


def _brain_png(background: np.ndarray, overlay: np.ndarray, zooms, voxel, threshold: float, vmax: float) -> str:
    """Three slices through ``voxel`` of RAS volumes; left is on the left (neurological, as SPM shows it)."""
    from matplotlib.figure import Figure

    fig = Figure(figsize=(11, 4), facecolor="black")
    positive = background[background > 0]
    top = float(np.percentile(positive, 99)) if positive.size else 1.0
    image = None
    for n, (axis, title) in enumerate(((0, "sagittal"), (1, "coronal"), (2, "axial"))):
        ax = fig.add_subplot(1, 3, n + 1)
        i, j = [a for a in range(3) if a != axis]
        aspect = zooms[j] / zooms[i]
        ax.imshow(np.take(background, voxel[axis], axis=axis).T, cmap="gray", origin="lower", vmin=0, vmax=top,
                  aspect=aspect)
        image = ax.imshow(np.ma.masked_invalid(np.take(overlay, voxel[axis], axis=axis)).T, cmap="autumn",
                          origin="lower", vmin=threshold, vmax=vmax, aspect=aspect, interpolation="nearest")
        ax.axvline(voxel[i], color="#39f", lw=0.6)
        ax.axhline(voxel[j], color="#39f", lw=0.6)
        ax.set_title(title, color="white", fontsize=10)
        if axis != 0:
            ax.text(0.02, 0.95, "L", color="white", transform=ax.transAxes)
        ax.axis("off")
    bar = fig.colorbar(image, ax=fig.axes, shrink=0.7, pad=0.02)
    bar.set_label("t", color="white", rotation=0)
    bar.ax.tick_params(colors="white")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, facecolor="black", bbox_inches="tight")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def show(analysis_dir: Path, index: int, p: float, k: int, background=None, at=None, correction="none") -> dict:
    """Threshold T contrast ``index`` at voxel p < ``p`` (``correction``: none or fwe) and cluster size >= ``k``;
    ``at`` (mm) places the slices."""
    analysis_dir = Path(analysis_dir)
    spm = _spm(analysis_dir)
    contrasts = _t_contrasts(spm)
    if index not in contrasts:
        raise ValueError(f"no T contrast number {index}")
    if not (math.isfinite(p) and 0 < p < 1):
        raise ValueError("p must be between 0 and 1")
    if k < 0:
        raise ValueError("the cluster size cannot be negative")
    if at is not None and not all(math.isfinite(v) for v in at):
        raise ValueError("the position must be numbers")
    if correction not in ("none", "fwe"):
        raise ValueError("correction must be none or fwe")
    name, filename = contrasts[index]
    df = float(spm.xX.erdf)
    volume = getattr(spm, "xVol", None)  # smoothness (resel counts) and search volume that SPM estimated
    resels, voxels = ([float(v) for v in volume.R], float(volume.S)) if volume is not None else (None, None)
    if correction == "fwe" and resels is None:
        raise ValueError("this SPM.mat has no smoothness estimate, so FWE correction is not possible")
    threshold = fwe_threshold(p, df, resels, voxels) if correction == "fwe" else float(tdist.isf(p, df))

    img = nib.as_closest_canonical(nib.load(analysis_dir / filename))
    data = img.get_fdata()
    above = np.nan_to_num(data) > threshold
    labels, n = ndimage.label(above, ndimage.generate_binary_structure(3, 2))
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    keep = [i for i in range(1, n + 1) if sizes[i] >= k]
    clusters = []
    if keep:
        for i, voxel in zip(keep, ndimage.maximum_position(np.nan_to_num(data), labels, keep)):
            x, y, z = (int(round(v)) for v in nib.affines.apply_affine(img.affine, voxel))
            peak = float(data[voxel])
            clusters.append({"voxels": int(sizes[i]), "t": peak, "p": float(tdist.sf(peak, df)), "x": x, "y": y, "z": z,
                             "p_fwe": fwe_p(peak, df, resels, voxels) if resels else None})
        clusters.sort(key=lambda c: -c["t"])

    if at is None:
        at = [clusters[0][a] for a in "xyz"] if clusters else nib.affines.apply_affine(img.affine, np.array(data.shape) / 2)
    voxel = np.clip(np.rint(nib.affines.apply_affine(np.linalg.inv(img.affine), at)), 0, np.array(data.shape) - 1)
    voxel = tuple(int(v) for v in voxel)
    source = background if background else analysis_dir / "mask.nii"
    overlay = np.where(np.isin(labels, keep), data, np.nan)
    vmax = max(clusters[0]["t"] if clusters else 0, threshold + 1)
    with _DRAW:
        brain = _brain_png(_on_grid(source, img), overlay, img.header.get_zooms()[:3], voxel, threshold, vmax)
    return {"name": name, "df": df, "correction": correction, "t_threshold": threshold, "clusters": clusters, "brain": brain,
            "at": [int(round(v)) for v in nib.affines.apply_affine(img.affine, voxel)],
            "background": "subject T1" if background else "analysis mask"}
