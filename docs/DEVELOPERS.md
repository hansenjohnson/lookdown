# For developers

A local web server (Python 3.10–3.15, `aiohttp`) with the interface in a browser. The browser code is plain ES modules, with no build step and no framework.

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.lock && .venv/bin/pip install pytest pyflakes
.venv/bin/python -m app path/to/project      # --no-browser, --port, -v
.venv/bin/python -m pytest
.venv/bin/python -m pyflakes app tests
tests/ui/run_all.sh                          # the browser walkthroughs (tests/ui/README.md)
```

## Packages and Python

`requirements.txt` says what the program needs (lower bounds); `requirements.lock` pins the exact versions, with hashes, that
the start files install and that were tested, for every Python from 3.10 to 3.15 on Mac, Windows and Linux. To update it:

```
uv pip compile requirements.txt --universal --python-version 3.10 --generate-hashes --no-header -o requirements.lock
```

then keep its two comment lines at the top, run the tests, and note it in the changelog. The tested Pythons are
`PYTHON_TESTED` in `app/__init__.py`; `pyproject.toml`'s `requires-python`, both start files and README say the same, and a
test checks that they agree. The program starts on other Pythons with a warning in the log.

## Layout

```
app/
  branding.py    the program's name, written only here (a test checks)
  config.py      this computer's settings, its projects folder (settings/projects) and its cache (playback copies); saving files
                 safely (write_json, read_json, replace) and notices for the page
  instance.py    one Lookdown per computer: a lock file in the settings folder, and the port the running one is on
  diag.py        the crash log, the start-up lines of the log, and Save diagnostics (About)
  updates.py     Settings › About › Check for updates: the latest GitHub release (branding.REPO) against __version__;
                 asks only when pressed, never downloads. APP_UPDATE_API points it elsewhere (the tests)
  shortcut.py    the double-clickable icon (python -m app --install-shortcut [--if-needed], run by the start files): an app in
                 Applications and the Desktop (Mac), shortcuts on the Desktop and in the Start menu (Windows), menu and Desktop
                 entries (Linux), opening the start file in a window. Made on the computer, so it isn't held back as downloaded
  importers/     one module per kind of log or track → plain arrays in SI units (see __init__.py)
  platforms/     one JSON file per drone and camera: lens, sensor, heading reference, how to recognize it
  timesync.py    every clock → UTC, with an uncertainty and a reason
  motion.py      how the picture slides between frames (cached), matched to the log's gimbal turns
  metrics.py     follow steps worked out (positions, headings, speeds per body part, uncertainty, flags), behaviors, per-follow summaries, the log, as plain dicts
  measure.py     measurements worked out: lengths along the midline (a centripetal Catmull-Rom spline through its points, the same as util.spline), widths
                 (heights from the side), landmarks, body volume, SA and BAI (CollatriX); what each measured (view, the landmarks its length runs between);
                 summaries count only complete ones, and only top views from rostrum tip to fluke notch as body condition
  export.py      a flight's analysis to a folder: CSVs, full-resolution frames with EXIF and XMP camera metadata, annotated frames
  native.py      the computer's own folder and Save as dialogs, opened for the page (AppleScript, PowerShell, zenity or kdialog,
                 as Spyhop does); the page falls back on its own picker when they can't be shown
  clips.py       frames and clips as shown: picture adjustments (the page's CSS filters, in numpy), the page's drawing composited,
                 clips re-encoded frame-exactly from the originals, subtitle files
  assist/        the plug-in point for suggestions at each follow step (dead reckoning, detectors): none installed yet
  vessel.py      the survey vessel's track on UTC (interpolated, not across gaps, with an uncertainty), and the measures between it
                 and the drone (DRONE_MEASURES) and each whale (WHALE_MEASURES); the takeoff and landing check
  geo.py         camera model, projection to the sea surface, sun position, declination
  flight.py      one flight worked out: clocks, height, heading, the camera's pose for any frame
  media.py       PyAV: probing, exact frames, playback copies
  annotations.py the template (behaviors, calibration objects, measurement settings), the landmarks, orientations and grades, and one flight's
                 store: animals, follows, steps, behaviors, measurements
  catalog.py     what the data folder holds, read once (several files at a time) and remembered in the project by path, size and date
  project.py     project.json, the projects list, the data folder per computer (settings → data_roots, by project id), suggesting flights
                 from the catalog and matching them to logs and time zones (match_log), the folder picker's listing
  markup.py      Annotate › Markup: points, paths, polygons, frames and clips worked out (UTC, points on the water, lengths,
                 areas, warnings), labels (M1; 1B-M1 across a project), and markup.csv with each one's saved files. Never in
                 Metrics. The categories are fixed (annotations.MARKUP_CATEGORIES); the store numbers markups (markup_next)
  review.py      Setup › Review: the checklist, and a flight's review (who, when, and a fingerprint of its setup,
                 so a later change shows as stale)
  projectmetrics.py  Project › Summary: each started flight's row and complete body condition measurements by EGNO, combined
                 (also over a team's copied annotations), and CSV
  flightlist.py  the survey's flight list (Setup › Flight › Metadata): an .xlsx read with zipfile and XML (shared strings, date
                 styles) or a CSV, its columns recognized by heading, and a flight's row found by log name or date and flight number
  timezones.py   the time zone at a place (data/timezones.bin, a 0.05° grid made by tools/build_timezones.py from
                 timezone-boundary-builder's boundaries, ODbL 1.0, © OpenStreetMap contributors; offshore water takes the
                 nearest coast's zone within 300 km) and its offset on a date (zoneinfo, with the tzdata package on Windows)
  align.py       RGB–thermal alignment: the thermal camera's rotation against the wide one (and a scale on its focal length),
                 fitted to pairs of clicks; flight.py's camera(), pose() and cross() (a markup on the other video) use it
  horizon.py     Fit to horizon: a pitch and roll correction (and a field of view hint) from points marked on the real horizon,
                 by Gauss-Newton on each point's elevation against the dip; flight.py's pose() and series() add it
  prepare.py     python -m app --prepare DATA_FOLDER: playback copies kept with the raw data (media.make_shared), from a terminal
  team.py        working as a team: the team folder (master/ written by the lead, analysts/<name>/ by each analyst), sharing,
                 publishing, assignments and rounds, joining, and an analyst's Sync (copies of changed annotation files, written
                 whole then put in place; two computers' copies kept apart until the analyst chooses). See its docstring
  server.py      routes (listed together in Server.build), the request guard (and team_guard: an analyst's setup refused, an
                 older version view-only, opening another flight copies to the team folder), the frame cache, background work
  web/js/        app (putting it together, moving through time, keeping windows in step), layout (panes, pop-outs),
                 viewer (canvas; JPEG or lossless PNG frames when paused), annotate (data, overlay, layers, Metrics, Settings › Annotations, undo),
                 follow (Annotate › Follow, step by step, and a follow's step table), measure (Annotate › Body Condition and Calibration: landmarks
                 first, then the midline through those ticked for it), map3d (the 3D map, three.js, loaded when first shown), glyphs (one look for
                 each kind of mark), timeline, mapview (with the coastline made drawable across the 180° meridian), side (Setup, Settings › General
                 and Shortcuts, Export, About), project (the Project tab, the projects list, Find flights), clipexport (saving a frame, marking and saving a clip; each saved through a markup, which records it),
                 vesselview (the vessel's timeline feeds and lane of fixes), guide (Settings › Guide and About's changelog, from Markdown),
                 status (a flight's status menu), projectmetrics (Project › Summary), team (Project › Team; an analyst's flights),
                 markup (Annotate › Markup in three steps, and Project › Summary's markup), keymap (this computer's own
                 shortcuts: a key pressed is translated to the program's before any handler sees it),
                 dialogs, util (helpers, geometry)
  web/icon.svg   the icon drawn for small sizes (the browser tab, the name card); web/img/ the full drawing (icon.svg) and the
                 icon files the shortcut uses: app.icns (Mac), app.ico (Windows, 16 to 256 px), app.png (1024 px)
  web/vendor/    Leaflet, topojson, three.js r147 and the Natural Earth coastline, unchanged
docs/            USER_GUIDE.md (shown in Settings › Guide, served as GET /api/guide; CHANGELOG.md as GET /api/changelog), DEVELOPERS.md
tests/           pytest: test_app (media, clocks, projects, server), test_annotations (store, measurements, exports), test_metrics (follows),
                 test_vessel, test_security (every route refuses what it should), test_core (saving, Python and package versions),
                 test_status (flight status, review, playback copies kept with the data, Metrics › Project), test_team (a team, from
                 sharing to the combined export)
  ui/            browser walkthroughs (Playwright) over the example data; not run by pytest (README.md there)
```

## Where things are kept

| What | Where | Why |
|---|---|---|
| Decisions: flights, clock marks, heights, definitions | `<project>/project.json` | the record |
| Annotations | `<project>/annotations/<flight>.json` (a team's later rounds: `<flight>.r<n>.json`; a marked version kept on reopening: `<flight>.marked-<time>.json`) | the record |
| Playback copies kept with the raw data | `<data folder>/lookdown-playback/<path>.mp4`, with a `.json` beside each (the original's size, frames, length) | made once per drive |
| A team's files | the team folder: `master/` (team.json, project.json, assignments.json), `analysts/<name>/` (annotations, status.json) | shared |
| Where the team folder is | this computer's `settings.json` → `team_folders[team id]` | differs between computers |
| What an analyst last copied | `<project>/team-sync.json` | to copy only changes, and find two computers' changes |
| Exports | a folder chosen each time (the last one is remembered per computer) | results leave by export |
| What was read from the data folder; picture movement | `<project>/cache/` | can be rebuilt |
| Where the data folder is | this computer's `settings.json` → `data_roots[project id]` | differs between computers |
| Playback copies of videos | this computer's `cache/playback` | large, can be rebuilt |
| Layout, annotator's name, last project | this computer's `settings.json` | per person and computer |

Projects live in `settings/projects/<name>/` unless opened from elsewhere. `Project.flight()` keeps each flight worked out until its record (or the data folder) changes. The page sends the flight it has open as the `X-Flight` header; the state works out only that flight in full (and any already worked out), and gives the others `resolved: null` with a rough `start_utc` from the record.

## Where the data is, for speed

The imagery and logs are almost always on a **portable SSD** (USB-C, typically 400–1000 MB/s, often exFAT so Mac and Windows can share it). Judge speed with that in mind:

- **Reading is rarely the limit.** 4K H.264 at 100 Mbps is about 12.5 MB/s, a small share of the drive. Decoding (playing, stepping, making playback copies, matching the log to the picture) is limited by the processor, not the drive.
- **Opening many files is cheap but not free.** Walking a folder only reads names, sizes and dates. Reading a file's contents (a video's index at the end of a MOV, a whole log) costs more, which is why the catalog remembers what it read, by size and date. exFAT keeps dates to 10 ms, which is enough for that.
- **The drive may go away.** It can be unplugged, sleep, or come back under another name or letter. Every read must fail politely (the data folder is then "missing", and is chosen again in the Project tab), and nothing waits on it without a timeout the person can see.
- **Nothing is written to it.** Projects, caches and playback copies are on the computer's own disk; the drive is only read.

Speeds measured during development were on the computer's own disk. For work that reads a lot (a first search of hundreds of flights), check on an SSD over USB before drawing conclusions.

## Widths: which side is which

A width's `l` and `r` (and `left_m`, `right_m` in the exports) are the two ends across the midline: `l` is in the direction of `along()`'s normal, which on the picture is to the right of the way from rostrum to fluke notch. On a whale seen from above that is the animal's **right**; from below, its left. The page names sides for the animal (`Measures.sideName`). `mirrored` is the side copied onto, or null.

## Saving safely

Everything the program writes goes through `config`: `write_bytes`/`write_text` write a temporary file beside the target with
a unique name, flush it to the disk, and swap it into place (`replace`), so a file is either the old one or the new one, never
half of each. `write_json` first copies the last good file to `.<name>.bak` beside it. `read_json` uses that copy when the file
is missing, and when it is damaged moves it aside as `.<name>.damaged-<time>` and adds a **notice**: `config.notice(text)`
collects them, the state sends them, and the page shows each once until closed. On Windows a file open in another program
(Excel, say) can't be replaced for a moment, so `replace` tries for about 1.5 s and then raises `WriteError` saying so.

Each flight's annotations are changed under the store's lock (`Store.lock`). Work that reads them for a while (Metrics, the
step table, exports, suggestions) takes `Store.frozen()`, a copy, so edits can go on while it runs.

## One copy per computer

`instance.acquire` takes a lock on `settings/running.lock` (the operating system frees it if the program dies) and writes the
port to `running.json`. A second start finds the lock taken and opens a window on the running copy instead. Two copies would
each keep their own idea of the projects and could overwrite each other's annotations.

## The log file and diagnostics

`config.setup_logging()` (called from `__main__`) writes `settings/logs/log.txt`, rotated at 2 MB, four files. INFO and up: start-up (`diag.log_startup`: the version, Python, the operating system, the packages' versions, ffmpeg and the folders), every changing request (method, path, status, time), refusals, errors and crashes (`sys.excepthook`), and errors in the page (POST `/api/log`, at most 200 a session). Not every frame, look-up or aiohttp access line. Never file contents or annotations. A crash inside Python itself or a package (PyAV, numpy) is written by `faulthandler` to `logs/crash.txt`.

**Save diagnostics…** (About) saves a zip for someone helping: `system.json` (versions, packages, folders), the logs, this
computer's settings, and the open project's `project.json` with the paths of its folders. No annotations, videos or logs of flights.

## Thermal video

A clip of a thermal drone has a `thermal` record beside its own: an id, name, path, SRT and media of the thermal video
filmed with it (`project.pair_views` joins `_T` to `_V` when flights are found, leaves `_S` out, and keeps a lone `_T` as a
clip with `sensor: thermal`). Everywhere else the thermal video is a clip of its own: `Flight.clip(id)` and
`Project.find_clip(id)` take its id and give `flight.thermal_view(clip)` (`sensor` thermal, `view_of` the clip),
`Flight.all_clips()` lists both, `Flight.lens` gives it the platform's `thermal` lens, and `Flight.sync["clips"]` has it with
the clip's clock. So frames, poses, annotations, measurements, exports and clips need nothing of their own. In the page,
`A.clip` is the clip, `A.vclip` the video shown (`A.ui.view`), `A.openClip(id, t, quiet, exact)` takes either id, and
`A.goClip` goes to an annotation's own video.

## Rules the code keeps

- **Only decisions are stored.** Positions, headings and UTC times are always worked out from the logs and the stored decisions, so correcting an offset or a height corrects everything.
- **Places in a picture** are pixels of the original frame plus the frame's number and media time, never of the playback copy. Annotations store only these and names; `metrics.step_rows` and `measure.compute` work out the rest each time.
- **`offset_s`** is always what to add to a clock's reading to get UTC.
- **Nothing outside `importers/` knows about a log's format or units,** and nothing outside `platforms/` knows about a particular drone.
- `toSurface` in `util.js` must give the same answer as `geo.to_surface`, and `util.spline` the same as `measure.spline`.
- **A measurement says what it measured.** A body condition measurement's view (top: widths; side: heights) and the landmarks its length runs between go with every row it exports. Only a top view from rostrum tip to fluke notch is body length and body condition; converting between lengths is left to analysis elsewhere.
- **American spelling** in the program, its exports and its documents (behavior, center, gray).
- **Few words on screen.** A tab says what it must in a line or a label; anything more goes in an `info()` button (util.js) beside the heading or setting, shown on hover or focus and kept open by a click.
- **Picking only looks.** A record clicked on the timeline or map goes to its frame and its tab (`Annotate.go(it, true, false)`), picked out in its table; opening it to change it is the table's Continue or Edit.

## Windows

A pane opened in its own window is the same page with `?panel=<name>`, showing only that pane. Windows keep in step over a
`BroadcastChannel`: `nav` (flight, clip, media time, playing), `ann` (annotations changed), `state` (project changed),
`ui` (view settings), and `here`/`who`/`dock`/`bye` for which window holds which pane. Only moves a person makes are sent;
following another window's move is "quiet", so windows don't echo each other. The main window alone saves the layout
(`settings.json` → `ui`).

## The survey vessel

A measure between the vessel and the drone or a whale is one entry in `vessel.DRONE_MEASURES` or `vessel.WHALE_MEASURES`:
an id (its column and feed name), a name, a unit ("m", "m/s" or "deg") and a function of the moment's context. The exports
(`steps.csv`, `vessel.csv`), the series the page gets and the timeline's feeds all come from these lists, so adding an entry is
all it takes. The vessel's position, speed and course come from `Track.at`, which works the same at any fix rate: with fixes
every second the window, gap limit and uncertainty shrink by themselves.

Possible later, using the vessel: marking the vessel on frames where the drone sees it, so the difference between where it
shows and where its GPS says it is gives the drone's heading error (several frames: a fitted correction), and how far below the
horizon its waterline is gives the camera's height without lidar. Both work best with a faster vessel track than 30 s.

## Frames and clips as shown

The annotations on a saved frame or clip are drawn by the page, with the same code that draws them on screen, so they always
match. For a frame, `clipexport.drawing` draws the overlay onto a transparent canvas the size of the original (marks keep their
size relative to the picture, as on screen) and sends it with the picture settings; `clips.save_frame` decodes the original,
applies `clips.adjust` (the CSS filter functions of `Viewer.setPicture`, in order) and composites. For a clip, the server plans
every frame (`POST flight/{id}/clip`), the page draws each one as it would show while playing (by putting a stand-in for the
viewer in `A.viewer` for the length of one synchronous draw) and sends only drawings that differ from the frame before
(`POST job/{job}/overlay`), then `POST job/{job}/go` encodes in the background (`GET job/{job}` for progress).

A combined export (video with the timeline and map) was left to screen recording for now. Built in, the video and timeline
(both canvases) could be recorded together in the page with `MediaRecorder`, in real time; the 2D map (Leaflet, DOM) is the hard part.

## Adding a drone

1. Copy a file in `app/platforms/` and change its values. `match.encoder` is text found in the video's metadata.
2. If its log isn't AirData, add a module to `app/importers/` with `sniff` and `read`, and list it in `LOGS`.
3. Find out whether its heading is true or magnetic: film the horizon with the sun low, and use the viewer's guides.

## API

It listens on 127.0.0.1 only, and refuses other hosts and origins. Requests that change something need the header `X-App: 1`. Every route is listed in one place, `Server.build` in `server.py`; `tests/test_security.py` sends every changing route without the header, and with a foreign host or origin, and expects a refusal, so a new route is covered as soon as it is listed. (The tests' `conftest.py` makes the test client send the header by default.)

`APP_SETTINGS_DIR` puts the settings folder elsewhere (the tests use it); `APP_NATIVE_DIALOGS=0` turns off the computer's own dialogs, so the page's picker is used.

## The user guide

`docs/USER_GUIDE.md` is the whole manual, and README.md only an overview and how to install. The program shows the guide in
Settings › Guide (`guide.js` reads its Markdown: headings, paragraphs, lists nested by indenting, tables, code, bold,
italics and links), so keep to those. Link to a section as `[text](#its-heading)`; a test checks every such link has its
heading, and that the guide names every tab. When a feature changes, change the guide with it. The guide and changelog are
read from beside the `app` folder, so they are there when run from the repository or the release zip.

## Tests

- **Name a test by what it shows** (`test_saved_files_survive_damage`), not by the version or the bug it came from, and keep it with others on the same subject.
- **Test what the program does, not what it no longer does:** when a feature is removed, remove its tests; don't add tests that it is gone.
- Unit tests make their own small files; only the walkthroughs in `tests/ui/` need the example data.

## Releasing

The version is `app/__init__.py` → `__version__`; each version gets a section at the top of `CHANGELOG.md`. Before 1.0.0 nothing is kept for older project or annotation files. Before a release: `python -m pyflakes app tests` is clean, `python -m pytest` passes, `tests/ui/run_all.sh` passes, `VERSION_DATE` is set, and docs/USER_GUIDE.md and README.md say what the program does now.
