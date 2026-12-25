/* Mewsic.exe: starts Mewsic on Windows.

   Mewsic is a Python program. This small program sits in the top folder of the installation, beside the folders
   bin (libraries and helper programs), lib (Python's and GStreamer's parts), share and app (Mewsic itself). It tells
   those parts where they are, keeps settings of other programs' Pythons and GStreamers out of the way, loads the
   Python library and lets it run app\mewsic.py.

     Mewsic.exe [files...]            Mewsic
     Mewsic.exe --helper script ...   one of Mewsic's helper scripts, on the same Python (the cover helper)

   Built twice from this one file: Mewsic.exe (a window program, no console) and mewsic-console.exe (-DCONSOLE: the
   same with a console, for --check and for tests).

   Copyright (c) 2026 Ed Naybers. PolyForm Noncommercial License 1.0.0: see LICENSE. */
#include <windows.h>
#include <wchar.h>
#include <stdio.h>
#include <stdlib.h>

#ifndef PYDLL
#error "PYDLL must name the Python library, for example -DPYDLL=L\"libpython3.14.dll\""
#endif
#define MAXP 32768

typedef int (*py_main_t)(int, wchar_t **);

static void fail(const wchar_t *what, const wchar_t *path)
{
    static wchar_t msg[MAXP + 512];
    DWORD e = GetLastError();
    _snwprintf(msg, MAXP + 511, L"Mewsic cannot start: %ls\n%ls\n(Windows error %lu)\n\nInstalling Mewsic again repairs this.", what, path ? path : L"", (unsigned long)e);
#ifdef CONSOLE
    fwprintf(stderr, L"%ls\n", msg);
#else
    MessageBoxW(NULL, msg, L"Mewsic", MB_ICONERROR | MB_OK);
#endif
    ExitProcess(3);
}

static wchar_t *join(const wchar_t *a, const wchar_t *b)
{
    size_t n = wcslen(a) + wcslen(b) + 2;
    wchar_t *p = malloc(n * sizeof(wchar_t));
    if (!p) ExitProcess(3);
    wcscpy(p, a); wcscat(p, L"\\"); wcscat(p, b);
    return p;
}

