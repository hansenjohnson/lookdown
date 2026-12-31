# Lookdown

*Working title.* Lookdown turns drone video of whales into time-aligned, georeferenced measurements of movement, behavior and body condition. It runs on your own computer (Mac, Windows or Linux) in a browser window, and only ever reads your imagery and logs.

- **Flights**: finds the flights in a folder of drone videos and matches each to its flight log, lidar log and the survey vessel's track. DJI Inspire 2, Mavic 3 and Mavic 3TA (with its thermal video, to switch to and annotate) so far.
- **Time**: puts every clock on UTC, from one frame of a filmed GPS clock, with an uncertainty for each.
- **Follows**: track an animal step by step: its state (above water, below, out of view), its position, its heading and its behaviors. Times above and below water, swim speed, turning rate and the blow rate are worked out, with a quality flag and position uncertainty at each step.
- **Body condition**: landmarks, a midline and widths (heights from the side), graded for quality, giving length, body volume, surface area and body area index as CollatriX does.
- **Calibration**: objects of known length check each flight's scale.
- **The survey vessel**: its distance, bearing and course relative to the drone and to each whale.
- **Maps and a timeline**: the drone's track and camera view in 2D and 3D, and every annotation and log feed along the flight.
- **Projects**: each flight's status (mark complete), a review of its setup before analyzing, metrics across the whole project and by individual (EGNO), and playback copies made once and kept with the raw data.
- **Teams**: a lead shares a project through a shared folder (OneDrive, SharePoint or a network drive), publishes reviewed flights and assigns them; analysts annotate on their own computers, their work is copied to the shared folder now and then, and the lead puts everyone's annotations together. Working alone is unchanged.
- **Export**: tables (CSV) in UTC and SI units, full-resolution frames with camera metadata for measuring in other programs, and frames and video clips as shown, with subtitles.

## Install

Lookdown is written in Python and needs **Python 3.10 to 3.15** (3.13 is a good choice). It keeps its own packages in a private folder (`.venv`) inside the Lookdown folder, so it doesn't touch other Python programs, and Python programs that use the same Python (such as Spyhop) don't touch it.

### Mac

**Python.** In Terminal, `python3 --version` shows what you have. If it says 3.10 to 3.15, go on to Lookdown. If not:

