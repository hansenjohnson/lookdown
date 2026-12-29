# For developers

A local web server (Python 3.10–3.14, `aiohttp`) with the interface in a browser. The browser code is plain ES modules, with no build step and no framework.

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m app path/to/project      # --no-browser, --port, -v
.venv/bin/python -m pytest
```

## Layout

```
app/
  branding.py    the program's name, written only here (a test checks)
  config.py      this computer's settings, its projects folder (settings/projects) and its cache (playback copies); safe JSON writing
  importers/     one module per kind of log → plain arrays in SI units (see __init__.py)
  platforms/     one JSON file per drone and camera: lens, sensor, heading reference, how to recognize it
  timesync.py    every clock → UTC, with an uncertainty and a reason
  motion.py      how the picture slides between frames (cached), matched to the log's gimbal turns
  metrics.py     follow steps worked out (positions, headings, speeds per body part, uncertainty, flags), behaviours, per-follow summaries, the log, as plain dicts
  measure.py     measurements worked out: lengths along the midline (or its Bezier curve), widths, landmarks, body volume, SA and BAI (CollatriX)
  export.py      a flight's analysis to a folder: CSVs, full-resolution frames with EXIF and XMP camera metadata, annotated frames
  assist/        the plug-in point for suggestions at each follow step (dead reckoning, detectors): none installed yet
  geo.py         camera model, projection to the sea surface, sun position, declination
  flight.py      one flight worked out: clocks, height, heading, the camera's pose for any frame
  media.py       PyAV: probing, exact frames, playback copies
  annotations.py the template (behaviours, calibration objects, measurement settings) and one flight's store: animals, follows, steps, behaviours, measurements
  catalog.py     what the data folder holds, read once (several files at a time) and remembered in the project by path, size and date
  project.py     project.json, the projects list, the data folder per computer (settings → data_roots, by project id), suggesting flights
                 from the catalog and matching them to logs and time zones (match_log), the folder picker's listing
  server.py      routes
  web/js/        app (putting it together, moving through time, keeping windows in step), layout (panes, pop-outs),
                 viewer (canvas), annotate (data, overlay, layers, Data and Metrics tabs, definitions, undo), follow (Annotate › Follow, step by step), measure (Annotate › Measure), map3d (the 3D map, three.js, loaded when first shown), glyphs (one look for each kind of annotation),
                 timeline, mapview, side (tabs, the altitude plot), project (the Project tab, the projects list, Find flights), dialogs, util (helpers, geometry)
```

## Where things are kept

| What | Where | Why |
|---|---|---|
| Decisions: flights, clock marks, heights, definitions | `<project>/project.json` | the record |
| Annotations | `<project>/annotations/<flight>.json` | the record |
| Exports | `<project>/exports/` | results leave by export |
| What was read from the data folder; picture movement | `<project>/cache/` | can be rebuilt |
| Where the data folder is | this computer's `settings.json` → `data_roots[project id]` | differs between computers |
| Playback copies of videos | this computer's `cache/playback` | large, can be rebuilt |
| Layout, annotator's name, last project | this computer's `settings.json` | per person and computer |

Projects live in `settings/projects/<name>/` unless opened from elsewhere. `Project.flight()` keeps each flight worked out until its record (or the data folder) changes. The page sends the flight it has open as the `X-Flight` header; the state works out only that flight in full (and any already worked out), and gives the others `resolved: null` with a rough `start_utc` from the record.

## Rules the code keeps

- **Only decisions are stored.** Positions, headings and UTC times are always worked out from the logs and the stored decisions, so correcting an offset or a height corrects everything.
- **Places in a picture** are pixels of the original frame plus the frame's number and media time, never of the playback copy. Annotations store only these and names; `metrics.step_rows` and `measure.compute` work out the rest each time.
- **`offset_s`** is always what to add to a clock's reading to get UTC.
- **Nothing outside `importers/` knows about a log's format or units,** and nothing outside `platforms/` knows about a particular drone.
- `toSurface` in `util.js` must give the same answer as `geo.to_surface`.

## Windows

A pane opened in its own window is the same page with `?panel=<name>`, showing only that pane. Windows keep in step over a
`BroadcastChannel`: `nav` (flight, clip, media time, playing), `ann` (annotations changed), `state` (project changed),
`ui` (view settings), and `here`/`who`/`dock`/`bye` for which window holds which pane. Only moves a person makes are sent;
following another window's move is "quiet", so windows don't echo each other. The main window alone saves the layout
(`settings.json` → `ui`).

## Adding a drone

1. Copy a file in `app/platforms/` and change its values. `match.encoder` is text found in the video's metadata.
2. If its log isn't AirData, add a module to `app/importers/` with `sniff` and `read`, and list it in `LOGS`.
3. Find out whether its heading is true or magnetic: film the horizon with the sun low, and use the viewer's guides.

## API

It listens on 127.0.0.1 only, and refuses other hosts and origins. Requests that change something need the header `X-App: 1`.
