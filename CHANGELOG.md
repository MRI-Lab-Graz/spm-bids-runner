# Changelog

## Unreleased

### Fixed
- Two runs with different models on the same derivatives folder spoiled each other: estimation also picked up the other
  run's model files, did that work a second time and could remove contrasts it had already made. If you ran models in
  parallel with 2.2.0 or earlier, recompute them one at a time.

## 2.2.0

### New
- Results viewer for first- and group-level contrasts: uncorrected, FWE, and cluster-level FWE (voxel p, then cluster p,
  as CAT12's double threshold).
- Group TFCE with a permutation test, now also with a permutation-based cluster-level FWE.
- The model wizard now starts from your events: trial counts per condition and a contrast weight table.
- Project cards show fMRIPrep progress, the dataset type and a validation button.

### Changed
- **Renamed** from `bidspm` to `spm-bids-runner` (repository, command, image). Saved projects move to
  `~/.spm-bids-runner` on first start; see the README for upgrading an old checkout.
- The publish workflow can build the analysis image for arm64 (Apple Silicon) as well as amd64; the public `latest` image is still amd64 only.
- Long silent steps print a "still running" message.
- **Model estimation uses SPM's compiled standalone by default** when its image is on the machine
  (`docker pull ghcr.io/spm/spm-docker:docker-matlab-26.10.01`), which is much faster on long scans. Without it, the run
  continues in Octave and says so. `--estimation-engine octave` keeps the old behaviour.
- `Threshold` transformations are counted the way bidspm applies them.

### Fixed
- The readiness check blocks a group level that names a contrast no earlier level makes (running it would empty an
  existing group result).
- The image builds again after upstream MACS moved; the test suite passes on macOS.

### Security
- The GUI refuses requests that other websites send through your browser, and requests under a foreign host name.
  Update if you run the GUI.

## 2.1.1 and earlier
See the git history and the tags.
