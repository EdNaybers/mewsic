# Mewsic: the guide

Everything is in the window: there are no files to edit and no commands to learn. This page is for looking something up.

## The first start

Mewsic asks three things: which folders hold your music, which look you like, and four choices about what it may do in the background. All of it is in Settings later, under the sliders button at the top right. Settings, About, shows the three steps again.

## Finding music

- **Albums, Artists, Composers** open on 12 picked at random. The list beside **Show** switches to another set: by letter, by genre, by decade or period, with hearts, newest, recently played, most played, not played yet, or all.
- **Search** (Ctrl+F) looks through artists, albums and songs at once.
- **Genres** come in two levels, a family (Rock) and its styles (Post-Rock). They are read from the tags of your files, filled in from the artist's other albums, looked up if you want, or set by hand. The Genres page shows which is which. Up to 21 can be included and 21 left out at the same time.
- **Composers** have one name each, however the tags spell it, and their tracks are gathered into works.
- Covers come from a picture in the album's folder (`cover.jpg`, `folder.jpg` and the like), from inside the files, or from the picker in an album's menu.

## Playing

- Click an album's play button, double-click a song, or drop files and folders on the window. Files from outside your library play from where they are, without being added to it.
- **Random albums** plays whole albums, picked at random. **Shuffle** in the bar mixes songs.
- **Next album** (the leaping cat beside Next, or Ctrl+Shift+Right) goes on to the next album in the queue. If the queue has no other album, one is added and played, picked at random from what the Albums page is set to: the genres chosen under "By genre", which count whenever any are chosen, or the part of the library the page shows (a letter, a decade, the hearted ones, the hi-res ones, those not played yet). With neither, the pick is from the whole library. The paw (see Lately) says where the album came from. Albums that are in the queue already are passed over while there are others.
- **Right-click the leaping cat** to choose what the next album has in common with this one: the same artist, the same style, or the same decade. It is picked at random from those, put in after this album, and played.
- The heart keeps a song or an album. All of them are in the auto playlist **Favorites**.
- **Leveling** (the button with the bars, beside the volume; while it is on, a second icon stands beside them):

| Setting | What it does |
|---|---|
| Off | Nothing is changed, and nothing is measured |
| Track | Every song at the same loudness |
| Album | Albums at the same loudness, with their own ups and downs kept |
| Auto | Album when an album plays in order, Track otherwise |

Each song is measured once, in the background. "Quiet passages" in the same menu can lift the soft parts of wide-ranging recordings.

- **Tone**, in the same menu under the leveling, and in Settings: ten bands from the lowest bass to the highest treble, each up or down by 12 dB, and eight settings to start from. Draw a slider, or click above or below it: every click is half a decibel. Off, the equalizer is not in the sound's path at all. On, the music is turned down by as much as the raised bands need, so that nothing clips.

- **Follow each track's sample rate** and **exclusive output**, for those who want every bit untouched, are in Settings, Sound output. Both are off. On Windows there is exclusive output only: it gives Mewsic an output to itself and plays each track at its own sample rate. Without it, Windows runs each output at the one rate set in its Sound settings, and Mewsic converts to that with its best resampler.

## The queue

- The **Queue** page lists what plays next. Drag a track to another place, or select it and press Alt+Up or Alt+Down. Held at the top or the foot of the list, the list scrolls under it. Delete takes the selected track out of the queue. Your files are never touched by any of this.
- **Undo** (the round arrow on the page, Ctrl+Z there, or Undo in Lately) takes back a move, a removal, an addition, Clear, and "Shuffle tracks" and "Shuffle albums", thirty steps deep. What is playing goes on playing.
- With **Shuffle** on, the page shows the shuffled order, and a move changes only that: the queue's own order comes back when Shuffle goes off. The line under the heading says which of the two a move changes. **Keep this order** makes the order you see the queue's own and switches Shuffle off.

## Lately

The paw beside the Back button, or Ctrl+L: the last six things Mewsic did or has to say, the newest first, until Mewsic closes. What can be done about one is a button beside it: Undo after a change to the queue or a playlist, "Turn it off" for the sleep timer. The button goes when it no longer applies.

