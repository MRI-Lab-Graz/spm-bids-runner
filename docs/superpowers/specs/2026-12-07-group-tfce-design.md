# Group-level TFCE

Date: 2026-12-07. Status: approved 2026-12-07 and built.

## Why

Students do a group analysis on Flanker (ds000102) and should see a TFCE result next to uncorrected and FWE
thresholds in the results viewer.

## Goals / not goals

- One-sample group test (is the contrast above zero across subjects?) with TFCE and FWE-corrected p values.
- Not: TFCE within one subject (scans are correlated in time, so shuffling them is not valid), two-group or
  covariate designs, F tests, two-sided tests.

## Approaches

1. **`nilearn` `permuted_ols(tfce=True)` (chosen).** Maintained, tested, parallel. Adds a dependency to the runner's
   environment (not to the container).
2. Own TFCE with SciPy: no dependency, but slow in Python and ours to validate.
3. SPM TFCE toolbox inside the container: SPM-native, but unknown whether it runs on Octave, and the image grows.

## Measured (throwaway test, 2026-12-07)

nilearn 0.14.1, Flanker brain mask (218,188 voxels), 26 simulated subjects, 8 cores (Apple M4): 100 permutations in
30 s, so about **5 min for 1000 and 25 min for 5000, per contrast**. Memory use and the university Macs were not
measured. After building: the Flanker model has 3 contrasts and all are tested, so expect about 15 min for 1000.

## Design

- **CLI** (all logic here and in `lib/`): `spm_bids_runner.py --action tfce [--n-perm N]`.
  `lib/group_tfce.py` takes, for every T contrast of the model that is not per-run, the `con` image of each configured
  subject. It finds the image by contrast **name** in that subject's `SPM.mat`, never by number.
  Only voxels present in all subjects are tested. Fixed random seed, so a rerun gives the same result.
- **Output:** `<output>/bidspm-stats/derivatives/tfce/<task_space_FWHM>/<contrast>/` with `tmap.nii.gz`,
  `logp_tfce.nii.gz` (-log10 of the FWE-corrected p), `mask.nii.gz` and `tfce.json` (subjects, permutations, seed).
- **GUI:** a "TFCE group test" tick box in the Options stage that adds the action. Progress is the existing run log.
- **Viewer:** finished TFCE folders appear in the Analysis list. Threshold is "TFCE, FWE p < 0.05" (p editable); the
  table lists clusters with their peak position, t and TFCE p. Background: any subject-independent image, here the
  intersection mask unless a template is available.
- **Refusals with a clear message:** fewer than 8 subjects with the contrast (too few sign flips), a subject without
  first-level results (named), images on different grids.

## My calls (change any of them)

- Default 1000 permutations (about 5 min, fine for class), with 5000 selectable for a result to report.
- Minimum 8 subjects.
- Independent of bidspm's Dataset step: it needs only the first-level results.

## Needed before it is useful

fMRIPrep output for at least 8 Flanker subjects (planned on the Ubuntu server), then a first-level run for them
(about a minute per subject on the M4). Development itself uses small simulated images.

## Testing

Tests first. A simulated group with a known blob must be found and pure noise must not; contrast lookup by name with
differing numbering; each refusal; the viewer page showing a TFCE folder.
