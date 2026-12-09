# Session 1: Docker

**Goal:** you can start a program in a container and let it see a folder of yours.

## The idea

fMRI software is hard to install. **Docker** avoids that:

- an **image** is a ready-made package: a small Linux system with the program already installed;
- a **container** is one run of an image. It starts, does its work and disappears.

A container is a **closed box**. It cannot see your files unless you connect a folder.

| You can expect | You cannot expect |
|---|---|
| The same result on every computer with Docker | The container to see your folders by itself |
| Nothing inside the container stays after it ends | A window or buttons: it prints text in your Terminal |

## Start Docker

⌘ + Space, type `Docker`, Enter. Wait until Docker Desktop says it is running. It must stay open.

## Example 1: is Docker working?

```
docker run --rm hello-world
```

You should read `Hello from Docker!`. The first time, Docker downloads the image, which prints a few extra lines.

The parts: `docker run` starts a container, `--rm` deletes it afterwards, `hello-world` is the image.

## Example 2: connect a folder

Make a folder with one file in it:

```
mkdir $HOME/flanker-course/test
cd $HOME/flanker-course/test
echo hello > a.txt
```

Now let a Linux container list it:

```
docker run --rm -v $HOME/flanker-course/test:/data ubuntu:22.04 ls /data
```

You should see `a.txt`.

```
docker run --rm  -v  $HOME/flanker-course/test : /data   ubuntu:22.04   ls /data
       |    |        |                           |        |              |
       |    |        your folder (on the Mac)    |        the image      what to run inside
       |    connect a folder                     its name inside the box
       delete the container afterwards
```

(The extra spaces are only for reading. **Do not put spaces around the `:`**.)

The order is always: `docker run` → options for Docker → **image** → everything for the program inside.

## Example 3: read-only

Add `:ro` ("read only") and try to create a file:

```
docker run --rm -v $HOME/flanker-course/test:/data:ro ubuntu:22.04 touch /data/b.txt
```

You get `Read-only file system`. That is good: it protects data that must not be changed.

## Example 4: two folders, and a long command on several lines

A `\` at the **end** of a line means "the command goes on". Nothing may follow it, not even a space.

```
mkdir $HOME/flanker-course/test-out
docker run --rm \
  -v $HOME/flanker-course/test:/input:ro \
  -v $HOME/flanker-course/test-out:/output \
  ubuntu:22.04 \
  cp /input/a.txt /output/copy.txt
```

Nothing is printed. Check with `ls $HOME/flanker-course/test-out`.

Notice: the program inside only knows `/input` and `/output`. It knows nothing about `$HOME`.

## Hand in

1. Change example 4 so that the file in the output folder is called `yourname.txt`.
2. Hand in your command and a screenshot of `ls` showing that file.
3. Leave out the second `-v` line and run it again. Write down the message and explain it in one or two sentences.

## If it breaks

| Message | Meaning |
|---|---|
| `Cannot connect to the Docker daemon` | Docker Desktop is not running |
| `invalid reference format` | a space or a `\` is in the wrong place, so Docker took the wrong word for the image |
| `No such file or directory` (inside) | you used a Mac path after the image name, or the `-v` line is missing |
| The folder inside is empty | the Mac path in `-v` is misspelled. Docker then makes a new, empty folder without complaining |
