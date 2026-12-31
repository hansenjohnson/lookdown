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

## Install and start

1. Install **Python 3.10 to 3.14** from [python.org](https://www.python.org/downloads/) if you don't have it (3.13 is a good choice).
2. Download Lookdown and unzip it, or clone it with git, into a folder of your choice.
3. Double-click **Start (Mac).command** or **Start (Windows).bat**. On Linux, run `./Start\ \(Mac\).command` in a terminal.
   - The first start needs internet: it makes a Python environment in the folder (`.venv`) and installs the packages in `requirements.lock`, the exact versions that were tested. Later starts install again only when those change.
   - On a Mac, if it's blocked, allow it in System Settings → Privacy & Security, then double-click it again.
4. The first start also makes a **Lookdown icon**: on a Mac, Lookdown in Applications (and Launchpad) and on the Desktop; on Windows, on the Desktop and in the Start menu; on Linux, in the applications menu and on the Desktop. From then on, double-click the icon to start Lookdown. Drag it to the Dock, or pin it to the taskbar, to keep it handy. If you move the folder, double-click the start file in its new place and the icon is made again.
5. Lookdown opens in your browser (Chrome or Edge are recommended). Keep the Terminal (or console) window open while you work, and close it to quit. Starting it again while it runs opens another window on the same Lookdown.

To update, **Settings › About › Check for updates** says whether there's a newer release, with a link to it. Download it from the [releases page](https://github.com/hansenjohnson/lookdown/releases/latest), replace the folder's files with the new version's (or `git pull`), and start it again. Your projects and settings are kept elsewhere, in this computer's own folder for programs' settings, so they aren't touched.

## Use

The **[user guide](docs/USER_GUIDE.md)** covers everything, starting with a quick start that takes one flight from video to export. It is also in Lookdown, under **Settings › Guide**. What changed in each version is in the [changelog](CHANGELOG.md), also in **Settings › About**.

When reporting a problem, **Settings › About › Save diagnostics…** saves a zip of the log files, versions and settings (no annotations or imagery) to send along.

## For developers

See [docs/DEVELOPERS.md](docs/DEVELOPERS.md): how the program is put together, the rules the code keeps, and how to test it. The browser walkthroughs are in [tests/ui](tests/ui/README.md).

## License

Free software under the GNU General Public License, version 3 or later (GPL-3.0-or-later).

`app/data/timezones.bin` (time zones, for local time from a flight's position) is made from [timezone-boundary-builder](https://github.com/evansiroky/timezone-boundary-builder)'s boundaries, © OpenStreetMap contributors, and is under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/); `tools/build_timezones.py` makes it.
