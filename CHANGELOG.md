# Changelog

The version is set in `app/__init__.py`. The numbers are MAJOR.MINOR.PATCH: MINOR goes up for new features and PATCH for fixes. Until 1.0.0, the first release, project files may change between versions without a way to convert them.

## 0.46.0 — 2027-01-01

- **Fixed: lidar heights were several percent low**, so everything measured on lidar flights came out short (calibration rods 6–10% short on 2025 Inspire 2 flights). Each laser reading was corrected by the lidar box's own tilt reading, as CollatriX does; that reading comes from the box's accelerometer alone, which the motors shake in flight (20–45° while the drone was near level, when the laser held a steady range), and the error only ever adds tilt. The correction now uses **the drone's own pitch and roll** from the flight log (cos pitch × cos roll) by default: the same rods come out within +0.1% to +1.8%. **Lidar tilt** in Setup › Flight (under the height) can choose the box's tilt instead; it is also used when a log has no aircraft pitch and roll. Setup shows which tilt was used and its median.
- **Height above the water for calibration objects** (Setup › Camera › Calibration, **m up**): an object on a deck or a cabin roof is measured at that height rather than on the water, so objects on deck can calibrate too. Its measurements say the height they were measured at.

## 0.45.0 — 2027-01-01

- **Delete a saved project** in Project › Saved: its folder, with its annotations, goes to the Trash (the Recycle Bin on Windows), where it can be got back. A project opened from another folder is only taken off the list (**Remove**). The project open can't be deleted.
- **Refresh** in Project › Saved looks through the projects folder again.
- **The flight menu is back in the top bar**: the flight open, with the project's other flights to open one (Project › Current still lists them with their status).
- **Ground sampling distance** in Setup › Camera: beside the field of view and the picture's width at 30 m, how much of the water one pixel covers there (looking straight down), for the clip's width in pixels.

## 0.44.0 — 2027-01-01

The camera's clock zone: guessed per flight, shown with its reason, overruled in one place, and checked by the picture.

- **Guessed per flight from where the drone flew.** Finding flights guesses the zone of the camera's clock as local time where the log's drone took off, on that date (with daylight saving), so flights across a time change or in different regions each get their own. A camera with SRTs gives its own (the SRT's clock beside the video's UTC time). The rules that used the phone's zone from AirData (now only for a log with no position) and the zone of the day's other flights are gone.
- **One place to change it: Setup › Flight metadata and files › Camera's clock**, beside the logs, with where it came from (local time where the drone took off, the SRT, chosen by hand, or the log the picture follows). Choosing a zone matches the logs again in that zone, and the flight takes the log, lidar log and vessel track that fit; GPS clock readings are read again in the new zone. **Match again** goes back to the guess.
- **The picture checks it.** When **Match** (or Log-video synchronization in Batch processing) can't time the log by the picture's movement, it tries the next best logs and zones on the clips already read (only the zone chosen, if it was chosen by hand). If the picture follows one, the flight takes it, with a note saying which log it left; if none fits, the result says so.
- **Local time shown** is always where the flight was (or the camera's zone, without a log); the separate Local time setting in Setup › Sync is gone, and Sync shows both zones with their reasons. Find flights shows the camera's zone instead of a drop-down.
- In a team, analysts can't start Log-video synchronization over the project (it can change a flight's setup now), as they already couldn't for one flight.

## 0.43.7 — 2027-01-01

