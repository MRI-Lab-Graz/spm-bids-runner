"""Group TFCE: one-sample sign-flip test on the subjects' first-level con images, plus its view and CLI action."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import nibabel as nib
import numpy as np
from scipy.io import savemat
from scipy.stats import t as tdist

from lib import group_tfce, results_viewer as rv

REPO = Path(__file__).resolve().parent.parent
SHAPE = (12, 12, 12)
AFFINE = np.diag([2.0, 2.0, 2.0, 1.0])
FOLDER = "task-x_space-S_FWHM-6"
SUBJECTS = [f"{i:02d}" for i in range(1, 11)]
OUT = f"bidspm-stats/derivatives/tfce/{FOLDER}"


def make_subject(derivatives: Path, sub: str, rng, names=("blob", "noise", "blob_run-1"), affine=AFFINE):
    """A first-level folder whose SPM.mat numbers the contrasts in the order of ``names``."""
    d = derivatives / "bidspm-stats" / f"sub-{sub}" / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    con = np.zeros(len(names), dtype=[("name", object), ("STAT", object), ("Vcon", object)])
    for i, name in enumerate(names, start=1):
        data = rng.standard_normal(SHAPE).astype(np.float32)
        if name == "blob":
            data[3:6, 3:6, 3:6] += 4
        data[0] = np.nan  # outside the brain
        nib.save(nib.Nifti1Image(data, affine), d / f"con_{i:04d}.nii")
        con[i - 1] = (name, "T", {"fname": f"con_{i:04d}.nii"})
    savemat(d / "SPM.mat", {"SPM": {"xCon": con}})


def make_group(derivatives: Path, subjects=SUBJECTS):
    rng = np.random.default_rng(1)
    for n, sub in enumerate(subjects):
        # the same contrast has a different number in different subjects
        make_subject(derivatives, sub, rng, ("blob", "noise", "blob_run-1") if n % 2 else ("noise", "blob", "blob_run-1"))


class TestGroupTfce(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.deriv = Path(cls.tmp.name)
        make_group(cls.deriv)
        cls.outputs = group_tfce.run_group_tfce(cls.deriv, SUBJECTS, n_perm=200, log=lambda *_: None)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def logp(self, name):
        return nib.load(self.deriv / OUT / name / "logp_tfce.nii.gz").get_fdata()

    def test_one_output_per_combined_contrast(self):
        self.assertEqual(sorted(p.name for p in self.outputs), ["blob", "noise"])  # per-run contrasts are skipped

    def test_finds_the_blob_by_name_and_nothing_in_noise(self):
        significant = self.logp("blob") > -np.log10(0.05)
        self.assertTrue(significant[3:6, 3:6, 3:6].all())
        self.assertLess(significant.sum(), 80)
        self.assertEqual((self.logp("noise") > -np.log10(0.05)).sum(), 0)

    def test_records_what_was_run_and_only_tests_shared_voxels(self):
        info = json.loads((self.deriv / OUT / "blob" / "tfce.json").read_text())
        self.assertEqual((info["subjects"], info["n_perm"], info["seed"]), (SUBJECTS, 200, 0))
        self.assertEqual(int(nib.load(self.deriv / OUT / "blob" / "mask.nii.gz").get_fdata().sum()), 11 * 12 * 12)

    def test_cluster_permutation_finds_the_blob_and_nothing_in_noise(self):
        def significant(name):
            return nib.load(self.deriv / OUT / name / "logp_cluster.nii.gz").get_fdata() > -np.log10(0.05)
        self.assertTrue(significant("blob")[3:6, 3:6, 3:6].all())
        self.assertLess(significant("blob").sum(), 80)
        self.assertEqual(significant("noise").sum(), 0)
        info = json.loads((self.deriv / OUT / "blob" / "tfce.json").read_text())
        self.assertEqual(info["cluster_forming_p"], 0.001)

    def test_viewer_shows_the_cluster_permutation_result(self):
        out = rv.show(self.deriv / OUT / "blob", 1, p=0.5, k=0, correction="cluster-perm")
        self.assertEqual((out["correction"], out["n_perm"]), ("cluster-perm", 200))
        self.assertAlmostEqual(out["t_threshold"], tdist.isf(0.001, 9))  # fixed at run time, not the p sent now
        top = out["clusters"][0]
        self.assertLess(top["p_cluster"], 0.05)
        self.assertIsNone(top["p_fwe"])
        self.assertGreater(top["t"], out["t_threshold"])
        self.assertTrue(out["brain"].startswith("data:image/png"))

    def test_cluster_permutation_clusters_are_joined_by_faces_only(self):
        """nilearn measured its null distribution on 6-connected clusters, so the table must use the same."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = np.zeros((6, 6, 6), np.float32)
            data[1, 1, 1] = data[2, 2, 1] = 9.0  # touching by an edge
            logp = np.where(data > 0, 2.0, 0.0).astype(np.float32)
            for name, volume in (("tmap", data), ("logp_cluster", logp), ("mask", np.ones((6, 6, 6), np.float32))):
                nib.save(nib.Nifti1Image(volume, AFFINE), folder / f"{name}.nii.gz")
            (folder / "tfce.json").write_text(json.dumps(
                {"contrast": "c", "subjects": SUBJECTS, "n_perm": 100, "cluster_forming_p": 0.001}))
            out = rv.show(folder, 1, p=0.001, k=0, correction="cluster-perm")
            self.assertEqual([c["voxels"] for c in out["clusters"]], [1, 1])

    def test_a_tfce_folder_without_cluster_results_says_to_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "tfce.json").write_text(json.dumps({"contrast": "c", "subjects": SUBJECTS, "n_perm": 100}))
            with self.assertRaisesRegex(ValueError, "rerun"):
                rv.show(folder, 1, p=0.001, k=0, correction="cluster-perm")

    def test_viewer_shows_the_tfce_result(self):
        analysis = f"{OUT}/blob"
        self.assertIn(analysis, rv.find_analyses(self.deriv))
        folder = self.deriv / analysis
        self.assertEqual(rv.list_contrasts(folder), [{"index": 1, "name": "blob"}])
        self.assertIsNone(rv.design_matrix(folder))
        out = rv.show(folder, 1, p=0.05, k=0)
        self.assertEqual(out["correction"], "tfce")
        top = out["clusters"][0]
        self.assertTrue(6 <= top["x"] <= 10 and 6 <= top["y"] <= 10 and 6 <= top["z"] <= 10, top)
        self.assertLess(top["p_fwe"], 0.05)
        self.assertIsNone(top["p"])
        self.assertTrue(out["brain"].startswith("data:image/png"))


