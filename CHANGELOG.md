# What's new in Mewsic

## 2.4.2 (January 1, 2027)

One new theme, and clearer icons. Apart from that, the program was read through from end to end, twice and by different eyes: for what it costs, for what was left lying about, and for what could go wrong.

### New

- **Housecat, a theme that follows your desktop.** It takes the desktop's accent color, is dark or light as the desktop is, and changes along when you change either. The color stays exactly as it is wherever it can be read, and is made lighter or darker only as far as it takes. For COSMIC, GNOME (from 47 on), KDE Plasma 6 and Windows. It is in the list of themes, under FROM THE DESKTOP.
- **Clearer icons in the player bar.** The bars beside the volume stand for the sound: leveling and tone controls are behind them. While leveling is on, an icon for it joins them. The decibels are gone from the bar and from the Now playing page; they are in that menu, and follow the song there. The visualizer, which had the bars until now, has an icon of its own: a swirl.

### Lighter

- **Paused, it rests.** The clocks behind the time display, the lyrics and the performance log stop when nothing moves, and when the window is minimized or covered. Paused, Mewsic used to wake the processor 14 times a second; now it is once or twice.
- A search with two letters waits a quarter of a second, so that typing a longer word does not stop to draw half the library.
- The part that talks to the internet is loaded when it is first used, not at every start.

### Mended

Your library:

- **A song that does not answer is not a song that is gone.** A file its drive cannot read for a moment, or a linked folder whose drive is not connected, stays in the library and in its playlists. It used to be taken for deleted.
- **"Forget missing tracks" drops what it has shown, and nothing else.** What goes missing while the question is on the screen waits for the next check.
- **Two copies of an album are two albums**: an old edition and a new one, or the same album twice. They used to be one, in which every song played twice. An album whose songs lie in several folders stays one. What you gave an album (a heart, a cover, a genre) and its plays stay with its songs, also when the other copy is deleted or one of them gets a new title.
- Discs in folders of their own (CD1, CD2, or "... (Disc 2)") play one after the other also when the tags do not say which disc a song is on. Both first songs used to play first, then both second ones.
- A cover that was replaced by another under the same name shows up, and Copycat takes its colors from it, even while the album plays.
- The loudness of an album follows when a song in it is replaced, removed or added.
- Taking the last music folder off the list empties the library, as the question has always said. It now says what goes with it.
- A search for % or _ finds those signs, not everything.

The queue:

- The song that plays counts as played when you start another album in the middle of it, if enough of it was heard.
- Play on an empty list no longer clears the queue.
- With Repeat one on, a song that cannot be played is passed over, not tried again and again.
- An error that comes late no longer stops the song that was started since.
- A song that has left the library drops out of the saved queue, and the rest stays. Whatever is wrong with the saved queue, Mewsic starts.

The sound:

- **The sliders of the tone controls stay with the hand.** The list they are in grew and shrank with its lines of text while a slider was drawn, and the slider moved away under the pointer, at times even the wrong way. Now the list keeps its size. A click above or below a slider is half a decibel, and so is a notch of the wheel; a click used to send it to where the pointer was.
- In Settings, the wheel scrolls the page and no longer moves the sliders it passes.
- On Windows, and on Linux systems with a newer GTK, the numbers of the tone controls stood a little beside their sliders. They stand above them now.
- **The tone controls make room first.** A band raised while music plays could distort the loudest notes for half a second. Now the music goes down before the band goes up.
- Where another program has set the sound system's sample rate meanwhile, Mewsic leaves it alone.

Files:

- A playlist saved over an older one takes its place only when it is complete, and it cannot take the place of a song.
- A backup that Mewsic could not open afterwards is refused before anything is replaced. The newest backup is never the one that is thinned out. A # or % in the name of a folder is no trouble any more.
- Windows: opening a playlist cannot make Mewsic call computers that the playlist names. The installer does not install into a folder that holds other things.
- An answer from the internet that is absurdly large is refused.

To look at:

