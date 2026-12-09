# fMRI practical: the Flanker experiment

You will take real brain scans from a public experiment and find out which brain areas work harder when a
task gets difficult. You do not need to have used a Mac, a terminal, Docker or SPM before.

## The experiment

26 people lay in an MRI scanner and saw rows of five arrows. They had to press a button for the direction of
the **middle** arrow.

- Congruent (easy): `< < < < <`
- Incongruent (hard): `< < > < <`

**Question:** which brain areas are more active in the hard condition than in the easy one?

The data are on OpenNeuro as dataset **ds000102**.

## The sessions

| # | Session | What you do | You hand in |
|---|---|---|---|
| 0 | [The Mac and the Terminal](00-mac-and-terminal.md) | find your way around, type your first commands | a screenshot |
| 1 | [Docker](01-docker.md) | run programs in containers, connect folders | a command and a screenshot |
| 2 | [The data](02-data.md) | download the dataset, repair one error, read what is in it | answers to questions |
| 3 | [The fMRIPrep command](03-fmriprep-command.md) | build the preprocessing command yourself | the command, and you start it live |
| 4 | [One subject in SPM](04-one-subject.md) | statistics for one person, look at the results | result screenshots and answers |
| 5 | [The group](05-group.md) | statistics across people | a short report |

Do them in order. Each one needs the one before.

## Values you get from your instructor

Wherever a session shows one of these words in capitals, type the value from this table instead.

| Word | Meaning | Value |
|---|---|---|
| `RUNNER_FOLDER` | where the SPM runner is installed on the university Mac | _(instructor fills in)_ |
| `LICENSE_SOURCE` | how you get the FreeSurfer license file | _(instructor fills in)_ |
| `FMRIPREP_COPY` | where the preprocessed data are, for sessions 4 and 5 | _(instructor fills in)_ |

## Your course folder

Everything you make lives in one folder called `flanker-course` in your home folder:

```
flanker-course/
  flanker/          the dataset              (session 2)
  license.txt       the FreeSurfer license   (session 3)
  fmriprep-out/     preprocessing output     (session 3)
  fmriprep-work/    preprocessing scratch    (session 3)
  fmriprep/         preprocessed data you are given   (session 4)
  spm-work/         SPM results              (session 4)
```

## When something goes wrong

Errors are normal. Before you ask for help:

1. Read the **last** lines of the message, then scroll up to the first line that says `Error` or `CRITICAL`.
2. Look at the "If it breaks" table of the session.
3. Ask, and bring: the command you typed, and a screenshot of the message (⇧⌘4, then drag a rectangle).
