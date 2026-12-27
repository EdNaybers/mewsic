# What's new in Mewsic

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
