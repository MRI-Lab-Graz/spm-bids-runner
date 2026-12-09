# Session 2: the data

**Goal:** you have the Flanker dataset on your Mac, repaired, and you know what is in it.

| You can expect | You cannot expect |
|---|---|
| All file names and text files appear quickly | The brain images to be there: you download them separately |
| A well-organised public dataset | A perfect one. There is one error in it, and you repair it |

## 1. Copy the dataset with Worldline

The dataset is managed by **DataLad**: you first get the list of all files, then only the large files you need.
**Worldline Desktop** is the app that does this with clicks. Open it (⌘ + Space, `Worldline`). The first time it
asks for your name and email.

1. **Create Project**.
2. Choose **Copy a project from a server or website**, then **Remote URL**.
3. Paste this address: `https://github.com/OpenNeuroDatasets/ds000102.git`
4. **Location**: **Browse** to your `flanker-course` folder. **Project name**: `flanker`.
5. **Create Project**. If the app asks whether you trust the folder, choose **Trust this folder**.

## 2. Download two subjects

In the **Files** tab open **Choose data**, tick `sub-01` and `sub-02`, and press **Download selected**.
About 130 MB.

<details>
<summary>Same thing in the Terminal, if the app is not available</summary>

```
cd $HOME/flanker-course
datalad clone https://github.com/OpenNeuroDatasets/ds000102.git flanker
cd flanker
datalad get sub-01 sub-02
```
</details>

## 3. Look around

```
cd $HOME/flanker-course/flanker
ls
ls sub-01
ls sub-01/func
```

The layout follows a standard called **BIDS**: one folder per subject (`sub-01`), inside it `anat` (a picture of
the brain's structure) and `func` (the scans taken during the task, one file per **run**). Files ending in
`events.tsv` list what happened when:

```
head sub-01/func/sub-01_task-flanker_run-1_events.tsv
```

`onset` is the time in seconds, `trial_type` is what was shown and whether the answer was right.

## 4. Repair the error

The software of session 3 first checks the dataset, and it refuses this one with:

```
.CogAtlasID should match format "uri"
```

The entry `CogAtlasID` in the file `task-flanker_bold.json` is not written the way the standard demands. We do
not need it, so you **delete it**.

1. Open the file (this opens TextEdit; do not use Word or Pages):
   ```
   open -e $HOME/flanker-course/flanker/task-flanker_bold.json
   ```
2. Find the line that starts with `"CogAtlasID"`. Delete **that whole line** and nothing else.
3. Save (⌘S) and close.
4. Check that the file is still correct:
   ```
   RUNNER_FOLDER/.venv/bin/python -m json.tool $HOME/flanker-course/flanker/task-flanker_bold.json
   ```
   If it prints the whole file, it is fine. If it prints one line with an error and a line number, a comma or a
   quotation mark was damaged near that line.

A `.json` file is a list of `"name": value` pairs inside `{ }`, with a comma between the pairs (none after the
last one). Quotation marks must be straight `"`, not curly `“ ”`.

## Hand in

1. How many subjects does the dataset have? (`participants.tsv`)
2. How many runs does each subject have, and how many easy and hard trials per run?
3. Which four values can `trial_type` take?
4. For `sub-01`: how many trials of each type, over both runs? Did they make mistakes? Where?
5. What is the `RepetitionTime` in `task-flanker_bold.json`, and what does it mean?
6. The line you deleted.

## If it breaks

| Problem | Meaning |
|---|---|
| An image will not open or has size 0 | it is not downloaded yet (step 2) |
| TextEdit shows curly quotes after typing | TextEdit → Settings → Plain Text: switch off "Smart quotes" |
| You damaged the JSON file | ⌘Z in TextEdit, or `git -C $HOME/flanker-course/flanker checkout task-flanker_bold.json`, then try again |
