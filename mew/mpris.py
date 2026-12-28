"""MPRIS: the standard way a Linux desktop talks to a media player. This is what makes the keyboard's media keys
and the panel's sound applet able to see and control Mewsic."""
import os
import gi
from gi.repository import Gio, GLib
from . import config, defaultapp

XML = """<node>
 <interface name="org.mpris.MediaPlayer2">
  <method name="Raise"/><method name="Quit"/>
  <property name="CanQuit" type="b" access="read"/><property name="CanRaise" type="b" access="read"/>
  <property name="HasTrackList" type="b" access="read"/><property name="Identity" type="s" access="read"/>
  <property name="DesktopEntry" type="s" access="read"/>
  <property name="SupportedUriSchemes" type="as" access="read"/><property name="SupportedMimeTypes" type="as" access="read"/>
 </interface>
 <interface name="org.mpris.MediaPlayer2.Player">
  <method name="Next"/><method name="Previous"/><method name="Pause"/><method name="PlayPause"/><method name="Stop"/><method name="Play"/>
  <method name="Seek"><arg name="Offset" type="x" direction="in"/></method>
  <method name="SetPosition"><arg name="TrackId" type="o" direction="in"/><arg name="Position" type="x" direction="in"/></method>
  <method name="OpenUri"><arg name="Uri" type="s" direction="in"/></method>
  <signal name="Seeked"><arg name="Position" type="x"/></signal>
  <property name="PlaybackStatus" type="s" access="read"/><property name="LoopStatus" type="s" access="readwrite"/>
  <property name="Rate" type="d" access="readwrite"/><property name="Shuffle" type="b" access="readwrite"/>
  <property name="Metadata" type="a{sv}" access="read"/><property name="Volume" type="d" access="readwrite"/>
  <property name="Position" type="x" access="read"/><property name="MinimumRate" type="d" access="read"/><property name="MaximumRate" type="d" access="read"/>
  <property name="CanGoNext" type="b" access="read"/><property name="CanGoPrevious" type="b" access="read"/>
  <property name="CanPlay" type="b" access="read"/><property name="CanPause" type="b" access="read"/>
  <property name="CanSeek" type="b" access="read"/><property name="CanControl" type="b" access="read"/>
 </interface>
</node>"""
PATH = "/org/mpris/MediaPlayer2"


