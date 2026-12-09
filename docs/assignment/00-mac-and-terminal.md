# Session 0: the Mac and the Terminal

**Goal:** you can open the Terminal, move between folders and make your course folder.

| You can expect | You cannot expect |
|---|---|
| The Terminal does exactly what you type | It will not guess what you meant, or ask "are you sure?" |
| Silence after a command usually means it worked | A progress bar or a "done" message |

## A few Mac keys

| You want to | Press |
|---|---|
| Open any program | ⌘ (Command) + Space, type its name, Enter |
| Copy / paste | ⌘C / ⌘V (also in the Terminal) |
| Screenshot of a region | ⇧⌘4, then drag. The picture lands on the Desktop |
| Quit a program | ⌘Q |

On a **German keyboard** some signs you need are hidden:

| Sign | Press |
|---|---|
| `\` (backslash) | ⌥⇧7 (Option + Shift + 7) |
| `~` (tilde) | ⌥N, then Space |
| `\|` (pipe) | ⌥7 |

## Open the Terminal

⌘ + Space, type `Terminal`, Enter. You see a line ending in `%`. That is the **prompt**: the computer is waiting.
Type a command and press Enter. Never type the `%` yourself.

## Folders and paths

A **path** is the address of a file or folder, with `/` between the parts. `/Users/anna/flanker-course` is the
folder `flanker-course` inside `anna`'s home folder. `$HOME` is a short way to write *your* home folder.

Try these one at a time and read what comes back:

```
pwd
ls
echo $HOME
```

- `pwd` = "where am I?"
- `ls` = "what is in this folder?"

Now make your course folder, go into it and check:

```
mkdir $HOME/flanker-course
cd $HOME/flanker-course
pwd
```

- `mkdir` = make a folder, `cd` = go into a folder, `cd ..` = one folder up.
- Capital letters matter. Spaces separate words, so we use no spaces in folder names.

**Two tricks that save you time**

- Press **Tab** after typing the first letters of a name: the Terminal completes it.
- **Drag a folder** from the Finder into the Terminal window: its path is typed for you.
- **Arrow up** brings back your last command.

To see the same folder in the Finder: `open .` (with the dot).

## Hand in

One screenshot of your Terminal showing `pwd` with the output `/Users/YOURNAME/flanker-course`.

## If it breaks

| Message | Meaning |
|---|---|
| `command not found` | the first word is misspelled |
| `no such file or directory` | the path is wrong, or you are in another folder (`pwd`) |
| `File exists` after `mkdir` | the folder is already there, carry on |
| The prompt does not come back | a program is still running. Control + C stops it |
