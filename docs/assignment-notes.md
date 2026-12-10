# Assignment notes (Flanker, ds000102)

Working notes, not the assignment. Every step is something the instructor runs first on a Mac;
the student text is written afterwards from what really happened. Students use the GUI and have
never used macOS, the terminal, Docker or SPM.

Status marks: **done** = run and seen working, **open** = not yet run, **finding** = surprised us.

## Setup of this Mac (instructor)

| Item | State |
|---|---|
| Mac | Apple M4, arm64, Docker Desktop (updated 2026-12-06) |
| Runner image | `ghcr.io/mri-lab-graz/spm-bids-runner:latest`, arm64 (local build). **Published `:latest` is still amd64 only** until the publish workflow is run |
| fMRIPrep image | `nipreps/fmriprep:25.2.8` (was 25.2.5 until 2026-12-10), amd64 only, runs emulated (`--platform linux/amd64`), `--version` takes ~8 s |
| Runner end-to-end test | **done**: `testdata/run_test.sh`, study 141, smooth + stats, 3441 s, ALL PASSED |
| Data | `/Volumes/Evo/data/openneuro/flanker`, DataLad clone of the OpenNeuro mirror (origin `OpenNeuroDatasets/ds000102`) |
| FreeSurfer license | `.venv/license.txt` (instructor's file, not for the repo) |

## Item 0: clone the dataset and fix the one invalid entry  -- instructor did it, student text open

Students clone the Flanker dataset themselves (instructor's DataLad repo at MRI-Lab-Graz; URL to add)
and **delete the `CogAtlasID` entry from `task-flanker_bold.json` on their own**. That is the fix the
validator needs; after it they proceed exactly as in the steps below. So the dataset itself is not
patched for them: finding that error and fixing it is part of the exercise.

To write for the student (they know no terminal): which file, how to open it (a text editor, not Word),
which line to delete (the whole `"CogAtlasID": ...` line, mind the comma before/after so the JSON stays
valid), how to check it is still valid JSON, and how to see the validator no longer complains.
Not yet tried by a student-like path: only the instructor's edit (commit 7e94ed9) is verified valid.

## Step 1: get two subjects (DataLad)  -- done

```
cd /Volumes/Evo/data/openneuro/flanker
datalad get -J4 sub-01 sub-02        # 8 files, ~130 MB
```

- A fresh clone has only symlinks into `.git/annex/objects` for the images (`.nii.gz`); `events.tsv`
  and the top-level JSON files are real files.
- **Finding:** the symlinks are relative (`../../.git/annex/objects/...`), so a container only sees the
  images if the **whole dataset root** is mounted, not a single `sub-01` folder. Not yet tested in Docker.

## Step 2: the fMRIPrep command  -- partly done

Command tried (sub-01, no license file, scratch output):

```
docker run --rm --platform linux/amd64 \
  -v /Volumes/Evo/data/openneuro/flanker:/data:ro -v OUT:/out -v WORK:/work \
  nipreps/fmriprep:25.2.5 /data /out participant --participant-label 01 \
  --fs-no-reconall -w /work --nprocs 2 --mem-mb 6000
```

Findings:
1. **The BIDS validator stops it.** `task-flanker_bold.json`: `.CogAtlasID should match format "uri"`
   (dataset flaw, not the student's). Without `--skip-bids-validation` the command never starts the
   workflow. **Instructor removed `CogAtlasID` from `task-flanker_bold.json`** in the local DataLad clone
   (commit 7e94ed9, 2026-12-06), so no `--skip-bids-validation` is needed there. The fix must also be
   not patched for students: they delete the entry themselves (Item 0). The clone's origin is the public
   OpenNeuro mirror and nothing is pushed. Re-run 2026-12-10
   (bids-validator 1.14.10, `--participant-label 01 02 --boilerplate-only`): **no errors left**, only the
   `SliceTiming` warning; workflow graph (946 nodes) built, exit 0.
2. **fMRIPrep 25.2.5 is flagged by its developers** ("BOLD-Anat coregistration can be misreported if
   precomputed FreeSurfer reconstruction ..."; 25.2.8 is current). Not about our no-FreeSurfer use, but the
   banner will confuse students. Decide the version the server uses and use the same one here.
3. The container mount worked (the validator read the dataset through the symlinks).
4. A warning, not an error: no `SliceTiming`.

5. **The FreeSurfer license IS required, even with `--fs-no-reconall`.** Verified 2026-12-06 with
   fMRIPrep 25.2.5: the workflow stops while building the coregistration stage ("Stage 5") with
   `CRITICAL: a valid license file is required for FreeSurfer to run`. It looks in this order:
   `--fs-license-file`, `$FS_LICENSE`, then fixed paths in the image. So the command needs the license
   file mounted and `--fs-license-file`; the handout must say where students get it (free, personal
   registration at FreeSurfer; how the course hands it out is the instructor's call). No surface
   reconstruction runs, FreeSurfer is only used for tools inside the coregistration.
6. **The license file must be complete: 4 lines** (email, number, a `*` code, an `FS` code). A copy that
   lost its 4th line gives the same CRITICAL error as no license, which looks like a mount problem.
   Students will paste it by hand: have them check `grep -c "" license.txt` (`wc -l` undercounts without a final newline).

**Verified, run end to end on the Mac (2026-12-06, sub-01, both runs):**

```
docker run --rm --platform linux/amd64 \
  -v DATA:/data:ro -v OUT:/out -v WORK:/work -v /path/to/license.txt:/license.txt:ro \
  nipreps/fmriprep:25.2.5 /data /out participant --participant-label 01 \
  --fs-license-file /license.txt --fs-no-reconall --ignore fieldmaps \
  --output-spaces MNI152NLin2009cAsym:res-2 -w /work --nprocs 4 --mem-mb 6500
```

- Validator passes after the `CogAtlasID` fix; the workflow graph (473 nodes) is built within ~5 s of start.
- **"fMRIPrep finished successfully!" about 64 minutes after start** (19:59 to 21:04), emulated amd64 on an M4,
  one subject, two runs, no FreeSurfer. Output 1.3 GB.
- Outputs per run: `desc-preproc_bold` in MNI152NLin2009cAsym res-2, brain mask, `desc-confounds_timeseries.tsv`,
  boldref, transforms; plus `sub-01.html` report and `logs/CITATION.md`.
- DATA, OUT and WORK are different folders, and WORK is needed and large; students should not put it inside DATA.
- Because the full run takes about an hour per subject, "the command starts" (graph built, no CRITICAL)
  is the live check; they do not need to wait for the end.

Open:
- The Ubuntu server must use 25.2.8 too (its current version is not recorded).

## Step 3: runner on the fMRIPrep output (GUI)  -- open

Planned: readiness check, project for Flanker (task flanker, two runs), model for incongruent vs
congruent, run on the server's fMRIPrep output. Not started: needs the server's fMRIPrep output
for sub-01/sub-02.

## GUI walk-through, observations (instructor, 2026-12-07)

- Project dialog: the folder picker had no way to create the empty working directory ("New folder" button added).
- Wizard, step "Task and conditions": `congruent_incorrect` was ticked instead of `incongruent_correct` (the names
  differ only by "in"). Student text: tick exactly `congruent_correct` and `incongruent_correct`, then check
  the Summary box on the right.
- Wizard, step "Recipes": choose none, just click Next.
- Wizard, step "Contrasts": the comparison is `incongruent_gt_congruent`, Positive `incongruent_correct`, Negative
  `congruent_correct`. A name like `con_vs_incon` hides the direction. `congruent_incorrect` was picked by mistake:
  sub-01 has no such trials, and the wizard accepted it without a warning. Check: Summary shows 2 regressors, 3 contrasts.

- Wizard trap (fixed 2026-12-07): unticking a condition used in a comparison blocked every step. Now the Contrasts
  step stays reachable; remove or repair the comparison there. Review/save stay blocked until it builds.

**GUI run verified (2026-12-07):** wizard model, smooth + stats for sub-01 finished with exit code 0 in about a
minute. 9 t-maps (3 contrasts: each run and both runs); `incongruent_gt_congruent` max t = 4.50, voxel-identical to a
command-line run of the same model. Result to check: `reports/index.html` in the working directory.
The final summary students should see: "Pipeline completed successfully ... Subjects failed: 0".

## Open decisions for the instructor

- URL of the MRI-Lab-Graz DataLad repo for Item 0.
- fMRIPrep version: **decided 2026-12-10, 25.2.8** (not flagged; 25.2.7 also fixed the BOLD brain mask).
  **Full sub-01 run with 25.2.8 verified 2026-12-10:** finished successfully, 59 min, 1.3 GB output, same
  options as Step 2. The commands and results above were recorded with 25.2.5.
- Publish `v2.2.0-rc1` so students on Apple Silicon get an arm64 runner image.
- What students do in the GUI vs in the terminal (fMRIPrep has no GUI in this repo).
