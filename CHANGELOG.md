# Changelog

All notable changes to **Opening Trainer**, newest first. Each release adds an
entry explaining what was added or extended. Ready-to-run downloads for every
version are on the [Releases page](https://github.com/vancoeur/chess-opening-trainer/releases).

The interface is bilingual (English/German); version numbers follow
`MAJOR.MINOR.PATCH`.

## [Unreleased]

- Repertoire editor: a comment you are typing is saved before the next move, with ‹ ›, when changing pages and on quitting.
- Repertoire editor: a chapter stays linked to its PGN file when a comment contains »}« or the file is briefly locked, and
  new moves reach the file and the training even after a colour change elsewhere. »Undo« no longer duplicates a chapter.
- Repertoire editor: changing the colour asks first when training stops or other chapters change too; »Make main line«
  works step by step from any move; promotions offer all four pieces; the editor returns to the move you left.
- »All openings«: a note is no longer lost when you quickly select another opening, and its 📝 appears at once.
- »All openings«: the list shows the colour an opening is really trained with. »None« now takes it out of training after
  a question; your learning progress is kept. Changing the colour is faster, and the app says what changed.
- »All openings«: the search finds move sequences (»3.e5 Bf5«), openings are sorted by ECO code, rows with the same name
  show where they differ, and selection and scroll position stay. »Open in repertoire tree« opens the selected variation.
- »All openings«: the board is never cut off, Black openings are shown from Black's side, and an empty filter says so.
- Free play no longer touches the learning plan; accuracy and mistakes are still recorded. A running line continues
  after a visit to another page, and the opening list is sorted with every opening reachable.
- Blitz: no more pause of about a second when the colour changes, clock and score stay in place, and the heading always
  fits the situation. Other prepared moves are named with the solution.
- Repertoire tree: »Train whole repertoire« is back (below the list; with an opening selected it trains all of it).
  Variations are sorted by ECO code, and your selection stays after training or changing pages.
- Repertoire tree: a line answered in another chapter, checkmate and stalemate are no longer shown as gaps; the total
  matches the list, and »Add in editor« opens the chapter with the line you clicked.
- Repertoire tree: the app asks before starting a round of more than 200 positions. Bogo-Indian and queen's pawn games
  are separate openings; opening names are English in the English interface.
- »Due today«: Return starts the round, or the opening whose »Train« button is selected with the keyboard.
- While practising, the header counts the remaining lines (one line can contain several due positions); Escape ends the
  round. The sidebar shows the keyboard shortcuts.
- »Open proposals« has a window title and is marked under »Theory analysis« in the sidebar.
- »Edit profile …« in the Accuracy window opens the engine settings in front of it; before, they opened behind it and
  »Done« seemed dead.
- Engine settings: »Save« checks a typed Stockfish path first; a wrong path is no longer stored and no longer blocks
  »Save« afterwards.
- Theory analysis: another move is only proposed after a reproducible check (each move calculated on its own and
  measured twice, master practice, material). Everything else is listed under »For info« with the reason.
- A move that still leaves you clearly better is no longer called a mistake, only »good, … even stronger«; a proposal
  without any master games says so.
- Adopting, noting or undoing a proposal and the repertoire editor never overwrite comments or marks that were added
  to the PGN file outside the app.
- After the Stockfish analysis the findings are the next step right away; comparing with master practice is optional.
- Theory analysis: the result no longer depends on settings. The search depth cannot be set too low, deeper earlier
  results are always reused, changed thresholds never hide a finding, and scrolling no longer changes a value.
- Theory analysis: the page says how long a run takes, which later moves are not checked, and what is missing
  (chapters without a colour, access to master games), each with a link that fixes it. Clearer labels.
- Theory analysis works with every setting and without any setup: all profiles calculate deeply enough (»Quick« is now
  »Gentle«: just as accurate, fewer cores), a time limit cuts no position short, the file decides the colour, and
  without a Lichess token Stockfish alone proposes clear improvements (from 0.75 pawns).
- Theory analysis: the tick and the results are only shown as current for the selection they belong to. After another
  colour, file, chapter, limit or depth, or a change to the repertoire, the page, the findings and the table say so.