- A dot on the paw: there is something you have not looked at yet, or a question.
- What is still going on, such as covers being looked up, shows there how far it is.
- A press that cannot do anything says why in one line over the foot of the page, for eight seconds. The compact player shows no such line, only the paw.

## Sleep timer

The moon in the player bar: the music stops by itself.

| Choice | The music stops |
|---|---|
| After this track | when the track that is playing ends |
| After this album | when the album that is playing ends: the list says how many more tracks that is |
| 15 min to 2 hours, or a number of minutes of your own | when the time is up. It is turned down over the last eight seconds, and Play goes on from that place. |

With "let the track finish first" ticked, a timed stop waits for the end of the track that is playing when the time is up. Repeat and "When the queue ends" do not get past the timer: the music stops there all the same. While the timer is set, the moon is lit and says what it waits for. A click on it changes the timer or turns it off.

## The compact player

The button in the header that shows a small window, or Ctrl+M, swaps the big window for a small one: the cover, title, artist and album, the progress, previous, play, next and next album, the heart, "add to a playlist" and the sleep timer.

- It is the same Mewsic: the same queue and the same sound. The music plays on through the change, both ways.
- Drag it by any place that is not a button.
- Ctrl+M again, the button in its corner, or a double-click on the cover brings the big window back: where it stood, on Windows, on X11 and on COSMIC (other Wayland desktops place it themselves).
- While the small window shows, the big one costs nothing: no visualizer, no lyrics clock, no dancing Mew, no pages redrawn, no cover copies made ahead.
- Closed as the small window, Mewsic starts as the small window.

Where it stands:

- It starts down in the right corner of the screen, comes back wherever you leave it, and stays on top of other windows. The **pin** in its top row switches "on top" off and on, and so does Settings, under "Compact player". The pin is filled while it is on and an outline while it is off.
- It always has the same size. What Mewsic has to say is behind the paw in its top row.
- On a Linux desktop that runs on Wayland, the pin does a little more, because such a desktop places every window itself. Pinned, the compact player is a panel fastened to the screen: on top, at the place you drag it to, and there again next time. Right-click it for "Back to the bottom right corner", for the next screen if you have more than one, and for unpinning. Unpinned, it is an ordinary window that the desktop places. A window that fills the whole screen (a film, a game) covers the pinned player, as it covers the desktop's own bars. Starting Mewsic again while the pinned player shows (a click on its launcher or in the dock) brings the big window back. This needs a desktop with "layer shell": COSMIC, KDE Plasma, Sway, Hyprland and others have it, GNOME does not, and there the pin is not shown.

## Themes

- The palette button in the top bar lists every theme with its colors. The list stays open, so you can try several. Settings has the same choice under "Look".
- The four **Copycat** themes, at the top of the list, take their colors from the cover of the album that plays, and change in one step when the album does. Where a cover has too few, a metal or a night blue of their own fills in.
  - **Copycat Prowl** and **Copycat Pounce** take one color: the cover's main one. The ground is tinted with it, more so the more of the cover has it. The play button, the sliders and whatever is marked (the page you are on, the track that plays) are in it. The rest is a quiet silver. Prowl is as deep as the other dark themes, Pounce a shade lighter.
  - **Copycat Calico** and **Copycat Tabby** always have two: the ground in one color, and everything that is highlighted in another (what is marked, the hearts, the play button, the sliders, the switches, the headings). Calico is the deep one, Tabby the lighter.
    - A cover with two clear colors gives those two: its main color in the ground, its second in the highlights.
    - A cover with one color gives that color in the ground and gold in the highlights (copper over sea green and yellow-green).
    - An orange, golden or yellow cover keeps its color in the highlights, over a night blue ground.
    - A cover in red and black gives a black ground with red highlights, in all four themes.
    - So they look different from Prowl and Pounce, except on those red and black covers.
  - The main color is the one most of the cover has. Brown, tan, beige and skin count for little beside a clear color.
  - All four are dark whatever the cover: a white cover gives the same depth as a black one.
  - The ground never comes out brown, olive or khaki. For a cover in orange or yellow it stays next to charcoal in Prowl and Pounce (in Calico and Tabby it is the night blue), for yellow-green it leans to pine green, for red to wine red (black, where the cover is red and black), and the cover's color shows where it is light enough to be itself: amber, gold or lime in what is marked and on the buttons.
  - A cover in black and white or gray, an album without a cover, and nothing playing give charcoal and silver in Prowl and Pounce, charcoal and gold in Calico and Tabby.
  - With Shuffle on across albums, the colors change with every track.
