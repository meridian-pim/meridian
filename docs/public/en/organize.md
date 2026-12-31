# Organize tasks by project

English · [简体中文](../organize.md) · [User guide](README.md)

These steps use the current source build. Check the [release notes](../../release/v1.10.0-rc.1.md) if you run the default Compose image.

## Follow one project across calendars

Open **Tasks → Project directory**. Create a folder called Courses, choose **New project** and select Courses as the parent folder. Name the project Physics and save. You can also create a project at the root.

Create a task called Write lab report in your personal calendar. Pick Physics as the project. Edit a lab event in another calendar and select Physics there too. Filter the calendar by project to see both entries. Each entry keeps its original calendar and access rules.

Use **Project and parent** on a task to change its project or select **No project**. You can also pick a project when you [log time](time.md). Events, tasks and time entries each have one optional project. You can use several tags. Contacts belong to address books.

To move a project or folder, choose **Rename or move** and pick a destination. Choose **Root** to move it out of its folder. Folders can contain folders and projects. Move their contents out before deleting them. For recurring items, check the series prompt before saving a project change.

## Break down a task

Choose **Add subtask** on Write lab report. Type Review measurements and press Enter. Expand the task to see its children. You can add another level and check off each task separately.

To move a subtask, open **Project and parent** on the child. Pick a parent or select **Top-level task**. The picker uses the ordinary tasks already loaded in your list. Check filters and load the target if it is missing. You can set the child’s project separately.

## Quick create

Press C outside a text field or use **New**. Choose a type and check the destination. Alt+1 through Alt+4 select an event, a task, a time entry or a contact, respectively. Separate commands with spaces. These examples use the Chinese date and repeat expressions that the parser recognizes.

```text
/t Write lab report ;明天18:00 !下周五18:30 p1 #study +Physics
/e Lab ;下周一14:00-16:00 /a 15m /r 每周一
/w Review notes ;昨天14:00-15:00 +Physics
/c Sam Lee
```

The task starts tomorrow at 18:00. Check the date shown for next Friday before you save. Use `p1`, `p2` or `p3` for high, medium or low priority. A range sets an event’s start and end or a task’s start and due time. The lab repeats on Mondays with a 15-minute reminder. Time entries require a finished interval.

Use `+` to pick a project for an event, task or time entry. Add tags to events, tasks and contacts with `#`. Type `@` to choose a reference. Pick the intended project if names are ambiguous. Review the detected fields before saving. **Literal text this time** keeps the full line as typed and lets you set fields manually.

With suggestions open, use the arrow keys and Enter to choose one. Press Enter to save or Ctrl+Enter (⌘+Enter on Mac) to keep the panel open for the next item. Open **Full forms** for more options.

## Open a plugin project page

If your plugin offers a project page, select the projects, calendars and record types it may read in plugin settings. Save and open the page. Pick a project to review tasks, events and time entries. Choose whether to include independent time entries. Open the original task or event to edit its dates.

On a board, drag a card or use the status button and confirm the change. Reopening a task resets its progress to zero. If the board is read-only, check the status grant and writable calendar selection. Load the remaining cards before comparing columns. Editing milestones requires its own grant. Available views depend on the plugin.