- Theory analysis: after a stopped run the page says how many positions are still unchecked instead of an all-clear.
- Theory analysis: chapters without a colour are never guessed; the app asks which colour you play before it starts.
- Theory analysis: results already calculated are reused whatever the number of cores or memory, and the preview counts
  exactly what the run will reuse. Extreme thresholds no longer empty the table or skip the control search.
- Findings without master data no longer mention »0 master games«; the finding is shown as open.
- Findings: the continuation after the other move is shown for up to 10 moves and can be played through on the board.
- A move that is listed twice in a PGN chapter keeps both comments when the chapter is written back.

### Offene Vorschläge: Abspiele, Vorzeichen, Warnungen (2026-12-18)
- Tabelle »Deine Abspiele«: jede vorbereitete Gegnerantwort nach beiden Zügen, die stärkste Antwort oben; Fehler des Gegners werden genannt.
- Bewertungen wie in der Schachliteratur: + = Weiß steht besser, dazu in Worten, wer besser steht.
- Warnung bei weniger als 20 Meisterpartien und wenn der neue Zug Material kostet.
- Vor dem Aufnehmen steht, welche Abspiele noch keine eigene Antwort haben; unnötige Kapitelfrage beim Speichern entfällt.

**New: proposals as attachments.** »Review findings« no longer changes an opening: »Save as proposal« stores
the engine move as an attachment (your PGN file stays unchanged) and compares both moves ten moves deep in the
background (Stockfish at the position, master games, main line and worst case). The new page »Open proposals«
shows the comparison; there you decide: adopt as a sideline or new main move into exactly one chapter (backup,
count check, exact undo), only note it as a comment, or reject it. Open proposals are marked ◆ in the repertoire
tree. Earlier »Take« decisions were converted into open proposals.

**Safer: a move of your repertoire is never deleted with its continuation any more.** Replacing a move
without keeping the old one is switched off everywhere; a new repertoire version can no longer be saved into a
folder that is loaded as repertoire (it would be trained twice); writing a chapter back refuses when a comment
stands before a variation (it would have been lost silently).

**Fixed: castling in the master database:** the database writes castling as »king takes rook«; the theory
analysis compared it letter by letter, so your O-O counted as »never played by masters« and an opponent's castling
could show up as a missing reply. Castling now matches everywhere, also for data already stored.

**Changed: »Due today« looks like the former start page again:** headline, buttons and next position on top, the
openings with most due below and your repertoire beside them; the full list is one click away.

**Fixed: the board no longer jumps to a bigger size while practising.** A long move list or note now scrolls
instead of stretching the window.

**Changed: the move list while practising reads like a book again:** `1.e4 c5 2.c3 Nf6 …` side by side, wrapping
at the edge, instead of one move pair per row. The last move is bold, the move you are looking for is marked blue.

## [1.7.0] — 2026-12-16

A large release: a new look, a much faster start, a restructured start page, the theory analysis
(Stockfish and master practice over your whole repertoire) and many fixes since 1.6.3.

**Please note when updating: the editor now writes your changes back into your PGN file.** Only the changed
chapter is rewritten; before the first change a copy of the old file is put into `PGN-Sicherungen` in the data
folder. If a chapter cannot be written safely, the change stays in the app only. The sample openings are never
written.

**Added: a settings page** (language, appearance, board colour, evaluation bar) and a new typeface (Hanken
Grotesk).

**Changed: new look for all pages**, following a fresh design.

**Changed: Home and Due today no longer show the same thing.** Home now shows the next gap in your repertoire (or,
with an empty program, three ways to start); everything about today's review is on Due today.

**Changed: much faster.** PGN files are only re-read when something changed, and computed results are remembered,
so the program starts in about a second instead of about six (the first start after a change still takes longer).

**Added: theory analysis can be limited to the first N half-moves.**

**Fixed: an opening file that could not be read once stayed missing on later starts.**

**Fixed: long opening names were cut off in lists, and in a small window the explorer hid Black's percentage.**

**Fixed: a new code signature no longer invalidates the stored engine analyses.** The engine is now identified
by its code and data, not by the whole file; analyses stored so far are used again.