- **Housecat** takes the accent color of your desktop, is dark or light as the desktop is, and changes along when you change either there.
  - COSMIC, GNOME (from 47 on), KDE Plasma 6 and Windows tell programs their accent color. On a desktop that only says whether it is dark or light, Housecat is steel and silver. On one that says nothing, it is dark as well.
  - Your color stays exactly as it is wherever it can be read on the theme's grays. Where it cannot, it is made lighter or darker, only as far as it takes: a deep red stays a red. A desktop set to high contrast gives stronger lines and writing.
  - Mewsic asks the desktop only while this theme is in use or the list of themes is opened, and it is told of changes. It never keeps looking.
- A playlist can have a theme of its own (see Playlists). While it plays, that one shows.

## Playlists

- The icon with three lines and a plus adds one song. The + on a cover adds an album, or everything by an artist or composer. The right-click menus do both. Every time, Lately has Undo.
- **Auto playlists** fill themselves. The + beside the heading makes one with a rule of your own.
- The small arrow beside PLAYLISTS imports `.m3u`, `.m3u8`, `.pls` and `.xspf`. Your own playlists can be saved as `.m3u8`.
- The palette button on a playlist's page gives it a theme, which comes on when the playlist plays and goes when something else does.

## Now playing

- **Lyrics** are taken from a `.lrc` or `.txt` file beside the song, from inside it, or from LRCLIB when you ask. Timed lyrics follow the song, and a click on a line goes there.
- **Visualizer**: the list at the top right has MilkDrop, 12 drawn scenes and 10 shapes from Wave.js. The heart beside it keeps what you like, and **♥ Favorites** plays only those.
- **MilkDrop**: the Presets button opens its menu, with search, groups, and whether the preset changes every song or every album. Presets of your own: put `.milk` files into the folder that Settings, Look names, and start Mewsic again.
- While the graphics chip is nearly full, the visualizer draws lighter by itself. Away from its page it draws nothing.
- The picture keeps a shape between a square and a wide screen's (2.4 times as wide as high), in the middle of the room the window leaves it.

## Keys

| Key | |
|---|---|
| Space | Play or pause |
| Ctrl+Right, Ctrl+Left | Next, previous |
| Ctrl+Shift+Right | Next album |
| Ctrl+F | Search |
| Ctrl+M | The compact player, and back |
| Ctrl+L | Lately: what Mewsic did last |
| Alt+Up, Alt+Down | Queue page: move the selected track up or down |
| Delete | Queue page: take the selected track out of the queue |
| Ctrl+Z | Queue page: undo the last change to the queue |
| Ctrl with + and - | Larger and smaller, Ctrl+0 goes back to 100% |
| Alt+Left | Back |
| F11 | Fullscreen visualizer. Escape leaves it. |
| Left, Right | Fullscreen: another scene |
| Up, Down, R, F, M | Fullscreen with MilkDrop: previous, next, random, keep it, menu |

The media keys work too, and so do the desktop's sound applet on Linux and the media panel beside the volume on Windows.

## Where things are

| | Package (`.deb`) | Folder version |
|---|---|---|
| The program | `/usr/share/mewsic-player` | the folder you unpacked |
| Index, playlists, hearts, settings, fetched covers and lyrics | `~/.local/share/mewsic` | the same, or `data` in the folder if you made one there |
| Small copies of covers (safe to delete) | `~/.cache/mewsic` | the same, or `data/thumbs` |
| Daily backups | `~/.local/share/mewsic-backups`, or where you say | the same, or `backups` in the folder |
| What a restore replaced (the two newest) | `~/.local/share/mewsic/replaced` | the same, or `data/replaced` |
| Messages, for problem reports | `~/.local/share/mewsic/mewsic.log` | the same, or `data/mewsic.log` |

