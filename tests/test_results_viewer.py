"""Results viewer: pick a first-level T contrast, threshold it, get peaks, brain slices and the design matrix."""
import tempfile
import unittest
from pathlib import Path

import nibabel as nib
import numpy as np
from scipy.io import savemat
from scipy.stats import t as tdist

from lib import results_viewer as rv

SHAPE = (20, 24, 18)
AFFINE = np.array([[-2, 0, 0, 20], [0, 2, 0, -24], [0, 0, 2, -18], [0, 0, 0, 1]], float)  # x flipped, as in SPM
REL = "bidspm-stats/sub-01/task-x_space-S_FWHM-6"


def make_analysis(derivatives: Path) -> Path:
    d = derivatives / REL
    d.mkdir(parents=True)
    t = np.zeros(SHAPE, np.float32)
    t[3:6, 3:6, 3:6] = 5.0      # 27 voxels
    t[4, 4, 4] = 8.0            # its peak
    t[12:14, 12, 12] = 6.0      # 2 voxels
    t[0, 0, 0] = np.nan         # outside the brain
    t[15:18, 3:6, 3:6] = -9.0   # negative values never count for a T contrast
    nib.save(nib.Nifti1Image(t, AFFINE), d / "spmT_0001.nii")
    nib.save(nib.Nifti1Image(np.isfinite(t).astype(np.uint8), AFFINE), d / "mask.nii")
    con = np.zeros(2, dtype=[("name", object), ("STAT", object), ("Vspm", object)])
    con[0] = ("a_gt_b", "T", {"fname": "spmT_0001.nii"})
    con[1] = ("any", "F", {"fname": "spmF_0002.nii"})
    savemat(d / "SPM.mat", {"SPM": {"xX": {"X": np.random.rand(30, 3), "erdf": 100.0,
                                           "name": np.array(["a", "b", "constant"], dtype=object)},
                                    "xCon": con, "xVol": {"R": np.array([1.0, 5.0, 20.0, 40.0]), "S": 8000.0,
                                             "FWHM": np.array([3.0, 3.0, 3.0])}}})
    return d


class TestFweMatchesSpm(unittest.TestCase):
    """Reference values from SPM25 itself (spm_uc, spm_P) for the Flanker sub-01 first-level analysis."""
    R, S, DF = [1.0, 68.18318983119755, 1049.2649311572864, 3740.220212731897], 218188.0, 266.0

    def test_threshold(self):
        for alpha, u in ((0.05, 5.09754377), (0.01, 5.46913484)):
            self.assertAlmostEqual(rv.fwe_threshold(alpha, self.DF, self.R, self.S), u, places=5)

    def test_peak_p(self):
        for t, p in ((4.5, 0.42532785), (7.65, 4.0315452e-08)):
            self.assertAlmostEqual(rv.fwe_p(t, self.DF, self.R, self.S) / p, 1, places=5)


class TestClusterFweMatchesSpm(unittest.TestCase):
    """Reference values from spm_P_RF of the SPM in the container image, stationary smoothness."""
    def test_cluster_p(self):
        for voxels, p in ((20, 0.9628393938), (100, 0.03009352923), (400, 6.174843178e-07)):
            got = rv.cluster_p(voxels, 3.1211522297, 266, TestFweMatchesSpm.R, [3.9, 4.1, 3.8])
            self.assertAlmostEqual(got / p, 1, places=6, msg=voxels)

    def test_cluster_p_with_few_degrees_of_freedom(self):
        for voxels, p in ((5, 0.9825817175), (50, 0.01794720368)):
            got = rv.cluster_p(voxels, 2.5279769826, 20, [1.0, 20.0, 150.0, 300.0], [2.5, 2.5, 2.5])
            self.assertAlmostEqual(got / p, 1, places=6, msg=voxels)