**Changed: unnamed chapters are named from the data in the file.** A chapter called »?« (typical for ChessBase
exports) is now named after its player field or file name preceded by the ECO code (»E05/01 · Katalanisch«), and for
these chapters the ECO code in the file wins over guessing from the moves. Named chapters keep their titles.
Colour assignments stored under the old name still apply; PGN files are not renamed.

**Fixed: very large chapters could silently lose moves.** Internal move IDs were random and never checked for
repeats; a repeat overwrote an earlier move.

**Fixed: chapters with the same name in different files no longer borrow each other's opening title.**
Unnamed chapters (»?«, common in ChessBase exports) are unique only within one file; a Catalan file could
appear under "Nimzo-Indian". Titles are now resolved per chapter tree (and, in the theory analysis, per
analysed file and move sequence); an ambiguous name is shown as it is, never guessed. Learning data and
PGN files are unchanged.

**Added: ply limit for the theory analysis ("Check up to: N plies", or "unlimited").** Only positions with
fewer than N plies before them are planned, analysed, queried at the masters and reported, so a run over
the opening phase takes a fraction of the time. Free number (default 20), stored in `theory_settings.json`.
A line cut off only by the limit is never reported as "line ends"; reports and exports carry `max_plies`
(`null` = whole lines; older reports count as unlimited). Already analysed positions stay valid in the cache
(the limit is not part of the cache key). A preview line shows the number of positions with and without the
limit, how many are already cached and, after an earlier run, an estimated duration.

**Fixed: the daily limit for new positions also applies to the "train" button of a single opening,
to "Train whole repertoire" and to training a file.** Before, each of these could add more. When
nothing is due and no new position is left for today, the already learned positions are practised.

