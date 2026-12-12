"""Group-level TFCE: is a first-level contrast above zero across subjects?

One-sample, one-sided sign-flip permutation test with threshold-free cluster enhancement and family-wise error control
(nilearn's permuted_ols). The same permutations also give cluster-size FWE at a voxel p of CLUSTER_FORMING_P. It needs
only the subjects' first-level results; contrasts are matched by name.
"""
import json
import re
from pathlib import Path

import nibabel as nib
import numpy as np

from .report_generator import _ensure_list, _load_spm_struct

MIN_SUBJECTS = 8  # fewer subjects give too few sign flips for a usable p value
SEED = 0
CLUSTER_FORMING_P = 0.001  # voxel p that forms the clusters, as in CAT12's double threshold


class TfceError(ValueError):
    pass


def _contrast_images(folder: Path) -> dict:
    """{name: con image} of the T contrasts over all runs in one first-level folder."""
    spm = _load_spm_struct(folder / "SPM.mat")
    if spm is None:
        raise TfceError(f"cannot read {folder / 'SPM.mat'}")
    return {str(c.name): folder / Path(str(c.Vcon.fname)).name
            for c in _ensure_list(getattr(spm, "xCon", None))
            if str(c.STAT) == "T" and not re.search(r"_run-\w+$", str(c.name))}


def _collect(derivatives: Path, subjects: list) -> dict:
    """{first-level folder name: {contrast name: [con image per subject]}}, refusing anything incomplete."""
    stats = derivatives / "bidspm-stats"
    folders = sorted({p.parent.name for s in subjects for p in (stats / f"sub-{s}").glob("*/SPM.mat")})
    if not folders:
        raise TfceError("no first-level results found; run the Stats step first")
    jobs = {}
    for folder in folders:
        per_subject = {}
        for sub in subjects:
            directory = stats / f"sub-{sub}" / folder
            if not (directory / "SPM.mat").is_file():
                raise TfceError(f"sub-{sub} has no first-level results in {folder}; run Stats for it or leave it out")
            per_subject[sub] = _contrast_images(directory)
        names = list(dict.fromkeys(n for images in per_subject.values() for n in images))
        for sub, images in per_subject.items():
            missing = [n for n in names if n not in images]
            if missing:
                raise TfceError(f"sub-{sub} has no contrast {', '.join(missing)} in {folder}")
        jobs[folder] = {name: [per_subject[s][name] for s in subjects] for name in names}
    return jobs


def _load_stack(paths: list, subjects: list):
    images = [nib.load(p) for p in paths]
    for sub, img in zip(subjects, images):
        if img.shape != images[0].shape or not np.allclose(img.affine, images[0].affine):
            raise TfceError(f"sub-{sub}: its image is on a different grid than sub-{subjects[0]}'s")
    data = np.stack([img.get_fdata(dtype=np.float32) for img in images], axis=-1)
    return data, images[0].affine


def run_group_tfce(derivatives, subjects: list, n_perm: int = 1000, log=print) -> list:
    """Run every combined T contrast; returns the output folders below bidspm-stats/derivatives/tfce."""
    from nilearn.maskers import NiftiMasker
    from nilearn.mass_univariate import permuted_ols

    derivatives = Path(derivatives)
    subjects = [str(s).removeprefix("sub-") for s in subjects]
    if len(subjects) < MIN_SUBJECTS:
        raise TfceError(f"a group test needs at least {MIN_SUBJECTS} subjects, got {len(subjects)}")
    if n_perm < 1:
        raise TfceError("the number of permutations must be positive")

    outputs = []
    for folder, contrasts in _collect(derivatives, subjects).items():
        for name, paths in contrasts.items():
            log(f">>> TFCE: {name} ({folder}), {len(subjects)} subjects, {n_perm} permutations. "
                "This takes minutes and prints nothing while it works.")
            data, affine = _load_stack(paths, subjects)
            mask = np.isfinite(data).all(axis=-1)  # only voxels every subject has
            if not mask.any():
                raise TfceError(f"{name}: the subjects' images share no voxel")
            masker = NiftiMasker(mask_img=nib.Nifti1Image(mask.astype(np.uint8), affine), standardize=None).fit()
            y = masker.transform(nib.Nifti1Image(np.nan_to_num(data), affine))
            result = permuted_ols(np.ones((len(subjects), 1)), y, model_intercept=False, n_perm=n_perm, tfce=True,
                                  threshold=CLUSTER_FORMING_P, two_sided_test=False, masker=masker, n_jobs=-1,
                                  random_state=SEED, output_type="dict", verbose=0)
            out = derivatives / "bidspm-stats" / "derivatives" / "tfce" / folder / re.sub(r"[^A-Za-z0-9_-]", "_", name)
            out.mkdir(parents=True, exist_ok=True)
            masker.inverse_transform(result["t"][0]).to_filename(out / "tmap.nii.gz")
            masker.inverse_transform(result["logp_max_tfce"][0]).to_filename(out / "logp_tfce.nii.gz")
            masker.inverse_transform(result["logp_max_size"][0]).to_filename(out / "logp_cluster.nii.gz")
            nib.save(nib.Nifti1Image(mask.astype(np.uint8), affine), out / "mask.nii.gz")
            (out / "tfce.json").write_text(json.dumps(
                {"contrast": name, "subjects": subjects, "n_perm": n_perm, "seed": SEED,
                 "cluster_forming_p": CLUSTER_FORMING_P}, indent=2), encoding="utf-8")
            outputs.append(out)
            log(f"    written: {out}")
    return outputs
