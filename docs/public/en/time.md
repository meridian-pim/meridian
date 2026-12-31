# Time tracking

English · [简体中文](../time.md) · [User guide](README.md)

To compare a meeting with the time it actually took, schedule the meeting, then start a timer when it begins.

**Check your version.** [v1.10.0-rc.1](../../release/v1.10.0-rc.1.md) supports basic time records. The two tracks, segmented timers, top bar menu and motion levels below require the current source. [Choose a build](quick-start.md)

Choose a project when logging time. See [device access](credentials.md) for timer handoffs.

## Log your first session

1. Go to **Time → Timeline** (`/app/time`) and click **Today**. On a wide screen, read **Planned** on the left and **Actual** on the right. On a phone, use the shared date and time scale to compare the tracks.
2. Open an event or task and choose **Start timer** to keep a link to it. Check the description and start. For an independent timer, choose **New time record**, enter `Draft weekly report #work`, leave **Still running** checked and **Save**. Overlapping times alone never create a link.
3. Open the timer in the top bar and click **Pause**. This closes the current segment. Even after reloading, you can find it under **Paused timers**. **Resume** starts a new segment now with the same description, tags and link. Click **Finish** when done. Finishing while paused adds no segment.

Start at 09:00, pause at 09:20, resume at 09:35 and finish at 10:00. The actual track shows a 15-minute gap and 45 minutes of work. Select the plan to see linked segments or select a segment to see its source. A series link alone cannot identify a specific occurrence.

## Work on more than one thing

- Choose **Start in parallel** to keep another timer running. To hand off, use **Switch to** on a running timer and enter a description, or **Switch here** on a previous record. When prompted, choose which timer to stop. Only that timer ends. Its replacement starts at the same instant.
- With several timers running, the top bar shows the primary timer and a count. **Make primary** changes the display while the others keep running. Choose **Focus mode** from the menu, then **Exit focus mode** to return. Leaving focus mode keeps the timer running.
- Use **Start again** on a finished record to preserve the original times. Use **Resume** for a paused record.

## Fix a late stop or split a record

- On a running timer, use **Stop earlier** and pick a preset such as ten minutes ago or enter a time. Use **Correct start** if you started too late or too early. Check the date as well as the time. The stop must be after the start and no later than now.
- Open a finished, unpaused segment on the actual track and choose **Split**. Pick a point strictly between its endpoints. The two pieces meet there and keep the same combined duration. Edit their descriptions separately. Editing a time record leaves the original event intact.
- Confirm time changes with **Apply**. If the state has changed, refresh and check the records before trying the action again.

## Review a date range

Choose a day, week, month or custom range. Both tracks move together. Tap the text card for a short entry to read its times. Close the details or press Esc to return to the range summary. On small screens, use **Range overview**. Open **Report** for totals by tag or linked item. Only time inside the range counts. Parallel timers count separately, so their total can exceed elapsed wall time.

In **Settings → Appearance → Interface motion**, choose **None**, **Balanced** (default) or **Expressive**. The choice stays in this browser. The system’s reduced motion preference takes priority.