**Changed: "Due today" numbers match the buttons.** Each row shows exactly what its button asks (not the
opening's whole stock of untrained positions), "Train all" shows due + new, and a short note explains
the daily limit and positions shared by several openings.

**Changed: the "Due today" list.** Openings with due positions come first, ordered by ECO code, the rest below;
the due count is shown as a blue badge. Rows with the same title now show their moves up to where the lines differ.
The order of "Train all" is unchanged.

**Fixed: London chapters without an ECO code.** London set-ups against the King's Indian showed only
»London-System«: the ECO entry »A48 London System« has no colon and lost to »A46 Indian Defense:
Knights Variation«, which was then rejected as not London. For London/Torre set-ups the deepest ECO
entry carrying the name now wins; the Jobava London (»D01 Rapport-Jobava System«) counts as London.
5 of 288 chapters change title, all London.

**Added: »Due today« survives quitting the app.** Newly learned moves whose end-of-round check
was skipped by quitting are asked again on the next start the same day; the start page and the
round summary show how many moves were practised today in total (`opening_trainer/day_progress.py`,
`day_progress.json`, valid for the current day only).

**Changed: »Due today« practises move sequences, not isolated positions.** Each due position is
reached through its line from move 1; the app plays the opponent, you play every own move yourself.
Several due positions on one line are one run (»Line 3 of 13«). Only due moves count for the
schedule and the hit rate; a known move forgotten on the way counts as a miss (reset, asked again at
the end of the round). Moves never learned are shown in blue and not scheduled; another prepared
continuation is not a mistake. Misses and newly learned moves return at the end of the round as one
line. Weak spots, Blitz and single-position drills are unchanged.

**Changed: much faster pages.** Start page 2.3 s → 0.04 s, »Drill weak spots« 2.8 s → 0.04 s,
Progress 2.5 s → 0.3 s, Accuracy & mistakes 1.9 s → 0.2 s, language switch
6 s → 2 s (measured with a large repertoire). Training events are indexed by position, each
chapter's own positions are cached until the chapter changes, ECO titles are memoized per move
sequence. Results unchanged.

**Fixed: an engine that hangs and is dropped no longer leaves a background thread running**
(python-chess 1.11.2 + Python 3.14 cleanup error; guard in `opening_trainer/chess_compat.py`). The
test suite now exits on its own.

**Changed: free-play chapter list sorted by ECO code** (A00 → E99, same code by name; chapters
without a code at the end). Chapters with the same ECO title show their moves until they differ
(at least 10 plies); if that would take more than 16 plies or the main lines are identical, the
own chapter name is added in brackets — no two entries look alike any more.

**Changed: practice that doesn't overwhelm.**
- **No new positions while the backlog is large:** with more than **60** reviews due, »Due
  today« brings no new positions; the home page says so. New positions return once the pile
  is smaller.
- **A miss comes back at the end of the same round** (»Once more (missed earlier)«), so you
  find the move yourself minutes later instead of tomorrow. Only the first try counts for your
  schedule and accuracy; missing it again is not punished twice and it is not repeated
  endlessly. The round summary shows how many misses you got right the second time.
- **White and Black alternate** in »Due today«, so a short session covers both sides.
- **The idea stays with its position:** after a correct move that has an idea, the board and
  the idea stay until you press **Continue** (Space/Enter); the move line no longer shows the
  opponent's next move. Without an idea the drill moves on as before. When learning a new
  position, its idea is shown too.
- Tests no longer read or write the real app settings (each test uses a throw-away settings file).

**Changed: learning new positions is honest.** A new position is shown with its move marked
**blue**, and you **play it yourself** on the board (the »Got it« button is gone). Playing it back
does not count as a hit in your accuracy; at the end of the round every just-learned position is
asked **once more** without help, and only that answer counts. Colours are now strict: **green** =
you played it right (board and status line, shown briefly before moving on), **red** = wrong,
**blue** = a move the app shows you (learning, »Show solution«, Blitz answer). Only **5** new
positions per side per day in »Due today« (was 10). The feedback line under a new position now
starts with »Previous position:«.

**Added: flip button and evaluation bar on every board.** All seven boards (editor, practice,
repertoire tree, play vs Stockfish, explorer, game viewer, theory analysis) have a round
⇅ button under the board to turn it by hand, and a Stockfish evaluation bar on the left that
turns with the board. A manual flip lasts until the next line or practice position. During
practice the bar stays grey while your answer is still open (it would give the answer away)
and shows the evaluation once the answer is settled; in Blitz it is off. One shared
background Stockfish computes only for visible boards and only the latest position; positions
already analysed by the Theory analysis use that deeper value at once. Switch all bars on/off
via View → Show evaluation bar. Numbers always fit inside the bar (also when one side is far
ahead). The explorer board is slightly smaller so the window still fits a MacBook screen.

**Changed: “All openings” list shows ECO code and opening name.** Each entry is now titled
from its moves, e.g. “B13 · Caro-Kann Defense: Exchange Variation”, instead of the raw PGN
chapter name (“Chapter #17: …”). The opening is found by position, so transposed move orders
get the right name. Below the title: side and the main line (“1.e4 c6 2.d4 d5 …”), which
tells apart entries with the same ECO name. Search also finds ECO codes and names; chapters
with uninformative names are grouped by their moves instead of under “Other”.

**Changed: ECO code and opening name everywhere.** The same title (“B12 · Caro-Kann Defense:
Advance Variation”) now appears on every page: Repertoire tree (variation groups, also by
position), Today due, Progress, Accuracy & mistakes, Repertoire check, editor and drill
selection, Theory analysis (table, chapter list, details also name the PGN chapter) and the
opening explorer (Lichess ECO code). Where several chapters share a title, the main line is
shown beneath it (or appended in drop-down lists). Learning progress and notes still belong to
the chapter; exports keep the PGN chapter names.

**New: Theory analysis (own page in the sidebar).** Checks a whole repertoire
position by position with Stockfish and against master games:

- **Engine check** of every position where it is your move: three best moves,
  fixed depth, results cached so a second run is instant. Cancel stops the running
  search right away; mates and missed mates are recognised.
- **Master database** (Lichess Masters explorer): how often masters play your move
  and the opponent's replies, with reference games; disagreements between practice
  and engine are shown.
- **Findings with priorities** (urgent / high / check / watch): weak or losing
  moves, better alternatives, frequent opponent moves your repertoire does not
  answer yet ("gaps"), positions that are already covered by a transposition.
- **Revision workspace:** filter and sort findings, mark them as done or add a
  comment, compare candidate moves, accept proposals and write a **new PGN
  version** of the repertoire, then compare old and new version side by side.
- **Export:** JSON, CSV, an annotated PGN and a chapter summary; files are never
  overwritten. Adjustable thresholds and engine profiles
  (File → Engine settings).
- The theory results table fits the window without sideways scrolling; details
  of the selected row appear on the right.

**Stricter, safer PGN reading.** A detailed error log lists every unreadable move
with file, chapter and position instead of silently skipping it; a strict mode is
used before analysing. The python-chess version is pinned.

**New design.**

- One rounded shape for every button, field and list; no text runs outside its
  box; disabled controls stay readable.
- Colours "modern macOS": one blue accent in light and dark mode, readable
  contrast everywhere.
- The repertoire tree and the editor's move list read **like a book** (moves in
  running text with indented variations) instead of a staircase.
- The sidebar marks the practice that is running (Due today / Blitz).
- Move notation is **always English** (N, B, R, Q), also in the German
  interface; German input is still understood.

**Fixes.**

- Switching the language asks first when work is running and keeps the state of
  every page.
- The window fits a MacBook screen again.
- Hardening of the review schedule, weak spots and loading of stored data.
- Selftest for the built app (`--selftest`): network, master query, PGN, analysis,
  cache, export.

**Documentation.** New manual chapter 16 "Theory analysis"; all screenshots and
the manual PDF show the current design.

## [1.6.3] — 2026-07-04

**A deep hardening pass — five review rounds across every part of the app.** The
look and the way you work are unchanged; the app just behaves correctly in many
more places, and a few things that could lose data or freeze can no longer happen.
Highlights:

- **No silent data loss.** Two different files that happen to share a filename and
  a chapter name no longer overwrite each other — both repertoires are kept.
  Editing a loaded opening survives restart. Notes are written safely so a crash
  mid-save can't wipe them.
- **No freezes or crashes.** A daily-review streak on one position can no longer
  overflow the schedule and crash the drill; "Play Stockfish" no longer freezes on
  "Stockfish is thinking…" after an engine hiccup.
- **Displays always current.** Deleting or loading a repertoire immediately updates
  the repertoire-tree list, dashboard and stats — no more stale entries lingering
  until restart. Study/puzzle chapters no longer clutter the opening selector.
- **Correct numbers and review.** The mistakes list shows the move you actually
  played (not the correct one); overall accuracy ignores openings you've deleted;
  games and the repertoire check honour a study's own start position (Chess960 /
  set-up positions) instead of misreading them; the repertoire check no longer
  shows stale results after you edit.