- Scrollbars can be seen in every theme.
- On Windows, and on Linux systems with a newer GTK, three icons came out as blots: the exclamation mark and the question mark in Lately, and the little list on "Open the check-up".
- On a computer that draws slowly, a visualizer could hold back what the window had to say for seconds: the name of the next song, a cover that was just found. Now it comes through at once.
- The first start asks about covers and lyrics one by one, and says that the length of a song goes along to the lyrics service.
- Close to the end of a song with timed lyrics, the page went on trying to scroll past the last line for as long as it was open.
- In the light themes, the heart on a cover was dark on a dark spot. Now it can be seen.

### Tidier

- On Linux, a list of running programs shows it as **mewsic**, not as python3. The helper that makes small copies of covers is **mewsic-covers**; it comes and goes.
- Code that nothing used any more is gone.

## 2.4.1 (December 30, 2026)

Themes that take their colors from the cover, no more notices that push the window about, tone controls, a check-up for the library, and more ways to leap.

### No more notices

- **The notice bar is gone**, in the big window and in the compact player. It opened between the page and the player bar, and everything moved for it.
- **Lately**, the paw beside the Back button (Ctrl+L), lists the last six things Mewsic did or has to say, newest first, each with the time it was. What could be pressed on a notice is there: Undo, Turn it off, and the like, for as long as it still applies. A dot on the paw says there is something you have not looked at. The paw lights up for a second when a new line comes. What is still going on (covers being looked up, a folder being read) shows there how far it is.
- **A press that cannot do anything** (Next at the end of the queue, a song whose file is not there) still says so: one line over the foot of the page, for eight seconds. It lies over the page and the side menu keeps its place. Nothing moves.
- **The compact player never changes its size.** It has the paw in its top row and shows no line at all.

### New

- **Right-click the leaping cat** for another album by the same artist, of the same style, or from the same decade as the one that plays, picked at random. A plain click does what it did.
- **Tone controls**: ten bands, up or down by 12 dB, with eight settings to start from (more bass, less treble, warm, voices, quiet listening and others). In the list of the leveling button, and in Settings. **Off, the equalizer is not in the sound's path at all**, so the sound is untouched. On, Mewsic makes room for what is raised, so nothing clips.
- **Library check-up** (Settings, Music library): the albums without a cover, a year or a genre in one list, with what can be done about each beside it. An album leaves the list as soon as it has what it lacked.
- **Check for a new version**: in Settings under About, and off unless you switch it on. Then it asks GitHub once a day which version is the newest and says so in Lately. It downloads nothing and installs nothing. A button beside it asks once, now.
- **The cover in the player bar is larger** where the window is 900 wide or more.

### Four themes that take their colors from the cover

Four themes that take their colors from the cover.

- **Copycat Prowl, Pounce, Calico and Tabby**, at the top of the palette button's list under "From the cover". They take their colors from the cover of the album that plays, and change when the album does. Where a cover has too few, a metal or a night blue of their own fills in.
- **Prowl and Pounce: one color.** The cover's main color tints the ground, more so the more of the cover has it. Whatever is marked is in it, and so are the play button and the sliders. The second accent is a quiet silver. Prowl is as deep as the hand-made dark themes, Pounce a shade lighter.
- **Calico and Tabby: two colors, on every cover.** The ground is in one color and everything that is highlighted is in another: what is marked, the hearts, the play button, the sliders, the switches and the headings. Calico is the deep one, Tabby the lighter.
  - A cover with two clear colors gives those two: the main one in the ground, the second in the highlights. A green painting with magenta in it gives a green window with magenta highlights.
  - A cover with one color gives that color in the ground and a metal that goes with it in the highlights: gold, or copper over sea green and yellow-green. A blue cover gives midnight blue and gold.
  - An orange, golden or yellow cover keeps its color in the highlights, where it is light enough to be itself, and the ground under it is a night blue.
  - A cover without color gives charcoal and gold.
- **Black counts on red covers.** A cover in red and black, a fifth of it or more black and no other clear color in it, gives a black window with red in it, in all four. (By color alone it came out wine red, which is not what one sees on such a cover.) Red highlights are a clear red there, not a pink.
  - They do not repeat Prowl and Pounce, except on those red and black covers. Tried for 16,994 covers with one color, two and none: every other time, either the highlights or the ground are plainly another color than in the one-color theme.
