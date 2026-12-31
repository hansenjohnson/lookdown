# Browser walkthroughs

These scripts drive Lookdown in a real browser (with [Playwright](https://playwright.dev/python/)) the way a person would:
they click, type, drag and press keys, and check what the page shows. They cover what the unit tests (`pytest`) can't: the
drawing tools, the timeline, the maps, the folder pickers and the files saved.

| Script | What it does |
| --- | --- |
| `ui_walkthrough.py` | From nothing: a project and its flights, a clock mark, a follow, a body condition measurement from the top and from the side, a calibration, the step table, the timeline, Metrics and Export. Makes the project the others use. |
| `frames_clips.py` | Save frame; a clip marked with I and O, its end bar dragged, exported with its subtitles. |
| `vessel.py` | The survey vessel: the launch check, timeline points, the boat on the 2D and 3D maps, the steps' vessel columns. |
| `thermal.py` | A Mavic 3TA flight: its clip's thermal video, RGB \| Thermal, measuring on the thermal video, and the thermal camera in Setup. |
| `saving_units.py` | The page's own folder picker (with New folder…), each table, Export…, and the units of distance. |
| `native_dialogs.py` | The computer's own Save and folder dialogs, with a stand-in for zenity (Linux only). |
| `team.py` | Working as a team: sharing a copy of the project, publishing and assigning, an analyst joining, annotating and being copied, the lead's status, Metrics › Project and everyone's tables. Runs last. |
| `popout.py` | The Tools pane in its own window: measuring a calibration object with its tools on the main window's video, its keys, its tabs, and putting it back. |
| `markup.py` | Annotate › Markup: a point, a path and a polygon drawn, a flag resolved, lengths and areas, the timeline lane, Project › Markup and markup.csv. |

## Running them

They need the example data (the videos, flight logs, lidar log and vessel tracks), which is too large for the repository. By
default it is in `test_data` beside the repository's files; otherwise set `LOOKDOWN_TEST_DATA` to its folder. The files used
are listed in `SUBSET` in `lib.py`; a small data folder of links to them is made for the run.

```sh
python3 -m pip install playwright
python3 -m playwright install chromium
python3 -m pip install -r requirements.lock      # Lookdown's own packages, if they aren't in this Python already
tests/ui/run_all.sh                               # or one: python3 tests/ui/vessel.py (after ui_walkthrough.py)
```

Each check prints `ok` or `FAIL`; a script ends with an error if any check failed. `run_all.sh` runs them in order and stops
if the first fails, as the others use its project.

The scripts run their own copy of Lookdown on port 8771, with its own settings in a temporary folder, so they don't touch
your projects or settings, and can run while Lookdown is open. The computer's dialogs are turned off (`APP_NATIVE_DIALOGS=0`)
so the page's own folder picker is used. Screenshots and saved files are kept in `lookdown-ui` in the temporary folder
(`/tmp/lookdown-ui` on a Mac or Linux) to look at afterwards.

| Setting | Default | |
| --- | --- | --- |
| `LOOKDOWN_TEST_DATA` | `test_data` beside the repository | the example data |
| `LOOKDOWN_UI_PORT` | 8771 | the port for this copy of Lookdown |
| `LOOKDOWN_UI_WORK` | `lookdown-ui` in the temporary folder | settings, screenshots and saved files |
| `CHROME` | Playwright's Chromium | another browser to use, such as `/usr/bin/google-chrome` |
| `PYTHON` | `python3` | the Python `run_all.sh` uses |

## Writing one

Start from `lib.py`: `lib.start()` runs Lookdown, `lib.browser(p)` opens a page with helpers (`top`, `sub`, `key`,
`click_img`, `drag`, `choose`, `until`, `shot`, `open_test_project`), and `check(ok, what, got)` records a check. Reach into
the page through `window.__app` to read state rather than reading text where you can, and wait for files with `P.until`
rather than fixed pauses. Name a check by what it shows a person can do.