class Mpris:
    def __init__(self, app):
        self.app, self.core = app, app.core
        self.con = None
        self.info = Gio.DBusNodeInfo.new_for_xml(XML)
        self.owner = Gio.bus_own_name(Gio.BusType.SESSION, "org.mpris.MediaPlayer2.mewsic", Gio.BusNameOwnerFlags.NONE, self._on_bus, None, None)

    def _on_bus(self, con, _name):
        self.con = con
        for iface in self.info.interfaces:
            con.register_object(PATH, iface, self._call, self._get, self._set)

    # ---- property values
    def _meta(self):
        it = self.core.current()
        if not it:
            return {"mpris:trackid": GLib.Variant("o", PATH + "/TrackList/NoTrack")}
        t = it["t"]
        m = {"mpris:trackid": GLib.Variant("o", f"{PATH}/track/{it['qid']}"), "mpris:length": GLib.Variant("x", int((t.get("duration") or 0) * 1e6)),
             "xesam:title": GLib.Variant("s", t.get("title") or ""), "xesam:artist": GLib.Variant("as", [t.get("artist") or ""]),
             "xesam:album": GLib.Variant("s", t.get("album") or ""), "xesam:trackNumber": GLib.Variant("i", int(t.get("trackno") or 0)),
             "xesam:url": GLib.Variant("s", GLib.filename_to_uri(t["path"]))}
        a = self.app.album_row(t.get("album_id"))
        if a:
            thumb = os.path.join(self.app.art.dir, f"a{a['id']}_{a.get('art_ver') or 0}.jpg")
            if os.path.exists(thumb):
                m["mpris:artUrl"] = GLib.Variant("s", GLib.filename_to_uri(thumb))
        return m

    def _props(self, iface):
        c, s = self.core, self.core.settings
        if iface == "org.mpris.MediaPlayer2":
            return {"CanQuit": GLib.Variant("b", True), "CanRaise": GLib.Variant("b", True), "HasTrackList": GLib.Variant("b", False), "Identity": GLib.Variant("s", "Mewsic"),
                    "DesktopEntry": GLib.Variant("s", config.APP_ID), "SupportedUriSchemes": GLib.Variant("as", ["file"]), "SupportedMimeTypes": GLib.Variant("as", defaultapp.TYPES)}
        st = {"playing": "Playing", "paused": "Paused"}.get(c.player.state, "Stopped")
        return {"PlaybackStatus": GLib.Variant("s", st), "LoopStatus": GLib.Variant("s", {"off": "None", "all": "Playlist", "one": "Track"}[s.get("repeat")]),
                "Rate": GLib.Variant("d", 1.0), "Shuffle": GLib.Variant("b", bool(s.get("shuffle"))), "Metadata": GLib.Variant("a{sv}", self._meta()),
                "Volume": GLib.Variant("d", float(s.get("volume"))), "Position": GLib.Variant("x", int(c.player.position() * 1e6)),
                "MinimumRate": GLib.Variant("d", 1.0), "MaximumRate": GLib.Variant("d", 1.0), "CanGoNext": GLib.Variant("b", True), "CanGoPrevious": GLib.Variant("b", True),
                "CanPlay": GLib.Variant("b", True), "CanPause": GLib.Variant("b", True), "CanSeek": GLib.Variant("b", True), "CanControl": GLib.Variant("b", True)}

    def _get(self, _con, _sender, _path, iface, prop):
        return self._props(iface).get(prop)

    def _set(self, _con, _sender, _path, iface, prop, value):
        s = self.core.settings
        if prop == "Volume":
            self.app.bar.vol.set_value(max(0.0, min(1.0, value.get_double())))
        elif prop == "Shuffle":
            self.core.set_shuffle(value.get_boolean())
        elif prop == "LoopStatus":
            s.set("repeat", {"None": "off", "Playlist": "all", "Track": "one"}.get(value.get_string(), "off"))
        self.changed()
        return True

    def _call(self, _con, _sender, _path, iface, method, params, inv):
        c = self.core
        if method == "Raise":
            self.app.activate()         # as a second start does: the window that shows comes forward, or the big one if the compact player is pinned
        elif method == "Quit":
            self.app.shut()
        elif method == "Next":
            c.next()
        elif method == "Previous":
            c.prev()
        elif method == "Pause":
            c.player.pause()
        elif method == "PlayPause":
            c.toggle()
        elif method == "Play":
            if c.player.state != "playing":
                c.toggle()
        elif method == "OpenUri":
            self.app.open_given([Gio.File.new_for_uri(params.unpack()[0])])
        elif method == "Stop":
            c.stop()
        elif method == "Seek":
            self._seek_by(params.unpack()[0])
        elif method == "SetPosition":
            self._set_position(*params.unpack())
        inv.return_value(None)

    def _track_path(self):
        it = self.core.current()
        return f"{PATH}/track/{it['qid']}" if it else PATH + "/TrackList/NoTrack"

    def _set_position(self, track_id, micros):
        """A place in the track with this id. The desktop may ask for it a moment after that track has ended: such a request
        is for a track that is no longer the one playing and is dropped, as is a place outside the track (both as MPRIS
        has it). Before, the id was not looked at, and the jump was made in whatever played by then."""
        p = self.core.player
        if p.state not in ("playing", "paused") or track_id != self._track_path():
            return
        length = p.duration()
        if micros < 0 or (length and micros > length * 1e6):
            return
        p.seek(micros / 1e6)

    def _seek_by(self, micros):
        """Forward or back by so much: before the start is the start, past the end is the next track (as MPRIS has it)."""
        p = self.core.player
        if p.state not in ("playing", "paused"):
            return
        to, length = p.position() + micros / 1e6, p.duration()
        if length and to >= length:
            self.core.next()
        else:
            p.seek(max(0.0, to))

    def seeked(self, seconds):
        """Tell listeners about a jump inside the track, wherever it was asked for: they count the position on by themselves
        and would show the old one otherwise."""
        if not self.con:
            return
        try:
            self.con.emit_signal(None, PATH, "org.mpris.MediaPlayer2.Player", "Seeked", GLib.Variant("(x)", (int(max(0.0, seconds) * 1e6),)))
        except Exception as e:
            print("mpris:", e)

    def changed(self):
        """Tell listeners (panel applets, media-key daemons) that state or track changed."""
        if not self.con:
            return
        p = self._props("org.mpris.MediaPlayer2.Player")
        keys = ("PlaybackStatus", "Metadata", "Shuffle", "LoopStatus", "Volume")
        try:
            self.con.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                 GLib.Variant("(sa{sv}as)", ("org.mpris.MediaPlayer2.Player", {k: p[k] for k in keys}, [])))
        except Exception as e:
            print("mpris:", e)
