"""Read-only view of first- and group-level T contrasts: threshold, peak table, brain slices, design matrix.

For exploring and teaching. Voxel p is one-sided, either uncorrected or FWE-corrected as SPM does it (random field
theory with SPM.xVol, capped by Bonferroni). Cluster-level FWE (an uncorrected voxel p, then a corrected p per cluster)
comes from the same theory, or for group TFCE folders from their permutations. Clusters are 18-connected (6-connected
for permutations, as nilearn measured them) with one peak each, so the table is shorter than SPM's own Results table.
"""
import base64
import io
import json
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


def _ec_densities(t: float, df: float) -> tuple:
    """Euler characteristic densities (0-3 dimensions) of a t field (Worsley 1996), as in SPM's spm_ECdensity."""
    a = 4 * math.log(2)
    tail = (1 + t * t / df) ** (-(df - 1) / 2)
    b = math.exp(gammaln((df + 1) / 2) - gammaln(df / 2))
    return (float(tdist.sf(t, df)),
                 a ** 0.5 / (2 * math.pi) * tail,
                 a / (2 * math.pi) ** 1.5 * tail * t / (df / 2) ** 0.5 * b,
                 a ** 1.5 / (2 * math.pi) ** 2 * tail * ((df - 1) * t * t / df - 1))


def _expected_clusters(t: float, df: float, resels) -> float:
    """Expected Euler characteristic of a thresholded t field in a search volume of ``resels``."""
    return sum(r * rho for r, rho in zip(resels, _ec_densities(t, df)))


def cluster_p(voxels: int, t: float, df: float, resels, fwhm) -> float:
    """FWE-corrected p of a cluster of ``voxels`` above ``t``: SPM's spm_P_RF with stationary smoothness
    (SPM's default), ``fwhm`` in voxels."""
    densities = [max(rho, np.finfo(float).eps) for rho in _ec_densities(t, df)]
    dims = max(i for i, r in enumerate(resels) if r)
    expected = sum(r * rho for r, rho in zip(resels, densities))
    if not dims:
        return -math.expm1(-expected)
    beta = (math.exp(gammaln(dims / 2 + 1)) * densities[dims] / densities[0]) ** (2 / dims)
    return -math.expm1(-expected * math.exp(-beta * (voxels / math.prod(fwhm)) ** (2 / dims)))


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
    """Folders below <derivatives>/bidspm-stats that hold an SPM.mat or a TFCE result, relative to <derivatives>."""
    root = Path(derivatives) / "bidspm-stats"
    found = {p.parent.relative_to(derivatives).as_posix()
             for pattern in ("SPM.mat", "tfce.json") for p in root.rglob(pattern)}
    return sorted(found, key=lambda a: ("/derivatives/" in a, a))  # single subjects first, group results after


def _spm(analysis_dir: Path):
    spm = _load_spm_struct(Path(analysis_dir) / "SPM.mat")
    if spm is None:
        raise ValueError("SPM.mat cannot be read")
    return spm


def _t_contrasts(spm) -> dict:
    """{number: (name, map file name)} for the T contrasts; the number is SPM's (spmT_000N)."""
    return {i: (str(c.name), Path(str(c.Vspm.fname)).name)
            for i, c in enumerate(_ensure_list(getattr(spm, "xCon", None)), start=1) if str(c.STAT) == "T"}


def _tfce_info(analysis_dir: Path):
    """The tfce.json of a group TFCE folder (lib/group_tfce.py), or None for an SPM analysis."""
    path = Path(analysis_dir) / "tfce.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def list_contrasts(analysis_dir: Path) -> list:
    info = _tfce_info(analysis_dir)
    if info:
        return [{"index": 1, "name": str(info["contrast"])}]
    return [{"index": i, "name": name} for i, (name, _) in _t_contrasts(_spm(analysis_dir)).items()]


def design_matrix(analysis_dir: Path):
    if _tfce_info(analysis_dir):
        return None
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


def _check_inputs(p: float, k: int, at, cluster_alpha: float) -> None:
    if not all(math.isfinite(v) and 0 < v < 1 for v in (p, cluster_alpha)):
        raise ValueError("p must be between 0 and 1")
    if k < 0:
        raise ValueError("the cluster size cannot be negative")
    if at is not None and not all(math.isfinite(v) for v in at):
        raise ValueError("the position must be numbers")


def _clusters(img, data, above, k: int, describe, connectivity: int = 2):
    """Clusters of ``above`` (18-connected, or 6 with ``connectivity`` 1) with at least ``k`` voxels, strongest peak
    first; ``describe(voxel)`` adds p."""
    labels, n = ndimage.label(above, ndimage.generate_binary_structure(3, connectivity))
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    keep = [i for i in range(1, n + 1) if sizes[i] >= k]
    clusters = []
    if keep:
        for i, voxel in zip(keep, ndimage.maximum_position(np.nan_to_num(data), labels, keep)):
            x, y, z = (int(round(v)) for v in nib.affines.apply_affine(img.affine, voxel))
            clusters.append({"voxels": int(sizes[i]), "t": float(data[voxel]), "x": x, "y": y, "z": z, **describe(voxel)})
        clusters.sort(key=lambda c: -c["t"])
    return clusters, np.isin(labels, keep)


