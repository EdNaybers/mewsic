<p align="center"><img src="art/icon.svg" width="112" alt="Mew, a white cat with headphones"></p>
<h1 align="center">Mewsic</h1>
<p align="center"><b>The music player that puts on whole albums at random.</b><br>For people who own their music. For Linux and Windows. Free. Built around cover art, good manners, and a cat.</p>
<p align="center"><a href="https://github.com/EdNaybers/mewsic/releases/latest"><b>Download</b></a> &nbsp;·&nbsp; <a href="GUIDE.md">Guide</a> &nbsp;·&nbsp; <a href="CHANGELOG.md">What's new</a> &nbsp;·&nbsp; <a href="https://github.com/EdNaybers/mewsic/issues">Problems and wishes</a> &nbsp;·&nbsp; <a href="https://ko-fi.com/illegallydysabled">Tip jar</a></p>

![A wall of album covers in Mewsic, with a song playing](docs/albums.webp)

## Random albums

**One button, and Mewsic picks a handful of your albums at random and plays each of them whole, from its first song to its last.** That one wish is why Mewsic exists.

- From the whole library, or only from what the wall shows: one genre, one decade, your hearts.
- Five albums at a time, or any number from 1 to 30.
- "When the queue ends: add a random album" keeps the music going all day, album after album.
- **Next album**, the leaping cat beside Next, skips to the next album in the queue, and when there is none it brings one at random: from the whole library, or from the genres you have chosen, or the decade or the hearts the wall shows. Right-click it for another album by the same artist, of the same style, or from the same decade.
- An artist's page plays that artist's albums in random order, and the queue can reshuffle its albums. Neither breaks an album up.
- **Random albums** is an auto playlist as well, and you can make your own: random Classical albums, or random albums of anything but Christmas music.

![The queue after pressing Random albums: five whole albums in a row](docs/random.webp)

## Thirty looks

Every theme has its own picture at the foot of the menu. One click changes everything, and a playlist can bring its own.

![The same page in one theme after another](docs/themes.webp)

Four of them go by the music. The **Copycat** themes take their colors from the cover of the album that plays, and change when the album does. **Prowl** and **Pounce** take one color. **Calico** and **Tabby** always have two, the ground in one and everything highlighted in another: the cover's own two where it has two, and where it has one, that one with gold, copper or a night blue beside it. The ground is always dark and never brown or olive, and the writing always reads: a golden cover gives gold on charcoal, or gold on night blue, and a red and black one gives red on black.

![One window, four albums, one in each of the four: Prowl, Pounce, Calico, Tabby](docs/copycat.webp)

And one goes by your desktop. **Housecat** takes its accent color, is dark when the desktop is dark and light when it is light, and changes along with it. It knows COSMIC, GNOME, KDE and Windows.

![Housecat on four desktops: dark with a light blue and with a deep red accent, light with a blue and with a green one](docs/housecat.webp)

## A look around