class TestResultsViewer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.deriv = Path(cls.tmp.name)
        cls.dir = make_analysis(cls.deriv)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_finds_analyses_and_only_t_contrasts(self):
        self.assertEqual(rv.find_analyses(self.deriv), [REL])
        self.assertEqual(rv.list_contrasts(self.dir), [{"index": 1, "name": "a_gt_b"}])

    def test_peak_table_follows_the_threshold(self):
        out = rv.show(self.dir, 1, p=0.001, k=0)
        self.assertAlmostEqual(out["t_threshold"], tdist.isf(0.001, 100), places=6)
        self.assertEqual([c["voxels"] for c in out["clusters"]], [27, 2])  # strongest peak first
        top = out["clusters"][0]
        self.assertEqual((top["x"], top["y"], top["z"]), (12, -16, -10))   # affine applied to voxel (4,4,4)
        self.assertAlmostEqual(top["t"], 8.0)
        self.assertAlmostEqual(top["p"], tdist.sf(8.0, 100))

    def test_cluster_size_and_stricter_p_remove_clusters(self):
        self.assertEqual([c["voxels"] for c in rv.show(self.dir, 1, p=0.001, k=3)["clusters"]], [27])
        self.assertEqual(rv.show(self.dir, 1, p=1e-30, k=0)["clusters"], [])

    def test_fwe_correction_uses_the_corrected_threshold(self):
        out = rv.show(self.dir, 1, p=0.05, k=0, correction="fwe")
        self.assertAlmostEqual(out["t_threshold"], rv.fwe_threshold(0.05, 100, [1, 5, 20, 40], 8000))
        self.assertGreater(out["t_threshold"], rv.show(self.dir, 1, p=0.05, k=0)["t_threshold"])
        top = out["clusters"][0]
        self.assertAlmostEqual(top["p_fwe"], rv.fwe_p(8.0, 100, [1, 5, 20, 40], 8000))
        with self.assertRaises(ValueError):
            rv.show(self.dir, 1, p=0.05, k=0, correction="bonkers")

    def test_cluster_correction_keeps_only_significant_clusters(self):
        out = rv.show(self.dir, 1, p=0.001, k=0, correction="cluster")
        self.assertEqual([c["voxels"] for c in out["clusters"]], [27])
        self.assertAlmostEqual(out["t_threshold"], tdist.isf(0.001, 100))  # the voxel threshold stays uncorrected
        self.assertAlmostEqual(out["clusters"][0]["p_cluster"],
                               rv.cluster_p(27, out["t_threshold"], 100, [1, 5, 20, 40], [3, 3, 3]))
        loose = rv.show(self.dir, 1, p=0.001, k=0, correction="cluster", cluster_alpha=0.5)
        self.assertEqual([c["voxels"] for c in loose["clusters"]], [27, 2])
        for bad in (0, 1, float("nan")):
            with self.assertRaises(ValueError, msg=bad):
                rv.show(self.dir, 1, p=0.001, k=0, correction="cluster", cluster_alpha=bad)

    def test_cluster_correction_needs_the_smoothness(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_analysis(Path(tmp))
            spm = {"xX": {"X": np.random.rand(30, 3), "erdf": 100.0, "name": np.array(["a"], dtype=object)},
                   "xCon": {"name": "a", "STAT": "T", "Vspm": {"fname": "spmT_0001.nii"}},
                   "xVol": {"R": np.array([1.0, 5.0, 20.0, 40.0]), "S": 8000.0}}
            savemat(folder / "SPM.mat", {"SPM": spm})
            with self.assertRaisesRegex(ValueError, "smoothness"):
                rv.show(folder, 1, p=0.001, k=0, correction="cluster")

    def test_pictures_are_png_data_uris_even_with_nothing_above_threshold(self):
        for out in (rv.show(self.dir, 1, p=0.001, k=0), rv.show(self.dir, 1, p=1e-30, k=0, at=(0, 0, 0))):
            self.assertTrue(out["brain"].startswith("data:image/png;base64,"))
        self.assertTrue(rv.design_matrix(self.dir).startswith("data:image/png;base64,"))

    def test_rejects_unknown_contrast_and_bad_threshold(self):
        for bad in ({"index": 2, "p": 0.001, "k": 0}, {"index": 1, "p": 0, "k": 0},
                    {"index": 1, "p": float("nan"), "k": 0}, {"index": 1, "p": 0.001, "k": -1}):
            with self.assertRaises(ValueError, msg=bad):
                rv.show(self.dir, **bad)

    def test_background_is_the_subjects_t1_in_the_analysis_space(self):
        anat = self.deriv / "fmriprep" / "sub-01" / "anat"
        anat.mkdir(parents=True)
        t1 = anat / "sub-01_space-S_res-2_desc-preproc_T1w.nii.gz"
        nib.save(nib.Nifti1Image(np.ones((5, 5, 5)), np.eye(4)), t1)
        self.assertEqual(rv.find_background(self.deriv / "fmriprep", "S", REL), t1)
        self.assertIsNone(rv.find_background(self.deriv / "fmriprep", "Other", REL))