- **Which color is the main one.** The one that most of the cover has, where a lively pixel counts for more than a faint one. Brown, tan, beige, skin and the cast of an old photograph count only as far as they are stronger than those usually are, so they do not outvote a clear color beside them. A second color has to be a good way round the color circle from the first (red beside orange is one color), on a fiftieth of the cover or more, and not next to nothing beside the first.
- **No mud.** Orange, yellow and yellow-green are themselves only when they are light: dark, they are brown, olive and khaki. So the ground never takes those hues. In Prowl and Pounce it stays next to charcoal for orange and yellow, leans to pine green for yellow-green, and to wine red for red and orange-red (a dark red with orange in it is brown). The color goes where it is light enough to carry it: amber, gold and lime in what is marked, a golden or leaf green play button. A yellow cover gives gold, never green. A red that is not strong gives a copper button, not a rust one.
- **Always dark.** How deep the ground is never depends on the cover: a white cover gives the same depth as a black one. None of the four comes near a light theme.
- **Always readable.** The colors are worked out by lightness as the eye sees it (OKLCH) and then checked as contrast the way WCAG counts it; where two are too close, one is moved until they are not. Tried for 13,680 covers (every second hue of the circle in three amounts and three strengths, with and without a second color, in all four themes): the least contrast found was 8.1 for writing, 4.9 for dim writing, 4.9 for writing in the highlights' color, 4.7 for the sign on the play button, and 5.0 where a wash of a color lies under the writing. WCAG asks 4.5.
- A cover in black and white or gray, an album without a cover, and nothing playing give charcoal and silver in Prowl and Pounce, charcoal and gold in Calico and Tabby.
- A small second color counts when it is a strong one: a red ship on a blue sea gives blue and red.
- The colors change in one step, with no fade, at the moment the cover does. A playlist with a theme of its own still shows that one while it plays, and it can have any of the four as its own. The compact player follows, and so does the visualizer when it is set to the theme's colors. Stand-in covers keep charcoal and silver under all four.
- What it costs: a cover is looked at once (a thousand pixels of its small copy, picked out and not blended, so that two colors side by side do not mix). At the next album only the colors are handed to the window; the rules that use them are not read again.
- Each has its own picture at the foot of the side menu, in white and black that let the ground through: Mew beside a record sleeve with two fainter copies (Prowl), leaping off it (Pounce), in a patched coat (Calico), in a striped one (Tabby).

### Repairs

- Lists that scroll (the themes, for one) no longer lose a few pixels of their right side to the scrollbar.
- Pause pressed in the instant a track starts is no longer lost. Neither is a pause after a new track was started while the music was paused.
- **A crash is repaired**: under Wayland (seen on Sway, not on COSMIC), a press that landed where a hover text had just shown could end Mewsic a moment later, for instance when several tracks of the queue were dragged one after another. In every version since 2.2. Hover texts let the pointer through now.
- The big window no longer comes out a few pixels taller after a notice.

### Underneath

- For every theme, the colors and the rules written against them are two stylesheets now instead of one.
- In the list of themes, the first theme under a heading no longer has extra room above it.

## 2.4 (December 30, 2026)

Not published. In a low window the right side of the leveling and tone list was cut off; 2.4.1 replaces it.

## 2.3.2 (December 30, 2026)

Not published. It was the four themes alone; on covers in red and black the ground came out wine red. 2.4.1 replaces it.

## 2.3.1 (December 30, 2026)

Not published. Its Calico and Tabby put the cover's second color on the buttons only, and looked like Prowl and Pounce for every cover with one color, which is most covers; 2.3.2 replaces it.

## 2.3 (December 29, 2026)

Not published. It had the first two of the four under the names Copycat and Copycat Dusk, and they could come out brown or olive for covers in orange, yellow and yellow-green; 2.3.1 replaces it. A setting or a playlist that names Copycat or Copycat Dusk shows Copycat Prowl or Copycat Pounce.

## 2.2.2 (December 27, 2026)

A button for the next album, and repairs to the compact player.

