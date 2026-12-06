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
| fMRIPrep image | `nipreps/fmriprep:25.2.5`, amd64 only, runs emulated (`--platform linux/amd64`), `--version` takes ~8 s |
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
   OpenNeuro mirror and nothing is pushed. Not yet re-run: other validator errors could still show up.
2. **fMRIPrep 25.2.5 is flagged by its developers** ("BOLD-Anat coregistration can be misreported if
   precomputed FreeSurfer reconstruction ..."; 25.2.8 is current). Not about our no-FreeSurfer use, but the
   banner will confuse students. Decide the version the server uses and use the same one here.
3. The container mount worked (the validator read the dataset through the symlinks).
4. A warning, not an error: no `SliceTiming`.

Open:
- Is the license needed with `--fs-no-reconall`? (the run stopped at validation, before this is checked)
- Does the workflow actually start (log line after the validator) on the Mac, emulated?
- Which fMRIPrep version does the Ubuntu server use?

## Step 3: runner on the fMRIPrep output (GUI)  -- open

Planned: readiness check, project for Flanker (task flanker, two runs), model for incongruent vs
congruent, run on the server's fMRIPrep output. Not started: needs the server's fMRIPrep output
for sub-01/sub-02.

## Open decisions for the instructor

- Re-run the validator on the instructor copy to see whether anything besides `CogAtlasID` blocks (Step 2, finding 1).
- URL of the MRI-Lab-Graz DataLad repo for Item 0.
- fMRIPrep version (Step 2, finding 2).
- Publish `v2.2.0-rc1` so students on Apple Silicon get an arm64 runner image.
- What students do in the GUI vs in the terminal (fMRIPrep has no GUI in this repo).
