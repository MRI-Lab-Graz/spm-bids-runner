# Session 5: the group

**Goal:** you test whether the effect holds across people, and compare it with your single subject.

## The idea

Session 4 asked: "is there an effect **in this person**?" Now we ask: "is there an effect **in people**?" We take
each subject's contrast image and test whether, across subjects, it is above zero.

We use **TFCE** (threshold-free cluster enhancement): a voxel counts for more when its neighbours also show the
effect, so you need not pick a cluster threshold yourself. The p values come from a **permutation test**: the
computer flips the sign of subjects' images at random, many times, to see what chance alone produces. They are
already corrected for the many voxels (FWE).

| You can expect | You cannot expect |
|---|---|
| A stronger, more stable picture than from one person | The computer to be fast: first the statistics for every subject, then the test |
| No new output for many minutes during the test | To test only a few people: at least **8 subjects** are needed |

Plan the waiting time. On the instructor's Mac, statistics took about 1 minute per subject, and the TFCE test
about 5 minutes **per contrast** (15 minutes for your 3). Your Mac may be slower. Do not let it go to sleep.

## 1. Statistics for all subjects

Use your project from session 4, with the same model. Use all subjects in your `fmriprep` copy unless your
instructor says otherwise.

1. Options: **Smooth** and **Stats**, **Parallel subjects** `1`.
2. **Select Participants**: tick your subjects, then **Run Selected** (it only remembers the choice).
3. **Save & Run**. Check at the end: `Subjects failed: 0`.

Write down which subjects you used.

## 2. The group test

1. Options: untick Smooth and Stats. Tick **TFCE group test**, 1000 permutations.
2. **Select Participants**: exactly the **same subjects** as in step 1. Check this again if you reloaded the page:
   the choice is not kept.
3. **Save & Run**. Each contrast prints one line when it starts and one when it is written.

## 3. Look at the result

**View results**. In **Analysis** choose an entry with `tfce` in its name (one per contrast). The correction is
fixed to **TFCE (FWE)**; keep p < 0.05.

## Hand in: a short report (about one page)

1. Which subjects, which contrasts, how many permutations.
2. For `incongruent_gt_congruent`: a screenshot and the table of peaks.
3. Compare with `sub-01` from session 4. What is similar, what is different, and why?
4. The two single-condition contrasts: what do they show that the comparison does not?
5. This test only asks for **more** activity in the hard condition. How would you ask for **less**? (Hint: look at
   what you entered under Positive and Negative.)
6. One thing this analysis cannot tell you.

## If it breaks

| Message | Meaning |
|---|---|
| `a group test needs at least 8 subjects` | select more subjects |
| `sub-.. has no first-level results` | run Smooth + Stats for that subject, or leave it out |
| `sub-.. has no contrast ..` | that subject was run with another model: run Stats again with **Force Rerun** |
| `its image is on a different grid` | that subject was preprocessed differently: tell your instructor |
