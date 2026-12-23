# Kindle Highlights Recovery

**Get back the Kindle highlights that stopped showing up in `My Clippings.txt`.**

Since a firmware update in mid-2026 (around 5.19), Kindles no longer append new
highlights to `documents/My Clippings.txt`. Nothing is lost: the device now
keeps every highlight, note and bookmark in a SQLite database. This tool reads
that database, matches each highlight against the book's text, and gives you:

- an up-to-date **`My Clippings.txt`** in the Kindle's own format, ready for
  Readwise, Clippings.io, Obsidian plugins and other importers
- a **readable HTML page per book**, with search, sorting, dark mode and
  "copy all", plus an `index.html` that links every book
- **Markdown** and **JSON** exports

Everything runs on your computer and nothing is sent anywhere.

> **Works with:** books you added yourself (Send to Kindle, sideloaded KFX, and
> DRM-free AZW3/MOBI files such as the ones calibre makes).
> **Doesn't work with:** books bought from the Kindle Store. Those are DRM-protected,
> so their text can't be decoded. They're listed, and skipped with a message.

---

## Contents

- [Quick start (Windows)](#quick-start-windows)
- [No cable: the Kindle app for Windows](#no-cable-the-kindle-app-for-windows)
- [macOS and Linux](#macos-and-linux)
- [Command line](#command-line)
- [What you get](#what-you-get)
- [How it works](#how-it-works)
- [Troubleshooting](#troubleshooting)
- [Privacy](#privacy)
- [Development](#development)
- [Credits and license](#credits-and-license)

---

## Quick start (Windows)

On Windows the app reads your highlights from either of two places, so you don't
need to copy anything by hand:

- **Kindle (USB):** the Kindle itself, plugged in with a cable.
- **Kindle app:** the [Kindle app for Windows](#no-cable-the-kindle-app-for-windows),
  after the Kindle syncs over Wi-Fi. No cable needed.

Pick one with the buttons at the top of the window. **Help** (top-right corner)
explains how each one works.

1. **Install Python 3.10 or newer** from [python.org](https://www.python.org/downloads/).
   In the installer, tick **"Add python.exe to PATH"**.
2. **Download this project.** Click **Code → Download ZIP** on GitHub and unzip it
   somewhere permanent, such as `Documents\kindle-highlights-recovery`. You can
   also clone it:
   ```
   git clone https://github.com/K3yg/kindle-highlights-recovery.git
   ```
3. **Double-click `install.bat`.** It installs the four libraries the book decoder
   needs and adds a **Kindle Highlights Recovery** shortcut to your Desktop and
   Start Menu.
4. **Plug in your Kindle with a data cable and unlock it.** Windows can't see
   the Kindle's storage while the lock screen is showing.
5. Open **Kindle Highlights Recovery**. It finds the Kindle by itself and
   lists **every book on it**, with how many highlights each one has.
   - **One book:** double-click it.
   - **Several:** tick them (or use **Select all**), then click **Export**.
   - Type in the search box to find a book quickly.

The interface is available in **English and Portuguese** (top-right corner);
the exported pages follow the same language.

The results go to `Documents\Kindle Highlights` (you can change this at the
bottom of the window). When it finishes, the book page or the index opens in
your browser.

The first time, the app copies each book off the Kindle once to work out which
file is which book (the ASIN inside the file is the only reliable link, since
file names usually don't carry it). The copies are cached in
`Kindle Highlights\.kindle`, so later runs only copy new or changed books.

The first time, the app starts from the Kindle's own `My Clippings.txt`, so the
entries it wrote before the firmware change are kept. After that it only adds
what's missing and never duplicates an entry.

## No cable: the Kindle app for Windows

The Kindle app for Windows keeps the same highlight database as the Kindle, so
the app can read your highlights from it instead of from the device. Thanks to
`xl743` for working this out in #2.

1. On the Kindle, turn on Wi-Fi and sync (**Settings → Sync Your Kindle**).
2. Install the **Kindle app for Windows** from the Microsoft Store and sign in
   with the same Amazon account.
3. In the Kindle app, download the books you highlighted.
4. Open Kindle Highlights Recovery and choose **Kindle app** at the top.

The app reads everything from
`%LocalAppData%\Packages\AMZNKindle.AmazonKindleReadingApp_…\LocalState`:

| What | Where |
|---|---|
| The annotation database | `annotations\internal\amzn1.account.<ID>\ksdk_annotation_v1.db` |
| The books | `Classic\Content`, KFX files named `.azw` |

The database is copied before reading, so the Kindle app can stay open. The
books are copied with a `.kfx` extension into `Kindle Highlights\.kindle-app`.
Books you highlighted but haven't downloaded in the app show up as **not
downloaded in the app**. As with the USB route, books bought from the Kindle
Store are DRM-protected and get skipped.

## macOS and Linux

With [libmtp](https://libmtp.sourceforge.net/) installed, the app and `sync` read
the Kindle over USB, as on Windows. Without it, you can still
[copy the files yourself](#copying-the-files-yourself).

```bash
brew install libmtp                 # macOS (Homebrew)
sudo apt install libmtp9            # Debian and Ubuntu (libmtp9t64 on recent versions)

git clone https://github.com/K3yg/kindle-highlights-recovery.git
cd kindle-highlights-recovery
python3 -m venv .venv && source .venv/bin/activate
python3 -m pip install -r requirements.txt

# Plug in the Kindle, unlock it, then:
python3 -m khr sync                 # from the terminal
python3 -m khr gui                  # or the graphical app
```

- Quit calibre, OpenMTP and anything else that uses the Kindle first. Only one
  program can be connected to it at a time.
- The Kindle is only read. Nothing on it is changed.
- On Linux, libmtp's device rules give access to whoever is logged in at the
  computer. Over SSH you may get "can't be opened", because the user has no
  permission for the USB device.
- Tested on macOS and Debian 13 with a 12th generation Paperwhite.

The GUI uses Tkinter. If it's missing, install `python-tk` with Homebrew or your
Linux distribution's `python3-tk` package.

### Copying the files yourself

Kindles that show up as a USB drive don't use MTP, so use this for them too.

**1. Copy the files**

Connect the Kindle and copy:

| What | Where on the Kindle |
|---|---|
| The annotation database | `system/ksdk/.annotations/amzn1.account.<ID>/ksdk_annotation_v1.db` |
| Your books (`.kfx`) | `documents/` (sometimes in subfolders such as `documents/Downloads/`) |

`.annotations` is a **hidden folder**. On macOS press <kbd>⌘</kbd> <kbd>⇧</kbd> <kbd>.</kbd>
in the file browser to show hidden files. On Linux press <kbd>Ctrl</kbd> <kbd>H</kbd>.

Recent Kindles connect over MTP, which macOS doesn't support natively. Use
[OpenMTP](https://openmtp.ganeshrvel.com/) (free) to browse the device.
On Linux, most file managers support MTP through `gvfs`. You can also use `jmtpfs`.

Put everything in one folder, for example:

```
~/kindle-backup/
├── ksdk_annotation_v1.db
├── My Clippings.txt        (optional, from documents/; copy it into your output folder to keep old entries)
├── Some Book - Author.kfx
└── Another Book - Author.kfx
```

**2. Run it**

```bash
# Graphical app: click "Use files copied from it…" and pick the folder.
python3 -m khr gui

# Or from the terminal:
python3 -m khr export --db ~/kindle-backup/ksdk_annotation_v1.db --books ~/kindle-backup
```

## Command line

Run these from the project folder.

```bash
python -m khr gui                                  # the graphical app (also the default)

# Kindle connected: copy what's needed and export everything
python -m khr sync
python -m khr sync --asin B0EXAMPLE123 --out D:\Highlights

# Files you copied yourself (any OS)
python -m khr list   --db ksdk_annotation_v1.db --books ./books
python -m khr export --db ksdk_annotation_v1.db --books ./books ./more-books/Book.kfx
```

Options for `sync` and `export`:

| Option | Meaning |
|---|---|
| `--asin A B …` | Only these books. `list` shows the ASINs. Default: every book. |
| `--out DIR` | Output folder. Default: `./kindle-highlights` |
| `--format html,md,json` | Which files to write. Default: all three. |
| `--no-clippings` | Don't touch `My Clippings.txt`. |
| `--lang en\|pt` | Language of the HTML and Markdown pages. Default: the system's. |
| `--clippings FILE` | `export` only: update this file instead of `<out>/My Clippings.txt`. |

## What you get

```
Kindle Highlights/
├── index.html              every exported book, with highlight counts
├── My Clippings.txt        Kindle format, UTF-8 with BOM, only ever appended to
├── the-book-title.html     reading page: search, date/reading order, dark mode, copy all
├── the-book-title.md       Markdown: quotes, notes, pages
└── the-book-title.json     everything, for scripts
```

- **Notes** are attached to the highlight they were written on. A note with no
  highlight is kept as a standalone entry.
- **Page numbers** come from the book's own page list, so they match what the
  Kindle shows. A book without a page list has no page numbers.
- **Kindle locations** ("Location 1234") are not written. The database doesn't
  store them and they can't be derived exactly, so a guessed number would look
  real but be wrong.
- **Duplicates.** Entries are matched on their text (ignoring spacing) plus the
  page, including entries the Kindle wrote itself in another language.

## How it works

1. **Annotations.** `ksdk_annotation_v1.db` stores each highlight as a pair of
   positions inside the book, not as text. The same annotation can appear in
   several tables (synced, staging, unsynced edits, device-only). The tool reads
   them all, keeps the most local copy and drops anything deleted on the device.
2. **Text.** The `.kfx` book is decoded with
   [kfxlib](vendor/README.md), and the text between the two positions is
   extracted. Separate paragraphs stay on separate lines.
3. **Pages and chapters** come from the book's navigation data.
4. **Matching books.** A book file is matched to its annotations by the book ID
   (ASIN) inside the file, never by its name or title. On the device, a file
   whose name carries an ASIN is identified from the name; any other file is
   copied once and searched, and copying stops as soon as every highlighted
   book has been found.

## Troubleshooting

**"No Kindle found"**: unlock the Kindle and make sure the cable carries data
(some cables only charge). Wait a few seconds after plugging in. If it still
fails on Windows, open File Explorer: the Kindle should appear under *This PC*.

**"The Kindle is plugged in but can't be opened"** (macOS, Linux): another program
has it open, or an earlier connection was closed. Some Kindles stop responding
when that happens. Quit the other program, then unplug the Kindle and plug it in
again.

**"Annotation folder not found"**: the Kindle may be on older firmware that
still writes `My Clippings.txt` itself, in which case you don't need this tool.
Otherwise, unlock it and try again. If your Kindle doesn't show a `system`
folder at all, use the [Kindle app](#no-cable-the-kindle-app-for-windows) instead.

**"The Kindle app has no highlights yet"**: sync the Kindle over Wi-Fi, then open
the Kindle app and give it a moment to sync before clicking **Read again**.

**"DRM-protected, skipped"**: it's a Kindle Store purchase, and its text can't
be decoded.

**"book file not found" / "not on the Kindle"**: the book isn't on the device any
more (archived or deleted), or it's in a format the tool can't read (PDF, for example).

**AZW3 and MOBI books** are read without kfxlib (`khr/azw3.py`). Their highlight
positions are byte offsets in the book's HTML, which the tool rebuilds the way the
Kindle does. These books have no page numbers in the export.

**A database other than `ksdk_annotation_v1.db`** (for example `_v2`): Amazon
changed the format again. Please [open an issue](https://github.com/K3yg/kindle-highlights-recovery/issues).

## Privacy

Everything runs locally and the tool makes no network requests. The HTML pages
don't load web fonts or scripts either. The annotation database contains your
Amazon account ID, so don't share it publicly. This repository's `.gitignore`
excludes databases, books and exports.

## Development

```bash
python -m unittest -v        # no Kindle or book needed
```

| Module | Role |
|---|---|
| `khr/annotations.py` | reads the annotation database |
| `khr/book.py` | opens a KFX book via kfxlib, resolves positions to text, pages, TOC |
| `khr/azw3.py` | opens AZW3/MOBI books (KF8 reassembly, PalmDOC), resolves positions to text |
| `khr/export.py` | combines both, attaches notes, writes JSON and Markdown |
| `khr/clippings.py` | reads and appends to `My Clippings.txt` |
| `khr/html_page.py` | book pages and the index |
| `khr/device.py` | copying files from the Kindle over MTP |
| `khr/kindle_mtp.ps1`, `khr/libmtp.py` | the MTP side of that: Windows, and macOS/Linux |
| `khr/gui.py`, `khr/__main__.py` | the app and the command line |
| `khr/i18n.py` | English and Portuguese strings, saved settings |

Contributions are welcome. Testing with other Kindle models and other export
formats would be especially useful.

## Credits and license

- **kfxlib** by John Howell (jhowell), from the
  [KFX Input](https://www.mobileread.com/forums/showthread.php?t=291290) calibre
  plugin, does the actual KFX decoding. It's vendored unmodified under the GPL v3.
  See [vendor/README.md](vendor/README.md).
- [aakar/KFX-Highlights](https://github.com/aakar/KFX-Highlights) first
  documented where the annotations moved to. This project is an independent,
  cross-platform implementation and shares no code with it.

Licensed under the **GNU General Public License v3.0**. See [LICENSE](LICENSE).
This project isn't affiliated with Amazon. Kindle is a trademark of Amazon.com, Inc.
