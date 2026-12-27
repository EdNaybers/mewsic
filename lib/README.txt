What is in this folder
======================

libprojectM-4.so        projectM 4.1.8, built for desktop OpenGL. This is the one Mewsic uses.
libprojectM-4-gles.so   The same code built for OpenGL ES. Mewsic only tries it if the first one cannot start.
mewsic-projectm-4.1.8.patch   The two small changes made to projectM's source before compiling (below).
LGPL-2.1.txt            projectM's license.

projectM is the open-source engine that draws MilkDrop presets. Ubuntu and Pop!_OS only package a 2012 version
(2.1.0), which cannot be used for this, so these two files were compiled for Mewsic from projectM's own source.

Where the source came from
- https://github.com/projectM-visualizer/projectm  tag v4.1.8  (commit 4967dc003e5206d7df3ff447287f7609c47d2343)
- with its bundled expression library, projectm-eval (commit e8c311e86f4d8c082e96e02b6a33525034eee6d4)
- Compiled on Ubuntu 24.04 (the base of Pop!_OS 24.04) with GCC 13, Release settings, then stripped.

The two changes (mewsic-projectm-4.1.8.patch)
1. A function that lets the application say which picture buffer to draw into (projectm_opengl_render_frame_fbo).
   Release 4.1.8 can only draw straight to a window of its own; inside a GTK window that is not possible.
   The same function, with the same name, is in projectM's development branch for the coming 4.2.
2. That function catches any error a preset raises while drawing, so a faulty preset cannot close the music player.

Rebuilding it yourself, if you ever want to
  git clone --depth 1 --branch v4.1.8 --recurse-submodules https://github.com/projectM-visualizer/projectm.git
  cd projectm && git apply /path/to/mewsic-projectm-4.1.8.patch
  cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DENABLE_PLAYLIST=OFF -DENABLE_SYSTEM_PROJECTM_EVAL=OFF
  cmake --build build
  (add -DENABLE_GLES=ON for the second file)

sha256 of the files as delivered with Mewsic 1.1
  5626372191497c02df8da6a7621d078219f2412b65bb72b51a1c1b7c156dcb9f  libprojectM-4.so
  69734dcc809c5db6c0091e971298a36d6a09b76a482d3fabd9996aa25ba48152  libprojectM-4-gles.so

License: GNU Lesser General Public License 2.1 (LGPL-2.1.txt). You may replace these files with your own build.


libgtk4-layer-shell.so.0
========================

gtk4-layer-shell 1.3.0 by Sophie Winter and contributors. MIT License: MIT-gtk4-layer-shell.txt beside this file.
https://github.com/wmww/gtk4-layer-shell  tag v1.3.0  (commit 1c963c5), unchanged.

Mewsic uses it on Wayland desktops that have "layer shell" (COSMIC, KDE Plasma, Sway, Hyprland and others) to pin the
compact player to the screen: on top of other windows, at a place it keeps (mew/pin.py says how). A copy that the system
itself has installed (packages libgtk4-layer-shell0 or gtk4-layer-shell) is used in place of this one when there is one.
Ubuntu 24.04 and Pop!_OS 24.04 have no such package, which is why Mewsic brings its own. Without either, or on a desktop
without layer shell (GNOME), the compact player is an ordinary window and nothing else changes.

How it was built, on Ubuntu 24.04 with libgtk-4-dev, wayland-protocols and meson installed:
    meson setup build -Dintrospection=false -Dvapi=false -Dexamples=false -Dtests=false -Ddocs=false -Dsmoke-tests=false --buildtype=release
    ninja -C build
    strip -s build/src/libgtk4-layer-shell.so.1.3.0        (this file, under the name the system would give it)
It needs GTK 4.10.5 or newer and glibc 2.34 or newer, and nothing that GTK does not need already. It is for x86-64
processors; on others, Mewsic uses the system's copy or does without.