class TestRefusals(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.deriv = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def refuse(self, subjects, pattern):
        with self.assertRaisesRegex(group_tfce.TfceError, pattern):
            group_tfce.run_group_tfce(self.deriv, subjects, n_perm=10, log=lambda *_: None)

    def test_too_few_subjects(self):
        make_group(self.deriv, SUBJECTS[:7])
        self.refuse(SUBJECTS[:7], "at least 8")

    def test_subject_without_first_level_results_is_named(self):
        make_group(self.deriv)
        self.refuse(SUBJECTS + ["99"], "sub-99")

    def test_subject_missing_a_contrast_is_named(self):
        make_group(self.deriv)
        make_subject(self.deriv, "05", np.random.default_rng(2), ("noise",))
        self.refuse(SUBJECTS, "sub-05.*blob")

    def test_images_on_different_grids(self):
        make_group(self.deriv)
        make_subject(self.deriv, "05", np.random.default_rng(2), affine=np.diag([3.0, 3.0, 3.0, 1.0]))
        self.refuse(SUBJECTS, "sub-05.*grid")


class TestCliAction(unittest.TestCase):
    def test_action_tfce_runs_without_docker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            make_group(out)
            (root / "bids").mkdir()
            settings = root / "settings.json"
            settings.write_text(json.dumps({
                "WD": str(out), "BIDS_DIR": str(root / "bids"), "DERIVATIVES_DIR": str(out), "FMRIPREP_DIR": str(root),
                "SPACE": "S", "FWHM": 6, "MODELS_FILE": "", "TASKS": ["x"], "SUBJECTS": SUBJECTS}))
            run = subprocess.run([sys.executable, "spm_bids_runner.py", "-s", str(settings), "--action", "tfce",
                                  "--n-perm", "20"], cwd=REPO, capture_output=True, text=True, timeout=300)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertTrue((out / OUT / "blob" / "logp_tfce.nii.gz").is_file())