- **Look & language polish.** Switching light/dark keeps your chosen board colour;
  a board-colour change now recolours every board; German move notation is used in
  the drill hints ("Lösung: Sf3"); the opening explorer cancels superseded requests
  and shows a clear "too many requests — wait a moment" message.
- Import/export now preserves move glyphs (!, ?, !!) and a chapter's intro comment,
  and warns when a PGN has unreadable moves.

## [1.6.2] — 2026-07-04

**Correctness pass — ten fixes from a full review of every flow, each with a test.**
Nothing about the look or the way you work changes; the app just behaves correctly
in more places. Highlights:

- **No more lost edits.** Editing a loaded opening in the editor (adding a note,
  deleting a move, promoting a line, changing the side) used to be silently wiped
  the next time the app started. Your edits now survive, with no duplicate opening
  appearing beside them.
- **"Train this variation" stays on the opening you picked.** With several
  repertoires loaded, training a variation (or the starting move) could jump to a
  different opening that shares the same position — e.g. the Italian showing the
  English's 1.c4. It now always trains the opening you selected.
- **Game analysis can't land on the wrong game.** Starting Stockfish analysis and
  then switching games no longer paints the old game's blunder marks onto the new
  one.
- **Practice sessions don't leak state.** Leaving a daily session's learn mode for
  a free tree drill no longer freezes the board; the "play opponent moves myself"
  checkbox no longer disagrees with what actually happens.
- **Safer saved data.** All data is now written atomically, so a crash mid-save
  can't leave a truncated file that wipes your repertoire; a corrupt opening is
  skipped on load instead of crashing the editor.