On Windows:

| | Installed | Portable zip |
|---|---|---|
| The program | `%LOCALAPPDATA%\Programs\Mewsic` | the folder you unpacked |
| Index, playlists, hearts, settings, fetched covers and lyrics | `%LOCALAPPDATA%\Mewsic` | `data` in the folder |
| Small copies of covers (safe to delete) | `%LOCALAPPDATA%\Mewsic\Cache` | `data\thumbs` |
| Daily backups | `%LOCALAPPDATA%\Mewsic Backups`, or where you say | `backups` in the folder |
| What a restore replaced (the two newest) | `%LOCALAPPDATA%\Mewsic\replaced` | `data\replaced` |
| Messages, for problem reports | `%LOCALAPPDATA%\Mewsic\mewsic.log` | `data\mewsic.log` |

Paste a line that starts with `%LOCALAPPDATA%` into File Explorer's address bar to go there.

Mewsic writes nothing beside your music, unless you switch on "Also save fetched covers into the album folder". Which app opens a music file on a double-click is changed only by the button in Settings, and the same button gives it back. On Windows, Mewsic only adds itself to the "Open with" list of music files; which app opens them stays your choice, in Windows' Settings under Default apps.

## What goes online

Nothing, until you ask for it or switch it on. Each has a switch of its own: covers, lyrics, genres (a few artists at a time), and the check for a new version. Then the names of artists, albums and songs go to:

- MusicBrainz and the Cover Art Archive: covers, genres
- Wikimedia Commons and Wikidata: pictures of artists
- LRCLIB: lyrics. It is also told how long the song is, in seconds, to find the right recording

With "Check for a new version" switched on (Settings, About), Mewsic asks GitHub once a day which version is the newest. It sends nothing about you or your music, and it downloads and installs nothing. It is off unless you switch it on.

## If something is wrong

- **A song is skipped**: a line over the foot of the page says why, and so does Lately. On Linux, WMA needs the package `gstreamer1.0-plugins-ugly`, AIFF `gstreamer1.0-plugins-bad`. They are installed along with Mewsic unless your system leaves out recommended packages. The Windows version has all of them inside.
- **An album has no cover**: right-click it, "Find a cover online". Settings, Music library, **Library check-up** lists every album without a cover, a year or a genre.
- **Songs are missing**: Settings, Music library, checks the folders again. Files whose names are written in an old encoding are left out, and Mewsic says so.
- **A drive with music was not connected**: its songs stay in the library, with their play counts and their places in playlists, and play again once the drive is back. The same when a large part of a folder is missing at once. If that music really is gone: Settings, Music library, "Forget missing tracks" shows what would go, folder by folder, and asks. What goes missing while it asks is not part of the answer.
- **It feels slow**: on Linux, Settings, "If something feels slow", switches on a log of what it does.
- **It will not start**: `mewsic-player --check` in a terminal says what is missing. On Windows, open a terminal in the folder Mewsic is in and run `.\mewsic-console.exe --check`.
- **Windows says it protected your PC**: that is Windows meeting a program it has not seen often and that is not signed with a bought certificate. "More info", then "Run anyway". How the files are built is in the open, in this repository.
- **No sound on Windows after choosing exclusive output**: another app holds that output, or the device does not let itself be taken. Settings, Sound output, back to "Follow the system".
- **MilkDrop says it could not start, on Windows**: it needs OpenGL 3.3 from the driver of the graphics chip. A current driver from the chip's maker (Intel, AMD or NVIDIA) brings it. The 22 lighter scenes need no driver.
- **Everything is too small or too large on Windows**: Mewsic follows the scaling in Windows' Settings under System, Display, as it was when Mewsic started. After changing it there, close Mewsic and open it again. Ctrl and + or - change the size inside Mewsic.
- Everything else: [tell me](https://github.com/EdNaybers/mewsic/issues).
