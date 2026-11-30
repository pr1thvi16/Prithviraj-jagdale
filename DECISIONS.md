<!-- DRAFT. The brief says to write this yourself and be ready to talk it through. Rewrite every answer in your own words, and fill in 03 from your real chats. Delete this comment. -->
# DECISIONS

## 01 The visit
**Station S04 (Foothills Community Garden).** It is the only station with a fault that is still going on, still getting worse, and cannot be repaired afterwards in software. Its temperature has a warm bias that grows with sunshine, from about 0.2 °C to 5.7 °C by the last day (about 0.16 °C/day), so 62% of its temperature data is excluded from the spring summary. The rain gauge also blocked on 29 March and then dumped 33 mm at once; the volunteer found leaves and a bird nest in the funnel on 2 April, so it will block again.

In the hour: (1) first, look at the radiation shield on the freshly painted post. Check the louvres are not clogged or sealed by paint and that the shield is not touching or reflecting off the post. This is first because the bias starts around the repainting note of 15 March and it is the channel that matters most. (2) Hold a trusted thermometer in the shade next to the shield at midday and compare with the logger. A gap of several degrees in sun that disappears in cloud confirms the heating. (3) Clean the rain funnel and pour a measured cup of water through it to see the gauge tip. (4) Note the date the post was painted.

**Why not S03, the second best?** S03 had 4 spikes and an 80-hour stuck reading, which looks like a loose connection, but it lost about 8% of its temperature (485 of 6048 samples) and the fault has ended on its own. S02 (pressure board swap), S06 (clock) and S07 (wind scale) are fixed by arithmetic with a known factor. S05's humidity fault ended on 11 March, and its wrong position is a sheet error, fixed by editing the sheet. Only a person at S04 can recover future data.

## 02 My least certain call
**S04 temp_c, 7 to 16 March, `keep`, with `exclude` from 17 March.** For an earlier start: a ramp fit puts the start of the drift at 7 March, so if that is right I keep about 10 days of slightly warm daytime data. For a later start: before 17 March the error is no bigger than ordinary day-to-day scatter, and cutting good data is also a cost. The 15 March painting note points at the middle. One fact would settle it: the actual date the post and shield were painted (or a reference thermometer reading showing when the shield started to read high, if the technician can find an old photo or paint date).

## 03 Where the AI was wrong
TODO, write this yourself from your real chats. One or two moments where an AI gave you something plausible but wrong (a threshold, a formula, an explanation, a piece of code). Quote the line briefly and say how you noticed (a test failed, a number looked impossible, a station contradicted it). Do not invent one.

## 04 Next year, 500 stations
**Change:** compare each station with its nearest few neighbours (by distance and height) rather than "all other stations", since weather differs across 500 sites. Rank flags per station by how much usable data they remove and whether they are still active, and show the coordinator at most the top handful, not every flag. Keep the full list in the JSON.
**Drop:** the "extreme but real" keep rows and other keeps in the main output, since nobody will read them, and the maintenance-note matching as a source of evidence, since notes are free text and often wrong.
**Refuse to automate:** sending a technician; changing a station's recorded position or elevation; and cutting a slow drift like S04's backwards to a guessed start date. Those need a human who can look at the station. I would also only auto-apply corrections where GPS or a known unit factor confirms them, and otherwise exclude.

## 05 By hand: when is the sun highest at S04 on 20 March 2025?
S04 is at about 105.15° W (sheet and GPS agree). The sun covers 15° of longitude per hour, so local solar noon is 105.15 / 15 = 7.01 h = 7 h 01 min after 12:00 UTC, i.e. 19:01 UTC. Around the March equinox the real sun runs about 7 to 8 minutes behind the clock average (equation of time about -7.5 min), so noon comes that much later: about **19:08 UTC**. (In local time, MST = UTC-7, that is about 12:08.)
Use here: the daily peak of sunshine (ghi_wm2) should fall within a few minutes of this time at every station. A logger whose sunshine peak is hours off has a wrong clock, which is an independent check on the GPS-based clock offset (S06) and tells me whether to trust a station's timestamps at all.