- Smaller fixes: the "due today" per-opening counts no longer double-count shared
  positions; a file mixing White and Black chapters tags each chapter correctly;
  "Drill weak spots" shows a message instead of doing nothing when a position
  can't be found; descriptive chapter names like "London - d4 setup" are no longer
  truncated.

## [1.6.1] — 2026-07-03

**Small polish on the practice screen.**

- The opening name above the board is now a modest one-line label instead of a
  page-title-sized heading that could wrap across two lines.
- In a weak-spots round the "Show new positions first (learn)" checkbox is
  hidden — weak spots are always quizzed directly, so it had no effect there.

## [1.6.0] — 2026-07-03

**A friendlier finish and a gentler start.** Small touches that make the daily
loop feel complete and welcome newcomers.

- **Session-end summary card.** Finishing your "Train today" round now ends on
  a proper card instead of a bare line: how many you got **right first try**,
  how many needed **help**, how many were **newly learned** — plus an honest
  look ahead (still open today, or due again tomorrow) and one adaptive button
  (**Keep training** / **Drill weak spots**). The card knows its context: after
  a weak-spots round it talks about weak spots, not the daily plan.
- **Gentle 3-step onboarding.** A brand-new user is greeted with a **Welcome**
  card spelling out the three steps — load a repertoire · assign a side · train
  today — with **Try the samples** and **Load your PGN …** right there.
- **Weak spots are always quizzed.** Drilling your weak spots now tests you
  directly instead of showing the move first.
- **Sharper sidebar.** "Free-play" drops the "tree" jargon, and **Repertoire
  check** moved from *Practice* to *Review* (it's engine analysis, not
  practice) — so *Practice* now holds only real practice.

## [1.5.0] — 2026-07-02

**One clear way to practise — a calmer, more intuitive flow.** No new learning
machinery; the same spaced-repetition engine, reached through far fewer, clearer
buttons.

- **Home screen is one command centre.** The big **“Train today”** button now
  starts the day’s due session **immediately** — no more landing on an
  in-between page and pressing “Train all” again. The per-opening breakdown is
  still there, one small link away (“View breakdown”).
- **Clearer dashboard numbers.** The first card counts **real repertoires**
  (named openings), not chapters; “this week” is now **cumulative** (today +
  the rest of the week), and a one-line note explains the day’s round
  (reviews + new positions).
- **Repertoire tree: one button that adapts to your selection.** Select a
  **variation**, a **position**, or the **whole repertoire** and a single
  button trains exactly that — no greyed-out “broken-looking” buttons and no
  hidden double-click knowledge. A **gap (⚠)** turns it into
  “Fix in editor”, jumping straight to the missing move.
- **Library routes into the tree.** The library’s own train buttons are gone;
  clicking an opening (or **“Open in repertoire tree”**) takes it into the
  repertoire tree — the one place for targeted training. The library is now for
  finding, assigning sides and notes.
- **Consistent wording.** The mistake list’s button is now **“Drill weak
  spots”**, matching the home-screen card; the buried “Train selected”
  duplicate in the manage-sources dialog is gone.
- **Docs & help refreshed** to match the new flow (README, manual, in-app
  “How to get started”).

## [1.4.1] — 2026-06-29

**A clearer repertoire view — openings named by their ECO names.**

- **Repertoire tree, reorganised.** The repertoire page is no longer one long,
  endlessly-scrolling move list. It now shows your **named variations** as a
  **collapsible tree**: a handful of opening names up top, each expanding to its
  moves (the straight line opens to the first real branch in one click).
- **Openings named from the ECO database.** Each line is identified by its first
  moves against a built-in **ECO opening database** and grouped under its real
  opening name (e.g. *Caro-Kann Defense: Advance Variation*, *Sicilian Defense:
  Alapin Variation*). Where a line transposes into a foreign system that ECO can't
  name unambiguously (typical for setup systems like the **London**), the view
  falls back to your own — cleaned — chapter name instead of a wrong label.
- **Teaching chapters kept aside.** Introductions, instructive games and
  middlegame plans are collected into one **“Study material”** group at the end,
  so they don't clutter your opening variations.
- **Double-click a variation name** to train just that variation.
- **Blitz fix.** After a blitz round ends, **“Show solution”** now correctly
  marks the move on the board; the **“Idea”** line no longer shows raw Lichess
  arrow codes (`[%cal]`/`[%csl]`).