| | |
|---|---|
| ![MilkDrop beside the cover of the song](docs/milkdrop.webp) | ![Lyrics that light up with the song](docs/lyrics.webp) |
| **MilkDrop**, the classic one, with 8,700 presets, plus 22 lighter scenes, one of them with a cat. F11 fills the screen. | **Lyrics** from beside the song, from inside it, or looked up. Timed ones light up line by line. |
| ![A playlist with its own theme](docs/playlist.webp) | ![Genres in families and styles](docs/genres.webp) |
| **Playlists** by hand, by rule, or song by song with one icon. | **Genres** sorted into families and styles, from the tags you have. |
| ![An album with its songs](docs/album.webp) | ![Six composers on a light theme](docs/composers.webp) |
| **Albums** with everything at hand. The heart keeps a song or a whole album. | **Composers** by name, however the tags spell them, with their works gathered. |
| ![The compact player with the sleep timer's list open](docs/compact.webp) | ![A track being dragged to another place in the queue](docs/queue.webp) |
| **Compact player**: the same queue and sound in a small window (Ctrl+M). Here with the **sleep timer**'s list open. | **The queue**: drag a track to where it should play, or move it with Alt+Up and Alt+Down. Ctrl+Z takes it back. |

## What it does

- **Plays what you have**: FLAC, MP3, AAC and ALAC (M4A), Ogg, Opus, WAV, AIFF, WavPack, Monkey's Audio, WMA, DSF, Matroska. Without gaps between songs.
- **Leaves your files alone**: they are only read. Hearts, genres, playlists and covers live in Mewsic's own index, which backs itself up once a day.
- **Evens out the loudness** of songs or whole albums, so you can leave the volume where it is. Measured by the broadcast standard, EBU R128.
- **Tone controls** when you want them: ten bands and eight settings to start from. Switched off, the sound is untouched.
- **Walls of covers** for albums, artists and composers: a dozen at random, by letter, decade, genre, newest, most played, never played, or everything. Shuffle is there too, for songs.
- **A queue you can rearrange**: drag a track to another place or press Alt+Up and Alt+Down, with Undo for every change.
- **A sleep timer**: the music stops by itself after this track, after this album, or after a while.
- **A compact player**: a small window with the cover and the buttons to play, down in the corner of the screen and on top of other windows if you like. The same queue, the same sound, and nothing else running.
- **Classical is at home**: composers with one name each, and their pieces gathered into works.
- **Finds what is missing**, if you want: covers, lyrics and genres, from MusicBrainz, the Cover Art Archive, Wikimedia Commons and LRCLIB. A check-up lists the albums that still lack a cover, a year or a genre.
- **Keyboard, media keys and screen readers**: every button has a name. (Screen readers: on Linux so far.)
- **Light**: no browser inside. About 100 MB of memory with 23,000 songs (measured on a Linux PC), and paused it all but sleeps.
- **Quiet**: no account, no statistics, no updates behind your back, no notices that push the page about, nothing left running when you close it.

## Install

**Windows 10 and 11**

1. Download the file that ends in `-setup.exe` from the [latest release](https://github.com/EdNaybers/mewsic/releases/latest).
2. Open it. Windows says it does not know who made it ("Windows protected your PC"), because Mewsic is not signed with a bought certificate. Choose **More info**, then **Run anyway**.
3. It installs for you alone and asks for no administrator rights. Open **Mewsic** from the Start menu. It asks where your music is, and that's it.

Rather not install anything? The file that ends in `-portable.zip` is the same player as a folder: unpack it where it may stay, a USB stick will do, and open `Mewsic.exe`. Everything it stores stays in that folder.

**Ubuntu 24.04 or newer, Pop!_OS 24.04, Linux Mint 22 or newer, Debian 13 or newer**

1. Download the file that ends in `.deb` from the [latest release](https://github.com/EdNaybers/mewsic/releases/latest).
2. Open it with your software center, or install it in a terminal:

```
sudo apt install ~/Downloads/mewsic-player_*_amd64.deb
```

3. Open **Mewsic** from your app launcher. It asks where your music is, and that's it.

**Other Linux systems**

Download `mewsic-*.tar.xz`, unpack it where it may stay, and run `./install.sh` inside. It needs GTK 4.12, GStreamer 1.22, Python 3.10 and glibc 2.38 or newer, on a 64-bit Intel or AMD computer. The script names the packages for Fedora and Arch.

To update, do the same with the newer file. To remove it: `sudo apt remove mewsic-player`, or `./uninstall.sh`, or on Windows Settings, Apps, Installed apps. Playlists, hearts and settings stay in every case; the [guide](GUIDE.md#where-things-are) says where.

## Tip jar

Mewsic is free: no ads, no account, nothing locked away. If it becomes your player and you'd like to give something back, a tip helps me keep building free apps.

<a href="https://ko-fi.com/L1L22CT6WT"><img height="36" src="https://storage.ko-fi.com/cdn/kofi2.png?v=6" alt="Buy Me a Coffee at ko-fi.com"></a>

## Good to know

- The package is called `mewsic-player`, because there are other programs named Mewsic. This one has nothing to do with them.
- Before a release goes out, it is installed and plays a song on Ubuntu 24.04 and 26.04, Debian 13, Fedora and Arch. On Pop!_OS 24.04 it is in daily use. Linux Mint 22 is made of the same parts as Ubuntu 24.04. If yours behaves differently, [tell me](https://github.com/EdNaybers/mewsic/issues).
- The Windows version has its own GTK, GStreamer and FFmpeg inside, which is why it is a 40 MB download and needs nothing else. Before a release goes out, the installer and the zip are installed, played through and removed again on Windows Server 2022 and 2025, which are made of the same parts as Windows 10 and 11.
- Screen readers work with Mewsic on Linux. On Windows they do not yet: GTK, which draws the window, does not talk to them there.
- MilkDrop wants a graphics chip. Everything else runs on anything that runs the desktop.
- The albums in the pictures are invented, covers and all.

## License

Mewsic is free: use it, change it, pass it on, with credit, for any noncommercial purpose. Selling it, or any version of it, is not allowed. That makes it source-available software, under the [PolyForm Noncommercial License 1.0.0](LICENSE). It stands on [other people's work](THIRD-PARTY.txt): projectM, the MilkDrop community, Butterchurn, Wave.js, TinyTag, GTK, GStreamer and FFmpeg. Thank you.

Made by Ed Naybers.