def _picture(img, data, kept, clusters, threshold: float, source, at):
    """The slices (through ``at``, else the strongest peak, else the middle) and where they are in mm."""
    if at is None:
        at = [clusters[0][a] for a in "xyz"] if clusters else nib.affines.apply_affine(img.affine, np.array(data.shape) / 2)
    voxel = np.clip(np.rint(nib.affines.apply_affine(np.linalg.inv(img.affine), at)), 0, np.array(data.shape) - 1)
    voxel = tuple(int(v) for v in voxel)
    overlay = np.where(kept, data, np.nan)
    vmax = max(clusters[0]["t"] if clusters else 0, threshold + 1)
    with _DRAW:
        brain = _brain_png(_on_grid(source, img), overlay, img.header.get_zooms()[:3], voxel, threshold, vmax)
    return brain, [int(round(v)) for v in nib.affines.apply_affine(img.affine, voxel)]


def _show_tfce(analysis_dir: Path, info: dict, p: float, k: int, background, at, correction, cluster_alpha) -> dict:
    """A group permutation folder, thresholded on TFCE FWE p < ``p``, or with ``correction`` cluster-perm on
    cluster-size FWE p < ``cluster_alpha`` at the cluster-forming p of the run."""
    by_cluster = correction == "cluster-perm"
    df = len(info["subjects"]) - 1
    if by_cluster and "cluster_forming_p" not in info:
        raise ValueError("this folder has no cluster results; rerun the TFCE group test to get them")
    img = nib.as_closest_canonical(nib.load(analysis_dir / "tmap.nii.gz"))
    data = img.get_fdata()
    name = "logp_cluster.nii.gz" if by_cluster else "logp_tfce.nii.gz"
    logp = nib.as_closest_canonical(nib.load(analysis_dir / name)).get_fdata()
    above = logp > -math.log10(cluster_alpha if by_cluster else p)

    def describe(voxel):
        corrected = float(10 ** -logp[voxel])
        return {"p": None, "p_fwe": None, "p_cluster": corrected} if by_cluster else {"p": None, "p_fwe": corrected}

    clusters, kept = _clusters(img, data, above, k, describe, connectivity=1 if by_cluster else 2)
    if by_cluster:
        threshold = float(tdist.isf(info["cluster_forming_p"], df))
    else:  # TFCE has no single t threshold; colour from the weakest
        threshold = max(float(data[kept].min()), 0.0) if kept.any() else 0.0
    brain, position = _picture(img, data, kept, clusters, threshold, background or analysis_dir / "mask.nii.gz", at)
    return {"name": str(info["contrast"]), "df": df, "correction": "cluster-perm" if by_cluster else "tfce",
            "t_threshold": threshold if by_cluster else None, "n_perm": info["n_perm"], "clusters": clusters,
            "brain": brain, "at": position, "background": "subject T1" if background else "analysis mask"}


def show(analysis_dir: Path, index: int, p: float, k: int, background=None, at=None, correction="none",
         cluster_alpha: float = 0.05) -> dict:
    """Threshold T contrast ``index`` at voxel p < ``p`` (``correction``: none, fwe or cluster) and cluster size >= ``k``;
    ``cluster`` then keeps clusters with FWE p < ``cluster_alpha``. ``at`` (mm) places the slices. A TFCE folder is
    thresholded on its TFCE FWE p, or with ``cluster-perm`` on its permutation cluster p."""
    analysis_dir = Path(analysis_dir)
    info = _tfce_info(analysis_dir)
    if info:
        if index != 1:
            raise ValueError(f"no contrast number {index}")
        _check_inputs(p, k, at, cluster_alpha)
        return _show_tfce(analysis_dir, info, p, k, background, at, correction, cluster_alpha)
    spm = _spm(analysis_dir)
    contrasts = _t_contrasts(spm)
    if index not in contrasts:
        raise ValueError(f"no T contrast number {index}")
    _check_inputs(p, k, at, cluster_alpha)
    if correction not in ("none", "fwe", "cluster"):
        raise ValueError("correction must be none, fwe or cluster")
    name, filename = contrasts[index]
    df = float(spm.xX.erdf)
    volume = getattr(spm, "xVol", None)  # smoothness (resel counts) and search volume that SPM estimated
    resels, voxels = ([float(v) for v in volume.R], float(volume.S)) if volume is not None else (None, None)
    if correction == "fwe" and resels is None:
        raise ValueError("this SPM.mat has no smoothness estimate, so FWE correction is not possible")
    fwhm = getattr(volume, "FWHM", None)
    if correction == "cluster" and (resels is None or fwhm is None):
        raise ValueError("this SPM.mat has no smoothness estimate, so cluster correction is not possible")
    threshold = fwe_threshold(p, df, resels, voxels) if correction == "fwe" else float(tdist.isf(p, df))

    img = nib.as_closest_canonical(nib.load(analysis_dir / filename))
    data = img.get_fdata()

    def describe(voxel):
        peak = float(data[voxel])
        return {"p": float(tdist.sf(peak, df)), "p_fwe": fwe_p(peak, df, resels, voxels) if resels else None}

    above = np.nan_to_num(data) > threshold
    clusters, kept = _clusters(img, data, above, k, describe)
    if correction == "cluster":
        for c in clusters:
            c["p_cluster"] = cluster_p(c["voxels"], threshold, df, resels, [float(v) for v in fwhm])
        clusters = [c for c in clusters if c["p_cluster"] < cluster_alpha]
        smallest = min((c["voxels"] for c in clusters), default=data.size + 1)  # p falls with size: keep that and up
        kept = _clusters(img, data, above, max(k, smallest), describe)[1]
    brain, position = _picture(img, data, kept, clusters, threshold, background or analysis_dir / "mask.nii", at)
    return {"name": name, "df": df, "correction": correction, "t_threshold": threshold, "clusters": clusters,
            "brain": brain, "at": position, "background": "subject T1" if background else "analysis mask"}
