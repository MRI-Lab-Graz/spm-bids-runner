# Session 3: the fMRIPrep command

**Goal:** you build, on your own, the command that preprocesses one subject, and it starts without error.

## Why preprocessing?

Raw scans cannot be compared yet: people move their heads, and every head has its own shape. **fMRIPrep**
corrects the movement and brings every brain into a common space (called **MNI**), so that the same coordinate
means roughly the same place in every person.

| You can expect | You cannot expect |
|---|---|
| The command to start and plan its work within about a minute | It to finish during class: it takes over an hour per subject |
| Many lines of text, including some warnings | A clean, quiet output |

You only have to **start** it. For sessions 4 and 5 you get the finished data.

## What you need first

1. The repaired dataset (session 2).
2. A **FreeSurfer license file**. fMRIPrep uses some FreeSurfer tools and refuses to run without it, even though
   we do not use FreeSurfer's surface reconstruction. Get it from: `LICENSE_SOURCE`. Save it as
   `$HOME/flanker-course/license.txt`. It must have **4 lines**:
   ```
   grep -c "" $HOME/flanker-course/license.txt
   ```
3. Two empty folders for the results:
   ```
   mkdir $HOME/flanker-course/fmriprep-out $HOME/flanker-course/fmriprep-work
   ```
4. Check that the program is there:
   ```
   docker run --rm --platform linux/amd64 nipreps/fmriprep:25.2.5 --version
   ```
   It should print `fMRIPrep v25.2.5` (a notice about this version may appear above it; that is fine).

## All the building blocks

The command has the shape you know from session 1:

```
docker run  [options for Docker]  IMAGE  [arguments for fMRIPrep]
```

### Options for Docker

| Option | Meaning |
|---|---|
| `--rm` | delete the container afterwards |
| `--platform linux/amd64` | the image is built for Intel processors; this lets it run on any of our Macs |
| `-v MACPATH:INSIDEPATH` | connect a folder **or a single file**; add `:ro` for read-only |

### The image

`nipreps/fmriprep:25.2.5`

### Arguments for fMRIPrep

The first three have no name; their **order** counts: input folder (the dataset), output folder, and the word
`participant`.

| Argument | Meaning |
|---|---|
| `--participant-label 01` | which subject (without `sub-`) |
| `--fs-license-file PATH` | where the license file is, **as seen inside the container** |
| `--fs-no-reconall` | no FreeSurfer surface reconstruction |
| `--ignore fieldmaps` | skip the distortion correction with fieldmaps |
| `--output-spaces MNI152NLin2009cAsym:res-2` | write the results in MNI space with 2 mm voxels |
| `-w PATH` | folder for temporary files, **inside the container** |
| `--nprocs 4` | use at most 4 processor cores |
| `--mem-mb 6500` | use at most 6500 MB of memory |

## Your task

Write one command that

- processes **sub-01** with all the arguments above;
- reads the dataset **read-only**;
- writes results to `fmriprep-out` and temporary files to `fmriprep-work`;
- gets the license file into the container (read-only).

Hints:

- You need four `-v`. You choose the names inside the container (for example `/data`).
- Connect the **whole** `flanker` folder, not just `sub-01`: the image files are links into a hidden folder at
  the top of the dataset.
- The temporary folder must not be inside the dataset.
- Write the command in TextEdit (Format → Make Plain Text, ⇧⌘T), one part per line with `\` at the end, then
  paste it into the Terminal.

## How you know it started

After about a minute a line like this appears:

```
fMRIPrep workflow graph with 473 nodes built successfully.
```

and no line says `CRITICAL`. Then it works. Stop it: in Docker Desktop, **Containers**, press the **Stop** button
of the running container.

A warning that `SliceTiming` is missing is expected.

## Hand in

1. Your command, as text.
2. **Show it live**: start it in front of your instructor until the "workflow graph" line appears.
3. For each of your four `-v` lines, one sentence: why is it needed?

## If it breaks

| Message contains | Look at |
|---|---|
| `invalid reference format` | spaces around `:`, or something after a `\` |
| `CogAtlasID` | the repair of session 2 |
| `a valid license file is required` | the license has 4 lines? Is it connected with `-v`? Does `--fs-license-file` give the **inside** path? |
| `dataset_description.json` is missing / not a BIDS dataset | the Mac path of your dataset `-v` is wrong |
| `unrecognized arguments` or `the following arguments are required` | an argument is misspelled, or is before the image name, or one of the first three is missing |
| `Read-only file system` | you put `:ro` on a folder fMRIPrep must write into |
| Killed without a message | Docker has too little memory: ask your instructor |