static int is_dir(const wchar_t *p)
{
    DWORD a = GetFileAttributesW(p);
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

static int starts(const wchar_t *s, const wchar_t *prefix)
{
    return _wcsnicmp(s, prefix, wcslen(prefix)) == 0;
}

/* Sets a setting of this process, or takes it away (value NULL). There are two lists of them: Windows' own, which GTK and
   GStreamer read and which programs started from here inherit, and the copy of it that the C library made when this program
   started, which is the one Python reads. A change has to reach both, or Python goes on seeing what was there before. */
static void put(const wchar_t *name, const wchar_t *value)
{
    _wputenv_s(name, value ? value : L"");
    SetEnvironmentVariableW(name, value);
}

/* Settings that tell some other Python, GStreamer or GTK on this computer where its parts are would send Mewsic's
   own ones looking in the wrong place. They are taken out of this process (and of nothing else). MSYSTEM is among them:
   set by an MSYS2 terminal, it makes the Python inside write paths with forward slashes. */
static void forget_foreign_settings(void)
{
    static const wchar_t *prefixes[] = {L"PYTHON", L"GST_PLUGIN", L"GST_REGISTRY", L"GI_TYPELIB_PATH", L"GTK_PATH", L"GTK_EXE_PREFIX", L"GTK_DATA_PREFIX",
                                        L"GDK_PIXBUF_MODULE", L"GSETTINGS_SCHEMA_DIR", L"GIO_MODULE_DIR", L"GIO_EXTRA_MODULES", L"FONTCONFIG_", L"PANGOCAIRO_BACKEND",
                                        L"XDG_DATA_DIRS", L"XDG_CONFIG_DIRS", L"SSL_CERT_", L"MSYSTEM", NULL};
    wchar_t *block = GetEnvironmentStringsW(), *p;
    wchar_t **names = NULL; size_t n = 0, cap = 0, i;
    if (!block) return;
    for (p = block; *p; p += wcslen(p) + 1) {
        wchar_t *eq = wcschr(p + 1, L'=');        /* names may begin with '=' (Windows' own, per drive) */
        int k;
        if (!eq) continue;
        for (k = 0; prefixes[k]; k++)
            if (starts(p, prefixes[k])) {
                size_t len = (size_t)(eq - p);
                wchar_t *name = malloc((len + 1) * sizeof(wchar_t));
                if (!name) break;
                wcsncpy(name, p, len); name[len] = 0;
                if (n == cap) { cap = cap ? cap * 2 : 16; names = realloc(names, cap * sizeof(wchar_t *)); if (!names) ExitProcess(3); }
                names[n++] = name;
                break;
            }
    }
    FreeEnvironmentStringsW(block);
    for (i = 0; i < n; i++) { put(names[i], NULL); free(names[i]); }
    free(names);
}

static void prepend_path(const wchar_t *dir)
{
    DWORD n = GetEnvironmentVariableW(L"PATH", NULL, 0);
    size_t len = wcslen(dir) + n + 2;
    wchar_t *v = malloc(len * sizeof(wchar_t));
    if (!v) return;
    wcscpy(v, dir);
    if (n) {
        wcscat(v, L";");
        GetEnvironmentVariableW(L"PATH", v + wcslen(v), n);
    }
    put(L"PATH", v);
    free(v);
}

static int has_env(const wchar_t *name)
{
    return GetEnvironmentVariableW(name, NULL, 0) > 1;
}

#ifndef CONSOLE
static int has_output(DWORD which)
{
    HANDLE h = GetStdHandle(which);
    return h && h != INVALID_HANDLE_VALUE && GetFileType(h) != FILE_TYPE_UNKNOWN;
}

/* A window program has no output of its own. Asked --version, --help or --check from a terminal, it joins that terminal, and
   app\mewsic.py, finding no output, writes its answer there. If the answer is being sent into a file or to another program,
   it goes there as it is and nothing is changed. */
static void use_parent_console(void)
{
    if (has_output(STD_OUTPUT_HANDLE)) return;
    AttachConsole(ATTACH_PARENT_PROCESS);
}
#endif

int wmain(int argc, wchar_t **argv)
{
    static wchar_t exe[MAXP], root[MAXP], local[MAXP];
    wchar_t *slash, *bin, *dll, *script, *data, *cache, **args;
    HMODULE py;
    py_main_t py_main;
    int i, n = 0, helper = 0;

    if (!GetModuleFileNameW(NULL, exe, MAXP)) fail(L"its own place could not be found.", NULL);
    wcscpy(root, exe);
    slash = wcsrchr(root, L'\\');
    if (!slash) fail(L"its own place could not be found.", exe);
    *slash = 0;
    bin = join(root, L"bin");
    dll = join(bin, PYDLL);

    forget_foreign_settings();
    SetDllDirectoryW(bin);                      /* libraries are looked for in bin before anywhere else on the computer */
    {   /* the same for libraries loaded the newer, stricter way (Python's modules are) */
        typedef void *(WINAPI *add_dir_t)(const wchar_t *);
        add_dir_t add_dir = (add_dir_t)(void *)GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "AddDllDirectory");
        if (add_dir) add_dir(bin);
    }
    prepend_path(bin);                          /* ... and so are the helper programs (ffmpeg, ffprobe) */
    put(L"MEWSIC_EXE", exe);
    put(L"MEWSIC_HOME", root);
    put(L"PYTHONHOME", root);
    put(L"PYTHONUTF8", L"1");
    put(L"PYTHONDONTWRITEBYTECODE", L"1");
    put(L"PYTHONNOUSERSITE", L"1");
    put(L"GST_PLUGIN_SYSTEM_PATH_1_0", join(root, L"lib\\gstreamer-1.0"));
    put(L"GI_TYPELIB_PATH", join(root, L"lib\\girepository-1.0"));

    /* Where Mewsic keeps what it stores. A folder "data" beside this program makes it the portable kind: everything stays in
       its own folder. Otherwise: the place Windows means for an app's data (mew\plat.py knows the same rule). */
    data = join(root, L"data");
    if (!has_env(L"MEWSIC_DATA") && is_dir(data)) {
        put(L"MEWSIC_DATA", data);
        if (!has_env(L"MEWSIC_BACKUPS")) put(L"MEWSIC_BACKUPS", join(root, L"backups"));
    }
    if (GetEnvironmentVariableW(L"MEWSIC_DATA", local, MAXP) > 0) {
        cache = _wcsdup(local);
    } else {
        if (!GetEnvironmentVariableW(L"LOCALAPPDATA", local, MAXP)) fail(L"Windows does not say where apps keep their data (LOCALAPPDATA).", NULL);
        cache = join(local, L"Mewsic");
        CreateDirectoryW(cache, NULL);
        cache = join(cache, L"Cache");
    }
    CreateDirectoryW(cache, NULL);
    put(L"GST_REGISTRY_1_0", join(cache, L"gstreamer-registry.bin"));     /* GStreamer's list of its parts: Mewsic's own, not shared with other programs */

    if (argc >= 3 && wcscmp(argv[1], L"--helper") == 0) {
        helper = 1;
        script = _wcsdup(argv[2]);
    } else {
        script = join(root, L"app\\mewsic.py");
    }
#ifndef CONSOLE
    if (!helper && argc == 2 && (!wcscmp(argv[1], L"--version") || !wcscmp(argv[1], L"-v") || !wcscmp(argv[1], L"--help") || !wcscmp(argv[1], L"-h") || !wcscmp(argv[1], L"--check")))
        use_parent_console();
#endif

    py = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!py) fail(L"a part of it is missing or cannot be loaded:", dll);
    py_main = (py_main_t)(void *)GetProcAddress(py, "Py_Main");
    if (!py_main) fail(L"a part of it is not what was expected:", dll);

    args = calloc((size_t)argc + 3, sizeof(wchar_t *));
    if (!args) ExitProcess(3);
    args[n++] = exe;
    args[n++] = script;
    for (i = helper ? 3 : 1; i < argc; i++) args[n++] = argv[i];
    args[n] = NULL;
    return py_main(n, args);
}
