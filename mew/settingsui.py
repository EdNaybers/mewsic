"""Settings window. Every option is changed here; Mewsic writes its own settings file."""
import os, threading
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib
from . import config, plat, themes, update, loudness, backup, welcome, uiscale, place, pin, toneui, player as P
from .edges import Edges, SIDE
from .widgets import named, named_choice, described, label, button, clear, fmt_long, wheel_passes

TARGETS = [("auto", None), (-14.0, "loud"), (-16.0, ""), (-18.0, "common default"), (-20.0, ""), (-23.0, "broadcast standard, most headroom")]


class SettingsWindow(Gtk.Window):
    def __init__(self, app):
        wide, high = uiscale.fit(720, 780, app.win)           # lower on a low screen: everything in it scrolls
        super().__init__(transient_for=app.win, title="Mewsic settings", default_width=wide, default_height=high)
        self.add_css_class("mew-dialog")
        self.app, self.s = app, app.core.settings
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m in ("top", "bottom", "start", "end"):
            getattr(self.box, f"set_margin_{m}")(20)
        sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.box, margin_end=SIDE)          # its scrollbar stays clear of the window's edge
        content = Gtk.Overlay(child=sw); self.set_child(content)
        self.edges = Edges(self, content)
        k = Gtk.EventControllerKey(); k.connect("key-pressed", lambda _c, kv, *_: kv == Gdk.KEY_Escape and (self.close() or True)); self.add_controller(k)
        self._shut = False            # closed: what a helper thread brings after that is dropped
        self.build()
        h = app.core.connect("backup", lambda *_: self._backups())
        self.connect("close-request", lambda *_: setattr(self, "_shut", True) or (app.core.disconnect(h) and False))

    def later(self, find, show):
        """Three things in this window are asked of something that may take its time: the sound system (its outputs), the
        backup folder (a drive that sleeps, or is not there) and the folder of cover copies (tens of thousands of files).
        The window does not wait for them: find() runs beside it, and show(what it found) fills the place in when the
        answer is there, unless the window has been closed meanwhile."""
        def work():
            try:
                got = find()
            except Exception as e:
                print("settings:", e)
                return
            GLib.idle_add(lambda: (None if self._shut else show(got)) and False)
        threading.Thread(target=work, daemon=True).start()

    # ---- row helpers
    def section(self, text):
        self.box.append(label(text, css="set-section"))

    def row(self, name, desc, control=None):
        r = Gtk.Box(spacing=14); r.add_css_class("set-row")
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        v.append(label(name, css="name", wrap=True))
        if desc:
            r.desc = label(desc, css="desc", wrap=True)
            v.append(r.desc)
        r.append(v)
        if control is not None:
            control.set_valign(Gtk.Align.CENTER); r.append(control)
            if isinstance(control, Gtk.DropDown):
                named_choice(control, name)
            elif not isinstance(control, (Gtk.Button, Gtk.Box, Gtk.Label)):       # those say what they are by themselves
                named(control, name)
            described(control, desc or "") if not isinstance(control, (Gtk.Button, Gtk.Box, Gtk.Label)) else None
        self.box.append(r)
        return r

    def switch(self, key, name, desc):
        sw = Gtk.Switch(active=bool(self.s.get(key)))
        sw.connect("notify::active", lambda w, _p: self.s.set(key, w.get_active()))
        return self.row(name, desc, sw)

    def choice(self, key, name, desc, options, on_change=None):
        """options: [(value, text)]"""
        dd = Gtk.DropDown.new_from_strings([o[1] for o in options])
        vals = [o[0] for o in options]
        cur = self.s.get(key)
        dd.set_selected(vals.index(cur) if cur in vals else 0)
        dd.connect("notify::selected", lambda d, _p: (self.s.set(key, vals[d.get_selected()]), on_change and on_change()))
        self.row(name, desc, dd)
        return dd

    # ---- opening files
    def _open_with_text(self):
        from . import defaultapp
        if plat.WIN:
            self.open_text.set_label("Windows decides which app opens a music file on a double-click, and only you can change that there. "
                                     + ("Right-click a music file and choose 'Open with' to find Mewsic. " if not config.PORTABLE else
                                        "This is the portable Mewsic, which leaves Windows' lists alone: right-click a music file, choose 'Open with', then 'Choose another app', and point it at Mewsic.exe. ")
                                     + "A file opened with Mewsic starts playing at once, and your queue goes on after it. It is not added to the library.")
            self.open_btn.set_visible(not config.PORTABLE)
            self.open_btn.get_child().get_last_child().set_label("Open Windows' settings for default apps")
            return
        name, mine = defaultapp.current()[1], defaultapp.is_mewsic()
        self.open_text.set_label("Double-clicking a FLAC file opens it " + ("in Mewsic. " if mine else (f"in {name} now. " if name else "in no app yet. "))
                                 + "A file opened with Mewsic starts playing at once, and your queue goes on after it. It is not added to the library. "
                                 + ("" if mine else "The button changes this for all kinds of music and playlist files; you can change it back here at any time. 'Open with' in the file manager works either way."))
        before = defaultapp.earlier(self.s)
        from gi.repository import Gio
        old = None
        try:
            old = Gio.DesktopAppInfo.new(before["audio/flac"]) if mine and before.get("audio/flac") else None
        except Exception:
            pass
        self.open_btn.set_visible(not mine or old is not None)
        self.open_btn.get_child().get_last_child().set_label(f"Give them back to {old.get_name()}" if old else "Open music files with Mewsic")

    def _open_with(self):
        from . import defaultapp
        if plat.WIN:
            return self.app.open_uri("ms-settings:defaultapps")
        back = defaultapp.is_mewsic()
        err = (defaultapp.give_back if back else defaultapp.take)(self.s)
        now = defaultapp.current()[1]
        self.app.core.notify(err or (f"Music files open in {now} again." if back and now else "Double-clicking a music file in the file manager opens it in Mewsic from now on."), "warn" if err else "ok")
        self._open_with_text()

    # ---- content
    def build(self):
        app, s, core = self.app, self.s, self.app.core
        clear(self.box)
        self.box.append(label("Settings", css="h1"))

        self.section("Music library")
        self.folders = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); self.box.append(self.folders)
        self._folders()
        c = core.db.counts()
        row = Gtk.Box(spacing=8); row.set_margin_top(6)
        row.append(button("plus", "Add a music folder", tip="Add another folder that holds music", cb=lambda: app.choose_folder(lambda p: (app.add_library_folder(p), self._folders()))))
        row.append(button("refresh", "Check for new music now", tip="Look through the folders for added, changed or removed files", cb=lambda: core.rescan()))
        self.box.append(row)
        self.row("In the library now", f"{c['tracks']} tracks, {c['albums']} albums, {c['artists']} artists, {fmt_long(c['duration'])} of music. Mewsic only reads your music files. Covers it fetches, loudness data and playlists live in {config.DATA}.")
        self.switch("scan_on_start", "Check for new music when Mewsic starts", "A quick look for added or removed files each time Mewsic opens.")
        self.row("Library check-up", "Every album without a cover, a year or a genre in one list, each with the way to put it right.",
                 button("checkup", "Open the check-up", cb=lambda: (self.close(), app.nav("checkup"))))
        self.row("Missing tracks", "Tracks whose files are gone are dropped from the library at each check. The exception: when a music folder holds no music at all, or more than a fifth of it "
                 "and more than 200 tracks are missing at once, Mewsic keeps those tracks, with their loudness measurements and playlist places, because a drive that was not ready looks "
                 "exactly the same. If you really did remove that music, this shows what would go, folder by folder, and drops it when you say so.",
                 button("trash", "Forget missing tracks", tip="Look for every track whose file is gone, show how many there are in each folder, and drop them if you agree", cb=self._forget_missing))

        self.section("Backups")
        self.switch("backup_auto", "Back up once a day", "Mewsic keeps a copy of its index (loudness measurements, play counts, playlists, hearts, genres), its settings and the queue: "
                    "the first time it runs after 3 AM each day, or at 3 AM if it is left running. About a second of work. The last 7 days are kept, then one a week for 4 more weeks. "
                    "Your music files are not part of it; only Mewsic's own data is.")
        self.bk_where = label("", css="desc", wrap=True); self.bk_where.set_selectable(True)
        r = self.row("Where the backups go", None)
        r.get_first_child().append(self.bk_where)
        row = Gtk.Box(spacing=8); row.set_margin_top(2)
        row.append(button("save", "Back up now", tip="Make a backup right away, for example before a big tidy-up", css="go", cb=lambda: core.backup_now("manual")))
        row.append(button("folder", "Choose another folder", tip="Keep the backups somewhere else, ideally on another drive than Mewsic's own folder", cb=lambda: app.choose_folder(self._set_backup_dir, "Choose a folder for Mewsic's backups")))
        self.bk_default = button("refresh", "Back to Mewsic's own folder", tip="Keep the backups inside Mewsic's folder again", cb=lambda: self._set_backup_dir(""))
        row.append(self.bk_default)
        row.append(button("folder", "Open", tip=f"Show the backup folder in {plat.FILES}", cb=self._open_backups))
        self.box.append(row)
        self.bk_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); self.bk_list.set_margin_top(6); self.box.append(self.bk_list)
        self._backups()

        self.section("Sound output")
        cur = (s.get("output_mode"), s.get("output_device") if s.get("output_mode") != "auto" else "")
        if not cur[1]:
            cur = ("auto", "")
        # The list of outputs is asked of the sound system, which can take seconds on a bad day. Until it answers, the list
        # holds the present choice alone and cannot be opened.
        opts = [(cur, "Follow the system's default output" if cur == ("auto", "") else ("Exclusive: " if cur[0] == "exclusive" else "Always use: ") + (s.get("output_label") or cur[1]))]
        vals = [cur]
        dd = Gtk.DropDown.new_from_strings([opts[0][1]])
        dd.set_sensitive(False); dd.set_tooltip_text("Asking the sound system for its outputs...")
        self.out_dd, self.out_known = dd, False
        def set_out(d, _p):
            if not self.out_known or d.get_selected() >= len(vals):
                return                # the list is being filled in, nobody chose anything
            mode, dev = vals[d.get_selected()]
            core.set_output(mode, dev, opts[d.get_selected()][1].split(": ", 1)[-1] if mode != "auto" else "")
            if mode == "exclusive":
                core.notify("Exclusive output: Mewsic now talks to the sound card directly. Other apps stay silent while it plays, and playing fails if another app is using the card."
                            if not plat.WIN else "Exclusive output: Mewsic now has this output to itself. Other apps stay silent while it plays, and playing fails if another app holds the output.", "info")
        dd.connect("notify::selected", set_out)
        def outputs(outs):
            now = (s.get("output_mode"), s.get("output_device") if s.get("output_mode") != "auto" else "")
            now = now if now[1] else ("auto", "")
            new = [(("auto", ""), "Follow the system's default output")]
            new += [(("device", o["name"]), f"Always use: {o['label']}") for o in outs["shared"]]
            new += [(("exclusive", o["name"]), f"Exclusive: {o['label']}") for o in outs["exclusive"]]
            if now not in [o[0] for o in new]:
                # The output Mewsic is set to is not there right now. It still is what Mewsic will try, so the list says so,
                # instead of showing the system's default as if that had been chosen.
                new.append((now, f"Not connected: {s.get('output_label') or now[1]}" + (" (exclusive)" if now[0] == "exclusive" else "")))
            self.out_known = False
            opts[:] = new; vals[:] = [o[0] for o in new]
            dd.set_model(Gtk.StringList.new([o[1] for o in new]))
            dd.set_selected(vals.index(now))
            dd.set_sensitive(True); dd.set_tooltip_text(None)
            self.out_known = True
            if plat.WIN and outs["exclusive"]:
                out_row.desc.set_label(win_text(True))
        win_text = lambda excl: ("Follow the system: plays through whatever Windows has as its default output.\n"
                                 "Always use: sends Mewsic to one named output.\n"
                                 + ("Exclusive: Mewsic takes the output for itself, with nothing of Windows' mixer in between, and plays each track at its own sample rate where the device takes it. "
                                    "Other apps are silent meanwhile.\n" if excl else "")
                                 + "Otherwise Windows runs each output at one sample rate (Sound settings, the output's properties, Advanced). Music at another rate is converted "
                                 "by Mewsic with its best resampler. For CD rips without any conversion, set the output to 44100 Hz there.")
        self.later(P.list_outputs, outputs)
        if plat.WIN:
            out_row = self.row("Where the sound goes", win_text(False), dd)
        else:
            self.row("Where the sound goes",
                     "Follow the system: plays through the normal sound system, alongside other apps. If EasyEffects is running, the sound passes through it.\n"
                     "Always use: sends Mewsic to one named output. If EasyEffects is set to process all apps it may still pull Mewsic in; exclude Mewsic inside EasyEffects to bypass it.\n"
                     "Exclusive: straight to the sound card, bit for bit, skipping the sound system and EasyEffects. Other apps are silent meanwhile.", dd)
            self.switch("native_rate", "Follow each track's sample rate",
                        "The sound system normally runs at 48 kHz, so 44.1 kHz music (CD rips) is resampled on the way out. With this on, Mewsic asks the sound system to run at each track's own rate while it plays, and hands it back when playback stops.\n"
                        "It changes the whole sound system, not only Mewsic: other apps are resampled meanwhile, and when a track with a different rate follows, everything hiccups for a moment while the rate switches. Not needed in Exclusive mode. The chip on the Now Playing page shows the rate really in use.")
            self.row("EasyEffects and leveling", "If EasyEffects has Autogain switched on, it and Mewsic's leveling will both try to set the volume. Use one or the other for music.")

        self.section("Tone")
        self.row("Tone controls", "Lows and highs to taste, in ten bands. They are heard as you move them, and are off until you switch them on: off, the sound does not pass through them. The list at the player's level button has them too.")
        t = toneui.ToneBox(app); t.get_first_child().get_first_child().set_label("Switched on"); t.set_margin_start(4); t.set_margin_end(4); self.box.append(t)

        self.section("Leveling")
        self.choice("leveling_mode", "Leveling", "Off: original volume, samples untouched. Track: every track equally loud. Album: albums matched, balance inside an album kept (right for classical works). Auto: album balance when an album plays in order, track by track otherwise.",
                    [("off", "Off"), ("track", "Track"), ("album", "Album"), ("auto", "Auto")])
        auto = core.db.meta("auto_target", -18.0)
        topts = [(v, f"Automatic: {auto:.1f} LUFS, fits your library" if v == "auto" else f"{v:.0f} LUFS" + (f" ({note})" if note else "")) for v, note in TARGETS]
        self.choice("leveling_target", "Target loudness",
                    "The level everything is brought to. Quiet, wide-ranging recordings cannot be turned up past their peaks without clipping, so a lower target lets more of the library match exactly; you make up for it with your volume knob. Automatic picks the highest target about nine tracks in ten can reach.", topts)
        self.switch("leveling_prevent_clip", "Never push peaks into clipping", "If a quiet track would need more boost than its loudest peak allows, it gets as much as fits and no more. Leave on unless you know you want otherwise.")
        self.choice("dynamics", "Quiet passages",
                    "Natural leaves each recording's quiet-to-loud range alone. The lift settings raise quiet passages with slow gain riding that is worked out from the whole track in advance, so it does not pump. It changes the sound, so it is off unless you choose it.",
                    [("natural", "Natural"), ("gentle", "Gentle lift (up to 8 dB)"), ("strong", "Strong lift (up to 14 dB)")])
        left = core.db.loudness_left(loudness.SCAN_VER)
        self.row("Loudness measuring", (f"{c['scanned']} of {c['tracks']} tracks measured, {left} to go. " if left else f"All {c['tracks']} tracks are measured. ") +
                 "Each track is read and measured once, in the background at low priority, and new music as it arrives. Only leveling uses this, so nothing is measured while leveling is off." + ("" if loudness.FFMPEG else " ffmpeg is missing, so measuring cannot run: run the installer again."))

        self.choice("loudness_workers", "Measuring speed", "How many tracks are measured at the same time. Measuring always runs at low priority; pick Gentle if the desktop feels sluggish while it runs, or pause it and continue later.",
                    [(0, f"Normal ({loudness.LoudnessScanner.auto_workers()} at a time)"), (2, f"Gentle ({loudness.LoudnessScanner.workers_for(2)} at a time)"), (16, "Fast (16 at a time)"), (-1, "Paused")])

        self.section("Look")
        self.theme_dd = self.choice("theme", "Theme", "Changes every color at once. The palette button beside the Settings button in the top bar shows all of them with their colors. A playlist can bring its own: the palette button on the playlist's page.", [(k, themes.THEMES[k]["label"]) for k in themes.ORDER])
        self.rs_dd = self.choice("resizing", "Larger and smaller",
                    "For the - and + in the top bar (Ctrl with - and +) and the cover size below. Covers are shown from small copies made at exactly the size on your screen, so a new size means new files.\n"
                    f"Sharp: each size you use gets its own copies, {backup.fmt_size(app.art.estimate(0, core.db.val('SELECT COUNT(*) FROM albums WHERE art_src IS NOT NULL') or 0))} for the size in use now. No new files: the copies there are serve every size, and covers look a little softer the larger they are. "
                    "Off: the size stays as it is. The side menu's own - and + never need copies.",
                    [("ask", "Ask me the first time"), ("sharp", "Sharp at every size"), ("soft", "No new files"), ("off", "Off")], on_change=self._sync_look)
        sc = self.cover_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 120, 280, 4); sc.set_draw_value(False); sc.set_size_request(220, -1); wheel_passes(sc); sc.set_value(s.get("cover_size"))
        def slide(w):
            v = int(w.get_value())
            if v == s.get("cover_size"):
                return
            if s.get("resizing") in ("sharp", "soft"):
                return s.set("cover_size", v, save=False)
            w.set_value(s.get("cover_size"))              # not yet: put it back, ask, and go there once that is settled
            def go():
                self.rs_dd.set_selected(["ask", "sharp", "soft", "off"].index(s.get("resizing")))
                w.set_value(v)
            app.allow_resize(go, self, cover=v)
        sc.connect("value-changed", slide)
        self.row("Cover size on the walls", "Drag to make the covers smaller or larger. This is their size with the main area at 100%; the - and + in the top bar (or Ctrl with - and +) resize the main area as a whole, text and pictures together.", sc)
        self.switch("animations", "Fade effects", "Covers and buttons fade instead of switching at once. Each fade is redrawn at every refresh of the screen, "
                    "and moving the pointer over a wall starts one for every cover it crosses, so this is heavy on a small graphics chip. Off: hovering works the same, without the fade.")
        self.switch("cat_dance", "Mew moves with the music", "The cat by the Mewsic name flicks its ears to the bass and blinks while something plays. Off: it sits still, and plain listening costs even less (the bass no longer has to be measured).")
        self.choice("viz_quality", "Visualizer detail", "Every visualization, MilkDrop included, is drawn at this height and stretched to the window, which keeps the graphics chip's work small. Lower is lighter.",
                    [(540, "540 lines (lightest)"), (720, "720 lines"), (1080, "1080 lines"), (1440, "1440 lines (heaviest)")])
        self.choice("viz_fps", "Visualizer smoothness", "Frames per second.", [(30, "30 per second (lighter)"), (60, "60 per second")])
        gov = app.gov
        self.switch("viz_yield", "Give way to the desktop", "A visualizer draws all the time. When the graphics chip that also draws your desktop is nearly full, Mewsic draws the "
                    "visualizer with fewer frames and fewer lines, so the mouse and the other windows stay smooth, and goes back up when there is room. "
                    "The two settings above are the most it will use.\nRight now: " + gov.describe(int(s.get("viz_fps") or 60), int(s.get("viz_quality") or 720))
                    + (f". It has given way {gov.steps} time{'s' if gov.steps != 1 else ''} since Mewsic started." if gov.steps else "."))
        self.choice("viz_colors", "Visualizer colors", "Take colors from the playing album's cover, or from the theme. MilkDrop presets bring their own colors.", [("cover", "From the cover"), ("theme", "From the theme")], on_change=lambda: setattr(app, "_viz_pal", None))
        from . import milkdrop as MD
        if MD.available():
            self.row("MilkDrop", f"Choose MilkDrop in the visualizer's scene list, then use the Presets button beside it: search, favorites, and whether the preset changes every song or every album. The heart beside the list keeps what is showing, and ♥ Favorites at the top of the list plays only what you kept. Presets of your own: put .milk files into {MD.OWN.rstrip(chr(47) + chr(92))} and restart Mewsic; they are listed as {MD.MINE}.")
            left_out = len(s.get("milk_bad") or [])
            retry = button("refresh", "Try MilkDrop again", tip="Clears MilkDrop's trouble list: presets it left out and, if it switched itself off, that too", cb=lambda: (s.set("milk_bad", []), app.pages["now"].milk_retry(), app.core.notify("MilkDrop's trouble list is cleared. It will try everything again.", "ok")))
            self.row("MilkDrop trouble list", (f"{left_out} preset{'s' if left_out != 1 else ''} left out of random picks because {'they' if left_out != 1 else 'it'} failed here. " if left_out else "Nothing is left out. ") +
                     "A preset that fails to load, or that was being set up when Mewsic closed unexpectedly, is skipped from then on.", retry)
        else:
            self.row("MilkDrop", "Its engine or its presets were not found, so it is not in the scene list. Installing Mewsic again brings them back.")

        by = {r["art_src"]: r["n"] for r in core.db.q("SELECT art_src, COUNT(*) AS n FROM albums WHERE art_src IS NOT NULL GROUP BY art_src")}
        where = ", ".join(f"{by[k]} {t}" for k, t in (("embedded", "inside the music files"), ("folder", "as picture files in album folders"), ("fetched", "fetched by Mewsic")) if by.get(k))
        left = app.art.bg_left()
        copies = lambda now: (f"Your covers stay where they are, untouched ({where or 'none yet'}). For the walls and lists Mewsic keeps one small copy of each at "
                              f"exactly the size a tile has on this screen ({app.art.px} pixels) and a tiny one for list rows; the originals are only opened for the album page and Now playing. "
                              f"A separate helper makes the copies at the lowest priority. Copies of other sizes you have used are kept too, so going back to one is immediate. "
                              f"Now: {now}, in {config.cache_path('thumbs')}" + (f" ({left} covers still to do)." if left else "."))
        cbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        cbox.append(button("refresh", "Make them again", tip="Throws the small copies of every size away and makes the size in use again in the background; other sizes follow when you use them. Only needed if covers look wrong.", cb=self._redo_copies))
        crow = self.row("Small copies of covers", copies("counting them"), cbox)       # tens of thousands of files: counted beside the window, not before it
        def counted(got):
            (n, size, sets), (un, unsize) = got
            crow.desc.set_label(copies(f"{n} copies in {sets} size{'' if sets == 1 else 's'}, {backup.fmt_size(size)}"))
            if un:
                b = button("trash", f"Remove {backup.fmt_size(unsize)} not in use", tip=f"Removes the copies for the {un} other size{'s' if un != 1 else ''} you have used. The size on screen now is not touched. A size "
                           "you go back to later is made again in the background.")
                def go():
                    self.app.core.notify(f"Removed the copies of covers for sizes not in use: {backup.fmt_size(self.app.art.drop_unused())} free again.", "ok")
                    b.set_visible(False)
                b.connect("clicked", lambda _b: go()); cbox.append(b)
        self.later(lambda: (app.art.copies(), app.art.unused()), counted)
        self._sync_look()
        self.switch("covers_ahead", "Make the copies ahead of time", "In the background, a little after Mewsic starts, so the walls open at once. Off: a cover's copy is made when you first come across it, which takes a moment each time.")
        self.section("Compact player")
        how = "The button with the small window in the top bar, or Ctrl+M, puts a small player in place of this window; the same again brings this one back. "
        if pin.can():
            self.switch("compact_top", "Pin it to the screen", how + "Pinned, it lies on top of other windows, down in the right corner of the screen at first and "
                        "wherever you drag it afterwards, and it is there again the next time. Right-click it for the way back to the corner. "
                        "Off: an ordinary window, which the desktop places. The pin in the compact player's own top row is the same switch.")
        elif place.tops():
            self.switch("compact_top", "Keep it on top", how + "On top, other windows cannot cover it. It starts down in the right corner of the screen and comes back "
                        "wherever you leave it; this window, too, comes back where it stood. The pin in the compact player's own top row is the same switch.")
        elif place.kind():
            self.row("Where it stands", how + "It starts down in the right corner of the screen and comes back wherever you leave it; this window, too, comes back where it stood. "
                     "This desktop has no way for a program to keep its window on top.")
        else:
            self.row("Where it stands", how + "This desktop places every window itself: Mewsic can neither say where its windows go nor keep one on top here"
                     + (" (the desktop's own menu for a window may have \"Always on top\" or \"Sticky\")." if not plat.WIN else "."))

        self.section("Online lookups")
        self.row("What gets sent", "Only names: artist, album and track title (plus track length for lyrics); for the genre lookup on the Genres page, artist names. Nothing is looked up unless you ask, or switch on an automatic option below. Sources: MusicBrainz and the Cover Art Archive, Wikimedia Commons and Wikidata, and LRCLIB for lyrics. All of them are open and need no account.")
        self.switch("lookup_few", "Look genres up a few at a time, by itself", "While Mewsic is open it asks MusicBrainz about ten artists without a genre every half hour, until none are left. Nothing is saved by itself: "
                    "what it finds waits for you on the Genres page under 'To review'. Off: a lookup only runs when you start one there.")
        self.switch("lyrics_auto", "Look up lyrics automatically", "When a track has no lyrics on disk, search LRCLIB as it starts playing and keep the result for next time.")
        self.switch("art_auto", "Fetch missing covers automatically", "After a library check, look for covers for albums that have none. Only confident name matches are used.")
        self.switch("art_save_to_folder", "Also save fetched covers into the album folder", "Writes the cover next to the music as cover.jpg (or cover.png, cover.webp: whatever kind was downloaded, untouched), only if the folder has no cover yet, so other players and devices see it too. Off: fetched covers stay inside Mewsic's own folder and your library is left exactly as it is.")
        from .fetchui import BulkArt
        b = button("download", "Fetch missing covers now", tip="Search online for covers for every album that has none", cb=lambda: BulkArt.running or BulkArt(app))
        stop = button("close", "Stop", tip="Stop a running cover search", cb=lambda: BulkArt.running and BulkArt.running.stop.set())
        row = Gtk.Box(spacing=8); row.append(b); row.append(stop); self.box.append(row)

        self.section("Playing")
        sp = Gtk.SpinButton.new_with_range(1, 30, 1); sp.set_value(s.get("random_album_count"))
        sp.connect("value-changed", lambda w: s.set("random_album_count", int(w.get_value())))
        self.row("Random albums: how many at a time", "Used by the Random albums button and auto playlist.", sp)
        self.choice("endless", "When the queue ends", "Keep going with more music, or stop.", [("off", "Stop"), ("album", "Add a random album"), ("tracks", "Add random tracks")])
        self.switch("resume_play", "Start playing where it left off", "When Mewsic opens, carry on with the track and position it was at. Off: the queue is restored but waits for you to press Play.")

        self.section("Opening music files")
        self.open_text = label("", css="desc", wrap=True)
        r = self.row(f"Double-click in {plat.FILES}", None)
        r.get_first_child().append(self.open_text)
        self.open_btn = button("play", "", cb=self._open_with); self.open_btn.set_valign(Gtk.Align.CENTER); r.append(self.open_btn)
        self._open_with_text()
        self.row("Drag and drop", "Music files and folders dropped on the window go to the end of the queue. Playlist files (.m3u, .m3u8, .pls, .xspf) are imported as playlists; the small arrow beside PLAYLISTS does the same.")

        self.section("Keys")
        self.row("Keyboard", "Space: play or pause. Ctrl with + and -: larger or smaller text and pictures in the main area, Ctrl+0: back to 100%. Ctrl+Right and Ctrl+Left: next and previous track. Ctrl+Shift+Right: next album. Ctrl+F: search. Ctrl+L: Lately. Ctrl+M: the compact player and back. Alt+Left: back. F11: fullscreen visualizer (Escape leaves it, Left and Right change the scene; with MilkDrop, Up and Down step through presets, R picks a random one, F marks a favorite, M opens the menu). Double-click a track to play it; right-click almost anything for more. The keyboard's media keys work too.")

        if not plat.WIN:              # the log reads what Linux tells about a process
            self.section("If something feels slow")
            self.switch("perf_log", "Keep a performance log", "Once a second, while Mewsic is doing something, one line goes into " + app.perf.path + ": frames drawn, how long the window took "
                        "to answer, processor use, and how busy the graphics chip was and how much of that was Mewsic. It costs next to nothing and is what a complaint about "
                        "stutter can be checked against. It never grows past about 3 MB.\nThis machine: " + app.perf.describe_gpu() + ".")
        self.section("About")
        def web(icon_, text, tip, url):
            return button(icon_, text, tip=f"{tip}\nOpens {url} in the web browser", cb=lambda: app.open_uri(url))
        self.row(f"Mewsic {config.VERSION}", f"Made by {config.AUTHOR}. The program is in {config.ROOT}. Everything it stores is in {config.DATA}: playlists, hearts, genres, fetched covers, play counts and loudness data. Mewsic backs that up itself once a day (see Backups above). Closing the window stops the music; nothing keeps running in the background.")
        row = Gtk.Box(spacing=8); row.set_margin_top(2)
        row.append(web("cat", "Mewsic's page", "What Mewsic is, pictures, the guide and its source code", config.HOMEPAGE))
        row.append(web("refresh", "All versions", "The versions there are, with what is new in each.", config.RELEASES))
        row.append(web("lyrics", "Report a problem", "Say what went wrong, or what is missing", config.ISSUES))
        self.box.append(row)
        self.upd = self.row("Check for a new version", "Once a day Mewsic asks GitHub, where it is published, for the number of the newest version, and says so in Lately if there is a newer one. Nothing is downloaded or installed, and nothing about you or your music is sent. Off: it only asks when you press the button.",
                            Gtk.Switch(active=bool(s.get("update_check"))))
        self.upd.get_last_child().connect("notify::active", lambda w, _p: (s.set("update_check", w.get_active()), w.get_active() and app.daily.look()))
        r = Gtk.Box(spacing=10); r.set_margin_top(2)
        self.b_upd = button("refresh", "Check now", tip="Ask GitHub whether there is a newer version", cb=self._check_version)
        self.upd_said = label("", css="desc", wrap=True); self.upd_said.set_hexpand(True)
        self.b_new = button("sparkle", "See what is new", css="go", cb=lambda: app.open_uri(config.RELEASES)); self.b_new.set_visible(False)
        for w in (self.b_upd, self.upd_said, self.b_new):
            w.set_valign(Gtk.Align.CENTER); r.append(w)
        self.box.append(r)
        self.row("What leaves this computer", "Nothing, unless you ask for it or switched it on: then the names of artists, albums and tracks (and for lyrics, the length of the track) go to the services listed under Online lookups, and the check for a new version asks GitHub for a number. No account, no statistics, no advertising, and nothing about you or how you listen.")
        self.row("Free to use, not for sale", "Use Mewsic, change it and pass it on as you like, for any noncommercial purpose and with credit to its maker. Selling it, or any version of it, is not allowed. It comes without any warranty.", button("save", "Read the license", tip="Opens the license text", cb=lambda: app.open_text("LICENSE")))
        self.row("Other people's work inside", "MilkDrop is drawn by projectM (LGPL 2.1). The Wave.js shapes are ports of Wave.js (MIT). The MilkDrop presets are the community's, collected by the projectM and Butterchurn projects. TinyTag reads the tags of most files (MIT). The typefaces are Nunito and Quicksand (Open Font License).",
                 button("save", "Read the details", tip="Opens the list with sources and licenses", cb=lambda: app.open_text("THIRD-PARTY.txt")))
        self.row("First-start setup", "The three steps Mewsic shows when it is new: music folders, a look and a few choices.", button("sparkle", "Show it again", cb=lambda: (self.close(), welcome.show(app))))

    def _check_version(self):
        self.b_upd.set_sensitive(False); self.b_new.set_visible(False); self.upd_said.set_label("Asking...")
        def got(v, err):
            if self._shut:
                return
            self.b_upd.set_sensitive(True)
            new = bool(v) and update.newer(v)
            self.upd_said.set_label(f"GitHub could not be asked right now: {err}." if err else f"Mewsic {v} is out. This is {config.VERSION}." if new else f"This is the newest version ({config.VERSION})." if not update.newer(config.VERSION, v) else
                                    f"This is {config.VERSION}, newer than what is published ({v}).")
            self.b_new.set_visible(new)
        update.ask(got)

    def _sync_look(self):
        self.cover_sc.set_sensitive(self.s.get("resizing") != "off")

    def _redo_copies(self):
        app = self.app
        def go():
            app.art.drop_sets()
            app._on_art(None, "all", None)
            app._prebuild_covers()
        app.confirm("Make all small copies of covers again? Your covers themselves are not touched. It takes a few minutes in the background.", go)

    # ---- backups
    def _set_backup_dir(self, path):
        path = path or ""
        if path:
            try:
                os.makedirs(path, exist_ok=True)
                import tempfile
                with tempfile.NamedTemporaryFile(dir=path, prefix=".mewsic-write-test-"):      # a file of its own, never one that is there
                    pass
            except OSError as e:
                return self.app.core.notify(f"Mewsic cannot write to {path} ({e.strerror or e}). The backup folder was not changed.", "warn", line=True)
        self.s.set("backup_dir", path)
        self._backups()
        self.app.core.notify(f"Backups now go to {self.app.core.backup_folder()}. Earlier backups stay where they are.", "ok")

    def _open_backups(self):
        d = self.app.core.backup_folder()
        os.makedirs(d, exist_ok=True)
        self.app.open_folder(d)

    def _backups(self):
        if not hasattr(self, "bk_list"):
            return
        core = self.app.core
        d = core.backup_folder()
        own = not self.s.get("backup_dir")
        self.bk_where.set_label(d + ("  (inside Mewsic's own folder: safe from a damaged index or a slip of the hand, not from this drive failing)" if own else ""))
        self.bk_default.set_visible(not own)
        # The folder may be on a drive that takes its time (asleep, or not there today), and every backup is opened to read
        # what it holds: looked at beside the window. Until then the list as it was stays, or a line saying so.
        self._bk_asked = n = getattr(self, "_bk_asked", 0) + 1
        if self.bk_list.get_first_child() is None:
            self.bk_list.append(label("Looking at the backups...", css="dim"))
        def find():
            bs = backup.list_backups(d)
            return n, bs, [backup.info(b["path"]) for b in bs]
        self.later(find, self._show_backups)

    def _show_backups(self, got):
        n, bs, infos = got
        if n != self._bk_asked:
            return                    # asked again since (another folder, a new backup): that answer is on its way
        clear(self.bk_list)
        if not bs:
            self.bk_list.append(label("No backups yet. The first one is made about a minute after Mewsic starts.", css="dim"))
            return
        total = sum(b["size"] for b in bs)
        self.bk_list.append(label(f"{len(bs)} backup{'s' if len(bs) != 1 else ''}, {backup.fmt_size(total)} in all, newest first:", css="desc"))
        kinds = {"daily": "daily", "manual": "made by hand"}
        for b, i in zip(bs, infos):
            r = Gtk.Box(spacing=8); r.add_css_class("card"); r.add_css_class("bk-row")
            what = kinds.get(b["label"], b["label"].replace("before-", "before the upgrade to ") if b["label"].startswith("before-") and b["label"][7:8].isdigit() else b["label"].replace("-", " "))
            facts = (f"{i['tracks']} tracks, {i.get('measured', 0)} loudness measurements" + (f", {i['hearts']} heart{'s' if i['hearts'] != 1 else ''}" if i.get("hearts") else "")
                     + (f", {i['playlists']} playlist{'s' if i['playlists'] != 1 else ''}" if i.get("playlists") else "")) if i else "contents unknown"
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            v.append(label(f"{backup.fmt_when(b['when'])}  ·  {what}  ·  {backup.fmt_size(b['size'])}", css="name"))
            v.append(label(facts, css="desc"))
            v.set_tooltip_text(b["path"])
            r.append(v)
            r.append(button("refresh", "Restore", tip="Put Mewsic's index back to what it was at this moment. Mewsic restarts; what is replaced is kept, not deleted.", cb=lambda b=b, i=i: self._restore(b, i)))
            self.bk_list.append(r)

    def _restore(self, b, i):
        app = self.app
        w, box = app.dialog("Restore a backup", 520)
        box.append(label(f"Restore the backup from {backup.fmt_when(b['when'])}?", css="h2", wrap=True))
        box.append(label("Mewsic's index goes back to what it was then: loudness measurements, play counts, playlists, hearts and genres"
                         + (f" ({i['tracks']} tracks)" if i else "") + ". Mewsic closes and starts again, then checks the music folder, so music added since is picked up and measured.\n\n"
                         f"Nothing is deleted: the index being replaced is moved to {os.path.join(config.DATA, backup.KEPT)}, in a folder named after the date, and the two newest of those are kept. "
                         "If the restore cannot be finished, everything is put back as it was. Your music files are not touched.", wrap=True))
        sw = Gtk.Switch(active=False, valign=Gtk.Align.CENTER)
        r = Gtk.Box(spacing=12); l = label("Also bring back the settings as they were then (theme, folders, output)", wrap=True); l.set_hexpand(True); r.append(l); r.append(sw); box.append(r)
        row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        def go():
            with_settings = sw.get_active()            # asked here, while the window is still there
            w.close()
            app.core.notify("Preparing the restore...", "busy", key="restore")
            def work():
                try:
                    backup.prepare_restore(b["path"], with_settings=with_settings); err = None
                except Exception as e:
                    err = str(e) or type(e).__name__
                def fin():
                    if err:
                        app.core.notify(f"This backup cannot be restored: {err}. Nothing was changed.", "warn", key="restore", line=True)
                    else:
                        app.restart()
                    return False
                GLib.idle_add(fin)
            threading.Thread(target=work, daemon=True).start()
        row.append(button(text="Cancel", cb=w.close)); row.append(button(text="Restore and restart", css="go", cb=go))
        box.append(row); w.present()

    def _forget_missing(self):
        """Says first what would go, folder by folder: after this there is no way back but a backup."""
        app, core = self.app, self.app.core
        from .scanner import missing_now
        core.notify("Looking for tracks whose files are not there...", "busy", key="forget")
        def work():
            try:
                m, why = missing_now(core.db, core.settings.get("library_dirs") or []), "stopped"
            except Exception as e:
                m, why = None, str(e) or type(e).__name__
            def fin():
                if m is None:
                    core.notify(f"The music folders could not be checked: {why}", "warn", key="forget")
                    return False
                gone, empty, spared = m["gone"], m["empty"], m["spared"]
                n, kept = sum(gone.values()), sum(spared.values())
                stay = ""
                if kept:
                    r = max(spared, key=spared.get)
                    stay = (f"{kept:,} more {'are' if kept != 1 else 'is'} missing in {r}" + (f" and {len(spared) - 1} other folder{'s' if len(spared) > 2 else ''}" if len(spared) > 1 else "") +
                            ", which cannot be looked into right now (not there, or closed to Mewsic). Those stay in the library until the folder is back, or until you take it off the list above.")
                if not n:
                    core.notify("Nothing to forget: every track in the library has its file." if not kept else "Nothing to forget. " + stay, "ok" if not kept else "info", key="forget")
                    return False
                lines = [f"{k:,} in {r or 'folders that are no longer on the list of music folders'}" + (" (this folder holds no music right now: is its drive connected?)" if r in empty else "")
                         for r, k in sorted(gone.items(), key=lambda x: -x[1])]
                core.notify(f"{n:,} track{'s' if n != 1 else ''} without {'their files' if n != 1 else 'its file'} right now.", "info", key="forget")
                app.confirm(f"Forget {n:,} track{'s' if n != 1 else ''} whose file{'s are' if n != 1 else ' is'} not there right now?\n\n" + "\n".join(lines[:8]) + ("\n..." if len(lines) > 8 else "") +
                            "\n\nTheir play counts, loudness measurements and places in playlists go with them. The music files themselves are not touched." + ("\n\n" + stay if stay else ""),
                            lambda: core.rescan(forget=m["which"]), yes="Forget them")
                return False
            GLib.idle_add(fin)
        threading.Thread(target=work, daemon=True, name="missing").start()

    def _folders(self):
        clear(self.folders)
        dirs = self.s.get("library_dirs") or []
        if not dirs:
            self.folders.append(label("No music folder yet.", css="dim"))
        for d in dirs:
            r = Gtk.Box(spacing=8); r.add_css_class("card")
            r.append(label(d + ("" if os.path.isdir(d) else "   (not found right now)"))); r.get_first_child().set_hexpand(True)
            def drop(d=d):
                core = self.app.core
                last = [x for x in self.s.get("library_dirs") if x != d] == []
                def go():
                    self.s.set("library_dirs", [x for x in self.s.get("library_dirs") if x != d])
                    self._folders(); core.leave_library() if last else core.rescan()
                n = core.db.val("SELECT COUNT(*) FROM tracks") if last else 0
                self.app.confirm(f"Stop using {d}? " + (f"It is the only music folder, so Mewsic's library will be empty: all {n:,} track{'s leave' if n != 1 else ' leaves'} it" if n else "Its tracks leave Mewsic's library") +
                                 ", and their play counts, loudness measurements and places in playlists go with them. The files themselves are not touched.", go, yes="Remove folder")
            r.append(button("close", tip="Remove this folder from the library (files are not touched)", css=("flat", "round"), cb=drop, size=12))
            self.folders.append(r)
