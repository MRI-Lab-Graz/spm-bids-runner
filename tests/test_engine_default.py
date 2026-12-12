"""The default engine ('auto'): SPM standalone when its image is there, otherwise Octave with a warning."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import spm_bids_runner
from lib import spm_standalone
from lib.config import ContainerConfig
from lib.core import Pipeline, PipelineOptions
from tests.test_core_helpers import _make_config


class TestAutoIsTheDefault(unittest.TestCase):
    def test_cli_and_pipeline_default_to_auto(self):
        with patch("sys.argv", ["spm_bids_runner.py", "--action", "stats"]):
            self.assertEqual(spm_bids_runner.parse_arguments().estimation_engine, "auto")
        self.assertEqual(PipelineOptions(actions=["stats"]).estimation_engine, "auto")


class TestResolution(unittest.TestCase):
    def resolve(self, present, engine="auto", image="", container_type="docker", actions=("stats",)):
        """Run the pipeline up to the subjects; `present` are the Docker images on this machine."""
        asked = []

        def fake_inspect(cmd, **kwargs):
            asked.append(cmd[-1])
            return unittest.mock.Mock(returncode=0 if cmd[-1] in present else 1, stdout="sha256:feed\n")

        with tempfile.TemporaryDirectory() as tmp:
            p = Pipeline(PipelineOptions(actions=list(actions), estimation_engine=engine))
            p.config = _make_config(Path(tmp))
            p.container_config = ContainerConfig(container_type=container_type, docker_image="x",
                                                 spm_standalone_image=image)
            p.setup = lambda: True
            p.get_subjects_to_process = lambda: []
            with patch.object(spm_standalone.subprocess, "run", side_effect=fake_inspect):
                result = p.run()
        return p, result, asked

    def test_configured_image_is_used(self):
        p, result, _ = self.resolve(present={"my/spm:1"}, image="my/spm:1")
        self.assertEqual((p.options.estimation_engine, p.container_config.spm_standalone_image),
                         ("standalone", "my/spm:1"))

    def test_local_default_tag_is_used_and_pinned_to_its_id(self):
        p, result, _ = self.resolve(present={"spm-standalone:26.10.01"})
        self.assertEqual((p.options.estimation_engine, p.container_config.spm_standalone_image),
                         ("standalone", "sha256:feed"))

    def test_spms_official_image_is_used_when_there_is_no_own_build(self):
        official = "ghcr.io/spm/spm-docker:docker-matlab-26.10.01"
        p, result, _ = self.resolve(present={official})
        self.assertEqual((p.options.estimation_engine, p.container_config.spm_standalone_image),
                         ("standalone", "sha256:feed"))
        _, _, asked = self.resolve(present={"spm-standalone:26.10.01", official})
        self.assertNotIn(official, asked)  # an own build of the same release comes first

    def test_no_image_falls_back_to_octave_and_says_so(self):
        p, result, _ = self.resolve(present=set())
        self.assertEqual(p.options.estimation_engine, "octave")
        self.assertEqual(result.errors, ["No subjects found to process"])  # nothing about the image
        self.assertTrue(any("Octave" in w and "docker pull ghcr.io/spm/spm-docker" in w for w in result.warnings), result.warnings)

    def test_a_configured_image_that_is_missing_is_not_swapped_for_another(self):
        p, result, _ = self.resolve(present={"spm-standalone:26.10.01"}, image="my/spm:1")
        self.assertEqual(p.options.estimation_engine, "octave")
        self.assertTrue(any("my/spm:1" in w for w in result.warnings), result.warnings)

    def test_explicit_octave_never_looks_for_an_image(self):
        p, _, asked = self.resolve(present={"spm-standalone:26.10.01"}, engine="octave")
        self.assertEqual((p.options.estimation_engine, asked), ("octave", []))

    def test_runs_without_stats_need_no_image_and_no_warning(self):
        p, result, asked = self.resolve(present=set(), actions=("smooth",))
        self.assertEqual((asked, result.warnings), ([], []))

    def test_apptainer_without_a_sif_falls_back(self):
        p, result, asked = self.resolve(present=set(), container_type="apptainer")
        self.assertEqual((p.options.estimation_engine, asked), ("octave", []))
        self.assertTrue(result.warnings)

    def test_no_docker_program_falls_back_instead_of_crashing(self):
        with patch.object(spm_standalone.subprocess, "run", side_effect=FileNotFoundError("docker")):
            image, why = spm_standalone.find_image(ContainerConfig(container_type="docker", docker_image="x"))
        self.assertIsNone(image)
        self.assertIn("docker pull", why)