- **Fixed: a flight could be matched to the wrong log an hour away** (2025-07-09 5P got 7P's log). Finding flights guessed the camera's time zone from the flight log, and AirData keeps the zone of the phone that wrote it (Eastern), not local time where the drone flew (Atlantic). That guess outranked how much of the clips a log covers, so 17% of a later flight's log beat 90% of its own. Now the zone is looked up from where the log's drone took off (on its date, with daylight saving), and the phone's zone is used only for a log with no position. A camera left on home time still matches, with a note. Use Setup › Flight metadata and files › Match again on a flight found before.
- When a flight's time zone changes, each GPS clock filmed in its clips is read again from the reading typed (it was read in the old zone, and would have stayed an hour off). One that no longer fits the camera's clock is taken away, with a note to read it again.

## 0.43.6 — 2027-01-01

- **Fixed: flights whose lidar box had poor GPS got no lidar heights** (2025-08-09 1P and 2P, 2025-08-12 1P). The box's track had to stay within 15 m of the drone's; on days with few satellites it wanders 20-70 m for minutes. Only the box's time is needed from this match (it keeps GPS time), so a fit up to 40 m is now accepted if it is still at least 3 times better than a wrong time; such a match counts as good to about 2 s instead of half a second, and Setup › Sync says so when it is used.
- Each time tried in that match must now overlap at least half as much of the flight as the best-overlapping one, so a short flight can't be matched on a minute of the drone sitting on deck (possible since 0.43.5 searches 3 minutes either way).

## 0.43.5 — 2027-01-01

- **Fixed: some flights got no lidar heights** although their lidar file was linked. The lidar box's GPS track is matched to the flight log's, and the search allowed the log's clock to be at most 30 s off; a log can be a minute off (2025-08-06 5P: 60 s). It now looks up to 3 minutes either way; weak matches are still refused as before.
- The note when the lidar box and the sync disagree no longer calls the lidar box late: the box keeps GPS time, so it now says the clock the sync rests on (usually the camera's) is probably off by that much.

## 0.43.4 — 2027-01-01

- **Fixed: while Log-video synchronization runs over many flights, Project scrolled back up and the box flickered** every couple of seconds. Each refresh emptied the box before refilling it, so the page briefly got shorter and the browser pulled the scroll up; the box is now refilled in one step.

## 0.43.3 — 2027-01-01

- **Fixed: clips over 2 GB wouldn't play on Windows** ("Playback couldn't start: The element has no supported sources"), such as the Inspire 2's 4 GB clips, played as they are. A browser starting a video asks for all of it from the start, and Windows can't send more than 2 GB at once (Python asks it for up to 4 GB). Videos are now sent in pieces of at most 8 MB, as the browser asks for them; smaller clips, copies and Macs were never affected.

## 0.43.2 — 2026-12-31

- **Python 3.15 is accepted** (as Spyhop accepts it): the start files take Python 3.10 to 3.15. Before, a computer with only Python 3.15 was told to install another. Every package in requirements.lock has a build for 3.15, and the tests pass on it.
- **README: step-by-step installation** for Mac, Windows and Linux (Python, the Lookdown folder, the first start), what to do if something goes wrong, and starting, quitting and updating, with where projects and settings are kept.

## 0.43.1 — 2026-12-31

- Taken out again: 0.43.0's rewriting of playback copies made before, to give them color tags. The browser shows a copy without them just as it shows one with them (checked), so it changed nothing on screen. The slight change in brightness between paused and playing, on a Mac, is how macOS shows video (brighter than the same frame as a picture), not the copies. New copies still carry their original's color tags, for other players.

## 0.43.0 — 2026-12-31

- **Fixed: the camera's view on the maps didn't follow the zoom while playing** (around 17:23 UTC in the 1T flight). It is narrowed by the zoom of the moment, as on paused frames.
- **Zoom on the timeline:** a **Zoom (×)** feed (Feeds ▾, off at first), where a clip's SRT records its focal length.

## 0.42.0 — 2026-12-31

- **Smoother playback on large screens.** While playing, the video element itself is now shown (with the annotations on a canvas above it), so the browser puts its frames on screen in step with the display, in hardware. Before, each frame was painted into a canvas the size of the video pane at the screen's full resolution, which a large high-resolution monitor couldn't keep up with. Paused frames are still the original's exact frames, as before.

## 0.41.0 — 2026-12-31

- **Fixed: playback still choppy with the 3D map shown (the 1T flight).** Measured in the program on the computer it was choppy on:
  - with the 3D map in front, the flat map behind it has no size, so Follow drone moved it on every update (about 10 ms each, ten times a second); a hidden flat map is no longer moved, and catches up with the drone when shown again;
  - the 3D map was drawn again on every video frame: the readout set the pointer's mark on both maps each frame, even when it hadn't moved, and the survey vessel's 3D model was made again each frame. Now nothing is redrawn for a pointer that hasn't moved, the vessel's model is made once and moved, and the vessel is moved on the maps ten times a second while playing. The 3D map now draws about 9 times a second while playing, not 30.

## 0.40.0 — 2026-12-31

- **Fixed: the Tools pane in its own window couldn't annotate.** The popped-out window was a separate copy of the program, so its tools (Measure it, a follow's marks, Markup, Fit to horizon, alignment pairs) were armed there while the video was in the main window. The main window now draws the pane in the other window and does everything for it, so the tools act on its video; keys pressed in the popped-out window go to the main one, and its messages and questions show where you are.
- **Fixed: choppy playback (the 1T flight).** While playing, the map was made again up to ten times a second (about 20 ms each), and with Follow drone on it was moved each time, which redraws every track on it. The drone and its footprint are now moved instead, and the map follows only when the drone nears its edge.
- **Fixed:** a layer turned off in Layers ▾ still showed what was picked or selected in it (a markup shown on the other video, say): turning a layer off now clears those too. And "null" in Log-video synchronization once batch matching was done.
- **RGB–thermal alignment** starts each pair on the thermal video (a clear feature is harder to find there), then the RGB video.

## 0.39.0 — 2026-12-31

- **Zoom is followed, frame by frame.** A DJI camera that zooms in the middle of a clip (digitally, or to its telephoto camera) records its focal length on every frame of its SRT; the lens is now narrowed by as much there, for positions, lengths, measurements and the guides. Before, a zoomed frame was measured as if not zoomed (1.58× too long in the 1T flight's clip 0007 from 164.6 to 239.9 s). Setup › Camera lists the zoomed stretches, and the details under the video show the zoom.
- **Fixed: Fit to horizon on the 1T flight.** One mark was on a zoomed frame, so no pitch correction could fit both. With the zoom followed, the flight's frames agree on a steady gimbal bias of about 1.6° (the camera pointing further down than recorded), which Fit to horizon corrects.
- **Local time from where the flight was:** by default, the time zone where the flight log says the flight was, on its date, with daylight saving (from timezone-boundary-builder's boundaries, built in; offshore, the nearest coast's). A note in Setup › Sync says when the camera's clock was on another zone.
- **Picture presets** (Settings › Picture): five starting points (Cut glare, Sharper edges, Into the water, Callosities, Thermal contrast), and your own, saved by name on this computer.
- **Your own shortcuts** (Settings › Shortcuts): most actions can be given another key; kept on this computer, for every project, and through updates.
- **Fixed:** "null" in Batch processing's Log-video synchronization; and while batch processing ran, the whole side pane was drawn again every 2 s, so it flickered and typing in a box was lost. Now only the batch box is.
- The 3D map's cursor is drawn after the sea, so it's no longer nearly hidden, and a little bigger.
- Guides: the yellow line is labeled "Horizon". Settings › Annotations: the grade table is headed **Body Condition Metric Requirements**.
- Requires the tzdata package (installed by the start files).

## 0.38.0 — 2026-12-31

- **Markup shows on both videos** of a clip filmed with a thermal video: a point, path or polygon drawn on the thermal video is also drawn on the RGB video at the same moment, and the other way round. There it is dashed, labeled *from thermal* (or *from RGB*), and only to look at; selecting it offers **Show the thermal video** (or RGB) to change it. The markup still records the video and frame it was drawn on (shown in the table's Tool column).
- **RGB–thermal alignment** (Setup › Camera): click the same feature in the RGB and then the thermal video, a few times, and Lookdown works out how the thermal camera is turned against the wide one (and, with three or more pairs, how wide it sees). It places the translated markups, and turns the thermal camera for positions on the water. **Use for other flights** gives it to the project's other flights of the same drone.

## 0.37.0 — 2026-12-31

- **Settings › Picture:** brightness, contrast, color, midtones, sharpening and Invert are now a Settings page instead of a menu over the video (double-click a slider to reset it). While any is changed, **Picture adjusted** shows above the video and goes there.
- **Setup › Flight › Metadata:** "Its row" is now **Row**, showing just the row found; the "from the list" notes are gone, and every value shows as plain text. The flight list's notes are **Field notes**, apart from the flight's own Notes.
- **Setup › Review: Metadata checked**, a line of the checklist saying how many fields are filled and from where. Metadata now counts as setup, so changing it after the review shows as Setup changed.
- **Setup › Camera › Calibration:** the objects and their known lengths come first, then measuring them.
- **Labels on the video can be dragged** (markups', measurements' and follow steps'), on a paused frame, to where they can be read. A thin line joins a moved label to what it labels; it is kept with the flight's annotations (so it shows for everyone, and in saved frames and clips), and undo puts it back.
- **Annotate › Markup's table:** a click on a row goes to that markup and picks it out, with whatever else is annotated there, without opening it; **Edit** in its row opens it to change it. The timeline and Project › Summary also only go there.
- **Fixed:** labels on the video had black spikes out of some letters (M, V, W): their outline now has round corners.
- **Fixed:** a frame could fail to show (an error 500) when several videos were in use at once: the oldest open video was closed while another request was still reading it. It now opens again.

## 0.36.0 — 2026-12-31

- **Project › Summary** (after Saved) has the whole project together: every flight's metrics and each identified individual (from Metrics › Project) and every flight's markup (from Project › Markup). Metrics now has only This flight.
- **Annotate › Markup in three steps:** choose the **tool** (Point, Path, Polygon, **Frame** or **Clip**, keys 1–5), **make it** (place the point, draw the path or polygon, use the frame on screen, or set a clip's start and end with I and O or the timeline's bars), then **describe it** (its category and notes) and save it.
  - The categories are fixed: **None** (the default), **Measurement**, **Region of interest**, **Showcase**, **Flag**, **Issue** and **Other** (named when chosen, such as Entanglement; names used before are offered again). They are no longer in Settings › Annotations.
  - Each markup is numbered in its flight (**M1**, **M2**…, never given again) and named with its flight across the project (**1B-M3**). A table below lists them all, with their size (length, area or duration).
  - The Note shape and the end time on points, paths and polygons are gone: Frame and Clip take their place.
- **Saved frames and clips are recorded on markups.** Saving a markup's frame (with its drawing) or clip keeps a record on it: when, who, the files and the settings, shown with the markup, in Project › Summary and in `markup.csv` (*saved_files*). The Export tab's **Export current frame…** and **Export clip…** go to Markup with a Frame or Clip markup filled in, to choose its category before **Save markup and frame…** (or **clip…**).
- `markup.csv`: *markup* (M1…) instead of the internal id, *tool* instead of shape, *notes* instead of text, the typed name for Other as the category, and new *duration_s* and *saved_files*.

## 0.35.0 — 2026-12-31

- **Setup › Flight says what the flight is and which files it uses.**
  - **Metadata**: date, flight number, drone, pilot, visual observer, purpose, cruise ID, operation area, takeoff and landing, flight record file and notes, typed in or taken from the survey's **flight list** (an .xlsx or .csv with a row per flight, chosen once per project). Each flight finds its row by its log file's name, or else by its date and flight number; another row can be chosen. Typed values are kept over the list's. Metadata goes into `settings.json` in exports.
  - **Files**: the videos (with ×, Look for clips again and thermal videos) and the flight log, lidar log and vessel track pickers (with Match again), moved from Sync. **Sync** now holds only clocks and matching.
- **Fit to horizon** (Setup › Camera): mark the real horizon on a frame or more, and a pitch and roll correction is worked out for the whole flight and used everywhere. With marks at different tilts, it also says if the field of view looks off.
- **Heading from the rostrum tip and blowholes** (Annotate › Follow, an option): once both are placed, the heading runs from the blowholes toward the rostrum tip, drawn on the frame. A heading drawn by hand is kept.
- **The fluke notch no longer gives a position** (or speed): it moves too freely from the body. A step's position is its blowholes, else its rostrum tip, else the approximate position.
- **Batch processing** in Project › Current, below the flights: **Playback copies** (moved there) and **Log-video synchronization**, matching every flight's log to its picture's movement in the background, with each flight's result.
- **The tabs stay at the top** of the side pane while it scrolls.

## 0.34.0 — 2026-12-31

- **Annotate › Markup**, for anything worth noting that isn't a follow or a body condition measurement. Each markup is a **point**, a **path** (a scar, a line of gear), a **polygon** (a region) or a **note** (text only) on a paused frame, with a category (*Point of interest*, *Unusual behavior*, *Photo*, *Region of interest*, *Flag*, *Issue*, each with a key; editable in Settings › Annotations), a text, optionally an animal (Field ID and EGNO), and optionally an end time.
  - A path's length and a polygon's area and perimeter are worked out on the water, with warnings (no camera position, a point above the horizon, a camera far from straight down, a point near the picture's edge). They are listed lower in the tab (**Lengths and areas**) and exported, but never count in Metrics.
  - **Flags** and **issues** stay open until **Mark resolved** (which records who); **Mark complete** lists those still open.
  - Markup can be added to a flight marked complete without reopening it. Selected markup can be moved point by point, redrawn, given an end, or have its frame saved.
  - Markup shows on the video (its own layer), on the timeline (a Markup lane), in **Project › Markup** (every flight's, filtered, opening the flight at the markup) and in exports (`markup.csv`, also in a team's combined tables). The lead sees an analyst's markup in the read-only view.
- **Fixed:** Mark complete didn't list an unfinished body condition measurement.

## 0.33.0 — 2026-12-30

- **The lead sees an analyst's annotations:** on a flight an analyst has copied to the team folder, a menu beside the flight's status chooses **Your annotations** or an analyst's (and round). Theirs show everywhere (video, timeline, maps, Annotate, Metrics, exports), read only, with a note saying whose they are.
- **Calibration is part of Setup › Camera:** measuring objects of known length, and **Objects and known lengths** (names, lengths, adding and taking out objects) at the bottom of Camera. The objects are no longer in Settings › General or Settings › Annotations: they are set only here.
- **A padlock for analysts:** in a team, Setup's tab shows a padlock, and its settings (and Settings › Annotations) are locked for analysts; calibration objects can still be measured. The rest of Settings is each computer's own, for what it shows.

## 0.32.0 — 2026-12-30

- **Fixed:** going back from the 3D map to the flat map could show the whole globe: a flight opened while the flat map was hidden was fitted to a map with no size. It is now fitted when the flat map is shown.
- **Fixed:** "nullnullnull" beside Join (Project › Team).
- **Behaviors:** **Right side** (R), **Left side** (E), **Belly** (Y) and **Fluke slap** (S) are new, and Flukes out is now **Fluke dive**. Projects made before get them too, once (a key the project already uses is left off, and one taken out stays out). The heading reads just "4 Behaviors". G and T can't be behavior keys (they go back to the step and switch the video).
- **Metrics › Project:** a click on a flight opens its details under its row: each follow, each body condition measurement, and its calibration, with **Open this flight**.

## 0.31.0 — 2026-12-30

- **Setup, simpler.** Flight has just the name, platform, notes and Remove flight. Sync starts with the **time zones**, then the GPS clock, the **clips** (moved from Flight, with ×, Look for clips again and their thermal videos), the flight log and the vessel. Camera has the **camera height** (launch height and method, moved from Flight) and the calibration warning beside the calibration summary. Longer explanations are folded under **Details** on each page.
- **Survey vessel:** the takeoff and landing table no longer has a "Vessel clock" column, nor the note about a vessel barely moving; its explanation is one sentence. A correction is still offered when takeoff and landing both suggest the same one.
- **Ready to analyze, the same everywhere:** the top bar and the list of flights use the same words (**Ready to analyze**, **Setup changed**, **Check setup**, **Not reviewed**); a doubt from finding flights (such as the time zone) shows as Check setup until the flight is reviewed, and is listed in Setup › Review.
- **Status, the same everywhere:** the list of flights shows the open flight's status as annotated just now (it could still say Not started after the first annotation), and updates as you annotate.
- **Playback copies:** a clip on screen switches to its new copy as soon as one is made (or made again), instead of reading on from the file it had, which could stop it playing. **Show copies folder** opens the `lookdown-playback` folder, and **Which** lists the videos still without a copy.

## 0.30.1 — 2026-12-30

- **The icon, "Teal on light":** a dark teal lookdown fish over the water on a pale sky, with a plain white eye looking straight down, in the browser tab, the name card, Settings › About and the double-clickable icon (which the start file makes again by itself on the next start).

## 0.30.0 — 2026-12-30

- **Ready to analyze, in the top bar:** a tag beside the flight's name says whether its setup has been reviewed (**✓ Ready to analyze**, **Not reviewed**, or **! Setup changed** since); a click opens Setup › Review.
- **Setup › Review:** the Ready to analyze checklist has a tab of its own. **Setup › Calibration** moved from Annotate, after Camera.
- **Fixed:** the heading check in the review ignored the heading set in Setup › Camera (it used the platform's usual one), so changing it didn't clear the warning.
- **The Mavic 3TA's heading is taken as true.**
- **Local time apart from the camera's clock** (Setup › Sync › Time zones). A drone whose clock was left on another zone (Eastern, on a survey in Atlantic time) keeps its clips where they are: set **Local time** to the survey's zone and everything shown, exported and subtitled in local time follows; the **Camera's clock** zone (which does move the clips) now asks before changing. Exports' `settings.json` has `local_tz_h`.
- **T** switches between the RGB and thermal video.
- **Body condition:** a landmark that can't be seen has its own **Skip** button, and shows as *skipped*, so it's plain it wasn't forgotten (× undoes it). **‹ Previous** and **Next ›** at the top right go through Landmarks, Midline, Widths, Grades and Background; **Delete** and **Done** moved to the bottom right.
- **Metrics:** "Metrics relying on categories graded 3 were not calculated: …" in place of the old wording about grades "of 3 or poorer".
- **Zoom to survey** (was Survey) is in the map's header, works on the 3D map too, and stops following the drone.

## 0.29.0 — 2026-12-30

**Working as a team.** Working alone is unchanged: none of this appears in a project that isn't shared.

- **Project › Team.** The lead shares a project with a team folder (a synced OneDrive or SharePoint folder, or a network drive), names the analysts, **publishes** reviewed flights (their setup and the annotation definitions) and **assigns** them: flights × analysts, with what to annotate (everything, follows, body condition or calibration) and notes. Assigning a flight to an analyst again makes a second **round**, with annotations of its own. The Team page shows each assignment's status and when it was last copied, with totals.
- **Joining.** With no project open, an analyst chooses the team folder, their name and their own copy of the data. Their project lists **their flights** (Project › Current), grouped by status. Setup and definitions are the lead's: they come from the team folder each time the project opens, and the server refuses changes to them. Analysts need the version the lead last published with, or newer; with an older one they can look but not annotate.
- **Copying to the team folder.** An analyst's annotations stay in their own project, as when alone. A copy goes to their folder in the team folder when they open another flight, mark one complete, close the project, press **Sync now**, and every few minutes while there are changes. Each file is written whole and then put in place, and only the lead writes `master/`, each analyst only their own folder. The top bar says when it was last copied. Offline, it tries again later. Joining on a second computer brings the copies back; a flight changed on two computers asks which to keep and keeps the other aside.
- **Everyone's annotations together.** **Save everyone's tables…** (Team page) writes follows, steps, behaviors and measurements of every analyst, with the flight, analyst and round on each row and the **EGNO** beside each field ID (field IDs are each analyst's own; the EGNO joins them), plus assignments, flights and individuals tables.

**For everyone:**

- **Flight status.** Each flight is *Not started*, *In progress*, *Complete* or *Nothing to annotate*, shown beside its name (with **Mark complete…**, **Mark nothing to annotate** and **Reopen…**) and in the list of flights, which can be narrowed to one status. Mark complete lists anything unfinished first. A marked flight can't be changed until reopened; reopening keeps a copy as it was. Exports say the status.
- **Ready to analyze** (Setup › Flight) checks a flight's setup: videos, clocks, log, the picture's movement, height, vessel, heading and calibration. **Mark reviewed** records the check; the list of flights says *Changed* if the setup changes afterwards.
- **Playback copies kept with the raw data.** **Make playback copies…** (Project › Current) makes 4K videos' copies once, into `lookdown-playback` in the data folder, checked against their originals, so every project and computer using the drive plays them straight away. `python3 -m app --prepare DATA_FOLDER` does the same from a terminal, for a whole drive.
- **Metrics › Project**: every started flight together (follows, time above and below water, blow rate, measurements) and each individual (EGNO) across flights (length, BAI, volume), each saved as CSV. Metrics › This flight is as before.
- The flight-status lists in the Project tab show whether each flight's setup was reviewed.

## 0.28.0 — 2026-12-30

- **Check for updates** in Settings › About: asks GitHub for the latest release (https://github.com/hansenjohnson/lookdown/releases), only when pressed, and if it's newer shows its notes, a link to it, and how to update. Nothing is downloaded or installed.

## 0.27.1 — 2026-12-30

- **A new icon**: the lookdown fish redrawn, in the browser tab, the name card, Settings › About and the double-clickable icon. The start file makes the double-clickable icon again whenever the icon files change, so it updates by itself the next time Lookdown starts.

## 0.27.0 — 2026-12-30

- **Export:** the clip's button is **Export video clip…**, at the right as Export current frame… is; it marks a clip from the frame on screen.
- **Metrics:** times above water, below water and out of view, each on its own row, and the **blow rate** as the only behavior rate. Surfacings and dives are gone, from Metrics and the exports (the Surfacings and dives part, `state_runs.csv`): a follow's steps are too far apart to time them. `follows.csv` has `blows`, `blows_per_min` and `blows_per_min_in_view` in place of `surfacings`, `dives` and `behaviors`; every behavior is still in `behaviors.csv`.
- **New project** only shows while no project is open: close the open project first.
- **The battery's charge** (from the flight log) is a feed for the timeline (Show ▾ › Flight log › Battery).

## 0.26.1 — 2026-12-30

- **Fixed:** an error ("Cannot read properties of null (reading 'template')") when the window was resized, or a video redrawn, just as a project closed or another opened. The page built for the old project stops drawing, and drawing with no project open does nothing. Background checks (a playback copy being made, the log being matched) that find the project gone or changed redraw the page for it rather than half-taking it.

## 0.26.0 — 2026-12-30

- **A new platform: the DJI Mavic 3TA**, with its wide and thermal cameras (lenses from DJI's specifications; not yet checked against a calibration object).
- **Thermal video.** Its thermal video (`_T`) joins each clip filmed with it, and **RGB | Thermal** above the video switches between them at the same moment. Everything works on either: follows, measurements, positions (each with its own lens), exporting frames and clips. An annotation belongs to the video it was made on; picking it goes there. The choice is remembered.
- Split-screen videos (`_S`) and still pictures are left out when finding flights. A card copied whole is named by the folders above `DCIM` (such as *2026-08-13-NEA-DR 1T*).
- Setup › Camera shows the thermal camera's lens; Setup › Flight says which clips have a thermal video.

## 0.25.0 — 2026-12-30

- **The Lookdown icon**: a lookdown fish looking down over the water. It is the browser tab's icon, the name card's at the top right, and in Settings › About.
- **A double-clickable icon**, as Spyhop has: the first start makes Lookdown in Applications (and Launchpad) and on the Desktop on a Mac, on the Desktop and in the Start menu on Windows, and in the applications menu and on the Desktop on Linux. It opens the start file in a Terminal or console window, which Lookdown needs. It is made on the computer, so it isn't held back as a downloaded file, and made again if the folder moves (`python -m app --install-shortcut` makes it by hand).
- Settings › About starts with the name, version and icon; its longer notes are behind **i** buttons.

## 0.24.0 — 2026-12-30

- **Back where you left off.** A project opens on the flight, clip and moment it was left at, on this computer.
- **About is the last tab of Settings.** The name and version at the top right are now a small card that opens it.
- **The guide's contents stay in view**, as in Spyhop: beside the text in a wide pane, or in a narrow one as a bar across the top naming the section being read (click it for the list). The section being read is marked as you scroll.
- **Export, rearranged.** The title is just "Export". **Imagery**: Export current frame and Export clip. **Data**: tick boxes for each part (follow steps, behaviors, surfacings and dives, metrics, measurements, measurement images, vessel, all annotations, frame table), Select all and Deselect all, and one Export… that writes the parts ticked into one new folder; the choice is remembered. The metrics (each follow's summary, the averages and calibration) are a part of their own; the Metrics tab stays, to see them.
- **No flight and clip menus in the top bar**: it names the project and the flight open, and a click on the flight's name goes to Project › Current to choose another.
- **Starting a follow closes in**, once: the timeline to 15 s either side of the moment, the map to about 50 m across around the drone, with Follow drone on.
- **New follow has no step menu**: the time between steps is the Step in Settings › General (which also sets ← →).
- **The animal is two cells**: its Field ID in the flight (A, B, C…) and its EGNO (optional). A Field ID the flight has picks that animal; a new one makes an animal when the follow or measurement starts; in an open record it gives the record to that animal, and an animal left with no records is removed.
- Two exports in the same second each get a folder of their own.

## 0.23.0 — 2026-12-30

- **New project** is in Project › Current, under the open project, and is what the tab shows when no project is open. Project › Saved lists the projects.
- **Less text in Export and Settings.** Explanations are in a small **i** beside a heading or setting: hover to read it, click to keep it open. Settings › General no longer repeats the timeline's Show ▾.
- **Picking on the timeline or map only looks.** Clicking a measurement, a follow step, a behavior or a calibration goes to its frame and opens its tab, with it picked out in its table (a step in its follow's step table), but doesn't open it for changing: Continue or Edit does that.
- **Back to the step:** while a follow is open, **G** (or **⌖ Step**) goes back to the open step's frame after looking elsewhere, keeping what is marked.
- **Save frame** is only in the Export tab now (no longer above the video).
- **The pointer's place on the map** (the point under the pointer on a paused frame) is drawn above everything, the boat included, in 2D and 3D.
- **A 3D boat** in the 3D map: a hull, cabin and bridge 15 m long, 5 m wide and 5 m tall, turned to its course, drawn larger when far away so it can still be seen.

## 0.22.0 — 2026-12-30

- **A user guide** (`docs/USER_GUIDE.md`), also in the program under **Settings › Guide**, with its contents and links between sections. It starts with a quick start that takes one flight from video to export, then covers projects, setup and the clocks, watching the video, follows, body condition, calibration, Metrics, export, the survey vessel, settings, what to do when something goes wrong, and what to know about the numbers.
- **What's new** in About: this changelog. About also leads to the guide.
- **README** is now an overview and how to install and update; the detail moved to the guide.

## 0.21.0 — 2026-12-30

Getting ready to publish, with practices from Spyhop. Nothing changes in how the program is used.

- **Safer saving.** Every file is written beside its place under a unique name and swapped in whole, so it is never left half written. Project and annotation files keep a copy of their last good version beside them (`.<name>.bak`); if one is found damaged it is set aside (`.<name>.damaged-<time>`), the copy is used, and a notice says so. On Windows, saving over a file open in another program (Excel, say) tries again for a moment, then says what's wrong.
- **One Lookdown per computer.** Starting it again while it runs opens a window on the running one, so two copies can't overwrite each other's work.
- **Pinned packages.** `requirements.lock` holds the exact versions (with hashes) that were tested, for Python 3.10 to 3.14; the start files install from it, and again only when it changes, and warn when the Python is one that wasn't tested.
- **Edits and background work don't trip over each other.** Metrics, tables, exports and suggestions read a copy of the annotations, so editing can go on while they run.
- **Diagnostics.** The log starts with the versions of Python, the operating system and each package; a crash inside a package is written to `crash.txt`; **About › Save diagnostics…** saves a zip of these and the settings (no annotations or imagery) to send when reporting a problem.
- **Tests.** The browser walkthroughs are kept in `tests/ui/` (run with `run_all.sh` over the example data; see its README). A security test sends every route the requests it must refuse. Tests are named by what they show.
- **Removed:** reading annotation files from before 0.10 and projects from before 0.12, and turning old behaviors into moments. Before 1.0.0, files from older versions aren't converted.
- `APP_NATIVE_DIALOGS=0` turns off the computer's own dialogs.

## 0.20.0 — 2026-12-29

- **The computer's own dialogs**, as Spyhop has them: the Finder's on a Mac (through AppleScript), Windows' own (through PowerShell, opened in front of the browser), or zenity or kdialog on Linux. A table or a clip is saved through a **Save as** dialog suggesting its name, which asks before replacing a file; Export… and Save frame, and choosing the data folder or a project's folder, use the folder dialog. Each starts where you last saved. Where none can be shown, the program's own folder picker is used, as before.

## 0.19.0 — 2026-12-29

- **Short and long distance units** (Settings › General): short distances (the animal's lengths and widths, and other measurements) and long distances (the vessel's distances, the map's ruler and 3D grid) have units of their own, so whales can be in feet and the vessel in nautical miles or yards. Long distance offers m, km, yd, nautical miles and miles.
- **Exports ask where to save.** Export…, Save frame, Export clip and each table open a folder picker (which can make a new folder), starting where you last saved on this computer. Nothing goes into the project's folder any more. Tables are saved as files there, never replacing one already there; **Show the last export** opens the last folder saved to.

## 0.18.0 — 2026-12-29

- **The survey vessel's track.** The survey software's daily CSVs are found when the data folder is searched, and each flight is matched to the one that covers it (Setup › Sync shows it, and can change it). Only the time, latitude and longitude are read; the time zone comes from the time column's name ("TrkTime (ADT)"), or the times themselves, or else they're read as UTC with a note. Positions between fixes are interpolated but not across gaps, each with an uncertainty that grows between sparse fixes and in turns, and flags when turning or far from a fix. A faster track (fixes every second) works the same, more precisely.
- **The vessel relative to the drone and the whales.** Along the flight: the vessel's speed and course over ground, its distance from the drone along the surface, the bearings each way, its course relative to the drone and its speed toward it. At each follow step: distance to the whale, bearing from the vessel, where the vessel is relative to the whale's heading, its course relative to the whale and its speed toward it. In `steps.csv`, each follow's closest approach and median distance in `follows.csv`, and a new `vessel.csv` (every second; also on its own in the Export tab). New measures are one line each (docs/DEVELOPERS.md).
- **Takeoff and landing check** (Setup › Sync): how far the drone's GPS was from the vessel's track when it left and when it landed, and the vessel clock correction where along the track it came closest suggests, when the vessel was moving, with a button to apply it when both agree. A clock correction can also be typed.
- **On the timeline:** feeds for each measure under **Show ▾ › Vessel** (vessel to drone and vessel to whale shown at first), and **Vessel track points**, a mark at each fix that goes to that moment. **Show ▾** groups its feeds and scrolls when the list is long, opening upward from the timeline; the Layers and Picture menus scroll too.
- **On the maps:** the vessel's track (dashed, with a dot at each fix that goes to that moment) and a boat at its position, turned to its course, in 2D and 3D, each a layer of its own.

## 0.17.0 — 2026-12-29

- **Save frame**, above the video and in the Export tab: the frame on screen as it looks in the program, from the original at full resolution, with the picture adjustments and the annotations shown (none when they're hidden), as a JPEG with the camera's position, height and pointing in its EXIF and XMP metadata and a JSON file beside it. In the project's `exports/frames/`.
- **Clips of the video** (Export tab). **Mark a clip from here** puts start and end bars on the timeline, which can be dragged; **I** and **O** set them at the frame on screen. **Export clip** re-encodes the stretch from the originals (H.264, full size or at most 1080 high), starting and ending on the exact frames and joining clips when it spans more than one, with the annotations and picture adjustments that show while playing. A subtitle file (`.srt`) beside it gives the flight, UTC and local time, position, camera height and heading, as often as the log has them, every 0.5 s at most. In `exports/clips/`; it runs in the background and can be stopped.

## 0.16.0 — 2026-12-29

A clean-up before release: nothing new to do, less that isn't used, and documents that say what the program does now.

- **Fixed:** Export › Widths (the CSV on its own) had lost step with its columns since 0.15; it now comes from the same code as the full export.
- **Removed what can't be made any more:** the head length and "other" measurement types (body condition and calibration remain), the "found in the picture" flag on widths and its `found_in_picture` column (edge finding went in 0.13), the `curve` column and setting (a body condition midline is always a smooth curve), and unused code and styles left from the Data tab, the start screen and edge finding.
- **Documents:** README's follow section now has the step table; the developer notes list every part of the program, the rules it keeps (a measurement says what it measured; American spelling) and what to check before a release. In-program text that named old tabs or removed features is corrected.
- `pyproject.toml` takes its dependencies from `requirements.txt`.

## 0.15.0 — 2026-12-29

- **Side views measure heights, between the landmarks they can see.** The landmark table has a **Midline** column: tick the landmarks the midline runs through, and it runs from the first to the last. From the top the default is rostrum tip, blowholes, insertion and fluke notch; from the side it is rostrum tip and insertion (the fluke notch can't be seen, and the blowholes are on the back). Choosing a side under Orientation changes it, and ticking or unticking makes the midline again from the landmarks.
- **Every body condition measurement says what it measured**: its view (top or side), whether its measures across are widths or heights, the landmarks its midline runs through, and those its length runs between. All of it is in `measurements.csv`, `widths.csv` and `averages.csv` (`view`, `cross_measure`, `midline_through`, `length_from`, `length_to`, `body_condition`), and the Body Condition list shows each one's orientation and length.
- **Only views from the top from rostrum tip to fluke notch count as body length and body condition.** Others have no volume, surface area or BAI, and are averaged on their own in Metrics and `averages.csv`, one group per view and length. Converting between them is left to analysis elsewhere.
- **Renamed:** "Peduncle, narrowest point" is **Insertion** (columns `insertion_pct`, `insertion_m`; percents are of the measurement's own length); **Lying** is **Orientation**.

## 0.14.0 — 2026-12-29

- **View table**, beside each follow in Annotate › Follow: its steps in order (time, state, what was marked, heading, flags with the reason on hover), each with the behaviors that belong to it, the ones nearest it in time, with how long after (+) or before (−) the step they were. A step with a behavior but nothing marked yet is shown too. Click a step to go to it (without opening the follow), **Edit** to open the follow at that step, **⇤** to move a behavior to the frame on screen, **×** to delete one. The step on screen is highlighted.
- **The Data tab is gone.** What it had that wasn't elsewhere (each step, with flags; behaviors, with ⇤) is in the step table; follows and measurements are listed in Annotate; every table is in Export. Picking a behavior or measurement on the timeline or map now opens its own tab in Annotate.
- **American spelling throughout** (behavior, center, neighbor, gray), in the program, its exports and its documents. The point names in `points.csv` say "width 3 center".

## 0.13.0 — 2026-12-29

- **One list of every follow, and of every body condition measurement**, of every animal, with an Animal column (and its catalog ID); the animal no longer has to be chosen first to see what was done. The animal is chosen in the box that starts a new follow or measurement, and an open follow or measurement shows its animal, which can be changed there (a follow takes its steps and behaviors with it).
- **Clicking a measurement in a list goes to its frame and shows it there**, without opening it; **Edit** opens it (Body Condition and Calibration). Deleting from a list asks first.
- **Landmarks:** the left fluke tip now comes before the right (keys 7 and 8), as the eyes do.
- **Timeline:** a follow's states fill its lane, and lie within its dashed outline: each step's state runs from that step to the next, not from half a step before (which put the first one before the follow's start). An open follow's outline reaches its last step.
- Version numbers: changes like these now come as 0.x.0 versions; team mode will come later, when asked for.

## 0.12.6 — 2026-12-29

- **Background**, a fifth, optional stage of a body condition measurement, after Grades: points on water only, near the whale, as examples of what isn't whale for training a model to find edges later. Five are placed at random outside the outline (three within about a body width, two farther out, apart from each other and inside the picture), to drag off anything that isn't water; click to add more (up to 20), X or Delete to take one out, **New random points** to start again. They're placed on the water like the other points and exported in `points.csv` (background 1…), with a count in `measurements.csv` (`background_points`, beside the new `widths_mirrored`). They don't affect completeness or results.

## 0.12.5 — 2026-12-29

- **Midline points are added and taken out**, like the knots of a smoothing spline. The midline now starts from the landmarks alone (rostrum tip, blowholes, peduncle, fluke notch), which keeps it as stiff as a whale; it used to start with a point every 10%, each of which let the line bend on its own. Click on the line to add a point there and drag it; click a point, then X or Delete, to take it out (the landmarks stay). **A point every 10%**, **Landmarks only** and **Make again** do it all at once.
- **Edge finding is taken out** (Find edges, the body and water samples, and Find width edges automatically): it wasn't reliable enough. Widths start at the width template and are placed by hand; mirroring stays.

## 0.12.4 — 2026-12-29

- **Widths start from a width template**, not 2 m: a width for each place along the body as a share of body length, scaled by the midline's length. The published values are southern right whale mothers late in pregnancy, read off Christiansen et al. (2022), Fig. 5B, with 90% set to 85%'s value and 95% to 70%'s for the flukes. It's in the definitions (Settings › Annotations › Width template), to edit, add rows to, or put back.
- **Edge samples:** on Landmarks, a circle on the whale's back (B) and one on the water beside it (O). **Find edges** then finds where each width stops looking like the body and starts looking like the water, which pale callosities, glints and ripples don't throw off (on a test picture it found the edge to the pixel). Without samples it uses brightness, as before.
- **Find width edges automatically** (Settings › General, off by default) places the widths from the picture as soon as they're made.
- **Mirror** a width, or all of them (M), copying one side onto the other. The sides are named for the animal (its left and right, seen from above or below). Mirrored widths count in Metrics and are marked: in the tab, on the picture, and as `mirrored_onto` in the widths CSV.
- **Project › Current and Saved:** this project, and every project on this computer (the open one marked).
- **The program's name and version** at the top right, leading to About; **About** starts with the file paths, now with the projects folder and the log file.
- **A log file** (Settings folder › logs › log.txt, the last few MB): start-up details, what was done, refusals, errors with their tracebacks, crashes, and errors in the page. No file contents or annotations go in it.
- Fixed: on a whale lying on its side, wording of mirrored sides.

## 0.12.3 — 2026-12-29

- **Lossless frames while measuring.** On Body Condition and Calibration, paused frames now come as lossless PNG at full resolution (every pixel as decoded from the original) instead of JPEG. Elsewhere they stay JPEG, which is quicker to step through. Settings › General › **Lossless frames while measuring** turns it off (on by default), and both tabs say which is in use. The frames kept in memory for stepping are now limited to 150 MB, as a 4K PNG can be about 20 MB.

## 0.12.2 — 2026-12-29

- **The Inspire 2's scale follows the video mode.** The X5S uses the whole width of its sensor for video at up to 30 fps, and the central 72.7% at 48–60 fps. The profile assumed 72.7% for all video (it had been checked on a 1080p 59.94 fps flight), so 4K 29.97 fps clips measured about 27% short (a 4.1 ft rod read 2.9 ft). The share of width is now chosen for each clip by its frame rate. Setup › Camera shows which, and a value typed there still applies to the whole flight; leave it empty to go by frame rate. Changing one lens value no longer fixes the others for the flight.
- **A warning when calibration is off:** if a flight's calibration objects measure more than 5% from their known length on average, Setup › Flight and Annotate › Calibration say so, and the measurement is shown in red. The calibration check in Setup › Camera works again (it never found the measurements).
- **Playback copies are made in the background** as soon as a flight is opened (the clip on screen first, then the rest), so Play is usually ready when wanted. Play says Waiting or how far it has got. They are made about 25% faster, use half the processor so stepping stays quick, and are lighter for the browser to play.
- **Smoother playback with picture adjustments:** midtones (gamma) and sharpening took about 35 ms a frame to draw and dropped frames; they now show on paused frames only, and brightness, contrast, saturation, hue and invert still show while playing.

## 0.12.1 — 2026-12-29

- **Body condition, in a new order** (Annotate › **Body Condition**, which was Measure). **New measurement** (W) starts with the **landmarks**, now including the **rostrum tip** and **fluke notch** (keys 1–8). The **midline** is then made from them: a smooth curve from the rostrum tip to the fluke notch through the blowholes and peduncle, with a point every 10% of the length to drag onto the middle of the back. It passes through every point (a spline, which replaces the Bézier curve and the setting for it). Moving a landmark it runs through moves it too.
- **Widths** start shown 2 m across and dashed, until their ends are placed. **Find edges** is no longer used by itself: it's there to ask for.
- **Grades:** each grade can be opened to show what 1, 2 and 3 mean.
- **No results while measuring.** Body condition results are only in Metrics, and only for **complete** measurements (a midline and every grade); Metrics says how many were left out. The tab shows each measurement's progress instead. **Lying** is set on the measurement, once it's made.
- **Calibration** has its own tab (Annotate › **Calibration**, key C). Head length and other named lines are no longer made (any already made are still read).
- **An Export tab** holds everything that leaves the program: the detailed export (Export…), each table as CSV, and the frame table. It left Setup › Flight, the Data tables and Metrics.
- **No opening screen.** With no project open, the window shows the Project tab to open or create one.
- **A flight's clips can be fixed:** take a clip out (× in Setup › Flight), **Look for clips again** (reads the flight's folder again, adding videos that are in no flight and reading changed ones again), and **Match again** in Setup › Sync. Finding flights marks a clip hours away from the rest of its folder.
- **Maps:** the 2D coastline is right at world scale (land crossing the 180° meridian was drawn across the map, and Antarctica closed with a line); a **Survey** button zooms to the whole flight; the heading label is gone (the arrow stays).
- **Hidden means hidden:** with annotations hidden (L), nothing is drawn but the measurement being worked on; a step picked earlier no longer stays on the frame after moving on.

## 0.12.0 — 2026-12-28

- **Projects are kept in Lookdown's own folder**, as in Spyhop: a new project needs only a name and the data folder. Everything made while working is in the project's folder: `project.json`, annotations, exports, and a `cache/` folder (what was read from the data folder, and the picture's movement for matching logs, which used to be kept per computer). Playback copies stay on each computer.
- **Where the data folder is is kept on each computer**, not in the project, so it can be another drive letter or name on each.
- **A Project tab**, first in the Tools pane: this project's name, data folder and flights (click one to open it), **Find flights…**, **Show project folder**, the other projects, **New project** and **Open from another folder…**. The last project opens at start. The opening screen is only shown when no project is open, and shows the same list. *Add flights* and *Close project* left the bar.
- **Find flights** is rebuilt for many flights: a table grouped by day with a tick box each, **Tick all**, **Tick none**, a day's tick box, Shift-click for a range, a filter, **Ignore ticked** for folders not to offer again (remembered by the project; **Show ignored** brings them back), **Choose…** to look in one folder, and progress while it reads. Name, platform, logs and local time can be changed for each flight there. Only logs within a day of a flight are offered for it.
- **Flight names have to be different**, in a project and among new flights; suggested names never repeat one.
- **Big projects stay quick.** A flight is worked out (clocks, heights) when it is first opened, not every flight when the project opens, and it is kept until its own record changes. With 25–30 flights, a change went from about 1.5 s to under 0.1 s, adding 30 flights from 2.4 s to 0.1 s, and a project opens in about 0.2 s whatever its size.
- Projects from 0.11 open with **Open from another folder…**; their data folder is moved to this computer's settings.

## 0.11.4 — 2026-12-28

- **Follows can be reopened.** An ended follow has **Reopen follow** (takes the end away, so Enter goes on past it) and **Move end here**. An end can't be moved back past steps already marked. Both can be undone.
- **Choose a flight's log and lidar log** in Setup › Sync. Every log in the data folder is offered, those overlapping the flight's clips first. Changing the log clears the match to the picture's movement and the nudge, which were worked out against the old one.
- **Better matching of clips to logs and time zones.** Half-hour zones (UTC−3:30, −2:30) could slide clips into another flight's log. Each log and zone is now judged, in order, by whether the drone's GPS in the SRT agrees with the log, whether the zone is likely (the log's own, the zone of the day's other flights, or a whole hour), and how much of the clips the log covers. A doubtful match is marked **Check** with the reason, when adding flights and in Setup › Sync.
- **Finding flights is faster.** What each file holds is remembered in the project (`cache/files.json`) by its name, size and date, so a later search reads only new or changed files, several at a time, and says how far it has got.

## 0.11.3 — 2026-12-28

- **Follow:** "2 Body parts seen" is now **2 Position**, with **4 Approximate**: roughly where the animal is when it's far off or no part can be made out. It gives the step a position (flagged *approximate position*), used last, after blowholes, rostrum tip and fluke notch, and never for speed or the off-track check. Other named points move to key **5**. The steps CSV has approximate_x and approximate_y.
- **Follow points by state** on both maps and the timeline's Track row: orange above water, dark blue below (the same colors as the state buttons and the Follow row, which change to match). An approximate position is a hollow dot on the 2D map.
- **Maps:** the flight path is a thin line, without clips picked out. Start and end keep their dots, without the words.
- **Blows in 3D** are plumes: a cone with its point on the sea and its wide end up, darker and outlined so they show against the water.
- **Playback runs on into the next clip** at the end of one, instead of stopping.

## 0.11.2 — 2026-12-28

- **3D map controls** on the view: turn, tilt, pan and zoom buttons, **⌂** for the whole flight and **⊙** to look straight down (the mouse still works as before).
- **North up or Heading up** (or Free) on the 3D map. Heading up turns the view with the drone's heading; with **Follow drone** it watches from behind the drone, looking where the camera looks. Tilting and zooming still work; turning goes back to Free.
- **Layers** on the 3D map: flight path, altitude lines, start and end, camera view, annotations, grid and coastline, each on or off, remembered on each computer.
- **Bigger marks** in 3D, and they keep their size on screen at any zoom.
- **Start and end** of the flight log are marked on both maps.
- **The camera's view shows while the video plays**, on both maps, worked out in the browser from the flight log up to ten times a second (it matches the paused view to within centimeters). The flight series now carries the camera's roll for this.

## 0.11.1 — 2026-12-28

- **3D map:** fixes for a blank 3D view. The view is now drawn on an opaque canvas whose picture is kept, which some Macs need. It says **Loading the 3D view…** while it starts, and if it can't draw, it says why on the view (with the graphics hardware it found) instead of staying blank. If the graphics card drops the view, it is drawn again when it comes back. A flight log with no positions says so.

## 0.11.0 — 2026-12-28

- **The map in 3D:** the **3D** button in the map pane shows the flight in three dimensions, for checking geometry: the drone's path at its height (this clip's part thicker), lines straight down to the sea, the drone now, rays from it through the corners of the frame, and the part of the frame that reaches the water (stopping at the horizon). Follow steps, headings, behaviors and measurements lie on a flat sea with a grid and the offline coastline. Drag to turn, right-drag to move, scroll to zoom; a compass shows north. **Whole flight** goes back to the overview; **Follow drone** keeps close behind the drone. Hover the track to see the time and height there, click it to go there, and click a mark to open it. Heights are true to scale. Distances are best judged on the 2D map, which the button goes back to. It works offline (three.js is included) and is remembered on each computer.

## 0.10.1 — 2026-12-28

- **Folders remembered:** a new project offers the data folder and project folder used last on this computer.
- **Follow:** **]** and **[** (or Page Down and Page Up; with Shift, 10 at a time) page through the steps without changing them; **Home** and **End** go to the first step and the last marked. Enter still saves and goes on. ▶ and ◀ do the same in the panel.
- **Measure:** a list of the animal's measurements (and calibration objects), in time order, to go to and select each; those on the frame on screen are marked.
- **Orientation** (back, right side, left side, belly up), chosen before measuring and kept with each measurement (in the export too).
- **1 Midline** no longer starts redrawing: it shows the midline, with **Smooth curve through the points** and a **Redraw midline** button.
- **Widths** show and can be dragged only on **3 Widths**, so they stay out of the way of the landmarks.
- **Landmark keys** on **2 Landmarks:** 1 blowholes, 2 left eye, 3 right eye, 4 peduncle, 5 right fluke tip, 6 left fluke tip.
- **Skipping widths:** a small × beside each width on the picture skips it (the × of a skipped width brings it back), and the widths table no longer jumps back when one is skipped.
- Each side's width on the picture is in the chosen units.
- **Body volume** needs at least 3 widths measured from 20% to 70% of the length (both settable in Settings › Annotations).
- **Grades count only where they bear:** averages leave out a measure only when a poor grade bears on it. By default length counts A B D E F, widths and body condition all seven, landmark distances A C D E (settable in Settings › Annotations). A poorly seen outline (G) no longer leaves out a good length or landmarks. Metrics says how many were used for each; the export has the worst grade for each and whether each counted.

## 0.10.0 — 2026-12-28

Annotating in two tabs, Follow and Measure, and a detailed export. Annotations made with 0.9 can't be carried over: each flight's old annotations file is kept beside the new one as `<flight>.before-0.10.json`.

- **Annotate › Follow.** No set order: at each step, mark what can be seen, each with its own key and button. **A Z V** state (carried on from the step before); **1 2 3** rostrum tip, blowholes, fluke notch; **4** other points with a name of their own, offered again so they can be followed; **H** one heading line down the midline, drawn from the head end; behaviors at their own frame (**B** blow, **F** flukes out, **M** mouth open, **P** flipper slap, **X** head push, **O** other, named), each belonging to the nearest step; a note. Anything not marked counts as not seen. **Enter** saves and goes on; nothing goes on by itself. Confidence is gone.
- **Every mark on its own:** click a mark to select it; drag to move it, Delete removes just it, or remove it in the panel.
- **Annotating only within a follow or a measurement:** the loose point, line and event tools are gone. Tail beats, surfacing and dive events are gone too: surfacings and dives come from the states.
- **Follow metrics:** time above, below and out of view; behaviors as counts and rates per minute of follow and per minute in view; surfacings and dives as runs of steps (incomplete where they touch the follow's ends or a step out of view). A step's position is its blowholes, else rostrum tip, else fluke notch, and speeds only join steps that marked the same part.
- **Annotate › Measure,** of an animal or a calibration object. **Body condition** (W): the midline from rostrum tip to fluke notch (a smooth Bezier curve if wanted), then landmarks (blowholes, eye callosities, narrowest peduncle, fluke tips), then widths every 5% (adjustable), skippable, then the seven quality grades of Christiansen et al. (2018). **Head length** (K, rostrum tip to blowholes), **other** named measurements (E), and **calibration objects** (C): a rod (1.24 m), a vessel's beam, an object on deck, or others with known lengths.
- **Body condition metrics** as CollatriX works them out: body volume (circular or elliptical frustums), surface area and body area index (parabola or trapezoids), with methods and ranges in Settings › Annotations. Averages per animal leave out measurements graded 3 (adjustable).
- **On the picture:** points are open rings with a dot at the exact pixel; calibration objects are plain segments; each width shows its total and each side's distance from the midline.
- **Export** (Metrics): a folder of follows, steps, every step point, behaviors and state runs, and measurements with every point in pixels and on the water, widths, landmarks, body condition and grades, per-animal averages and calibration errors; for each measurement the frame at full resolution with camera height, focal length, pixel size and pointing in EXIF and XMP (drone-dji names), a JSON file beside it, and an annotated copy.
- The timeline's whale lane rows are Follow, Track, Behaviors and Measurements; calibration objects have a lane of their own.

## 0.9.0 — 2026-12-27

Control over what the video shows, a better picture, and more quality flags.

- **Layers ▾** above the video, like the map's layer menu: points and lines, widths, events, follow steps, track and labels, each on or off for a paused frame and for playback. **L** shows or hides everything. Follow steps now show during playback like other annotations (for about half a second after they were marked), and the track's reach (was "Track on video" in Settings) is set here. Anything picked on the map, in a table or on the timeline is shown even when its layer is hidden, until Esc or another pick.
- **Picture ▾**: brightness, contrast, saturation, hue, gamma, sharpen and invert, remembered on each computer. Only the display changes.
- **Heading of a Body length** now points to the rostrum, its first point, on the video, the map and in exports. Lines drawn from the head (those starting at the follow's head point) are treated this way; Measure and Head heading still point to their second end.
- **Map ruler:** Measure on the map, for distances and bearings.
- **Whale lanes:** rows are now Follow, Track, Events (blows and every other event) and Measurements.
- **New step flags:** *camera tilting* (pitch changing faster than 10°/s) and *camera turning* now look at the 1.5 s before each step as well as the moment itself, since a sudden gimbal move just before can still throw the position off; *off track by X m* marks a position well off the midpoint of the steps either side: more than 5 times the follow’s typical step-to-step scatter, and at least 1 m (only the worst of three neighboring steps, since one bad position moves its neighbors’ midpoints too). The steps CSV has camera_turn_dps, camera_tilt_dps and off_track_m.
- The drawing of a line shows its length as you go.

## 0.8.0 — 2026-12-26

Measuring bodies, and some renames.

- **Multi-point lines** for a curved body. **Body length** (W, was Body axis) now runs from the rostrum tip through as many points down the midline as you click to the fluke notch; **Enter**, or a click on the last point, finishes it. Its length follows the curve, and the straight-line length is kept too. **Measure** can bend as well. Any line can be made multi-point in Settings › Annotations.
- **Widths along a length:** a Body length gets widths every 10% of its length (10% to 90%), each a line across the body with a handle at each edge. The edges are found in the picture: the biggest change in brightness out to about 3 m (10 ft) on each side. Found handles are yellow, so they can be checked. Drag a handle to the edge; select a width and press **X** (or Skip) when its edge can't be seen. **Find edges** finds them again for widths not placed by hand. The number of divisions (10 means every 10%) is set per line in Settings › Annotations, and finding edges can be turned off in the Annotate tab.
- **Measurements table:** each width is a row under its length (Body length, width at 30%: 1.42 m, 11.2% of length). The measurements CSV has a row for each width too, and so does All.
- **Metrics** has a Measurements section: each kind of length averaged per animal (mean, spread, CV), the error against a known length such as the calibration rod, and the mean width at each station, in meters and as a share of length.
- **Calibration object length** is in Settings › General (1.24 m unless changed).
- **Step** replaces Interval everywhere; **All** replaces Log. CSVs: steps.csv and all.csv.
- **Follows table:** speed is gone (it's in Metrics), and the analyst is shown.
- Projects from 0.7 are changed over when opened: Body axis becomes a multi-point Body length (rostrum to fluke notch) with widths every 10%, and Measure becomes multi-point.

## 0.7.0 — 2026-12-25

Follows, and the Data tab in four tables.

- **Bouts are now follows**, and their steps are **intervals**. A follow is while the drone has an animal in view. Each follow has a short name: the animal and its number (A1, A2, B1…). Projects from 0.6 are changed over when opened.
- **What's marked at each interval:** the **blowholes** (the position), then the **rostrum tip** (the heading, from blowholes to rostrum). **X** skips the point asked for when it can't be seen. **H** draws a heading line down the midline (back end, then front end), as an extra: when both are there, the more precise of the two gives the heading, and the interval says which. It goes on to the next interval after the rostrum when the blowholes were marked, and after a midline line.
- **Length check:** each interval's blowholes-to-rostrum distance is compared with the median for the same animal and state (above or below water). More than 15% off is flagged; the tolerance is in Settings › Annotations. Metrics gives the median and spread (CV) above and below water.
- **Data tab:** **Follows** (every interval, with its follow), **Events** (starts and ends, retimed with ⇤), **Measurements** (points and lines drawn outside follows), and **Log** (everything in one list, in time order, read only). Each has its own CSV, plus a follows summary CSV. A click on the timeline or the map opens the right table with the row selected.
- **Whale lanes:** each animal's lane on the timeline has rows: its follows (with the above/below strip), its **track** (an arrow along the heading at each interval, a dot for a position with no heading, an × where both points were skipped), and one row per kind of event. Click any of them to go there. Zoomed out, the track shows as many arrows as fit. **Show ▾** can hide an animal's event rows.
- Settings › Annotations has the follow settings: position point, head point, heading line, surface reference, and the length check.

## 0.6.1 — 2026-12-24

Fixes from the first real bout.

- **Units** (Settings › General): speed in m/s, km/h, mph or knots; altitude in m or ft; distance in m, cm, ft or yd; positions in decimal degrees, degrees and decimal minutes, or degrees, minutes and seconds; time of day in UTC or local. Times always say which zone they are in, and exports stay in UTC and SI units.
- **One Data table:** annotations, event starts and ends, and bout steps together, in time order. **Show** picks everything, bout steps, all events, points and lines, or one kind.
- **Headings from bouts** show on the timeline (a *Whale heading* feed, one color per animal, and a *Swim speed* feed, off at first), on the map (an arrow along the heading at each step, on a track per animal), and as the animal's current heading arrow.
- **Blow is a moment** (the start of the blow), not a span. Projects from 0.6.0 are changed over when opened; blow duration is gone from Metrics.
- Fixed: choosing Above water, Below water or Out of view (and confidence, and skip) didn't show as chosen until later.
- Fixed: pressing the frame-step keys or buttons quickly could jump to the start of the clip. Quick presses now add up, so they move as far as you pressed.
- **Swim speed** uses the furthest positions within 2.5 s either side of each step, so steps next to a skipped position still get a speed. On the test bout, 15 steps had a speed before and many more now.
- Events within half a step of a bout's start or end count as in the bout (a blow on the frame just before the first step was left out). An open bout runs a step past its last step.

## 0.6.0 — 2026-12-24

Bouts and metrics.

- **Bouts** (Annotate tab): while one animal is in view, **Start bout here** and the program steps through it on a regular UTC grid (every 1 s by default; 0.5, 2 or 5 s possible). At each step:
  - **state**: A above water, Z below water, V out of view (judged by the blowholes; it carries over from the step before)
  - **position**: one click on the center of the blowholes, or X to skip it for that step (the step keeps a placeholder saying so)
  - **heading**: the longest straight line down the midline, back end then front end
  - **confidence** (G good, Y fair, R poor) and a **note** (N)
  - Enter goes on, Backspace goes back, Delete clears the step. After the heading line it goes on by itself. Frame steps are fine: a step is saved at the frame on screen. **End bout here** marks where the animal leaves view.
  - The step before is drawn faintly, carried into this frame through the logs, and other animals' steps are shown faintly with their labels.
- **Events for availability and behavior:** Surfacing (a span you mark from the first roll to the last), Flukes out and Other part out (spans), Tail beat (marked when the flukes are closest to the surface), with Blow as before. New projects get these; older ones can add them in Settings › Annotations (**Add them**).
- **Data** (was Annotations): annotations and events as before, or **Bout steps**, one row per step with its state, position uncertainty, heading, speed, confidence, flags and note. Click a step to open it.
- **Metrics** tab: per bout, swim speed (all, above and below water), net speed, turning rate, blows and blows per minute of bout, blow duration, time above water and rolls, surfacings (rolls, time above water and blows each, and whether the bout cut into it), flukes out, other parts out, and tail beat frequency. Exports: bouts, steps, surfacings and events CSV.
- **Quality flags** on every step: oblique view, near the edge of the frame, drone moving or turning, short heading line, fair or poor confidence, position skipped. Every position has an estimated uncertainty (GPS, height, heading, tilt, click, timing), and every heading one too.
- **Where each annotation came from:** annotations and steps carry a source (manual for now) and a confidence. A plug-in point for suggestions (dead reckoning, detectors) is in place, with none installed; suggestions would be shown hollow and accepted with Enter, and recorded as accepted or corrected.
- **Timeline:** drag across a stretch to zoom to it; the playhead goes to its start. Double-click shows the whole flight. Dragging along the time axis at the top scrubs. Each animal's lane shows its bouts (dashed) and its state at each step (a strip along the bottom).
- **Map:** bout positions are drawn as a track for each animal.
- Bout settings (which body part is the position, which line is the heading, and what says above or below water) are in Settings › Annotations.

## 0.5.0 — 2026-12-23

A reorganized Tools pane, editable event times, and a heading fix for the Inspire 2. (Movement measures move to 0.6.)

- **Heading fix (Inspire 2):** AirData's gimbal heading for the Inspire 2 is already true, not magnetic. The program was taking 17° off it, which is why the drone on the map pointed about 20° left of its track. On 64 straight legs of the July 4 flight the log's heading ran 1.4° from the GPS track. Every 1P heading, Guide line and annotated bearing moves by about +17°.
- **Heading check** (Setup › Camera): on the flight's straight, steady legs, the log's heading is compared with the GPS track, and it says whether the heading looks true or magnetic, and whether that matches how it is treated. The Mavic 3's comes out magnetic, as it is treated.
- **Tools pane tabs:** Setup (Flight, Sync, Camera), Annotate, Annotations, Settings (General, Shortcuts, Annotations), About.
- **Annotations** is now a tab of the Tools pane, and the Timeline pane holds only the timeline. Clicking an annotation on the map or the timeline opens the table with its row selected.
- **Event starts and ends** are rows of their own in the table. **⇤** on a row moves that start or end (or a moment event) to the frame on screen, and the duration follows. An end before its start is refused.
- **Height:** launch height and the method are back in Setup › Flight. The Altitude tab and its plot are gone; the timeline's Height feed shows it.
- **Fit panes automatically** (Settings › General): after a change to the window, the panes or the clip, the panes are fitted to the video. After you drag the timeline's height, it keeps that height and changes the width instead.
- **Settings › Shortcuts** lists every key; **Settings › Annotations** holds the definitions (names, keys, colors), which were at the bottom of the Annotate tab.
- **About:** *Environment* (with the computer first) and *File Paths*, where each path opens in Finder or Explorer.

## 0.4.0 — 2026-12-23

Timing the log by the picture, an Altitude tab, and faster moving around.

- **Match the log to the picture's movement** (Sync tab). When the camera turns, the picture slides; this lines those slides up with the turns in the flight log, to about 0.1 s. It reads each clip once (a minute or two each, kept on this computer) and needs some turning in flight. It ranks above the lidar match, and below the SRT match, which it checks. On the 1B test flight it agreed with the SRT match to 0.02 s. On the 1P (Inspire) flight it moves the log about 1.1 s from where the lidar put it, which is why the Guides were off during turns.
- **Sync notes:** the Sync tab says when the picture's movement agrees or disagrees with the sync in use, and when the lidar box's timestamps look early or late.
- **Altitude** tab: launch height (in feet or meters), the method (automatic, barometer corrected by lidar, or barometer plus launch height), and a plot of the whole flight's height by each method. Click the plot to go there. It replaces the height section of the Flight tab.
- **Timeline zoom:** scroll on the timeline to zoom (Shift+scroll moves along it), or use − + and **Whole flight** in its header. Zoomed in, it pages along to keep the current moment in sight.
- **Timeline annotations:** hover over one to see what it is, its value, time and who made it; click it to go to its exact frame, selected, so it shows on the picture.
- **Annotations show while playing**, each for 0.6 s after its frame, fading.
- **Moving through clips:** ← → (and frame steps) past the end of a clip go on into the next clip of the flight, and back.
- **Bigger jumps:** ⌘ (Ctrl on Windows) + ← → moves 10 s, and ⌘/Ctrl + Shift + ← → 30 s, landing on whole UTC seconds. The « » buttons now jump 10 s.
- **Annotator required:** annotating needs a name in Settings. Choosing a tool without one goes to Settings and says so; the server refuses too.
- **Follow drone** in the map's header keeps the drone in the middle of the map. Dragging the map turns it off.
- **Settings** and **About** tabs are written out.
- Fixed: **Show ▾** on the timeline opened its menu out of sight.

## 0.3.0 — 2026-12-23

A tidier layout. (Movement measures move to 0.4.)

- **Panes** each have a header with buttons to minimize (–), maximize (□) and open in their own window (⧉), for a second screen. Minimized panes wait as chips in the top bar. A pane in its own window follows the main one: the same flight, clip, frame and annotations, either way round. **↩ Back to main window** returns it.
- **⤢ Fit panes** resizes the panes so the video fills its pane, with no black margins.
- **Details** under the video can be hidden.
- The layout, the timeline's choices and where each separate window was are **remembered on each computer**, in its settings file.
- **Timeline:** **Show ▾** chooses which feeds to show (clips, each animal, height, camera pitch, heading, drone speed). The ones shown share the height.
- **One look for annotations everywhere:** ● point, ▲ line (an arrow toward its second end), ◆ moment, ■ span (a bar on the timeline), in each definition's color, on the video, timeline, map, tool buttons and table.
- **Map:** heading and body-axis lines are drawn with an arrow along their bearing, and each animal's latest heading near the current moment is a large arrow with its bearing.
- **Settings** tab (⚙): annotator, step size for ← →, how far the track on the video reaches, map background, timeline feeds, layout, and the playback copies (with their size, and a button to delete them).
- **About** tab (ⓘ): version, license, the keys, what the program is built with, and where it keeps things.
- The zoom buttons sit on the picture, and the UTC time is shown beside the playback controls.

## 0.2.0 — 2026-12-22

Annotating.

- **Points** for body parts, **lines** from one part to another (head heading: blowholes to rostrum tip; body axis: fluke notch to rostrum tip), and **events**, either a moment (fluke stroke, dive) or a span with a start and an end (blow, at surface, mouth open). An event can also be placed where it happened.
- **Animals:** each flight has its own labels (A, B, …) with an optional catalog ID. Annotations belong to the animal chosen.
- Each annotation shows its **position, true bearing and length on the ground**, worked out from the logs. Correcting a clock, height or heading corrects every annotation.
- **Tracks:** the same animal's positions from 15 s either side are drawn on the frame, carried into it through the logs, and on the map as a line per animal and body part.
- **Calibration:** a line with a known length shows how far off each measurement is. The Camera tab sums them up. The calibration rod is set to 1.24 m.
- **Definitions:** names, keys and colors of body parts, lines and events can be changed for the project. One still in use can't be removed.
- **Annotations table** below the picture (click a row to go there) and **Annotations CSV** export, one row per annotation with UTC, local time, pixels, positions, bearing, length and duration.
- **Editing:** drag a point to move it, Delete removes the selected one, Esc cancels, and Ctrl+Z (⌘Z on a Mac) undoes. Clicking within 10 px of an existing point snaps to it.
- The annotator's name is kept on each computer and saved with every annotation.
- **Add flights** finds a clip's log from its SRT when the video has no creation time.

## 0.1.1 — 2026-12-21

Fixes found with the full test flights.

- **Inspire 2 scale:** its video uses 72.7% of the X5S sensor's width, not all of it. Lengths were 35% too long; the 1.24 m calibration rod now measures 1.22–1.23 m.
- **Add flights** matches a video to its log when the camera's clock is set to local time in any time zone. The Inspire 2 writes local time and labels it UTC.
- A camera clock tens of seconds off is no longer flagged as a misreading. The Inspire 2's was 10 s slow.

## 0.1.0 — 2026-12-21

First version: importing, time sync, viewer and map.

- **Projects** in a folder of their own; imagery and logs are only read. Works when an external drive's name or letter changes.
- **Add flights:** finds videos and logs in a folder and matches them by time.
- **Platforms:** DJI Mavic 3, and DJI Inspire 2 with X5S and Olympus 25 mm. Each is a small file, and so is each log importer.
- **Logs:** AirData CSV (any units), DJI SRT, LidarBox.
- **Time sync:** mark a filmed GPS clock in local time or UTC; the camera's clock carries it to the flight's other clips; the flight log is matched to the SRT or the lidar box's GPS automatically. Every clock shows its uncertainty and source.
- **Height:** barometer plus launch height, or barometer corrected by lidar.
- **Heading** corrected from magnetic to true.
- **Viewer:** the original's frames at full resolution, zoom, stepping by frame or whole UTC second, playback from a small copy, and guides that draw the horizon and the sun's bearing to check the geometry.
- **Map and timeline** of the flight, with the camera's footprint and the position under the pointer.
- **Export:** a frame table with one row per UTC second.
