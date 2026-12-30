# TicketProfiler

<p align="center">
  <img src="docs/flags/gb.svg" height="13" alt=""> <b>English</b> ·
  <img src="docs/flags/de.svg" height="13" alt=""> <a href="README.de.md">Deutsch</a>
</p>

---

[![Stars](https://img.shields.io/github/stars/michaelblaess/ticketprofiler-tui?logo=github&logoColor=white&color=fbbf24)](https://github.com/michaelblaess/ticketprofiler-tui/stargazers)
[![Forks](https://img.shields.io/github/forks/michaelblaess/ticketprofiler-tui?logo=github&logoColor=white&color=34d399)](https://github.com/michaelblaess/ticketprofiler-tui/network/members)
[![Issues](https://img.shields.io/github/issues/michaelblaess/ticketprofiler-tui?logo=github&logoColor=white&color=f87171)](https://github.com/michaelblaess/ticketprofiler-tui/issues)
[![Pull Requests](https://img.shields.io/github/issues-pr/michaelblaess/ticketprofiler-tui?logo=github&logoColor=white&color=a78bfa)](https://github.com/michaelblaess/ticketprofiler-tui/pulls)

[![Last Commit](https://img.shields.io/github/last-commit/michaelblaess/ticketprofiler-tui?logo=git&logoColor=white&color=3b82f6)](https://github.com/michaelblaess/ticketprofiler-tui/commits/main)
[![License](https://img.shields.io/badge/license-Apache_2.0-3b82f6)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12+-3b82f6?logo=python&logoColor=white)](https://www.python.org/)

**Ticket insights and timesheets for Jira.** A terminal application (TUI) that shows your tickets, their history and your worklogs — including manual time entry for hours that are not booked in Jira.

<p align="center">
  <img src="docs/images/teaser.png" width="70%" alt="ticketprofiler-tui">
</p>

> **TicketProfiler was called jira-timesheet until version 1.29.** Settings, cache and manual entries are
> copied from `~/.jira-timesheet` on first start, the old folder stays as a backup.
> It still contains the token in plain text - delete it once everything works.

> **Disclaimer:** This project is **not** developed, supported, or authorized by Atlassian. "Jira" and "Atlassian" are registered trademarks of [Atlassian Corporation](https://www.atlassian.com/). This tool uses the public Jira REST API and is not affiliated with Atlassian.

## Screenshots

The interface ships with retro themes. Every view is shown below across a range of them.

### List view

<p align="center">
  <img src="docs/screenshots/01-main-beastie.png" width="32%" alt="List view (Beastie)">
  <img src="docs/screenshots/01-main-bebox.png" width="32%" alt="List view (BeBox)">
  <img src="docs/screenshots/01-main-classic-terminal.png" width="32%" alt="List view (Classic Terminal)">
  <img src="docs/screenshots/01-main-corleone.png" width="32%" alt="List view (Corleone)">
  <img src="docs/screenshots/01-main-gemstone.png" width="32%" alt="List view (Gemstone)">
  <img src="docs/screenshots/01-main-metropolis.png" width="32%" alt="List view (Metropolis)">
  <img src="docs/screenshots/01-main-miami.png" width="32%" alt="List view (Miami)">
</p>

### Month view

<p align="center">
  <img src="docs/screenshots/02-month-view-beastie.png" width="32%" alt="Month view (Beastie)">
  <img src="docs/screenshots/02-month-view-bebox.png" width="32%" alt="Month view (BeBox)">
  <img src="docs/screenshots/02-month-view-classic-terminal.png" width="32%" alt="Month view (Classic Terminal)">
  <img src="docs/screenshots/02-month-view-corleone.png" width="32%" alt="Month view (Corleone)">
  <img src="docs/screenshots/02-month-view-gemstone.png" width="32%" alt="Month view (Gemstone)">
  <img src="docs/screenshots/02-month-view-metropolis.png" width="32%" alt="Month view (Metropolis)">
  <img src="docs/screenshots/02-month-view-miami.png" width="32%" alt="Month view (Miami)">
</p>

### Year view with projection

<p align="center">
  <img src="docs/screenshots/03-year-view-beastie.png" width="32%" alt="Year view (Beastie)">
  <img src="docs/screenshots/03-year-view-bebox.png" width="32%" alt="Year view (BeBox)">
  <img src="docs/screenshots/03-year-view-classic-terminal.png" width="32%" alt="Year view (Classic Terminal)">
  <img src="docs/screenshots/03-year-view-corleone.png" width="32%" alt="Year view (Corleone)">
  <img src="docs/screenshots/03-year-view-gemstone.png" width="32%" alt="Year view (Gemstone)">
  <img src="docs/screenshots/03-year-view-metropolis.png" width="32%" alt="Year view (Metropolis)">
  <img src="docs/screenshots/03-year-view-miami.png" width="32%" alt="Year view (Miami)">
</p>

### Ticket details

<p align="center">
  <img src="docs/screenshots/04-details-beastie.png" width="32%" alt="Ticket details (Beastie)">
  <img src="docs/screenshots/04-details-bebox.png" width="32%" alt="Ticket details (BeBox)">
  <img src="docs/screenshots/04-details-classic-terminal.png" width="32%" alt="Ticket details (Classic Terminal)">
  <img src="docs/screenshots/04-details-metropolis.png" width="32%" alt="Ticket details (Metropolis)">
</p>

### Settings

<p align="center">
  <img src="docs/screenshots/05-settings-beastie.png" width="32%" alt="Settings - language (Beastie)">
  <img src="docs/screenshots/05-settings-classic-terminal.png" width="32%" alt="Settings - language (Classic Terminal)">
  <img src="docs/screenshots/05-settings-corleone.png" width="32%" alt="Settings - language (Corleone)">
  <img src="docs/screenshots/05-settings-gemstone-1.png" width="32%" alt="Settings - language (Gemstone)">
  <img src="docs/screenshots/05-settings-gemstone-2.png" width="32%" alt="Settings - calculation (Gemstone)">
  <img src="docs/screenshots/05-settings-metropolis.png" width="32%" alt="Settings - calculation (Metropolis)">
  <img src="docs/screenshots/05-settings-metropolis-02.png" width="32%" alt="Settings - export (Metropolis)">
  <img src="docs/screenshots/05-settings-metropolis-03.png" width="32%" alt="Settings - Jira (Metropolis)">
</p>

### Info

<p align="center">
  <img src="docs/screenshots/06-info-beastie.png" width="32%" alt="Info dialog (Beastie)">
  <img src="docs/screenshots/06-info-bebox.png" width="32%" alt="Info dialog (BeBox)">
  <img src="docs/screenshots/06-info-metropolis.png" width="32%" alt="Info dialog (Metropolis)">
</p>

## Features

- **Jira Cloud & Data Center** — Worklogs via REST API; Jira Cloud (v3, basic auth with API token) by default, with a toggle for legacy Jira Server/Data Center (v2, bearer token)
- **Budget field auto-detect** — Find the budget custom field automatically on Jira Cloud (no manual ID lookup)
- **List view** — Tabular with calendar week, weekday, day groups, target/actual hours
- **Search / filter** — Live filter by ticket ID or description (`/` to focus, history with dropdown)
- **Resizable columns** — Drag the divider in the column header; double-click resets it, widths are persisted. Otherwise the description column fills the remaining width automatically
- **Fill gaps quickly** - `N` jumps to the next working day without a booking, `Enter` records time there. A manual entry can cover several working days at once or be duplicated with `Ctrl+D`
- **Manual time tracking** — Record time that is not booked in Jira via a dialog (`m`), edit and delete it (`DEL`); stored in SQLite, colour-marked in the list, Excel and PDF
- **Planning mode** - Forecast for the coming workdays in timesheet, month and year view (`f`), skipping weekends and holidays, only displayed and never saved
- **Booking types** - Tickets with their own factor on the hourly rate, such as on-call duty (25 %) or emergency work (200 %). They are shown separately in list, calendar, year view and export and do not count towards target hours, overtime and the yearly quota. Net and gross remain the invoice total across all budgets
- **Configurable export columns** — Every column can be toggled and renamed (settings tab "Columns"), including a customer column
- **Month view** - Monthly calendar with color-coded day tiles
- **My tickets** — All open tickets, grouped by whose turn it is: what you are working on, what waits for approval, what sits in the backlog, what should be handed back, and what Jira counts as done although work remains. With flags such as "stale", "blocked" or "pile of shame" and an idle time counted in real working days
- **My activity** — Tickets not assigned to you that you have touched: reported, watched, worked on, updated or mentioned by name
- **My team** — The same view on a colleague's tickets, without them having to install anything. No worklogs and no analysis: it shows what the Jira board shows everyone on the team anyway. From every ticket list, "Show tickets of X" in the context menu leads straight there, matched by the Jira account id. Anyone not yet on the roster appears temporarily and can be added with a button. "Add X to my team" in the context menu of every ticket list adds a person directly.
- **New tickets** - The morning view: which tickets the colleagues on your "My team" list created recently. Pick a person in the drop-down, with "All" first, and a period with 1T, 2T, 3T or 7T. The period counts working days: 1T means since the start of the last working day, so on a Monday since Friday, and public holidays do not count. The count shows in the tab title, and the tab can open right on start
- **Analysis** — Inflow versus outflow per month and the age distribution of open tickets, drawn as real charts with axes right in the terminal (collapsible, via [textual-plotext](https://github.com/Textualize/textual-plotext))
- **Tab navigation** — Switch between views with TAB or click
- **Year view** — Own tab: 12 monthly tiles with progress bar and year projection, loaded on first view
- **Export to four formats** — pick the format in the save dialog: Excel
  (formatted timesheet with logo and signature line), PDF (Adobe-signable,
  Unicode font Arial), JSON (complete data set for further processing) and
  Markdown (table for tickets, mails and docs)
- **Public holidays** — German public holidays per federal state, gap detection
- **Target/actual** — Working time comparison with difference display
- **Configurable VAT** — VAT rate as a setting for the net/gross calculation (default 19%)
- **Ticket details** — Enter/D shows status, type, assignee, components in the log
- **Ticket analysis** - Turns any ticket into an interactive report: a true-to-scale timeline of its life cycle, waiting time per status (calendar time versus actual working hours), the people involved, key figures such as flow efficiency and first response, plus findings with evidence. The result is a single HTML file that works offline (key `B`) Unusually long waiting times are marked in red, related tickets show their title, and the finished report opens straight in the browser.
- **Anonymization** — Anonymize data with a keypress for safe screenshots
- **Several Jira accounts** - Switch between instances or customers with `W`. Each account keeps its own token, cache, manual entries, hourly rate, status mapping and team list
- **Token in the system's key store** - Windows Credential Manager, macOS Keychain or Secret Service on Linux. Where none is available, the token stays in `settings.json` as before
- **English or German output** - Export and ticket analysis can use a different language than the interface
- **Worklog cache** — Completed months cached, year view loads instantly. A refresh (F5) reconciles
  instead of overwriting: worklogs on tickets that Jira has archived since stay in the cache
- **Bilingual UI** — German/English, switchable via `--lang` or the settings dialog
- **41 retro themes** — via theme picker (Ctrl+P), see [textual-themes](https://github.com/michaelblaess/textual-themes)

## Prerequisites

The program signs in to Jira with your own account - there is no server and no
sign-up. You need three things: the address of your Jira instance, a token and
your login. How you get the token depends on which Jira you have.

### Jira Cloud (address ends in `.atlassian.net`)

1. Open [id.atlassian.com/manage-profile/security/api-tokens](https://id.atlassian.com/manage-profile/security/api-tokens) and sign in.
2. Choose **Create API token**.
3. Give it a name you will recognise later.
4. Pick an expiry date - anything from 1 to 365 days, one year by default.
5. **Create**, then **Copy to clipboard**.

The token is shown **only once**. If you dismiss it, create a new one. Put it
straight into your password manager.

Atlassian offers tokens **with and without scopes**. Without scopes the token
has the same rights you have and will work in any case. With scopes it is more
tightly limited and therefore safer - you then need read access to Jira, or the
server answers with 401 or 403.

For the login, enter the **email address of your Atlassian account**, not your
display name.

Keep the expiry date in mind: after a year at the latest the fetch stops
working, and the error only says that authentication was refused. Create a new
token and enter it in the settings.

### Jira Data Center / Server

Avatar in the top right, then **Profile**, then **Personal access tokens** in
the left menu. This exists from Jira Core/Software 8.14 and Jira Service
Management 4.15 onwards.

Here the login is your **Jira username**, not your email address. And the
**Jira mode (legacy API)** switch in the settings has to be on - otherwise the
program talks to the Cloud endpoint, which does not exist here.

**ScriptRunner is required on Data Center.** The program looks up your work
logs through the JQL function `issueFunction in workLogged(...)`, which
ScriptRunner provides. Without the plugin Jira rejects the query as invalid
JQL. On Jira Cloud this does not apply - there the search goes through the
regular worklog endpoint.

### Budget field (optional)

If your instance has a custom field for budget, the program can carry it along
as a column.

On Cloud the **Auto-detect** button in the settings dialog is enough. It queries
`/rest/api/3/field` and offers every field whose name contains "budget".

By hand it works anywhere: open `https://YOUR-INSTANCE/rest/api/3/field` in the
browser (Data Center: `/rest/api/2/field`), find the field name and take its
`id`. It looks like `customfield_12345`.

The field may stay empty. You then only lose that one column.

### Status values for the ticket views (optional)

The six status fields in the settings dialog start out empty. You find your own
status names on any Jira issue at the top, or as the column titles of your
board - enter them comma-separated, spelled exactly as they are there.

Leaving them empty is fine: the program then sorts by the status category Jira
assigns itself (to do, in progress, done). The views work, they just lack the
finer distinction - between "waiting for approval" and "my turn", for instance.

## Installation

### One-Click Install

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/michaelblaess/ticketprofiler-tui/main/install.ps1 | iex
```

**Linux/macOS:**
```bash
curl -fsSL https://raw.githubusercontent.com/michaelblaess/ticketprofiler-tui/main/install.sh | bash
```

Afterwards just type `ticketprofiler-tui` in the terminal.

### Manual Installation (from source)

Running from source needs [uv](https://docs.astral.sh/uv/) - it fetches a
matching Python and every dependency. Install it once:

**Windows (PowerShell):**
```powershell
irm https://astral.sh/uv/install.ps1 | iex
```

**Linux/macOS:**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Close and reopen the terminal afterwards, then:

**Windows (PowerShell):**
```powershell
git clone https://github.com/michaelblaess/ticketprofiler-tui.git
cd ticketprofiler-tui
./bootstrap.ps1
./run.ps1
```

**Linux/macOS:**
```bash
git clone https://github.com/michaelblaess/ticketprofiler-tui.git
cd ticketprofiler-tui
./bootstrap.sh
./run.sh
```

`bootstrap` sets up the environment once, `run` starts the program - that is
the command you use from then on.

This route also works on **Intel Macs**: the released binary is built for Apple
Silicon and refuses to start there with `bad CPU type in executable`, while the
source build picks the Python matching your processor.

## Usage

```bash
ticketprofiler-tui
```

### Liability notice on first start

On its first start the program shows a notice that has to be confirmed - without your consent it exits. The reason: this tool reads work log entries from a third-party system through the Jira REST API. Which issues and work logs become visible is determined solely by the permissions of the account you use, and depending on how rights are assigned these may include entries booked by other people. By confirming, you declare that you will only use the program against Jira instances you are authorised to access, and that you will only evaluate data you are permitted to process.

Your consent is recorded in `~/.ticketprofiler-tui/disclaimer.json` and is only requested again when the wording changes. The "Storage" tab of the settings dialog shows the location, where you can also delete the file to see the notice again.

The interface language (German/English) follows the `--lang` flag — the choice is saved and can also be changed in the settings dialog:

```bash
ticketprofiler-tui --lang en
```

On first start, press `S` for settings and configure - where token and
field ID come from is covered under [Prerequisites](#prerequisites):
- Jira host URL (Cloud: the canonical `https://your-company.atlassian.net`)
- Token — Jira Cloud: an API token, Data Center: a personal access token
- Email / login — Cloud: your Atlassian login email; Data Center: your Jira username
- **Jira mode** — leave off for Jira Cloud, enable for a legacy Server/Data Center
- Budget custom field — on Cloud use **Auto-detect** to fill it in automatically
- Federal state (public holidays)

Then `G` to generate the timesheet.

### Recording time that is not in Jira

Not every hour ends up as a worklog in Jira. `M` opens a dialog for date,
ticket, description, customer and effort. The effort may be written the way you
note it anyway: `3h 30m`, `3:30`, `3.5` or `45m`.

These entries live in their own SQLite file
(`~/.ticketprofiler-tui/manual-entries.db`) and **never** in the Jira cache. They
count everywhere — daily total, monthly total, target/actual, month view, year
view, Excel and PDF — and are colour-marked so it is obvious at a glance what
comes from Jira and what does not. How much of it was entered manually is shown
in the stats line, in every month tile of the year view and in its yearly total.

With the cursor on a manual entry, `M` opens it for editing and `DEL` deletes it
after a confirmation. The edit dialog also has a **Delete** button that asks the
same question.

A **right-click** on a row opens a context menu: show details, open the ticket in
the browser, record time for that day, edit or delete the entry. Whatever does
not apply to the clicked row is greyed out, so the items always sit in the same
place. It also works on a gap row (`— no entry —`) to fill in time right there.

### Planning mode (forecast)

`F` opens a dialog with start, end and hours per day, optionally with a
different value for the last day. The forecast then shows in all three
timesheet tabs:

- **Timesheet:** a "Plan" row with the daily plan for each planned day, next to
  it booked plus planned. Filter, details and export ignore it.
- **Month:** the daily plan in a dashed frame, the week tile with booked plus
  planned.
- **Year view:** a second section in the month tile's bar and hours line
  (`35.5h + 64.5h / 176h`), and "Forecast" in the year total.

In all three tabs the status bar shows the forecast hours and, with an hourly
rate set, the forecast amount net.

- Weekends and public holidays of the configured federal state are skipped.
- Days before today get no forecast, only what is booked counts there.
- Totals only count the open rest. 0.75 h booked with an 8 h plan gives 8 h for
  the day, not 8.75 h.

`F` is a toggle: while a plan is active the footer reads "Forecast off", and the
same key removes it. The last input stays prefilled, so press `F` twice to
change it.

Nothing is saved, neither in Jira nor in the cache. The plan lasts until the
application is closed.

With booking types set up (see next section), the field **Additionally** plans
one of them next to the work, for instance on-call duty over the holidays. It
counts every calendar day, weekends and public holidays included, with the
target hours per day as availability. The calendar shows it as
"Plan On-call duty 8h", and the forecast amount includes it with its factor.

### Booking types (on-call duty, emergency work)

Some time is paid from a different budget at a different rate. On-call duty at
25 % of the hourly rate means: four days of availability cost as much as one day
of work. Emergency work, on the other hand, may be paid at double the rate. In
the settings tab **Booking types** each type gets a name, a factor in percent
and the tickets it is booked on. All other tickets stay regular work.

For each type you decide what Jira holds:

- **Converted hours:** Jira already holds the billable hours at the regular
  rate. At 25 %, one day on call is 2 h in Jira, and the tool shows 8 h of
  availability. Amount: booked times hourly rate.
- **Actual time:** Jira holds the real time, the amount is calculated with the
  factor. 3 h of emergency work at 200 % make 6 billable hours.

What you then see:

- **Timesheet:** the row in the type's colour with a tag in front, such as
  "On-call duty (25 %, 8.00h)". The daily total counts work only.
- **Month:** "On-call duty 8h" in the day tile, without a target marking.
- **Status bar:** one entry per type with days, availability, billable hours
  and amount. Actual, target and average from work only, net and gross across
  all budgets.
- **Year view:** one line per type in each month, one entry per type in the
  year total. The yearly quota counts work only.
- **Export:** the column "Type", but only in months in which a type occurs. The
  hours in the export are the booked ones, so the billable hours for converted
  bookings.

Manual entries have a **Type** field, so on-call duty works without a ticket as
well. A type chosen there takes precedence over the ticket assignment.

### Adjusting export columns

In the settings tab **Columns** each of the nine columns (week, day, date,
ticket, description, customer, type, effort, daily total) has two checkboxes:
**Display** controls the list view, **Export** the Excel and PDF file. Both are
switched independently — a column can go into the export without cluttering the
list.

The text field next to them is the heading **in the export**; the list keeps its
translated headings so it follows a language change. The description is the
flexible column: it takes whatever width the other visible columns leave.

### Setting up the ticket views

The tabs **My tickets**, **My activity** and **My team** group the tickets by whose
turn it is. Which status belongs to which group is something only your Jira
instance knows - every workflow uses different names. You therefore enter the
mapping once in the settings tab **Tickets**, one comma-separated list per group.

| Group | What belongs there | Example |
|-------|--------------------|---------|
| My turn | Status values you are actively working in | `In progress, In review` |
| Backlog | Ready to pull, not started yet | `Ready, Scheduled` |
| Someone else's turn | Waiting for approval by someone else | `Awaiting approval` |
| Live, test pending | Deployed to production, waiting for the reporter to test | `Delivered` |
| Handover | Counted as done by Jira, still waiting to go live | `For handover, Deployment pending` |
| Completed | Really finished, a control view only | `Done, Completed` |

### Setting up My team

In the settings tab **My team** you add the colleagues whose ticket status you
want to see. Search by **name**, not by email address - and there is a solid
reason for that:

- A Jira account only reveals its email address if the profile allows it. In one
  measured instance it was invisible for every fourth person.
- One person may run several accounts. Which one carries the work cannot be
  derived from the address: sometimes it is the one with an address, sometimes
  the one without.

The hit list therefore shows, next to name and address, the number of open
tickets and the timestamp of the **most recent change**, sorted by recency. With
several accounts the current one is not necessarily the largest - which is
exactly why that column is there.

A hit is either added as a new person or attached to an existing one as a further
account. The display name is free to choose and overrides the one from Jira,
which helps when the same person appears under three different spellings.

**What the view deliberately does not show:** no worklogs, no "pile of shame",
no analysis. The Jira board shows everyone on the team the tickets of the others,
but neither bookings nor throughput - and this view sticks to that. It is a
faster lens on what the board already holds, not a productivity tool.

**"Handover" is the most important field.** Jira files these status values
under the *Done* category - a query on `statusCategory != Done` will not find
them, and they show up in no list at all. On one measured instance that was 24
out of 93 assigned tickets, missing silently. Only if you enter them here does
the application fetch them with a second query.

Anything you leave out is mapped roughly by Jira itself, using its status
category. That works right away but is much coarser - hand-backs and pending
approvals cannot be told apart that way.

The **Flags** column shows why a ticket stands out:

| Flag | Meaning |
|------|---------|
| Pile of shame | The status claims activity, but since the threshold there was neither a change nor a logged hour |
| stale | Unchanged for a very long time (default: 180 days) |
| priority | Priority level in the upper group of your order |
| follow up | Waiting for approval by someone else |
| hand back | Delivered, foreign reporter - return it instead of working on it |
| blocked | A predecessor is still open |

**Idle (WD)** counts working days, Monday to Friday between 8 am and 6 pm. A
ticket left on Friday afternoon and picked up on Monday morning has been idle
for one working day, not three. Public holidays are not taken into account.

The three **thresholds** decide when a ticket earns the pile-of-shame flag -
separately per group, because a backlog ticket sitting still is normal while a
ticket in progress sitting still is not. `0` disables the check for a group. The
defaults are settings taken from practice, not measurements: if your tickets
usually rest longer, raise them instead of ignoring the flags.

Both views load when first opened and after that on `F5` - a query across
all tickets takes about a minute depending on the instance. The **Analysis**
below the table starts collapsed and only fetches its numbers when opened: it
needs a query of its own across the entire history. It shows inflow versus
outflow per month and the age distribution of open tickets, plus a line with
backlog, throughput and balance. The cumulative backlog curve exists only in the
Qt edition - the terminal is not wide enough for a third chart.

### New tickets for other programs

The list of the "New Tickets" tab is also available without the interface, as JSON on standard
output. Another tool can show it without talking to Jira itself and without knowing the
credentials:

```bash
ticketprofiler-tui --new-tickets-json --days 2
```

`--days` counts working days back, today is always included. Without it the period last chosen
in the tab applies.

```json
{
  "format": 1,
  "since": "2026-10-07",
  "tickets": [
    {
      "key": "ABC-123",
      "summary": "Counter overflows",
      "type": "Bug",
      "priority": "High",
      "status": "Open",
      "reporter": "Anna",
      "assignee": "",
      "created": "2026-10-08T14:50:09+02:00",
      "url": "https://jira.example.com/browse/ABC-123"
    }
  ]
}
```

A failed run prints the same shape with an empty list plus `error` (`settings`, `team`,
`account` or `jira`) and a `message` to read, and ends with exit code 1. The
[turbo-mod](https://github.com/michaelblaess/turbo-mod) for Claude Code shows this list in its
side pane.

## Keyboard Shortcuts

Key bindings are **switchable** - *Settings -> Keyboard* offers two switches
that combine independently.

### What the style changes

Function keys are added **to** the letters, they take none away. If you are
used to `S`, keep pressing `S`.

| Action | Classic | With function keys |
|--------|---------|--------------------|
| Info | `I` | `F1` or `I` |
| Settings | `S` | `F2` or `S` |
| Focus filter | `/` | `F3` or `/` |
| Toggle log | `L` | `F4` or `Alt+L` |
| Refresh | `F5` | `F5` |
| Ticket details | `D` | `F6` or `D` |
| Ticket analysis | `B` | `F7` or `B` |
| Manual time entry | `M` | `F8` or `M` |
| Anonymize data | `A` | `F9` or `A` |
| Export | `E` | `F10` or `E` |
| Next gap | `N` | `N` |
| Jira accounts | `W` | `W` |
| Current month | `0` | `0` |
| Duplicate manual entry | `Ctrl+D` | `Ctrl+D` |

**One exception:** the log moves from `L` to `F4` respectively `Alt+L`. In vim
navigation `L` means "column right", and a binding on the widget shadows the
one on the application - on `L` the log toggle would be silent whenever a table
has focus.

`F11` and `F12` are deliberately left free, many terminals claim them.

### The same in both styles

| Key | Action |
|-----|--------|
| TAB | Switch tab (Timesheet / Month / Year / My Tickets / My Activity / My Team / New Tickets) |
| DEL | Delete the highlighted manual entry (with confirmation) |
| F | Turn the forecast on and off (planning mode) |
| A | Anonymize data |
| R | Reset cache |
| T | Change theme |
| C | Copy log |
| < / > | Change month |
| ? | Overview of the current bindings |
| Q | Quit |

`F5` refreshes the visible view and **always the timesheet as well**, straight
from Jira. The remaining views reload the next time you switch to them.

Without an explicit choice the operating system decides: classic on macOS,
because the system grabs F3, F4 and F11 there, function keys everywhere else.

### Vim navigation (optional, off by default)

Only while a table has focus.

| Key | Meaning |
|-----|---------|
| J / K | Row down / up |
| H / L | Column left / right |
| G / Shift+G | Jump to start / end |
| Ctrl+D / Ctrl+U | Half page down / up |

### Remapping individual keys

If your terminal grabs a key, remap it in `~/.ticketprofiler-tui/settings.json`
under `keymap_custom`:

```json
"keymap_custom": {
  "show_settings": ["f2", "alt+s"],
  "toggle_log": ["alt+l"]
}
```

A custom binding wins over the style. If it takes the last key away from
another action, that is reported in the log instead of passing silently.
`Q` for quit cannot be taken away.

## Configuration

Settings are stored in `~/.ticketprofiler-tui/settings.json`:

| Setting | Description | Default |
|-------------|-------------|---------|
| Jira host | URL of the Jira instance (Cloud: `…atlassian.net`) | — |
| Token | API token (Cloud) or bearer token (Data Center) | — |
| Email | Atlassian login (Cloud) or Jira username (Data Center) | — |
| Jira mode (legacy API) | Off = Jira Cloud (v3), on = Data Center (v2) | off |
| Budget custom field | Custom field ID; Cloud supports **Auto-detect** | (leer) |
| Verify server certificate | Off means encrypted but unverified. Only turn off if no CA bundle can be obtained | on |
| CA bundle (PEM) | Root certificate of the corporate proxy. Empty = system store or `SSL_CERT_FILE` | (empty) |
| Client certificate / key | If the server asks for a client certificate | (empty) |
| Federal state | For public holiday calculation | SN |
| Target hours/day | Working hours per day | 8.0 |
| Max. yearly hours | Upper limit for progress bar | 1720 |
| Vacation days | For the year projection | 30 |
| Hourly rate | Net, TUI display only | 0 (off) |
| VAT rate | Percent, for the gross calculation | 19 |
| Year | For year view | current year |
| Target hours in export | Shows target row in Excel/PDF | false |
| Ticket links in export | Hyperlinks in Excel/PDF | false |
| Default customer | Customer for all entries fetched from Jira | Vertrieb |
| Customer choices | List for the customer dropdown (comma-separated) | Vertrieb, Corporate |
| Highlight manual entries | Colours manual time in list, Excel and PDF | true |
| Highlight colour | `#RRGGBB`, `RRGGBB`, `#RGB` or `255,0,0` | FF0000 |
| Columns | Per column display, export and label | all enabled |
| Language | UI language (de / en) | de |
| My turn | Status values you are actively working in | (empty) |
| Backlog | Status values ready to pull | (empty) |
| Someone else's turn | Status values waiting for external approval | (empty) |
| Live, test pending | Status "deployed, waiting for the reporter to test" | (empty) |
| Handover | Status Jira counts as done although the go-live is pending | (empty) |
| Completed | Status that are really finished - no action needed | (empty) |
| Priorities | Order of priority levels, most urgent first | (built-in) |
| Time window | Days that "My activity" looks back (0 = all) | 90 |
| Stale after | Days without a change until the "stale" flag | 180 |
| Threshold active | Working days without motion in "my turn" (0 = off) | 20 |
| Threshold approval | Working days without motion in "someone else's turn" (0 = off) | 10 |
| Threshold closing | Working days without motion in "closing open" (0 = off) | 0 |

## Tech Stack

- [Python](https://python.org) >= 3.12
- [Textual](https://textual.textualize.io) — TUI framework
- [Rich](https://rich.readthedocs.io) — Terminal formatting
- [httpx](https://www.python-httpx.org) — Async HTTP client
- [openpyxl](https://openpyxl.readthedocs.io) — Excel export
- [fpdf2](https://py-pdf.github.io/fpdf2) — PDF export
- [holidays](https://python-holidays.readthedocs.io) — Public holiday calculation

## When something goes wrong

If the program crashes, the report is written to disk instead of only to the
terminal - two files next to the settings, both linked from the storage tab in
the settings once they exist:

| File | What for |
| --- | --- |
| `last-crash.txt` | Python errors including the traceback. Written **before** the error dialog runs - if that dialog dies during its own re-layout, the report would otherwise be lost. |
| `fault.log` | Everything below that: native access violations, stack overflow, fatal interpreter errors. Such crashes bypass Python's error handling entirely. |

Both files are **appended to**, not replaced - a second crash does not hide the
first one.

`fault.log` also gets a start and an end line per run, which makes the file
readable at a glance:

| What the file contains | What it means |
| --- | --- |
| start, traceback, end | Python error, the program saw it |
| start, end | exited cleanly |
| start, then nothing | process was killed - **not** a Python error |

A killed process and a crash look identical in the terminal. Only the missing
end line tells them apart.

On Windows, prefer starting the program via `run.ps1`: the script restores the
terminal even when the program crashes hard and can no longer do so itself.
Otherwise mouse tracking stays on and every mouse move spills control
characters into your prompt.

### If the interface stops responding

A hang leaves no crash report - nothing crashed. Open a **second** terminal
window (macOS: Cmd+N) and collect the evidence there:

**macOS:**
```bash
pgrep -fl ticketprofiler_tui
top -l 2 -pid $(pgrep -f ticketprofiler_tui | head -1) | grep -E "^PID|python"
```

**Linux:**
```bash
pgrep -fl ticketprofiler_tui
top -b -n 2 -p $(pgrep -f ticketprofiler_tui | head -1) | grep -E "^ *PID|python"
```

**Windows (PowerShell, second window):**
```powershell
$p = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*ticketprofiler_tui*' }
Get-Process -Id $p.ProcessId | Select-Object Id, CPU
Start-Sleep 3
Get-Process -Id $p.ProcessId | Select-Object Id, CPU
```

`CPU` counts processor seconds. Identical in both readings means the program is
waiting; a climbing value means a busy loop. End it with
`Stop-Process -Id $p.ProcessId -Force`.

The CPU column tells the cases apart:

| Reading | What it means |
| --- | --- |
| CPU near 0 %, state `S` | waiting for a network reply - a slow or dropped connection |
| CPU near 100 %, state `R` | busy loop - please report it with the last log lines |
| state `U` (macOS) / `D` (Linux) | stuck in file system access, cannot be killed. Cloud-synced folders (Dropbox, iCloud Drive) are the usual cause - keep the working copy outside of them |

To get out of the hang: `kill <PID>` from the second window, or "Force Quit"
from the Apple menu. Nothing is lost, the settings are written on change.

## License

Apache License 2.0

---

> **Trademark Notice:** "Jira" is a registered trademark of [Atlassian Corporation](https://www.atlassian.com/). This project is not affiliated with, endorsed by, or sponsored by Atlassian.