- **Next album**: the leaping cat beside Next in the player bar and in the compact player, or Ctrl+Shift+Right. It goes on to the first track in the queue that is from another album. If the queue has no other album, one is added and played, picked at random from what the Albums page is set to: the genres chosen under "By genre" (they count whenever any are chosen, also while the page shows 12 random or all albums), or the part of the library the page shows (a letter, a decade, the hearted ones, the hi-res ones, those not played yet). With neither, the pick is from the whole library, and the notice always says where the album came from. Albums that are in the queue already are passed over while there are others. With Shuffle on, the new album's tracks follow in any order; with Repeat on the whole queue, it goes round to the queue's first other album. In the narrowest window the bar does without the cat.
- **The pin says what it does**: filled, on a tinted disc, while the compact player is pinned or kept on top, and an outline while it is not.
- **Mended, Wayland desktops with the compact player pinned**: while it was dragged it stayed where it was and only jumped to its new place when let go. It follows the pointer now. (GTK stops drawing a window that has nothing left to draw, and that is how 2.2.1 hid the panel under its moving picture.) What a drag needs is made ready when the mouse button goes down, so the picture moves with the first step.
- **A button is never a handle**: a press that goes down on a button and slides off it neither presses the button nor drags the player. The pinned player can be dragged by a notice as by any other place that is not a button.
- **Notices in the compact player open on the side it grows to**: above the buttons when it sits low on the screen, below them when it sits high. The buttons stay where they are under the pointer, so a button can be pressed again at once, also without moving the mouse first.

## 2.2.1 (December 27, 2026)

Where Mewsic's windows stand, and a shape for the visualizer.

- **The compact player has a place of its own.** It starts down in the right corner of the screen, clear of the taskbar, comes back wherever you leave it, and stays on top of other windows. The pin in its top row switches that off and on; Settings has the same switch under "Compact player". When a notice makes it higher, it grows away from the edge of the screen it is nearest to, so it does not slide under the taskbar.
- **The big window comes back where it stood** when you return from the compact player, and at the next start. (Its size was remembered already.) A place on a screen that is no longer there is not used.
- **The visualizer keeps a shape.** Its picture is never narrower than a square and never wider than 2.4 times its height (the shape of the widest common screens), and sits in the middle of the room it has. Before, a tall or a very wide window pulled the scenes out of shape.

How much of the first two a desktop allows differs, because desktops differ in what they let a program do with its windows:

- **Windows, and Linux desktops on X11** (Cinnamon, MATE, Xfce and others): all of it. Mewsic notes where its windows stand and puts them back.
- **Linux desktops on Wayland that have "layer shell"** (tested on COSMIC and Sway; KDE Plasma, Hyprland and others have it too): the compact player is pinned to the screen. Pinned, it is no window but a panel: on top, down in the right corner or wherever you drag it, and there again the next time. Right-click it for the way back to the corner, or to the next screen if there is more than one. A window that fills the whole screen covers it, as it covers the desktop's own bars, and starting Mewsic again while it shows (a click on its launcher, say) brings the big window. Unpinned, it is an ordinary window as before. Where the big window comes up remains the desktop's choice there, at the start and after the compact player: a Wayland desktop tells no program where its window is.
- **COSMIC** in addition: while the compact player shows, the big window is minimized instead of hidden, so it returns exactly where it stood, and Mewsic's icon in the dock brings it back as well. Down there it costs what a hidden window costs (measured). A COSMIC that does not bring a minimized window back when a program asks is noticed the first time: the window is then shown anew as before, and Mewsic tries again once COSMIC has been updated.
- **GNOME on Wayland**: as before. That desktop offers a program none of this.

Underneath:

- To pin the compact player, Mewsic brings the small library gtk4-layer-shell 1.3.0 (MIT License, built from its unchanged source for x86-64 Linux). A copy the system has installed is used in its place. `mewsic-player --check` says whether it was found.

## 2.2 (December 27, 2026)

A sleep timer, a queue you can rearrange, and a compact player.

