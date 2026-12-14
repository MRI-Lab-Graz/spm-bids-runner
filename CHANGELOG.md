# Changelog

## Unreleased

### Fixed
- Group result folders are named after the contrast only, so a second model with the same contrast name silently replaced
  the first one's group results. The readiness check and the group step now stop when the existing results were computed
  by a model with another first-level node name, and warn when existing group results will be replaced. Models that share
  the node name cannot be told apart there and only get the warning.
- All models made by the model wizard or the "create default model" button shared their subject folders (their first
  level was named `run_level`, which bidspm leaves out of the folder name), so a second model was skipped as already
  processed, or overwrote the first one. The first level is now named after the model (the file, for the default model).
  Model files made earlier keep `run_level`: the readiness check lists the ones in `<derivatives>/models` that would
  share folders. Group results made with them are not replaced by a newly saved model until you move those folders.
  If you overwrite a model with a changed one, tick Force when you run it.
- After `git pull`, `./scripts/setup.sh` did nothing, so new packages were never installed. It now updates them.

## 2.2.1

### Fixed
- With standalone estimation, two runs of different models on the same derivatives folder spoiled each other: each also
  estimated the other's model files, which could remove contrasts that were already made. If you ran models in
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