1. Download the macOS installer for Python 3.13 from [python.org](https://www.python.org/downloads/macos/) and run it.
2. When it's done, open the Python 3.13 folder in Applications and double-click **Install Certificates.command**, so Lookdown can check for updates over secure connections.
3. Open a new Terminal window and check `python3 --version` again.

The Python that comes with macOS is too old. Python from Homebrew (`brew install python@3.13`) works too.

**Lookdown.**

1. Download **Source code (zip)** from the [latest release](https://github.com/hansenjohnson/lookdown/releases/latest) and unzip it.
2. Rename the folder to `lookdown` (without the version number) and put it where it will stay, such as your home folder or Documents. The icon made at the first start points to this folder.
3. Double-click **Start (Mac).command**. The first time, macOS may block it: open System Settings → Privacy & Security, click **Open Anyway** beside the message about it, and double-click it again (on older macOS, right-click it and choose **Open**).

### Windows

**Python.** In Command Prompt, `py --version` shows what you have. If it says 3.10 to 3.15, go on to Lookdown. If not:

1. Download the **Windows installer (64-bit)** for Python 3.13 from [python.org](https://www.python.org/downloads/windows/) and run it.
2. On its first screen, tick **Add python.exe to PATH**, then **Install Now**. At the end, **Disable path length limit** is worth clicking if it's offered.
3. Open a new Command Prompt and check `py --version` again.

Use python.org's installer rather than the Microsoft Store. (Typing `python` on a Windows computer without Python can open the Store: that shortcut isn't Python.) If you have several Pythons, `py --list` shows them all; Lookdown uses the first it finds in 3.10 to 3.15.

**Lookdown.**

1. Download **Source code (zip)** from the [latest release](https://github.com/hansenjohnson/lookdown/releases/latest), right-click it and choose **Extract All…**.
2. Windows often makes a folder inside a folder (`lookdown-0.43.2\lookdown-0.43.2`): use the inner one, with this README and the start files in it. Rename it to `lookdown` and put it where it will stay, such as your Documents folder.
3. Double-click **Start (Windows).bat**. If Windows protects your PC with a blue window, click **More info**, then **Run anyway**.

### Linux

Check `python3 --version` (3.10 to 3.15). On Debian and Ubuntu, also `sudo apt install python3-venv`. Download and unzip the latest release (or `git clone` this repository), rename the folder to `lookdown`, and run `./Start\ \(Mac\).command` in a terminal from that folder.

### The first start

The first start needs internet and takes a minute or two: it makes Lookdown's Python environment (`.venv`) and installs the exact package versions that were tested (`requirements.lock`). Later starts install again only when a new version needs other packages. A firewall or proxy can block this: it needs to reach `pypi.org` and `files.pythonhosted.org`.

It also makes a **Lookdown icon**: on a Mac, in Applications (and Launchpad) and on the Desktop; on Windows, on the Desktop and in the Start menu; on Linux, in the applications menu and on the Desktop. From then on, double-click the icon to start Lookdown. Drag it to the Dock, or pin it to the taskbar, to keep it handy.

### If something goes wrong

- **"Python 3.10 to 3.15 is needed, and none was found."** Install Python as above, then open a new Terminal or Command Prompt (or restart) so it's found, and start Lookdown again.
- **The packages couldn't be installed.** Check the internet connection (and the firewall or proxy, above). If it still fails, delete the `.venv` folder inside the Lookdown folder and start again.
- **You installed a newer Python since.** Lookdown keeps using the one it was set up with. To use the new one, delete the `.venv` folder and start again. It warns at the start if its Python isn't one it was tested with.
- Anything else: see **When something goes wrong** in the [user guide](docs/USER_GUIDE.md#when-something-goes-wrong), and **Settings › About › Save diagnostics…** (below).

## Start, quit and update

- **Start**: double-click the Lookdown icon (or the start file). Lookdown opens in your browser (Chrome or Edge are recommended). Keep the Terminal (or console) window open while you work.
- **One at a time**: one Lookdown runs on a computer at a time. Starting it again while it runs opens another window on the same Lookdown.
- **Quit**: close the Terminal window, or press Ctrl+C in it. Everything is saved as you go.
- **Update**: **Settings › About › Check for updates** says whether there's a newer release, with a link to it. Download it from the [releases page](https://github.com/hansenjohnson/lookdown/releases/latest), replace the files in your `lookdown` folder with the new version's (or `git pull`), and start it again. The first start of a new version installs any packages it needs.
- **Your work is kept elsewhere**: projects and settings are in this computer's own folder for programs' settings, so updating or replacing the Lookdown folder doesn't touch them: on a Mac `~/Library/Application Support/Lookdown`, on Windows `%APPDATA%\Lookdown`, on Linux `~/.local/share/lookdown`. Your videos and logs are only ever read.
- **Moved the folder?** Double-click the start file in its new place, and the icon is made again.

## Use

The **[user guide](docs/USER_GUIDE.md)** covers everything, starting with a quick start that takes one flight from video to export. It is also in Lookdown, under **Settings › Guide**. What changed in each version is in the [changelog](CHANGELOG.md), also in **Settings › About**.

When reporting a problem, **Settings › About › Save diagnostics…** saves a zip of the log files, versions and settings (no annotations or imagery) to send along.

## For developers

See [docs/DEVELOPERS.md](docs/DEVELOPERS.md): how the program is put together, the rules the code keeps, and how to test it. The browser walkthroughs are in [tests/ui](tests/ui/README.md).

## License

Free software under the GNU General Public License, version 3 or later (GPL-3.0-or-later).

`app/data/timezones.bin` (time zones, for local time from a flight's position) is made from [timezone-boundary-builder](https://github.com/evansiroky/timezone-boundary-builder)'s boundaries, © OpenStreetMap contributors, and is under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/); `tools/build_timezones.py` makes it.