- **Clearer sidebar.** The section headers (Practice / Repertoire / Review /
  Explore) now stand out in the accent colour.

## [1.4.0] — 2026-06-28

**Two new ways to practise: a weak-spots radar and a timed blitz.**

- **Weak-spots radar.** The home screen now surfaces the positions you keep
  getting wrong as a **“Not solid yet”** card, with one button to drill exactly
  those — the most-missed first. This is separate from “Due today”: a position can
  be not due yet still trip you up every time, and now it won’t slip through. The
  **“Accuracy & mistakes”** page also gained a **“Drill all”** button to practise
  the whole mistake list at once instead of clicking each one. A single weak-spots
  round is capped so it stays short; the rest waits for the next round.
- **Blitz refresh.** A new **60-second sprint**: positions from your whole
  repertoire come fast, every correct move scores a point, and when the clock runs
  out you get your score and a restart. It’s a pressure-free speed drill, so it
  deliberately leaves your review schedule and mistake stats untouched — fast
  clicking can’t distort when things are next due. Start it from the home card or
  the **⏱ Blitz** entry in the sidebar.

## [1.3.0] — 2026-06-28

**A new look, a new icon, and notes are back.**

- **Refreshed colours & type.** The interface now uses a calm **blue** accent in
  light mode — on a subtle light-blue background with a distinct sidebar — and a
  warm charcoal with **green** in dark mode, set in a clean sans-serif. Switch
  under *View → Appearance*.
- **New app icon** — a faceted, dark Staunton knight in blue.
- **Per-opening notes are back.** Add a personal reminder to any opening from the
  “All openings” list (📝 button); it shows with a 📝 next to the opening.
- **One repertoire model.** Internal cleanup: the app now keeps a single
  position-based model of your repertoire (the old linear catalogue is gone), so
  the library, game review and side assignments all derive from the same trees.

## [1.2.0] — 2026-06-26

**A modern redesign.**

- **New look, light & dark.** A refreshed interface with an indigo accent, cleaner
  cards and spacing. Switch between **light and dark mode** under *View →
  Appearance* — the choice is remembered, and dark mode also picks a fitting board.
- **Fixed sidebar navigation.** A navigation rail on the left is now visible on
  every page, grouped *Practice / Repertoire / Review / Explore*, with the current
  page highlighted. It replaces the old “Go” menu; the familiar ⌘1–6 / R / E / D / T
  shortcuts still work.
- **Home is a dashboard.** The start page now shows a “due today” hero card with the
  train button plus at-a-glance cards (repertoires, positions, due this week).
- **More elegant typography.** Serif headings and numbers paired with a clean,
  humanist body font.
- **Streamlined training.** The position-based repertoire model is now the single
  training path; the old dormant linear-training code has been removed.

## [1.1.2] — 2026-06-24

**A home start page and smarter back navigation.**

- **New start page (home hub).** The app now opens on a clear home screen: the
  daily **“Train what's due (N)”** action with a today / tomorrow / this-week
  forecast (or a “try the samples” prompt for new users), plus tiles grouped
  *Practice / Repertoire / Review / Explore* that link to every part of the app.
  “Home” is now one place instead of two competing start screens.
- **“Back” returns to the previous page.** Every page’s back button now goes to the
  page you came from — stepping back through your path — and falls back to the home
  hub, instead of always jumping straight to the start.

## [1.1.1] — 2026-06-23

**Live language switching, plus fixes and a consistency pass.**

- **Language switch is now live.** Pick English or German under *View → Language*
  and the whole interface switches **immediately** — no restart needed. Window
  size, the current page and all your data are kept.
- **Due-today overview:** the per-opening *train* button could render as an empty
  box on wider windows — fixed. Scrollbars are now clearly visible, and the
  unnecessary horizontal scrollbar is gone.
- **Design consistency:** every page’s back button now reads *Back to start* and
  returns there reliably; page headers and margins are unified across the app.
- **Review games:** a clear, actionable message when macOS blocks a protected
  folder (Downloads/Desktop/Documents) instead of a raw error, and the file
  dialog opens in the folder where your PGNs are.