- **Sleep timer**: the moon in the player bar. The music stops by itself after this track, after this album, or after a while: 15 minutes to 2 hours, or a number of minutes of your own. It stops there with Repeat or Keep going switched on as well. A timed stop turns the music down over its last eight seconds and keeps the place, so Play goes on from there; tick "let the track finish first" and it stops at the end of the track that is playing when the time is up. While the timer is set the moon is lit and says what it waits for ("Track", "Album", "17 min"), and its notice offers Turn it off.
- **Moving tracks in the queue**: drag a track to another place (held at the top or the foot of the list, the list scrolls under it), or select it and press Alt+Up or Alt+Down. Delete takes the selected track out of the queue. The right-click menu is as it was, and now names the keys.
- **Undo** for the queue: the button on the Queue page, Ctrl+Z there, and Undo in the notice after each change. It takes back moves, removals, additions, Clear and the one-time shuffles, thirty steps deep. What is playing goes on playing.
- **The shuffled order or the queue itself**: the Queue page says which of the two a move changes. With Shuffle off it is the queue itself. With Shuffle on it is only the shuffled order, and the queue's own order comes back when Shuffle goes off; "Keep this order" makes the order you see the queue's own.
- **Compact player**: the button in the header, or Ctrl+M. A small window with the cover, title, artist and album, the progress, previous, play and next, the heart, "add to a playlist" and the sleep timer. It is the same Mewsic with the same queue and the same sound, and the music plays on through the change. While it shows, nothing of the big window is drawn or kept up to date: the visualizer, the lyrics clock and Mew stand still, and no cover copies are made ahead. Ctrl+M, its corner button or a double-click on the cover bring the big window back. Closed as the compact player, Mewsic starts as it.

Smaller:

