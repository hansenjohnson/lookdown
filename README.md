# Lookdown

*Working title.* Lookdown turns drone video of whales into time-aligned, georeferenced measurements of movement and behavior. It runs on your own computer (Mac or Windows) in a browser window, and only ever reads your imagery and logs.

It imports flights, puts every clock on UTC, and has two ways of annotating: **follows**, to track an animal's movement and behaviour step by step, and **measurements** of body length and condition. Everything can be exported in detail, with full-resolution frames for measuring in other programs.

## Start

1. Install Python 3.10 to 3.14 ([python.org](https://www.python.org/downloads/); 3.13 is a good choice), if you don't have it.
2. Double-click **Start (Mac).command** or **Start (Windows).bat**. The first start needs internet to install its packages. On a Mac, if it's blocked, allow it in System Settings → Privacy & Security.
3. Chrome or Edge is recommended. Keep the Terminal (or console) window open while you work.

## Use

1. **Create a project.** Give it a name and choose the data folder (the videos and logs, for example on an external drive). Lookdown keeps the project in its own projects folder. It opens the last project at the next start, and the **Project** tab (first in the Tools pane) has this project's name, data folder and flights, the other projects, and New project.
2. **Find flights** (Project tab). It looks through the data folder, makes a flight of each folder of videos, and matches each to a flight log and lidar log by time. The flights are listed by day, to tick and check: name, platform, logs and local time can be changed there. A doubtful match is marked **Check** (hover to see why). **Tick all** and **Tick none**, a day's own tick box and Shift-click for a range, and the filter, help with long lists. **Ignore ticked** leaves out folders for good, such as another drone's (**Show ignored** brings them back). **Choose…** looks in one folder only. What each file holds is remembered, so the next search reads only new files. Flight names have to be different. A flight's log, lidar log and time zone can be changed later in Setup › Sync.
3. **Set the GPS clock** (Setup › Sync). Step to the first frame where the clock's seconds change, type what it shows, and press Set. Local time or UTC both work. One clip per flight is enough: the camera's own clock carries the time to the others. Then press **Match** under *Match the log to the picture's movement* to time the flight log to about 0.1 s (it reads the clips once, a minute or two each).
4. **Check the geometry** (Setup › Camera). On a frame that shows the horizon, tick **Guides**. The yellow line should lie on the horizon and the orange line should run down the sun's glint.
5. **Enter the launch height** (Setup › Flight) for flights with no lidar, like `6 ft` or `1.8 m`, and choose how height is worked out. The timeline's Height feed shows the result.
6. **Export frame table** (Setup › Flight) saves one row per whole UTC second.
7. **Annotate**: type your name or initials once in Settings (annotating needs it). **Annotate › Follow** is for movement and behaviour, **Annotate › Measure** for body measurements (below).

### Follows (Annotate › Follow)

A follow is the time the drone has one animal in view: the observation period that behaviour rates are counted over, so all follow annotations belong to one. Go to the frame where the animal comes into view and press **Start follow here**. The program goes through it one step at a time (every second, or the step you choose). At each step, in any order, mark what you can see; anything not marked counts as not seen:

1. **State**: **A** above water, **Z** below, **V** out of view. It carries on from the step before.
2. **Position**: **1** rostrum tip, **2** blowholes, **3** fluke notch, then click. **4** places an *approximate* position when the animal is far off or no part can be made out (never used for speed). **5** places an *other* point under a name you type (a scar, say); names are offered again so the same feature can be followed.
3. **Heading**: **H**, then click the head end of the longest straight stretch of midline you can see, then its other end.
4. **Behaviours** at the frame on screen: **B** blow, **F** flukes out, **M** mouth open, **P** flipper slap, **X** head push, **O** other (named). Step with **, .** to the exact frame first. A behaviour belongs to the step whose moment is nearest.

**Enter** saves the step and goes on; **Backspace** goes back. **] [** (or Page Down, Page Up) page through the steps without changing them. Click a mark to select it: drag it to move it, **Delete** removes just that mark. **N** adds a note. **End follow here** when the animal leaves view. An ended follow can be reopened (**Reopen follow**) or its end moved (**Move end here**).

A step's position is its blowholes, or else its rostrum tip, or else its fluke notch, or else the approximate position; swim speed only joins steps that marked the same part. Each step carries quality flags (oblique view, camera turning or tilting, off its track, and so on) and an estimated position uncertainty, so poor views can be kept but told apart.

### Measurements (Annotate › Measure)

Choose the animal and which way it lies (back, side or belly up), or a calibration object, then:

| Key | | |
|---|---|---|
| W | Body condition | Click the rostrum tip, points down the midline, then the fluke notch; Enter. Then the **landmarks**: asked for one by one, or chosen with keys **1–6** (blowholes, left eye, right eye, peduncle, right fluke tip, left fluke tip); **X** skips one. Then the **widths**, every 5% of the length, their ends found in the picture (yellow): drag them to the edges, and click the small **×** beside one (or select it and press **X**) to skip it. Then the **grades** (Christiansen et al. 2018): 1 good, 2 medium, 3 poor for each of seven attributes, with keys 1 2 3. Each part can be gone back to. A smooth curve through the midline can be turned on. |
| K | Head length | Rostrum tip, then blowholes. |
| E | Other | Two or more points, under a name you type. |
| C | Calibration object | Its two ends: a rod (1.24 m), a vessel's beam, an object on deck, or one you add, each with its known length (Settings › General and Annotations). |

Body condition gives length, widths (total and each side of the midline, shown on the picture), the landmark distances, and body volume, surface area and body area index as CollatriX works them out; the methods and ranges are in Settings › Annotations. Averages per animal leave a measurement out of a measure only when a grade of 3 bears on that measure: a poorly seen outline leaves out widths and body condition, but not length. The Measure tab lists every measurement of the animal, to go back to any of them.

### Data, metrics and export

The **Data** tab has four tables: **Follows** (every step), **Behaviors**, **Measurements** and **All**, each with CSV exports. **Metrics** sums up each follow (time above, below and out of view; swim speed; turning rate; surfacings and dives; each behaviour's count and rate per minute of follow and per minute in view) and averages the measurements. **Export…** in Metrics writes a folder with all of it in detail, and for each measurement the frame at full resolution with its camera height, focal length, pixel size and pointing in its EXIF and XMP metadata (and in a JSON file beside it), plus the same frame with the measurement drawn on it.

### Panes

The window has four panes: Video, Timeline and annotations, Tools, and Map. Each has buttons in its header to minimize (–), maximize (□) and open it in its own window (⧉), for example to put the map on a second screen. **⤢ Fit panes** in the video's header sizes the panes so the video has no black margins, and **Details** under the video shows or hides its readout. Settings › General has the rest, including **Fit panes to the video automatically** and a button to reset the layout; Settings › Shortcuts lists every key. On the timeline, drag across a stretch to zoom to it (double-click for the whole flight), scroll to zoom (Shift+scroll to move along), hover over an annotation to see what it is, and click it to go to its frame. **3D** shows the flight in three dimensions, for checking where the drone and camera were: the drone's path at its height, what the camera sees on the water, and the annotations on a flat sea (drag to turn, scroll to zoom, or use the buttons on it; North up, Heading up and layers are at its top left; click the track to go there). Both maps mark where the flight log starts and ends, and show the camera's view while the video plays. **Follow drone** keeps the drone in the middle of the map (in 3D, close behind it), and **Measure** on the 2D map gives distances and bearings between clicked points (double-click or Esc to finish). The layout is remembered on each computer.

### What the video shows

**Layers ▾** above the video chooses what is drawn on it, separately for a paused frame and for playback: follow steps, behaviors, measurements, widths, the track (the same animal's positions from nearby moments, paused only, with how far it reaches) and labels. **L** shows or hides all of it at once. Whatever you pick on the map, in a table or on the timeline is always shown, even on a hidden layer; Esc clears that. **Picture ▾** adjusts brightness, contrast, saturation, hue, gamma and sharpening, or inverts the picture, to help see edges; it changes only what you see, never the measurements.

### Keys

All keys are listed in Settings › Shortcuts. Behaviour names, keys and colors are set in Settings › Annotations. Annotations are always tied to an exact frame of the original video. Step with **, .** for single frames and **← →** for whole seconds.

| Key | |
|---|---|
| Space | Play or pause |
| ← → | Previous or next whole UTC second (on into the next clip at the end) |
| Shift + ← → | 10 steps |
| ⌘ + ← → (Ctrl on Windows) | 10 seconds |
| ⌘ + Shift + ← → (Ctrl on Windows) | 30 seconds |
| , . | Previous or next frame |
| Scroll, drag, double-click | Zoom, move, fit |

While paused, the picture is the original video's frame at full resolution. Playing uses a small copy: the drone's `.LRF` if there is one, or one made the first time you press Play (kept on this computer, not on the drive).

## How time works

Every clock gets an offset to UTC, an uncertainty and a stated source. For the flight log, the SRT comes first, then the picture's movement, then the lidar box.

| Clock | How it gets to UTC | Typical uncertainty |
|---|---|---|
| Clip that films the GPS clock | Your mark | 0.1 s |
| Other clips in the flight, with SRT | The camera's clock, corrected by your mark | 0.1 s |
| Other clips, without SRT | The file's creation time (whole seconds), corrected | 0.8 s |
| Flight log, with SRT | Sliding the SRT's height and position along the log until they agree | 0.15 s |
| Flight log, by the picture's movement (when you press Match) | Sliding the log's gimbal turns along how the picture slides | 0.05–0.1 s, plus the clip's own |
| Flight log, with lidar box | Sliding the lidar box's GPS track along the drone's | 0.5 s (on 1P its timestamps looked 1.1 s late) |
| Anything with none of these | Its own clock, marked **Not checked** | 2 s or worse |

## What to know about the numbers

- **Heading:** the Mavic 3's gimbal heading in AirData is magnetic; the program adds the World Magnetic Model's declination for the place and date. The Inspire 2's is already true. Setup › Camera checks this on every flight by comparing the heading with the GPS track on straight legs.
- **Height:** barometer height is measured from the launch point, so launch height matters. With a lidar log, the good laser readings correct the barometer. The lidar writes exactly 130 or 150 m when it gets no echo, and those are dropped.
- **Scale** comes from the lens and sensor specifications. The Inspire 2's was checked against the 1.24 m calibration rod (within 2%); the Mavic 3's hasn't been checked. Lens distortion isn't calibrated for either, so measure near the middle of the frame.
- **Positions** aren't given within 3° of the horizon.
- The sea surface is treated as flat and still. Movement will be over the ground, not through the water.

## Files

Each project is a folder in Lookdown's projects folder (**Show projects folder** in the Project tab: on a Mac it is in Library/Application Support, on Windows in AppData). It holds everything made while working:

- `project.json`: what you decided (flights, clock marks, heights, names, definitions), and nothing that can be worked out again.
- `annotations/`: one file per flight, as pixels of the original frame plus the frame.
- `exports/`: what **Export** writes.
- `cache/`: what was read from the data folder and the picture's movement, kept to save time; it can be deleted.

Playback copies of videos are kept on each computer (Settings › General shows the space they use). Where the data folder is, is kept on each computer too, and file paths are relative to it, so if the drive's name or letter changes, choose it again once (Project tab, **Change…**). A project kept elsewhere, such as one from an earlier version, can be opened with **Open from another folder…**. Results leave a project by export.

Developers: see [docs/DEVELOPERS.md](docs/DEVELOPERS.md). License: GPL-3.0-or-later.
