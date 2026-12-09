# Session 4: one subject in SPM

**Goal:** you set up the statistics for `sub-01`, run them and read the result.

## The idea

For every voxel (a small cube of brain) we have a signal over time. We know when easy and hard trials happened.
**SPM** fits a model (the **GLM**) to each voxel: how much does the signal rise after each kind of trial? A
**contrast** is the question we then ask, for example "more for hard than for easy?". The **runner** is a web
page on your own Mac that runs SPM for you.

| You can expect | You cannot expect |
|---|---|
| One subject to be done in a few minutes | MATLAB windows: SPM runs hidden inside Docker |
| Many warnings from the data check | A strong, clean result from one person |

## 0. Checks

1. Docker Desktop is running.
2. You repaired the dataset (session 2) and downloaded `sub-01`.
3. Copy the preprocessed data from `FMRIPREP_COPY` to `$HOME/flanker-course/fmriprep`. Check that
   `ls $HOME/flanker-course/fmriprep` shows folders named `sub-...` directly.

## 1. Start the runner

```
cd RUNNER_FOLDER
./scripts/start_gui.sh
```

Your browser opens (if not, go to `http://127.0.0.1:5100`). **Leave the Terminal window open**: closing it stops
the runner. When you are done for the day, press Control + C in it.

## 2. Create a project

**New Project**, then fill in:

| Field | Value |
|---|---|
| Project Name | `flanker-yourname` |
| BIDS Folder | `flanker-course/flanker` |
| Working Directory | a **new** folder `spm-work` in `flanker-course` (button **New folder**, then **Select Folder**) |
| fMRIPrep Folder | `flanker-course/fmriprep` |
| Space | `MNI152NLin2009cAsym` |
| Container Type | Docker |
| Container Image | leave empty |

**Create Project**.

The analysis page has four stages: **Folders, Model, Options, Review and run**. Move with **Next**.

## 3. Folders

Task: `flanker`. FWHM (the smoothing width): `6`.

## 4. Model

Press **Create Model**. A wizard opens.

1. **Task and conditions**: tick exactly `congruent_correct` and `incongruent_correct`.
   Careful: `congruent_incorrect` looks almost the same. Check the **Summary** box on the right.
2. **Recipes**: choose nothing, **Next**.
3. **Nuisance**: `motion6` (this removes signal caused by head movement).
4. **Contrasts**: keep **One contrast per regressor**. Then **Add a comparison**:

   | Field | Value |
   |---|---|
   | Name | `incongruent_gt_congruent` |
   | Positive | `trial_type.incongruent_correct` |
   | Negative | `trial_type.congruent_correct` |

5. **Review**: the Summary must show **2 regressors and 3 contrasts**. **Check readiness**, then **Save and open**.

## 5. Options

- Actions: **Smooth** and **Stats**. Nothing else.
- **Parallel subjects**: `1`.
- **Select Participants** → **Select None** → tick `01` → **Run Selected**.
  This button only remembers your choice; nothing runs yet.

## 6. Review and run

**Check readiness**. The verdict "warnings" is fine; "blocked" or errors are not. Then **Save & Run**.

Watch the log. At the end you want:

```
Pipeline completed successfully ... Subjects failed: 0
```

A warning from SPM about missing slice timing is expected.

## 7. Look at the result

Press **View results**.

| Field | Meaning |
|---|---|
| Analysis | which subject |
| Contrast | which question. Use the ones **without** `_run-` in the name (those combine both runs) |
| Correction | **None** or **FWE** |
| Voxel p < | the threshold |
| Min. voxels | hide clusters smaller than this |

Press **Show**. You see three brain slices, a table with the strongest voxel of each cluster (click a position to
jump there) and the **design matrix**: one column per thing in the model, one row per scan.

**t** says how clear the effect is. The coordinates `x, y, z` are millimetres in MNI space.

**Why correction?** A brain has about 200,000 voxels. At p < 0.001, about 200 of them would pass by chance alone.
**FWE** raises the threshold so that the chance of even one false voxel is below the p you set.

## Hand in

1. A screenshot of the design matrix. What are the columns?
2. For each of the 3 contrasts, with **None, p < 0.001**: number of clusters and the highest peak (x, y, z, t).
3. The same with **FWE, p < 0.05**.
4. For `incongruent_gt_congruent`: try p = 0.01, 0.001 and 0.0001 without correction. What changes?
5. In 3 to 5 sentences: what can you say about this one person, and what not? "Nothing survives correction" is a
   valid result, not a mistake.

## If it breaks

| Problem | Look at |
|---|---|
| The browser says it cannot connect | is the Terminal with the runner still open? |
| **Check Folders** shows a missing folder | the paths in step 2 |
| The wizard will not let you continue at Contrasts | your comparison uses a condition you did not tick: remove or fix it |
| The run fails | scroll up in the log to the first `ERROR`, screenshot it |
| View results is empty | the run did not finish successfully |