- **Opening explorer:** *Take back* now steps all the way back to move 1, and
  *Restart from move 1* reliably returns to the starting position.

## [1.1.0] — 2026-06-22

**Position-based spaced repetition, an in-app repertoire editor, and branched
repertoires.** The biggest update so far — daily review is now Chessable-style.

- **Daily review, position by position.** A new **“Due today” overview** breaks
  down what’s due per opening (*X due · Y new*), forecasts today / tomorrow /
  this week, and lets you drill a single opening. After each answer it shows when
  the position is next due. Transposing lines share one card, so nothing is
  reviewed twice. The line-by-line **“play a line”** mode stays available.
- **Loading a PGN now feeds the review automatically** and keeps its variations,
  so “Due today” fills for any loaded repertoire — not only migrated data.
- **Repertoire editor with variations.** Build and correct repertoires move by
  move in the app (add lines, promote a variation to the main line, delete,
  comment, export to PGN); your edits are kept across reloads.
- **One single load path** that preserves branches and comments; the separate
  “import as trees” entry is gone.
- **Player color auto-detected** from the file name on load, and rare first moves
  (1.b3, 1.g3, 1.Nc3 …) are grouped correctly.
- **UX polish:** sparring and the Lichess explorer reachable from the menu;
  friendlier empty states and onboarding; clearer move feedback; editor
  move-list no longer jumps to the top when you click a later move.
- **Stability:** fixed a crash on quit (background worker threads weren’t always
  stopped before shutdown).

## [1.0.4] — 2026-06-14

**Interface quality-of-life.**

- **Selectable board colors.** New menu *View → Board color* with four themes —
  Green (default), Wood, Blue, Grey — applied instantly and remembered.
- **File and Go menus with keyboard shortcuts.** A proper menu bar: *File* → Load
  PGN (⌘O), Load folder (⇧⌘O); *Go* → Home (⌘1), All openings (⌘2), Analysis
  (⌘3), Progress (⌘4), Review games (⌘5), Repertoire check (⌘6).
- **Evaluation bar aligned to the board** — it now starts and ends exactly at the
  board’s top and bottom edges.

## [1.0.3] — 2026-06-14

**Wording polish.**

- Renamed the German label of the Stockfish repertoire scan from
  “Repertoire-TÜV” to the clearer **“Repertoire-Prüfung”**. The English label
  (“Repertoire check”) is unchanged.

## [1.0.2] — 2026-06-14

**Easier Lichess explorer and first steps.**

- **One-click Lichess token setup.** The “🔑 Lichess token” button opens a guided
  dialog with a *“Create token on Lichess”* button — the token page opens in your
  browser already filled in, with no permissions to tick.
- **Help → Getting started** — a short in-app guide to the key flows.
- **Help → Open project website** links to the GitHub repository.
- Fixed: the About dialog showed a stale version number.

## [1.0.1] — 2026-06-12

**Friendlier first start.**

- **Three sample openings included** (Italian Game, Caro-Kann, Queen’s Gambit
  Declined): on first start, one click on *“🎁 Try the sample openings”* and you
  can explore every feature immediately — no own PGN needed yet.
- **The interface follows your system language** (English/German) on first start;
  switch any time via *View → Language*.
- The first-start screen is now fully translated.

## [1.0] — 2026-06-12

**First public release** — a free, open-source chess opening trainer for the Mac.

- Practice your own **White & Black opening repertoires** (PGN import) with
  spaced repetition (“due today”).
- **Stockfish built in** (no installation): repertoire check, “was my move good?”,
  evaluation bar, and sparring against the engine.
- **Lichess opening explorer** — see what is played in real games (requires a free,
  no-permission Lichess API token).
- **Review your games** — load a PGN of your played games and see where you left
  your repertoire and where you blundered.

[1.7.0]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.7.0
[1.4.1]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.4.1
[1.4.0]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.4.0
[1.1.2]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.1.2
[1.1.1]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.1.1
[1.1.0]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.1.0
[1.0.4]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.0.4
[1.0.3]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.0.3
[1.0.2]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.0.2
[1.0.1]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.0.1
[1.0]: https://github.com/vancoeur/chess-opening-trainer/releases/tag/v1.0
