# Lookdown user guide

Lookdown turns drone video of whales into measurements of movement, behavior and body condition. Every measurement is tied to a time (UTC) and a place. This guide begins with a **Quick start** that takes one flight from video to export. It then covers each part of the program in detail. You can also read it in Lookdown, under **Settings › Guide**. To install Lookdown and Python, see the [README](../README.md).

Some words used throughout:

- **Data folder**: the folder holding your videos and logs, usually on a portable drive. Lookdown only reads it. It never writes, moves or renames anything there.
- **Project**: a set of flights and their annotations, kept by Lookdown on your own computer.
- **Flight**: one drone flight. It has one or more video **clips**, and usually a **flight log** (such as AirData's CSV). It may also have a **lidar log** (a laser altimeter's readings) and a **vessel track** (the survey vessel's GPS).
- **Follow**: the time the drone has one animal in view. You go through it one **step** at a time, marking where the animal is and what it does.
- **Measurement**: a body condition measurement of one animal on one frame, or a calibration measurement of an object of known length.

## Quick start

### a. Find your way around

The window has four **panes**:

- **Video** (top left). The clip, with the annotations drawn on it.
  - Above the video are **Layers ▾** (what is drawn) and **⤢ Fit panes**. **Picture adjusted** shows there while brightness, contrast or the like are changed in Settings › Picture.
  - Below it are the play controls and **Details** (the camera's time, position, height and heading for the frame on screen).
- **Timeline** (bottom). The whole flight, with its annotations and the feeds you choose under **Show ▾**: height, speed, the vessel's distance and more. Click anywhere on it to go there.
- **Tools** (right). The tabs: **Project**, **Setup**, **Annotate**, **Metrics**, **Export** and **Settings**. Some have tabs of their own underneath, such as **Setup › Sync**, which stay at the top of the pane as it scrolls.
- **Map**. The drone's track, the camera's view on the water, the annotations and the vessel. **3D** shows the flight in three dimensions.

The bar at the top shows the project and the flight open, in a menu of the project's flights to open another (**Project › Current** lists them too, with their status). Beside it, a tag says whether the flight's setup has been reviewed (**✓ Ready to analyze**, **Not reviewed**, or **! Setup changed** since the review; click it for Setup › Review), then the flight's status (see [Flight status: Mark complete](#flight-status-mark-complete)). The card at the top right with Lookdown's name and version opens **Settings › About**.

Each pane has buttons in its header: minimize (–), maximize (□), and open it in its own window (⧉), for example to put the map on a second screen.

Where a heading or setting has a small **i** beside it, hover over it (or click it to keep it open) for more about it.

### b. Make a project

1. Start Lookdown: double-click its icon (made the first time you double-click the start file; see the README). With no project open, it shows **Project › Current**.
2. Under **New project**, type a name (such as *Right whales 2026*) and choose the **data folder**, then press **Create project**.
3. Lookdown looks through the data folder and lists the flights it found, by day. Each one is matched to a flight log, a lidar log and a vessel track by time. Check them: a doubtful match is marked **Check** (hover to see why). Untick any you don't want, and press **Add** (it says how many flights, as in *Add 2 flights*).
4. Click a flight in the list in **Project › Current** to open it.

When you come back to a project, Lookdown opens it where you left it, on this computer: the same flight, clip and moment.

### c. Put the clocks on UTC

1. Open **Setup › Sync** and find the clip where the camera films the GPS clock.
2. Step frame by frame (**,** and **.**) to the first frame where the clock's seconds change.
3. Type the time the clock shows (for example *5:41:36 PM* or *17:41:36*) and press **Set**.
4. Under *Match the log to the picture's movement*, press **Match**. This times the flight log to about a tenth of a second.

One clock mark per flight is enough: the camera's own clock carries it to the other clips. See [Setting the clocks](#setting-the-clocks).

### d. Check the height and the camera

1. In **Setup › Flight**, type the **launch height** (the drone's height above the water at takeoff, such as *6 ft* or *1.8 m*). This matters most for flights with no lidar.
2. In **Setup › Camera**, go to a frame that shows the horizon and tick **Guides** under the picture. The yellow line should lie on the horizon, and the orange line should run down the sun's glint. If they don't, see [Checking the geometry](#checking-the-geometry).

### e. Annotate

1. In **Settings › General**, type your name or initials under **Annotator**. You can't annotate without it.
2. **Follow an animal** (Annotate › Follow). Type its **Field ID** (A, B, C…) and, if known, its **EGNO**, go to the frame where it comes into view, and press **Start follow here**. At each step, press **A**, **Z** or **V** for its state (above water, below, out of view). Press **1**, **2** or **3** and click to mark its rostrum tip, blowholes or fluke notch. Press **B** at the frame of a blow. Press **Enter** to save the step and go on. See [Follows](#follows).
3. **Measure its body** (Annotate › Body Condition). Pause on a frame where the whole animal is seen from above, and press **W**. Place the landmarks, check the midline, place the widths, grade the picture, and check the background points. See [Body condition](#body-condition).
4. **Measure a calibration object** (Setup › Camera, under Calibration). Press **C** and click both ends of the rod. This shows how far off the flight's scale is.

### f. See the results and export

- **Metrics** sums up each follow and averages each animal's measurements.
- **Export** saves the frame on screen or a clip of the video (**Imagery**), and the tables you tick, with the metrics and full-resolution frames for each measurement if you like, into a new folder (**Data**).

## Projects and the data folder

### The Project tab

**Project › Current** shows the open project:

- its name, which can be changed there;
- its **data folder**, with **Change…** for when the drive has a new name or letter;
- its flights, with when each starts, its clips and logs, whether its setup was reviewed (**Setup**: *Reviewed*, or *Changed* since), and its **Status**. The list can be narrowed to one status. Click a flight to open it;
- **Find flights…**, **Show project folder** and **Close project**;
- **Batch processing**, for every flight at once: **Playback copies** (see [Playback copies kept with the raw data](#playback-copies-kept-with-the-raw-data)) and **Log-video synchronization** (see [Matching every flight's log at once](#matching-every-flights-log-at-once));
- With no project open, the tab shows **New project** instead (a name and a data folder are all it needs). To make another project, close the open one first.

**Project › Team** shares the project with a team, or joins one (see [Working as a team](#working-as-a-team)). Working alone, it isn't needed.

**Project › Saved** lists every project on this computer, newest first, with **Open** and **Delete**. Delete moves a project's folder, with its annotations, to the Trash (the Recycle Bin on Windows), where it can be got back; a project opened from another folder is only taken off the list (**Remove**), its folder left as it is. The project open can't be deleted. It also has **Refresh** (to look again, such as after copying a project into the projects folder), **Show projects folder** and **Open from another folder…** (for a project kept somewhere else, such as one copied from another computer).

**Project › Summary** puts the whole project together: every flight's metrics, each identified individual, and every flight's markup (see [Project › Summary](#project-summary)).

Lookdown opens the last project used when it starts.

### Finding flights

**Find flights…** looks through the data folder and makes a flight of each folder of videos. Then it matches each flight to the logs that cover its time:

- a **flight log** (AirData CSV);
- a **lidar log**, if there is one;
- the **survey vessel's track** (see [The survey vessel](#the-survey-vessel));
- the **time zone of the camera's clock**: guessed as local time where the log's drone took off, on that date (with daylight saving). A camera with SRTs gives its own (the SRT's clock beside the video's UTC time).

The flights are listed by day, to tick and check before adding:

- The name, platform (drone and camera) and logs of each can be changed in the list. The camera's clock zone is shown; change it after adding, in Setup › Flight metadata and files.
- A doubtful match is marked **Check**. Hover over it to see why, such as two logs overlapping the same videos.
- **Tick all** and **Tick none**, each day's own tick box, Shift-click for a range, and the filter help with long lists.
- **Ignore ticked** leaves those folders out for good, such as another drone's videos. **Show ignored** brings them back.
- **All of the data folder ▾** can narrow the search to one folder inside it.

Each flight needs a different name. Lookdown remembers what each file holds (by its size and date), so the next search reads only new files. Search again after adding a new day's videos: flights already in the project aren't offered again.

A flight is named after its folder and the one above it, such as *2026-08-14-NEA-DR 1B*. When a drone's card was copied whole (with its `DCIM` folder), it is named after the two folders above `DCIM`, such as *2026-08-13-NEA-DR 1T*.

**Thermal drones (Mavic 3TA).** These record each camera's video of one recording side by side, named alike but for the last letter: `_V` the wide (color) camera, `_T` the thermal camera, `_S` a split screen of both. The thermal video joins its clip, so each clip has two videos to switch between (see [Thermal video](#thermal-video)). Split-screen videos are left out, since they can't be placed on the water, and so are still pictures. A thermal video recorded without a wide one becomes a clip of its own.

### Moving the data folder, or using another computer

Where the data folder is, is kept on each computer, not in the project. File paths in the project are relative to it. If the drive comes back with another name (or another letter on Windows), the Project tab says the data folder isn't there. Press **Change…** and choose it again, once.

To work on a project on another computer, copy its folder there (**Show project folder** shows where it is). On the other computer, use **Open from another folder…** and choose the data folder once. Two people shouldn't annotate the same flight in two copies of a project: each copy keeps its own annotations. For several people annotating, share the project with a team instead (see [Working as a team](#working-as-a-team)).

### Flight status: Mark complete

Each flight has a status, shown beside its name at the top and in the list of flights:

- **Not started**: nothing annotated yet.
- **In progress**: something annotated.
- **Complete**: marked complete by its annotator.
- **Nothing to annotate**: marked so, such as a flight with no whale in view.

To mark a flight, use the status menu beside its name. **Mark complete…** first lists anything that looks unfinished (a follow with no end, a measurement without its midline, a calibration without its length) and asks before going on. A flight marked complete or nothing to annotate can't be changed until it is reopened (**Reopen…**). Reopening keeps a copy of the annotations as they were when marked, beside them in the project's `annotations` folder. Who marked it, and when, is kept, and goes into exports (`README.txt`).

### Playback copies kept with the raw data

4K videos need a smaller copy to play in the browser (see [Playing and stepping](#playing-and-stepping)). **Make playback copies…** (Project › Current) makes them once, one after another in the background, into a folder at the top of the data folder (`lookdown-playback`). Every project and computer using that drive then plays them straight away. It is under **Batch processing**, below the flights. Each copy is checked against its original (its length and frames), and is made again if the original changes. The copies are only for playing: paused frames and measurements always come from the originals. Lookdown never offers that folder's videos as flights. **Show copies folder** opens it; **Which** lists the videos still without a copy. A clip on screen switches to its new copy as soon as it is made.

The same can be done from a terminal, for a whole drive at once, before handing it out:

```
python3 -m app --prepare /Volumes/WhaleDrive
```

(on Windows, `py -m app --prepare E:\`), in Lookdown's folder. Copies already made are skipped, so it can be stopped and run again.

### What a project keeps

Each project is a folder in Lookdown's projects folder:

- **`project.json`**: your decisions. This means the flights, clock marks, heights, names and definitions, and nothing that can be worked out again.
- **`annotations/`**: one file per flight, with the follows and measurements. Places are kept as pixels of the original video frame, together with the frame.
- **`cache/`**: what was read from the data folder, and the picture's movement. It saves time, and can be deleted.

Positions, headings, lengths and times are always worked out again from these and the logs. So when you correct a clock or a height, everything that depends on it is corrected too.

Each file is saved whole or not at all. A copy of the last good version is kept beside it as a hidden file (`.project.json.bak`). If a file is ever found damaged, Lookdown sets it aside, uses the copy, and shows a notice saying so.

Playback copies of the videos are kept on each computer, not in the project (see [Playing and stepping](#playing-and-stepping)).

## Setup

Setup holds what a flight needs to be right before annotating. It has four tabs: **Flight**, **Sync**, **Camera** (with **Calibration** at the bottom) and **Review**.

### Setup › Flight

Setup › Flight says what the flight is and which files it uses. (When those files' clocks are and how they are matched is in Sync.)

- **Name** and **Platform** (the drone and camera). The platform sets the lens, the sensor and how the log's heading is read.
- **Metadata**: date, flight number, drone, pilot, visual observer, purpose, cruise ID, operation area, takeoff and landing times, the flight record file and **field notes** (the notes taken in the field, from the flight list; the flight's own **Notes** are below). Type them in, or take them from the survey's **flight list** (see below). A value changed here is kept over the list's, for this flight only. Check them in Setup › Review (**Metadata checked**), and they are taken as right. Metadata goes into exports (`settings.json`) and changes no result.
- **Notes** about the flight.
- **Files**: every file the flight uses.
  - **Videos**: each clip's file, its size, frame rate and length, and its thermal video if it has one. Click its name to show it. **×** takes a clip out of the flight, such as a video from another day (the video file isn't touched). **Look for clips again** reads the flight's folder again: it adds back videos that are in no flight, and reads changed ones again.
  - **Logs**: the **flight log**, **lidar log** and **vessel track**, if the match was wrong. Logs that overlap the flight's clips are listed first. **Match again** suggests the logs and time zone again, for the clips as they are now; **Use these** applies the suggestion.
  - **Camera's clock**: the time zone the drone's clock (and its SRT) was set to, with where that came from (local time where the drone took off, the SRT, chosen by hand, or the log the picture's movement follows). If it's wrong, choose the right one: the logs are matched again in that zone, and the flight takes the log, lidar log and vessel track that fit (the clips move by whole hours, and any GPS clock reading is read again in the new zone).
- **Remove flight** takes it out of the project, with its clock marks and settings. Its files aren't touched.

**The flight list.** Many surveys keep a spreadsheet with a row per flight (date, flight number, drone, pilot, observer…). **Choose…** under Metadata picks it, once for the whole project: an Excel workbook (`.xlsx`, its first sheet) or a CSV, in the data folder or anywhere. Its columns are recognized by their headings (such as *Date*, *Flight No*, *UAS* or *Drone*, *PIC* or *Pilot*, *VO*, *Sample Type* or *Purpose*, *Cruise*, *Area*, *Flight Record File*). Each flight finds its row by its log file's name (a column such as *Flight Record File*), or else by its date and flight number (such as *1P* at the end of the flight's name). **Row** shows which row was found, and can choose another, or none. Other columns of the row are shown under **Other columns**. A flight list in the data folder is offered first.

Each Setup page shows its settings first; the longer explanations are folded under **Details**.

### Setup › Review

**Ready to analyze** checks the flight's setup (and anything finding flights said to check): its videos are there, its clocks are set, its log matches, the picture's movement agrees with the log, its height has a source, the vessel and heading look right, its calibration objects measure within 5% (see [Calibration](#calibration)), and its metadata is filled in (**Metadata checked**: check it in Setup › Flight; a change to it after the review shows as Setup changed). Each line says what to look at. **Mark reviewed** records that you checked it, and who you are. The top bar and the list of flights say the same: **Ready to analyze**, **Setup changed** (since the review), **Check setup** (finding flights had a doubt, such as about the time zone, and it hasn't been reviewed yet), or **Not reviewed**. In a team, only reviewed flights can be published to analysts.

### Setting the clocks

Every clock is put on UTC, with an uncertainty and a stated reason. **Setup › Sync** shows each one: the time zones at the top, then the GPS clock, the clips, the flight log and the survey vessel.

**The GPS clock.** Film a GPS clock with the drone's camera, on the vessel, before or after the survey:

1. Step frame by frame to the first frame where the clock's seconds change.
2. Type what it shows, in local time or UTC, and press **Set** (or Enter).

The camera's own clock carries the mark to the flight's other clips, so one mark per flight is enough. Sync says how fast or slow the camera's clock was. More than a minute off usually means a mistyped reading or the wrong time zone. **Show frame** goes back to the marked frame, and **Clear** removes the mark.

**Clips.** Each clip's start in UTC, with its uncertainty and how it was worked out. Which clips the flight has is in Setup › Flight.

**Flight log.** Which log, lidar log and vessel track the flight uses is chosen in Setup › Flight.

- The log's clock is matched to the camera's by sliding the SRT's height and position along the log until they agree.
- **Move by hand (s)** nudges the log, if needed.

**Match the log to the picture's movement.** When the camera turns, the picture slides. This lines up those slides with the turns in the log, to about a tenth of a second. It reads each clip once (a minute or two each), and needs some turning in flight. **Forget it** removes the result.

#### Matching every flight's log at once

**Log-video synchronization**, under **Batch processing** in Project › Current, does **Match** for every flight, one after another in the background. **Match N flights** matches those not yet matched; **Match every flight again** redoes them all. **Each flight** lists every flight's result (matched to ± so much, failed and why, waiting, or matching now). **Stop** leaves the flights not yet started.

**Survey vessel.** The vessel's track and its clock check: see [The survey vessel](#the-survey-vessel).

**Time zones.** Sync shows two zones:

- **Camera's clock**: the zone the drone's clock (and so its SRT) was set to, even if it was set wrongly, such as a drone still on Eastern time on a survey in the Atlantic zone. It is what turns the camera's clock into UTC. Finding flights guesses it (local time where the drone took off); change it in Setup › Flight metadata and files, which matches the logs again in the zone chosen.
- **Local time shown**: the time where the survey was, beside UTC everywhere (the details under the video, the timeline, tables, exports and subtitles). It is the time zone where the flight log says the flight was, on its date, with daylight saving (from the world's time zone boundaries; over open water, the nearest coast's within about 300 km). Without a log, it is the camera's clock's.

If **Match** can't time the log by the picture's movement, it tries the next best logs and time zones on the same clips. If the picture follows one of them, the flight takes it, with a note (Check) saying which log it left; if none fits, the result says so.

**How each clock gets to UTC:**

| Clock | How it gets to UTC | Typical uncertainty |
|---|---|---|
| The clip that films the GPS clock | Your mark | 0.1 s |
| Other clips in the flight, with SRT | The camera's clock, corrected by your mark | 0.1 s |
| Other clips, without SRT | The file's creation time (whole seconds), corrected | 0.8 s |
| Flight log, with SRT | Sliding the SRT's height and position along the log until they agree | 0.15 s |
| Flight log, by the picture's movement (Match) | Sliding the log's gimbal turns along how the picture slides | 0.05–0.1 s, plus the clip's own |
| Flight log, with a lidar log | Sliding the lidar's GPS track along the drone's | 0.5 s |
| Anything with none of these | Its own clock, marked **Not checked** | 2 s or worse |

### Checking the geometry

**Setup › Camera** holds what turns pixels into meters:

- **Camera height above the water**: the **Launch height** (the drone's height above the water at takeoff, in feet or meters: *6 ft*, *1.8 m*) and the **Method** (*Automatic*, *Barometer corrected by lidar*, or *Barometer plus launch height*). With a lidar log, **Lidar tilt** chooses whose tilt turns the laser's slant range into a height: **the drone's pitch and roll** from its log (the default), or **the lidar box's own tilt reading** (as CollatriX uses it). Below them, the program says what it is using, how many good lidar readings there were, and the median tilt.

- **Lens and sensor**: focal length, sensor width, the share of the sensor's width the video uses, and lens distortion. These come from the platform, and can be changed for one flight (**Restore the platform's values** undoes it). The horizontal field of view, the picture's width at 30 m, and the ground sampling distance there (how much of the water one pixel covers, looking straight down) are shown.
- **Share of width used.** Some cameras use less of the sensor at high frame rates. The Inspire 2's X5S uses all of it up to 30 fps and the central 72.7% at 48–60 fps. Lookdown chooses by each clip's frame rate unless you set it.
- **Heading**: whether the log's heading is magnetic or true, and any extra correction. Magnetic headings get the World Magnetic Model's declination for the place and date.
- **Heading check.** On straight, steady legs, the log's heading is compared with the GPS track. The check says whether the heading looks magnetic or true, and warns when that differs from how it is treated.
- **Calibration**, at the bottom: the objects and their known lengths, then measuring them (see [Calibration](#calibration)).
- **Guides.** Go to a frame that shows the horizon and tick **Guides** under the picture. The lines come from the logs. The yellow line should lie on the horizon (checking the camera's tilt and height), and the orange line should run down the sun's glint (checking the heading).
- **Fit to horizon.** If the yellow line lies above or below the real horizon, the log's camera pitch (or roll) is off, as with a gimbal that isn't calibrated. The height hardly matters: from 30 m the horizon is only 0.2° below level. Go to a frame showing the horizon, press **Mark the horizon here**, click two or more points along the real horizon, and press **Save mark** (or Enter; Backspace takes back a point, Escape cancels). A pitch and roll correction is worked out for the whole flight from every mark, and used everywhere (positions on the water, lengths, the guides). It matters most on tilted frames; frames looking straight down barely change. Marks on frames tilted differently tell more: if the guide is off by more the more the camera tilts, the field of view is wrong (the lens's focal length or share of width), which no pitch correction can fix, and the fit suggests by how much. **Clear the correction** removes it. The line follows the camera as it tilts only if the log's clock is right; a line that lags behind the horizon while the camera tilts points to the clocks instead.
- **Zoom.** A DJI camera can zoom in the middle of a clip, digitally or by switching to its telephoto camera. The SRT records its focal length on every frame, and Lookdown narrows the lens by as much there, frame by frame, for positions, lengths and the guides. **Zoomed in**, in Setup › Camera, lists the stretches, the details under the video show **Zoom** while it isn't 1×, and the timeline has a **Zoom (×)** feed (in its Feeds menu, off at first). The camera's view on the maps narrows with the zoom, while playing too. (A flight whose platform gives no equivalent focal length, or whose videos have no SRT, is taken as never zoomed.)

## Watching the video

### Playing and stepping

| Key | |
|---|---|
| Space | Play or pause |
| ← → | Back or forward one step (1 s by default), on whole UTC seconds, on into the next clip at the end |
| Shift + ← → | 10 steps |
| ⌘ + ← → (Ctrl on Windows) | 10 seconds |
| ⌘ + Shift + ← → (Ctrl on Windows) | 30 seconds |
| , . | Previous or next frame |
| Scroll, drag, double-click on the picture | Zoom, move, fit |

Every key is listed in **Settings › Shortcuts**. The ← → step is set in **Settings › General** (**Step**); new follows take their time between steps from it too.

**While paused**, the picture is the original video's frame at full resolution. It is sent as JPEG, for quick stepping. On Body Condition and Calibration it is sent as lossless PNG instead, with every pixel as the original has it (**Settings › General › Lossless frames while measuring**).

**While playing**, a smaller copy is shown: the drone's own `.LRF` if it has one (the Mavic 3), the original if it is no bigger than 1080p, a playback copy kept with the raw data (see [Playback copies kept with the raw data](#playback-copies-kept-with-the-raw-data)), or else a copy made once, in the background, as soon as the flight is opened. **Play** shows how far it has got. These last copies are kept on this computer (Settings › General shows their size, and can delete them).

### Thermal video

A clip from a thermal drone (the Mavic 3TA) has a thermal video filmed with it. **RGB | Thermal** above the video (or the **T** key) switches between them, at the same moment. The thermal video has the clip's clock, so nothing needs setting for it.

- Everything works on either video: stepping, playing, follows, body condition and calibration measurements, and exporting a frame or clip (the clip is of the video shown).
- Each video has its own lens and sensor: the thermal camera's are in **Setup › Camera** (from DJI's specifications). Positions and lengths on the thermal video use them, so a measurement means the same on both.
- Each annotation belongs to the video it was made on. Clicking one in a list, on the timeline or on the map goes to its video. Follow steps and measurements are drawn only there. A **markup**'s point, path or polygon is also drawn on the other video at the same moment, dashed, with *from thermal* (or *from RGB*) on its label. It is there to look at: select it and press **Show the thermal video** (or RGB) to change it. Its length or area comes from the video it was drawn on. The thermal camera sees only the middle of the wide picture (about 31° across against 72°), so an RGB markup outside that shows on the thermal video only where it overlaps.
- **RGB–thermal alignment** (Setup › Camera) makes those translated shapes land in the right place. The two cameras sit side by side on the gimbal, but DJI's lens figures don't say exactly how the thermal camera is turned against the wide one (often about a degree, which is tens of pixels on the 4K picture) or exactly how wide it sees. Press **Mark a pair here** and click a clear feature in the thermal video, which comes up by itself (a corner of the vessel, a buoy, a whale's blowholes: one is usually harder to find there), then the same feature in the RGB video, which comes up next at the same moment. One pair gives the turn left-right and up-down; two, the roll; three or more spread across the thermal picture, how wide it sees too. The box says how far off each pair still is. The alignment also turns the thermal camera for positions and lengths on the water. **Use for other flights** gives it to the project's other flights of the same drone that have no pairs of their own. It counts as setup, so a change after the review shows as Setup changed.
- The thermal video is 640 × 512, so each pixel covers several times as much as on the wide video. Measure fine detail, such as widths, on the wide video where you can.
- Lookdown remembers which you chose, and opens on it next time.

### What the video shows

**Layers ▾** chooses what is drawn on the video, separately for a paused frame and for playback:

- follow steps;
- behaviors;
- measurements;
- widths;
- markup (shown while paused);
- the **track**: the same animal's positions from nearby moments, while paused, with how far around the moment it reaches;
- labels.

**L** shows or hides them all at once (the measurement you're working on stays). Whatever you pick on the map, in a list or on the timeline is shown even on a hidden layer, until you move on or press Esc.

**Labels can be moved.** On a paused frame, drag a markup's, a measurement's or a follow step's label to where it can be read, such as off another label. A thin line joins it to what it labels. It stays there for everyone, in saved frames and clips too, and changes no result. **Ctrl + Z** (⌘ + Z) puts it back.

**Settings › Picture** adjusts brightness, contrast, saturation, hue, gamma and sharpening, or inverts the picture, to help see edges. It changes only what you see, never a measurement. Gamma and sharpening are slow to draw, so they show on paused frames only.

### The timeline

- **Show ▾** chooses its feeds, in groups: annotations, follows, the flight log (height, camera pitch and heading, speed, the battery's charge), and the vessel. The list scrolls when long.
- Drag across a stretch to zoom to it, and double-click for the whole flight. Scroll to zoom; Shift + scroll moves along it.
- Hover over an annotation to see what it is. Click it to go to its frame: the tab it belongs to opens with it picked out in its table (a follow step in its follow's step table, a measurement in its list), but it isn't opened for changing. Use **Continue** or **Edit** for that. Clicking an annotation on the map does the same.
- Each animal has a lane of its own, with its follows, steps, behaviors and measurements, and so do calibration and the vessel.

### The maps

The 2D map shows the drone's track, where the log starts and ends, the camera's view on the water while playing, the annotations, and the vessel's track with a boat at its position.

- **Follow drone** keeps the drone in the middle.
- **Zoom to survey**, in the map's header, zooms out to the whole flight (and stops following the drone), on the 2D or 3D map.
- **Measure** gives distances and bearings between points you click (double-click or Esc to finish).
- The layers button chooses what is drawn. The background is set in Settings › General: the coastline (works offline) or Esri Ocean (needs internet).

While paused, the point under the pointer on the video is shown on both maps, above everything else.

**3D** shows the flight in three dimensions, for checking where the drone and camera were. It shows the drone's path at its height, what the camera sees on the water, the annotations on a flat sea, and the survey vessel as a boat 15 m long and 5 m tall (drawn larger when the view is far away, so it can still be seen). Drag to turn and scroll to zoom, or use its buttons. **North up**, **Heading up** and its layers are at its top left. Click the track to go to that moment. **Follow drone** keeps close behind the drone.

### Arranging the panes

- **⤢ Fit panes** (in the video's header) sizes the panes so the video has no black margins. Settings › General can do this automatically after any change.
- Minimized panes wait in the top bar.
- A pane opened in its own window stays in step with the main one. The **Tools** pane in its own window works just as it does in the main one: its tools (Measure it, a follow's marks, Markup, Fit to horizon, alignment pairs) act on the video in the main window, and its keys go there too, so the video can fill one screen and the tools another. Its messages and questions show in its window while you use it; a few larger dialogs (such as Find flights) open in the main window.
- The layout, and where each window was, are remembered on this computer. **Settings › General › Reset layout** starts again.

## Follows

A follow is the time the drone has one animal in view. Behavior rates are counted over it, so every step and behavior belongs to a follow. Open **Annotate › Follow**.

### Starting a follow

1. Under **New follow**, type the animal's **Field ID** and, if known, its **EGNO** (see [The animal](#the-animal)).
2. Go to the frame where the animal comes into view, and press **Start follow here**.

The time between steps is the **Step** in Settings › General (1 s at first); a follow keeps the step it was started with.

As the follow starts, the timeline zooms to 15 s either side of the moment, and the map to about 50 m across around the drone, with **Follow drone** on. This happens only at the start: zoom as you like afterwards.

Below that, the list has every follow of the flight, of every animal. Click one to go to its start. **Continue** opens it, **View table** shows its steps (see below), and **×** deletes it. An open follow shows its animal's Field ID and EGNO, which can be changed there.

### The animal

Each animal has two cells, in New follow, New measurement and an open follow or measurement:

- **Field ID**: its name in this flight, such as *A*, *B* or *C*. Field IDs belong to one flight: *A* in one flight is a different animal from *A* in another. The Field IDs already used in the flight are offered as you type.
- **EGNO**: its catalog ID, if known. It can be left empty and filled in later.

For a new follow or measurement, typing a Field ID the flight already has picks that animal, and shows its EGNO. A new Field ID makes a new animal when the follow or measurement starts. Left empty, the next free letter is used.

In an open follow or measurement, typing another Field ID gives the record to that animal, or to a new one. An animal that no longer has any records is removed. Changing the EGNO changes it for all of the animal's records.

### Each step

The program goes through the follow one step at a time. At each step, mark what you can see, in any order. Anything not marked counts as not seen.

1. **State**: **A** above water, **Z** below, **V** out of view. It carries on from the step before.
2. **Parts**: **1** rostrum tip, **2** blowholes, **3** fluke notch, then click. The fluke notch is kept as a mark, but never gives the animal's position or speed: it moves too freely from the body.
   - **4** places an *approximate* position, when the animal is far off or no part can be made out. It is kept for where the animal was, but never used for its speed.
   - **5** places an *other* point under a name you type, such as a scar. Names used before are offered again, so the same feature can be followed.
3. **Heading**: **H**, then click the head end of the longest straight stretch of midline you can see, then its other end. Or tick **Heading from the rostrum tip and blowholes**: once both are placed, the heading runs from the blowholes toward the rostrum tip, and is drawn on the frame. A heading drawn by hand is kept. The setting is kept on this computer.
4. **Behaviors**, at the frame on screen: **B** blow, **F** fluke dive, **S** fluke slap, **M** mouth open, **P** flipper slap, **X** head push, **R** right side, **E** left side, **Y** belly, **O** other (you type what). Projects made before these were added get them too, once (a key the project already uses is left off). Step with **,** and **.** to the exact frame first. A behavior belongs to the step whose moment is nearest.

Then:

- **Enter** saves the step and goes to the next; **Backspace** goes back one.
- **]** and **[** (or Page Down and Page Up) move through the steps without changing them. Add Shift for 10 steps. **Home** and **End** go to the first step and the last one marked.
- Click a mark to select it, then drag it to move it, or press **Delete** to remove just that mark. **Clear step** removes everything at the step.
- **N** adds a note to the step.
- **G** (or **⌖ Step**) goes back to the open step's frame, after you've looked elsewhere on the timeline or map. What is marked stays as it is.
- **Ctrl + Z** (⌘ + Z on a Mac) undoes.

**End follow here** ends the follow when the animal leaves view. An ended follow can be reopened (**Reopen follow**), or its end moved (**Move end here**).

Behavior names, keys and colors can be changed in **Settings › Annotations**, and behaviors added there. Keys A, Z, V, 1–5, H, N, G and L are taken while following.

### Positions, speeds and flags

- A step's **position** is its blowholes, or else its rostrum tip, or else the approximate position. The order can be changed in Settings › Annotations.
- **Swim speed** joins only steps that marked the same body part. It is over the ground, not through the water.
- Each step has an estimated **position uncertainty**, and **quality flags** that say why it may be poor: an oblique view, the animal near the edge of the frame, the drone moving, the camera turning or tilting, an approximate position, a short heading line, or no camera position. Poor steps can be kept and still told apart.

### The step table

**View table**, beside each follow in the list, shows its steps in order below the list. Each row has the time, state, what was marked, the heading and the flags (hover over ⚑ for why). Each behavior is shown in the row of the step it belongs to, with how long after (+) or before (−) that step it was. A step with a behavior but nothing marked yet is shown too.

- Click a row to go to that step without opening the follow.
- **Edit** opens the follow at that step.
- **⇤** moves a behavior to the frame on screen, and **×** deletes it.
- The step on screen is highlighted.

## Body condition

Open **Annotate › Body Condition**.

A measurement goes through five parts: **Landmarks**, **Midline**, **Widths**, **Grades** and **Background**. **‹ Previous** and **Next ›** at the top right of the measurement go from one part to the next (as do Enter and the numbered buttons). **Delete** and **Done** are at the bottom right.

### Starting a measurement

1. Under **New measurement**, type the animal's **Field ID** and EGNO (see [The animal](#the-animal)).
2. Pause on a frame where it can be seen whole, as close to straight down and as near the middle of the picture as you can.
3. Press **New measurement** (**W**).
4. Set its **Orientation**: back (seen from the top), left side, right side, or belly up.

The list below has every body condition measurement of the flight, of every animal. Click one to go to its frame and see it there, and **Edit** to open it. An open measurement shows its animal, which can be changed there.

A measurement goes through five parts. **Enter** goes on to the next, and each part can be gone back to with its button.

### 1. Landmarks

The program asks for each landmark in turn, or choose one with keys **1–8**, then click:

1. rostrum tip
2. blowholes
3. left eye
4. right eye
5. insertion (where the flukes start: the narrowest point of the peduncle)
6. fluke notch
7. left fluke tip
8. right fluke tip

A landmark that can't be seen is skipped on purpose: press **Skip** on its row, or **X** for the one asked for. It is then marked *skipped* (and listed as skipped in the exports), so it is plain that it wasn't forgotten. **×** on its row undoes the skip. Drag a landmark to move it.

The **Midline** column ticks the landmarks the midline runs through. From the top, these are the rostrum tip, blowholes, insertion and fluke notch. From the side, they are the rostrum tip and insertion: there the fluke notch can't be seen, and the blowholes are on the back, not on the body's axis. The first and last ticked are the ends of the length, and at least two are needed.

### 2. Midline

The midline is made from the landmarks: a smooth curve through the ticked ones, from the first to the last. With few points it stays as stiff as a whale's body.

- Where it doesn't follow the middle of the back, click on the line to add a point there, and drag it. Use as few points as it takes, since each one lets the line bend.
- Click a point, then press **X** or **Delete**, to take it out. A landmark can't be taken out here; move it, or untick it under Landmarks.
- **A point every 10%**, **Landmarks only** and **Make again** reshape the whole line at once.
- Moving a landmark the line runs through moves the line too.

### 3. Widths

A width is placed every 5% of the length. Each is shown dashed, at the **width template's** width, until you place it: drag both ends to the edges of the body.

- The template is a width for each place along the body, as a share of body length (**Settings › Annotations**). The published values are southern right whale mothers late in pregnancy (Christiansen et al. 2022), with 90% set to 85%'s value and 95% to 70%'s, for the flukes.
- Click the small **×** beside a width, or select it and press **X**, to skip it.
- **Mirror** copies one side of the selected width, or of every width (**M**), onto the other side, where only one side can be seen. Mirrored widths count, and are marked as mirrored in the tab and the exports.

From the side, these are **heights** (back to belly) instead of widths.

### 4. Grades

Grade the picture (Christiansen et al. 2018): **1** good, **2** medium, **3** poor, for each of seven attributes: focus, straightness, roll, arch, pitch, length and width. Open a grade to see what each level means.

In averages, a measurement is left out of a measure only when a category that measure relies on is graded 3 (poor). For example, a poorly seen outline leaves out widths and body condition, but not length. Which grades bear on which measures is set in Settings › Annotations.

### 5. Background (optional)

Points on water only, near the whale, for training a model later to tell whale from water. Five are placed at random outside the outline: three within about a body width and two farther out.

- Drag any that land on something else (another whale, a bird, flotsam, the boat). Glare and foam count as water.
- Click on water to add one, or click a point and press **X** to take it out.

They don't affect the measurement, and are exported in `points.csv` (as *background 1*, *2*…).

### What a measurement measured

Every measurement keeps what it measured: its view (top or side), whether its measures across are widths or heights, the landmarks its midline runs through, and the two its length runs between. Every percent along it is a percent of that length.

Only a view from the top, from the rostrum tip to the fluke notch, counts as **body length** and **body condition**. Others (a side view, or a length to the insertion) have no volume, surface area or BAI. They are averaged on their own in Metrics, one group per view and length. Converting between them is left to analysis elsewhere.

A measurement is **complete** once it has a midline and every grade. The tab shows its progress; the results are in **Metrics**.

## Calibration

Under **Calibration**, at the bottom of **Setup › Camera**, measure objects of known length, which show how far off the flight's scale is.

**Objects and known lengths**, first, sets each object's name, known length and height above the water (**m up**) for the whole project, and adds or takes out objects (one that has been measured can't be taken out). An object floating on the water is 0 m up. One on a deck or a cabin roof is measured at that height instead of on the water, so it calibrates too: make one object for each height, such as each vessel's deck. This is the only place they are set. Then, below it:

1. Choose the object: a calibration rod (1.24 m), a vessel's beam, an object on deck, or one you added.
2. Press **Measure it** (**C**) and click its two ends.

Each measurement shows its length and how far that is from the known length.

Measure on frames where the object is near the middle of the picture and the camera looks straight down. If the flight's objects measure more than 5% off on average, Setup › Flight and this tab warn about it. Then check the camera height and the lens values in Setup › Camera, especially the share of the sensor's width used.

## Markup

**Annotate › Markup** is for anything worth noting that isn't a follow or a body condition measurement: a scar or piece of gear to measure, a region, a frame or clip worth showing, a flag for someone else, or an issue with the data. Markup never counts in Metrics. A markup is made in three steps:

1. **Tool** (or its key): **Point** (1), **Path** (2), **Polygon** (3), **Frame** (4) or **Clip** (5).
2. **Make it**:
   - Point: click it.
   - Path: click along it (a scar, a line of gear), then press Enter or double-click. Backspace takes out the last point.
   - Polygon: click its corners, then click the first one again, press Enter or double-click.
   - Frame: step to the frame you want, then **Use this frame** (Enter).
   - Clip: press **I** and **O** at its start and end (or drag the bars on the timeline), then **Use this clip** (Enter). A clip can run across videos.
3. **Describe it**: its **category** (or its key): *None* (N, the default), *Measurement* (M), *Region of interest* (R), *Showcase* (S), *Flag* (F), *Issue* (I) or *Other* (O, then type what it is, such as *Entanglement*; names used before are offered again). Add **notes** and an **animal** (by Field ID and EGNO) if you like. Then **Save** (Enter), or **Save, then save frame…** (or **clip…**) to save it as a file too. **Cancel** (Esc) drops it.

Each markup is numbered in its flight: **M1**, **M2**… A number is never given again, even after its markup is deleted. In project views a markup is named with its flight's short name, such as **1B-M3**. The categories are the same in every project.

The **table** below lists every markup of the flight: its ID, tool, category, time, notes and size, whether it is open, and **⤓** if it has been saved as a file. Click a row (or the markup on the timeline) to go to it: the video shows it picked out, with whatever else is annotated there. **Edit**, in its row (or a click on it on the picture), opens it to change it: its box lets you change its category, notes or animal, drag its points, **Redraw** it (or choose **Another frame**, or **Change start and end** of a clip), **Save frame…** or **Save clip…**, or delete it. While a clip covers the moment on screen, it is named in the picture's corner.

**Saved frames and clips are recorded.** Each time a markup's frame or clip is saved as a file, the markup keeps a record: when, who, the file (and its subtitle file) and the settings. It is listed under **Saved as** in the markup's box, in Project › Summary and in `markup.csv` (*saved_files*). A point, path or polygon saves its frame with its drawing on it. The Export tab's **Export current frame…** and **Export clip…** come here with the frame or clip filled in, to choose its category before it is saved (see [Imagery](#imagery)).

A path's length and a polygon's area and perimeter are worked out on the water, as measurements are, from the camera's height, lens and pointing. They are only as good as those, so a markup says when there is no camera position, when a point is above the horizon, when the camera looks more than 20° from straight down, or when a point is near the edge of the picture. They are in the table's **Size** column, and in `markup.csv` (Export), with every point.

**Flags** and **issues** stay **open** until someone presses **Mark resolved**, which records who. **Mark complete** lists those still open. Markup can be added to a flight marked complete without reopening it, since it changes no result. The timeline has a **Markup** lane; **Project › Summary** lists every flight's.

## Metrics

**Metrics** sums up the flight on screen. The whole project together is in **Project › Summary** (see [Project › Summary](#project-summary), below).

### Metrics › This flight

**Metrics › This flight** sums up the flight on screen. Results update as you annotate. To save them, tick **Metrics** under Export › Data.

**Follows**, for each follow:

- time above water, time below water, and time out of view. A follow's steps are too far apart to time each surfacing or dive, so only these totals are given;
- swim speed (over the ground, between positions of the same body part) and turning rate;
- the blow rate: blows per minute of follow and per minute in view. Every behavior is listed, with its step, in `behaviors.csv` (Export › Data › Behaviors).

**Measurements**, for each animal: body condition (length, widths, landmark distances, body volume, surface area and body area index, as CollatriX works them out) from complete measurements, each view and length on its own. Then each calibration object, against its known length.

Times count steps, so they are to within half a step at each end. The methods and ranges for volume, surface area and BAI are in **Settings › Annotations**.

### Project › Summary

**Project › Summary** puts the whole project together:

- the totals: flights, follows, time followed, the blow rate, and how many complete body condition measurements there are;
- **Flights**: one row per flight, with its status, follows, time above and below water, blow rate and measurements. Click one for more: each follow (its EGNO, time, time above, below and out of view, blows and swim speed), each body condition measurement (field ID, EGNO, view, grade, length, BAI, volume) and its calibration, with **Open this flight**;
- **Individuals (EGNO)**: for each animal with an EGNO (catalog ID), its length, BAI and volume across every flight (mean ± standard deviation, and how many). Only complete measurements from above, rostrum tip to fluke notch, are used, leaving out poorly graded ones as in This flight. Animals without an EGNO are counted apart.

Each table can be saved as CSV (**Save as CSV…**; **Measurements…** saves each body condition measurement behind the individuals). Each flight is worked out from its setup and annotations, and kept until either changes, so the page is quick once opened. Leading a team, the menu at the top switches to **the team's** annotations: every analyst's, as last copied to the team folder, one row per flight, analyst and round.

- **Markup**: every flight's markup in one list, with its ID (such as *1B-M3*), tool, category, time, notes, animal, size, the last file it was saved as, and whether it is open. Narrow it by category, to open ones, or by ID, notes, EGNO, flight or file name; click one to open the flight at it (see [Markup](#markup)).

## Export

Everything that leaves Lookdown is in the **Export** tab, for the flight open. Exports are always in UTC and SI units (meters, seconds, degrees), whatever the screen shows.

The tab has two parts: **Imagery** (the frame on screen, or a clip of the video) and **Data** (the tables, chosen with tick boxes).

### Choosing where to save

Every export asks where to save it, in the computer's own dialogs, starting where you last saved:

- A **clip** opens a **Save as** dialog suggesting its name, which asks before replacing a file.
- **Export current frame…** and the data's **Export…** open a folder dialog.

Where the computer's dialogs can't be shown, Lookdown's own folder picker is used instead (with **New folder…**). **Show the last export** opens the folder of the last thing saved.

### Imagery

Every saved frame or clip is kept as a markup (see [Markup](#markup)), so there is a record of where it came from and where it went. **Export current frame…** and **Export clip…** take you to Annotate › Markup with a Frame or Clip markup filled in. Choose its category (and notes, if you like), then **Save markup and frame…** (or **clip…**). **Save markup only** keeps the markup without a file. The settings below (size, subtitles, annotations) are the ones used.

**Export current frame…** saves the frame on screen as you see it. It comes from the original at full resolution, with the picture adjustments and the annotations shown on the paused frame (none if they're hidden). It is a JPEG with the camera's position, height and pointing in its EXIF and XMP metadata, and in a JSON file beside it.

**A clip of the video:**

1. Press **Export video clip…**. This marks a clip from the frame on screen: a start and an end bar appear on the timeline.
2. Drag the bars, or press **I** and **O** at the frames you want. **Go** goes to either end.
3. Choose its size, and whether to save a subtitle file with it.
4. Press **Export clip…**, choose its category in Markup, and press **Save markup and clip…**.

The clip is re-encoded from the originals (H.264, at full size or at most 1080 high). It starts and ends on those exact frames, and joins clips if the stretch spans more than one. It shows the annotations and picture adjustments that show while playing (**Layers ▾** and Settings › Picture). It is made in the background and can be stopped.

Beside it, a subtitle file (`.srt`) gives the flight and clip, UTC and local time, position, camera height and heading, every 0.5 s at most. VLC and QuickTime load it by themselves.

To record the video together with the timeline or the map, use a screen recorder (on a Mac, ⌘ Shift 5). **⤢ Fit panes** and popping panes out help arrange them.

### Data

Tick what to export (**Select all** and **Deselect all** help), then press **Export…** at the bottom. The parts ticked go into one new folder in the folder you choose, named after the flight and the time, which opens when it's done. Lookdown remembers what you ticked. Hover over the **i** beside each part for the files it writes.

| Part | Files |
|---|---|
| Follow steps | `follows/steps.csv` (one row per step of every follow) and `follows/step_points.csv` (every point marked at every step, in pixels and on the water) |
| Behaviors | `follows/behaviors.csv`: every behavior, with the step it belongs to |
| Metrics | `follows/follows.csv` (each follow's summary, as in the Metrics tab: times above and below water, speeds, the blow rate), `measurements/averages.csv` (each animal's averages) and `measurements/calibration.csv` (each calibration object against its known length) |
| Measurements | `measurements/measurements.csv` (one row per measurement), `widths.csv` (every width or height) and `points.csv` (every point, in pixels and on the water) |
| Measurement images | `measurements/images/` and `images.csv`: for each measurement, the frame at full resolution with its camera height, focal length, pixel size and pointing in its EXIF and XMP metadata (and in a JSON file beside it), and the same frame with the measurement drawn on it, for measuring in other programs |
| Markup | `markup.csv`: one row per markup: its category, text, time (and end), animal and EGNO, open or resolved, a path's length or a polygon's area and perimeter, every point in pixels and on the water, and any warnings |
| Vessel | `vessel.csv`: the survey vessel every second (when the flight has a track) |
| All annotations | `all_annotations.csv`: steps, behaviors and measurements in one list, in time order |
| Frame table | `frames.csv`: one row per whole UTC second: the time, the frame, and the camera's position, height and direction |

Every export also has `README.txt`, which says what was chosen and what each file and column means, and `settings.json`, the settings the numbers were worked out with.

## Working as a team

Working alone, none of this is needed, and nothing changes. A team shares one project:

- the **lead** finds flights, sets them up and reviews them, then publishes them and assigns them to analysts;
- each **analyst** annotates their assigned flights on their own computer, with their own copy of the raw data;
- each analyst's work is copied to a **team folder** now and then, so the lead sees how far everyone has got and can put everyone's annotations together.

The team folder is a folder everyone has on their computer: a synced OneDrive or SharePoint folder, or a network drive. Only the lead writes its `master` folder, and each analyst only their own folder in `analysts`, so no two people ever write the same file. Each file is written whole and then put in place, so nobody (and no syncing) ever sees half of one.

### Leading a team

1. Enter your name in **Settings › General** (**Annotator**).
2. In **Project › Team**, press **Share with a team…** and choose the shared folder. The team's own folder is made there.
3. **Analysts › Change…**: one name per line. Each is also the name of that analyst's folder.
4. Review flights (**Setup › Review**, then **Mark reviewed**). **Publish** sends the reviewed flights' setup and the annotation definitions to the team. Publishing again sends any changes made since; the list says when a published flight has changed.
5. **Assign…**: pick flights and analysts, and what to annotate (*Everything*, *Follows*, *Body condition* or *Calibration*), with notes. Assigning a flight to an analyst who has it already makes it their next **round**: annotations of its own, for measuring how repeatable they are.

The **Assignments** table shows each one's status and when it was last copied, with totals above. Its kind and notes can be changed there, and **✕** takes one off (what was copied is kept). **Save everyone's tables…** saves every analyst's annotations in one folder: follows, steps, behaviors and measurements, with the flight, analyst and round on every row, and the **EGNO** beside each animal's field ID. Field IDs (*A*, *B*…) are each analyst's own, within a flight; the EGNO is what joins the same whale across analysts and flights. Project › Summary can show the team's metrics too.

**Seeing an analyst's annotations.** On a flight an analyst has copied, a menu beside the flight's status at the top chooses whose annotations to show: **Your annotations**, or an analyst's (and round) as last copied. An analyst's are shown everywhere (the video, timeline, maps, Annotate, Metrics and exports) but read only: nothing can be added or changed, and a note says whose they are. Choose **Your annotations** to go back.

Analysts must use the version of Lookdown the lead last published with, or a newer one. With an older one, they can look but not annotate until they update (Settings › About).

### Joining a team

1. Enter your name in **Settings › General**.
2. Close any open project. In **Project › Team**, choose the team folder, your name in the team, and your **data folder** (your copy of the videos and logs, laid out as the lead's).
3. **Join** makes a project of your own, named after the team and you.

**Project › Current** then lists **your flights**: your assignments, with their round, what to annotate, notes and status. Click one to open it. Annotate as when working alone, and **Mark complete** when done. The setup and the annotation definitions are the lead's: they come from the team folder each time you open the project, and can't be changed here. Setup's tab has a padlock, and its settings (and Settings › Annotations) are locked; calibration objects can still be measured (Setup › Camera › Calibration). Everything else in Settings is your own computer's, and only changes what you see.

### How your work is copied

Your annotations are kept in your project, on your computer, as when working alone. A copy goes to your folder in the team folder:

- when you open another flight, mark one complete (or reopen it), or close the project;
- every few minutes while there are changes;
- when you press **Sync now** (Project › Team, or under your flights).

The top bar says when it was last copied (**Team: copied 14:05**). Offline, it says so and tries again later: nothing is lost. Joining on a second computer brings back what was copied from the first. If the same flight was changed on two computers, you are asked which to keep; the other is kept aside.

## The survey vessel

The survey vessel's GPS track shows where the vessel was relative to the drone and the whales.

### Its track

When the data folder holds the survey software's daily CSVs (in a folder such as `effort/`), finding flights matches each flight to the file that covers its time.

- Only the time, latitude and longitude columns are read: **TrkTime**, **TrkLatitude** and **TrkLongitude**.
- The time zone comes from the time column's name, such as *TrkTime (ADT)*, or else from the times themselves. Otherwise they're read as UTC, with a note.
- Between fixes, the vessel's position is interpolated along a straight line, never across a gap. It has an uncertainty that grows between sparse fixes and in turns, and flags when the vessel is turning or far from a fix. A track with a fix every second works the same way, more precisely.
- Its speed and course are over the ground, worked out from its positions.

**Setup › Sync** shows the file (change it or choose none there), how often it has a fix, and a **clock correction** for the vessel's times.

### The takeoff and landing check

Drone and vessel positions should be close at takeoff and landing, but likely not exact: the vessel's GPS antenna is some way from the drone's launch spot. Setup › Sync shows, for each, how far the drone was from the vessel's GPS position, and how close it came anywhere along the track.

When both line up best with the vessel's times moved by the same amount, that is offered, with **Apply** (it sets **Clock correction**).

### What is worked out

Along the flight, relative to the drone: the vessel's speed and course, the distance along the surface, the bearings each way, its course relative to the drone, and its speed toward it.

At each follow step, relative to the whale:

- the distance along the surface;
- the bearing from the vessel;
- where the vessel is relative to the whale's heading (0° dead ahead, positive to the whale's right);
- the vessel's course relative to the whale (0° heading straight at it);
- the vessel's speed toward the whale (negative when moving away).

These are feeds on the timeline (**Show ▾ › Vessel**), columns of `steps.csv`, each follow's closest approach and median distance in `follows.csv`, and `vessel.csv`. **Vessel track points** on the timeline marks each fix; click one to go to that moment. Both maps show the vessel's track and a boat at its position, turned to its course.

## Settings

Settings belong to this computer, except where it says *for the whole project*.

### Settings › General

- **Annotator**: your name or initials, saved with everything you annotate. Needed to annotate.
- **Step**: 0.5, 1, 2, 5 or 10 s. How far ← → move, and the time between steps of a new follow.
- **Map background**: the coastline (works offline) or Esri Ocean (needs internet).
- **Lossless frames while measuring**: see [Playing and stepping](#playing-and-stepping).
- **Units**, for the screen only:
  - speed, altitude, and position;
  - **short distance**: the animal's lengths and widths, and other measurements (such as ft);
  - **long distance**: the vessel's distances, the map's ruler and the 3D grid (such as nautical miles or yards);
  - time of day.
- **Layout**: fit the panes to the video automatically, fit them now, or reset the layout.
- **Playback copies**: their size, and **Delete playback copies**. They are made again when needed.

### Settings › Picture

**Presets** keep settings to switch between in one click. The program's own are starting points to try, not rules: **Cut glare** (less sun glitter), **Sharper edges** (the body's outline, for landmarks and widths), **Into the water** (a whale just under the surface), **Callosities** (pale patches on dark skin) and **Thermal contrast**. **Save as a preset…** keeps the settings on screen under a name; your presets are kept on this computer, for every project, and through updates (× deletes one). **None** turns every adjustment off.

Brightness, contrast, saturation, hue, midtones (gamma) and sharpening, and **Invert**, to help see edges. They change only the picture on screen (and saved frames and clips), never a measurement. Midtones and sharpening are slow to draw, so they show on paused frames only. Double-click a slider to reset it; **Reset** resets them all. While any is changed, **Picture adjusted** shows above the video: click it to come here. They are kept on this computer.

### Settings › Shortcuts

Every key, in one place. **Your shortcuts** lets you give most actions another key: playing, stepping, showing annotations and switching videos; a follow's states, parts, heading, note and paging; body condition's new measurement, mirror and skip; calibration; Markup's tools; and a clip's start and end. Click the key beside an action, then press the new one (Esc leaves it as it was). The new key works in the old one's place, and the old one then does nothing there. **Reset** puts one back, **Reset all** every one. A key given to two actions that work at the same time is named in a note: the one of the page you're on wins over one that works everywhere. Behavior keys belong to the project, so they're set in Settings › Annotations; a shortcut that clashes with one is named too.

Your shortcuts are kept on this computer, for every project, and through updates: only the keys you changed are kept, so the rest follow the program. Below them, **Every key, as the program has them** lists every key, including combinations that can't be changed.

### Settings › Annotations

The definitions, **for the whole project**, saved together with the button at the bottom:

- **Body parts and heading**: their colors, and the order in which a step's position is chosen.
- **Behaviors**: names, keys and colors, and new ones.
- **Body condition**:
  - how volume, surface area and BAI are worked out (as in CollatriX) and over what range;
  - the **width template**;
  - the height-to-width ratios, for elliptical volume only;
  - **Body Condition Metric Requirements**: which grades leave a measurement out of which averages.

### Settings › Guide

This guide, with its contents beside it (or, in a narrow pane, in a bar across the top that names the section you're reading: click it for the list).

### Settings › About

The version, what's new (the changelog), where Lookdown keeps everything, and **Save diagnostics…** (see [When something goes wrong](#when-something-goes-wrong)).

**Check for updates** asks GitHub for the latest release of Lookdown (only when you press it). If there's a newer one, it shows its notes and how to update: download the release's zip from its page and unzip it over Lookdown's folder (or `git pull`, if the folder is a git checkout), then quit Lookdown and double-click the start file. Your projects and settings are kept elsewhere, so they aren't touched.

## When something goes wrong

- **The data folder isn't there.** The drive isn't connected, or has a new name or letter. Connect it, or press **Change…** in the Project tab and choose it.
- **A video file isn't there.** Setup › Flight marks the clip. If it was moved within the data folder, **Look for clips again**.
- **A notice says a file was damaged.** Lookdown set the damaged file aside (as `.<name>.damaged-<time>`) and used the last good copy. Recent work may be missing. Keep the damaged file if you need anything from it, and send it along with diagnostics (below).
- **"Is it open in another program?"** On Windows, a file open in Excel or another program can't be replaced. Close it there and save again.
- **Starting Lookdown again opens another window.** Only one Lookdown runs on a computer at a time, so two can't overwrite each other's work. Starting it again opens a window on the one already running.
- **Positions or lengths look wrong.** Check the clock in Setup › Sync, the height in Setup › Flight, and the Guides and heading check in Setup › Camera. Then measure a calibration object.
- **Your Python wasn't tested.** The start file warns if Lookdown wasn't tested with the Python it found. It may still work. Python 3.10 to 3.15 are tested.

**Settings › About** shows where Lookdown keeps everything: this project, the data folder, the projects, the settings, the log file and the playback copies. Click a path to open it.

The **log file** records what was done and any errors, to find the cause of a problem. When reporting a problem, **Settings › About › Save diagnostics…** saves a zip to send along. It holds the log files, this computer's settings, the program's and packages' versions, the project's settings file, and the names and sizes of the files in its folders. It never holds videos, the contents of flight logs, or annotations.

## What to know about the numbers

- **Heading.** The Mavic 3's gimbal heading in AirData is magnetic, so Lookdown adds the World Magnetic Model's declination for the place and date. The Inspire 2's is already true. Setup › Camera checks this on every flight.
- **Height.** Barometer height is measured from the launch point, so the launch height matters. With a lidar log, the good laser readings correct the barometer. The lidar writes exactly 130 or 150 m when it gets no echo, and those readings are dropped. A box fixed to the drone reads a slant range when the drone tilts, so each reading is multiplied by the cosine of the tilt: by default the drone's own (cos pitch × cos roll, from AirData's aircraft pitch and roll). The box's own tilt reading comes from its accelerometer alone, which the motors can shake in flight (on the 2025 boxes, 20–45° with the drone near level), pulling every height down by several percent; it can still be chosen in Setup › Flight, and is used when a log has no aircraft pitch and roll.
- **Scale** comes from the lens and sensor specifications, and the share of the sensor's width the video uses. The Inspire 2's scale was checked against calibration rods (within 2% at 59.94 fps, about 5% short at 29.97 fps); the Mavic 3's and Mavic 3TA's (wide and thermal) haven't been checked yet. A calibration rod measured on both of a 3TA's videos checks both.
- **Lens distortion** isn't calibrated for either drone, so measure near the middle of the frame.
- **Positions** aren't given within 3° of the horizon.
- The sea surface is treated as flat and still. Movement is over the ground, not through the water.