- The "When the queue ends" list on the Queue page follows a change made in Settings.
- Linux on X11: a click made right after choosing from a menu or a drop-down list, without moving the mouse first, could do nothing: GTK went on taking the closed menu for what was under the pointer. (Wayland was not affected.)
- Windows: when Mewsic looked for its own window (to tie Windows' media controls to it at the start, or to come to the front when started a second time), it could take one of its own tooltips or menus for it while nothing played. They are told apart now.

## 2.1.2 (December 26, 2026)

How Mewsic gets along with the desktop around it, four things that make it lighter, and one lock-up.

- **A window that stood still for good**: stopping a track (Next, another album, a jump near the end) in the very moment the next one was being handed to the sound system could lock GStreamer up inside itself, and Mewsic with it. It takes a press in the wrong hundredth of a second, and it was in every version. Every stop of a track now gets two seconds; if GStreamer has not come back, that sound path is left behind and a new one takes over. And a sound path that is stopped while a track is just beginning in it is not used again, because GStreamer can then end the program at the next start.

Linux:

- **Media keys and the sound applet**: a jump the desktop asked for was made in whatever track played by then, also when it was meant for a track that had just ended. Such a request is dropped now, and so is a place outside the track. Jumps are announced to the desktop, so its applet shows the right position, and volume, Shuffle and Repeat changed inside Mewsic reach it too.
- **Follow each track's sample rate**: the sound system's rate stayed forced after a track that could not be played, after a track at an unusual rate, and with exclusive output, and at every start Mewsic cleared a forced rate even if somebody else had set it. It is given back now whenever no track needs it, to what it was before, and a rate that is not Mewsic's is left alone.
- **Giving the default player back**: a kind of file given to another app in the meantime went back to the older one all the same. Only the kinds Mewsic still opens are given back.

Windows:

- A second start while Mewsic was closing and did not go could wait for a very long time. It waits 45 seconds at most and then says so.
- Two Mewsics that cannot find each other could run on the same data. The one that runs holds a lock in its data folder.
- `Mewsic.exe --check` asked by a program without a terminal ended with "all is well" and had checked nothing. It checks, writes what it found into `check.txt` among its data, and ends with the real result.

Lighter:

- Which playlists a track is in is looked up by an index: with large playlists, the start of every track and every library check are faster by a wide margin.
- Importing playlist files no longer reads the whole library into memory for each file.
- Measuring speed "Gentle" never measures more tracks at once than "Normal" (it did on computers with fewer than eight processors).
- Settings opens at once. The list of outputs, the backups and the count of cover copies fill in when the sound system and the drives have answered.

## 2.1.1 (December 26, 2026)

Repairs. Most of them need a bad day to show: a full disk, a power cut, a drive that is not connected. All of them were in 2.0 as well.

What could be lost:

- **Restore** could delete folders in the backup folder that were not Mewsic's, if their names began with `replaced-`. What a restore replaces now goes into Mewsic's own data folder, and only folders Mewsic made itself are ever tidied away.
- A restore that failed halfway could leave Mewsic without an index while saying that nothing was changed. Now a restore that cannot be finished is undone at once, and one that is cut short by a power cut is undone at the next start. If even that fails, Mewsic does not open a half-restored library: it says where the files are and tries again at the next start.
- **A drive that is not connected**, with its folder still there but empty, cost its tracks their play counts, loudness data and playlist places at the next library check. An empty music folder now counts as not ready, and its tracks are kept. Forget missing tracks, in Settings, shows what it would drop, folder by folder, and asks first.
- **Gentle and Strong lift** did not look at the last half second of a file, so a loud ending after a quiet passage could be pushed past full scale. The measurement now reaches the last sample. Tracks measured by an earlier version get a short look at their end the first time they are about to play; nothing is measured again in bulk.
- Reordering a playlist, or removing an entry, could leave it empty if the write failed. It now happens whole or not at all.
- A missing settings file made Mewsic start from scratch although it keeps a copy, and one holding the word `null` kept it from starting. A missing or damaged file is now replaced from the copy, and the music folders are also noted in the index.
- A playlist file's entry for a file outside the library could be matched to another recording of the same name in the library.

Playing:

- Taking the playing track out of the queue with Repeat one on left it playing.
- A queue of files that are not there left the earlier queue playing behind an empty page.
- Random albums and Newest albums, played with Shuffle on, had their albums taken apart. Shuffle goes off for such a list.
- Switching the sound output counted the playing track as played once more.
- After a change of level while a track played, a rewind brought the old level back.
- An exclusive output that is busy or unplugged made Mewsic call four songs unplayable and move on, and could make it hang or close. It stays on the track and says what is wrong. Settings names a chosen output that is not connected instead of showing the system's default.
- "Untouched samples" could stand beside "Resampled to 48 kHz". With a conversion on the way out it says "Level untouched".
- With leveling off, a change of the number of tracks measured at once started measuring all the same. A track about to play could be measured twice. Tracks whose files were away while measuring ran were filed as unreadable for good.

## 2.1 (December 26, 2026)

Mewsic for Windows.

- An installer for Windows 10 and 11 that asks for no administrator rights, and a zip that runs from any folder, a USB stick included, and keeps everything it stores in that folder.
- Nothing else to install: GTK, GStreamer and FFmpeg are inside, and every kind of file plays, WMA and Monkey's Audio too.
- The media keys work, and Windows' media panel beside the volume shows the song with its cover.
- Music files and playlists offer Mewsic under "Open with". It never makes itself the app that opens them.
- **Exclusive output** gives Mewsic a sound output to itself and plays each track at its own sample rate.
- On screens set to 125, 150 or 175 %, as most laptops are, Mewsic is shown at that size, and sharp.
- MilkDrop and its 8,700 presets, the themes, the lyrics, the loudness: all of it, the same as on Linux.
- Scrollbars stay where they are. They used to fade in when the mouse moved and out again two seconds later, moving or not, so over the covers they came and went every few seconds.
- On Linux, Settings, the welcome and the picture finder also open lower on a low screen instead of reaching past its edge.

## 2.0 (December 24, 2026)

The first version for everyone. Up to 1.9 Mewsic was one person's player.

- A first start that asks where your music is, lets you pick a look, and explains what runs in the background.
- A package for Ubuntu, Pop!_OS, Mint and Debian, and a folder version for everything else.
- Tags and covers are read from every kind of file: MP3, M4A, Ogg, Opus, WAV, AIFF, WMA, WavPack, Monkey's Audio, DSF and Matroska, not only FLAC.
- Odd libraries do not stop it: links that lead in circles, a game's `z:` drive, recycle bins, folders you may not open, damaged files, nonsense in tags.
- A file nothing on the computer can play is named, with the package that helps, and the queue goes on.
- MilkDrop looks the same where decimals are written with a comma.
- Covers are looked up at the Cover Art Archive, pictures of artists at Wikimedia Commons.
