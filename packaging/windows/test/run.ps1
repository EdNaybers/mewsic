# Tries Mewsic for Windows on a clean Windows machine, from the two files a release offers:
#
#   powershell -ExecutionPolicy Bypass -File packaging\windows\test\run.ps1 -Dist <folder with the installer and the portable zip>
#              -Samples <the test collection of make_samples.py> -Results <folder for notes and pictures> [-Mesa <folder with Mesa's OpenGL>]
#
# What it does, in this order: install without a single click; ask Mewsic whether everything it needs is there; run its
# parts that need no window; play every kind of file; play through Windows' sound system if the machine has a sound device;
# run the window through its paces with pictures; start it the way a person does, hand it files from a second start, close it,
# start it again; try the portable kind in a folder with spaces and accents; with Mesa at hand, draw MilkDrop in software;
# remove it and look at what is left. Everything is written to <Results>\summary.txt; the exit value is the number of failures.
#
# The machine's own PATH is not used: Mewsic must find everything inside its own folder. And settings of a foreign Python and
# GStreamer are put in its way on purpose, to prove that it ignores them.
param(
    [Parameter(Mandatory = $true)][string]$Dist,
    [Parameter(Mandatory = $true)][string]$Samples,
    [Parameter(Mandatory = $true)][string]$Results,
    [string]$Mesa = ""
)
$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Dist = (Resolve-Path $Dist).Path; $Samples = (Resolve-Path $Samples).Path
New-Item -ItemType Directory -Force -Path $Results | Out-Null
$Results = (Resolve-Path $Results).Path
$shots = Join-Path $Results "shots"; New-Item -ItemType Directory -Force -Path $shots | Out-Null
$summary = Join-Path $Results "summary.txt"
Set-Content -Path $summary -Value "" -Encoding UTF8
$script:fails = New-Object System.Collections.ArrayList
$script:passes = 0
$script:notes = New-Object System.Collections.ArrayList
$work = "C:\mt"
if (Test-Path $work) { Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force -Path $work | Out-Null

function Say($s) { Write-Host $s; Add-Content -Path $summary -Value $s -Encoding UTF8 }
function Group($s) { Say ""; Say "=== $s" }
function Check($cond, $text, $detail = "") {
    if ($cond) { $script:passes++; Say "PASS $text" }
    else { [void]$script:fails.Add($text); Say "FAIL $text   [$detail]" }
}
function Note($s) { [void]$script:notes.Add($s); Say "NOTE $s" }
function Q($s) { '"' + $s + '"' }
function Run-Out($exe, $argline, $timeoutSec = 120) {
    # runs a program and returns what it wrote and how it ended: @{ code; out; err }. Nothing of it reaches PowerShell's own error stream.
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $exe; $psi.Arguments = $argline; $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8; $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    try { $p = [System.Diagnostics.Process]::Start($psi) } catch { return @{ code = "not started"; out = ""; err = "$($_.Exception.Message)" } }
    $so = $p.StandardOutput.ReadToEndAsync(); $se = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit($timeoutSec * 1000)) { try { $p.Kill() } catch {}; return @{ code = "timeout"; out = ""; err = "no answer within $timeoutSec s" } }
    $p.WaitForExit()
    return @{ code = $p.ExitCode; out = "$($so.Result)"; err = "$($se.Result)" }
}

Add-Type -AssemblyName System.Windows.Forms, System.Drawing -ErrorAction SilentlyContinue
function Shot($name) {
    try {
        $b = [System.Windows.Forms.SystemInformation]::VirtualScreen
        $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
        $bmp.Save((Join-Path $shots "$name.jpg"), [System.Drawing.Imaging.ImageFormat]::Jpeg)
        $g.Dispose(); $bmp.Dispose()
    } catch { Say "  (no picture of the screen: $($_.Exception.Message))" }
}

# ---------------------------------------------------------------------------------------------- the machine
Group "the machine"
$os = Get-CimInstance Win32_OperatingSystem
Say "$($os.Caption) $($os.Version), $([math]::Round($os.TotalVisibleMemorySize / 1MB, 1)) GB memory"
try { Set-DisplayResolution -Width 1920 -Height 1080 -Force -ErrorAction Stop | Out-Null } catch { Say "  (screen size could not be changed: $($_.Exception.Message))" }
$screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
Say "screen $($screen.Width)x$($screen.Height); graphics: $((Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }) -join ', ')"
$sound = @(Get-CimInstance Win32_SoundDevice -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
Say "sound devices: $(if ($sound.Count) { $sound -join ', ' } else { 'none' }); Windows Audio service: $((Get-Service Audiosrv -ErrorAction SilentlyContinue).Status)"
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem;$env:SystemRoot\System32\WindowsPowerShell\v1.0"
# a foreign Python's and GStreamer's settings, put in the way on purpose
$env:PYTHONHOME = "C:\no-such-python"; $env:PYTHONPATH = "C:\no-such-python\lib"; $env:MSYSTEM = "UCRT64"
$env:GST_PLUGIN_PATH = "C:\no-such-gstreamer"; $env:GST_PLUGIN_SYSTEM_PATH_1_0 = "C:\no-such-gstreamer"; $env:GI_TYPELIB_PATH = "C:\no-such-typelibs"
$env:MEWSIC_TEST_SAMPLES = $Samples
$env:MEWSIC_QUIET_FAILURE = "1"        # a start that fails writes to its log and ends, instead of showing a window that waits for a click
$env:MEWSIC_TEST_WINDOW = "$([math]::Min(1380, $screen.Width - 40))x$([math]::Min(880, $screen.Height - 80))"
$setup = @(Get-ChildItem $Dist -Filter "Mewsic-*-setup.exe")[0]
$zip = @(Get-ChildItem $Dist -Filter "Mewsic-*-portable.zip")[0]
Check ($setup -ne $null -and $zip -ne $null) "the installer and the portable zip are there" "$Dist"
if ($setup) { Say "installer: $($setup.Name), $([math]::Round($setup.Length / 1MB, 1)) MB" }
if ($zip) { Say "portable: $($zip.Name), $([math]::Round($zip.Length / 1MB, 1)) MB" }

function Run-Py($name, $console, $script, $extraArgs, $timeoutSec, $envExtra, $resultsDir, $again = $false) {
    # one of the Python tests, on the Python inside Mewsic. Returns the number of failed checks (or 99).
    $out = Join-Path $resultsDir "$name.out.txt"; $err = Join-Path $resultsDir "$name.err.txt"
    $env:MEWSIC_TEST_RESULTS = $resultsDir
    foreach ($k in $envExtra.Keys) { Set-Item "Env:$k" $envExtra[$k] }
    $argline = "--helper " + (Q $script) + " " + $extraArgs
    $t0 = Get-Date
    $p = Start-Process -FilePath $console -ArgumentList $argline -RedirectStandardOutput $out -RedirectStandardError $err -NoNewWindow -PassThru
    $null = $p.Handle
    $code = "timeout"
    if ($p.WaitForExit($timeoutSec * 1000)) { $code = $p.ExitCode } else { Shot "timeout_$name"; & taskkill /PID $p.Id /T /F 2>&1 | Out-Null }
    foreach ($k in $envExtra.Keys) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }
    $text = ""; if (Test-Path $out) { $text = [System.IO.File]::ReadAllText($out, [System.Text.Encoding]::UTF8) }
    $etext = ""; if (Test-Path $err) { $etext = [System.IO.File]::ReadAllText($err, [System.Text.Encoding]::UTF8) }
    $pass = ([regex]::Matches($text, "(?m)^PASS ")).Count; $fail = ([regex]::Matches($text, "(?m)^FAIL ")).Count
    $secs = [math]::Round(((Get-Date) - $t0).TotalSeconds)
    if (-not $again -and $fail -gt 0 -and $text -match "Failed to write to device") {
        # The machine's sound device gave up in the middle of the test. These machines have a virtual sound card, and now and then it
        # does that; Mewsic says so, as it should, and what was being tested then cannot be judged. The test is run once more, and
        # what the second run finds is what counts. The first run's output is kept beside it.
        Say "  ${name}: $pass passed, $fail failed, exit $code, $secs s; the machine's sound device gave up meanwhile (Failed to write to device), so once more"
        foreach ($m in [regex]::Matches($text, "(?m)^FAIL .*$")) { Say "    the first time: $($m.Value.Trim())" }
        Copy-Item $out (Join-Path $resultsDir "$name.first.out.txt") -Force -ErrorAction SilentlyContinue
        [void]$script:notes.Add("${name}: the machine's sound device gave up during the first run (Failed to write to device); the test was run once more")
        if ($envExtra.ContainsKey("MEWSIC_DATA") -and $envExtra["MEWSIC_DATA"] -and (Test-Path $envExtra["MEWSIC_DATA"])) {
            Remove-Item $envExtra["MEWSIC_DATA"] -Recurse -Force -ErrorAction SilentlyContinue      # the second run starts as the first did
        }
        Start-Sleep -Seconds 3
        return (Run-Py $name $console $script $extraArgs $timeoutSec $envExtra $resultsDir $true)
    }
    Say "  ${name}: $pass passed, $fail failed, exit $code, $secs s"
    foreach ($m in [regex]::Matches($text, "(?m)^(FAIL |NOTE |MEASURED |drawing speed:|scrollbar:|for comparison:).*$")) { Say "    $($m.Value.Trim())" }
    $script:passes += $pass
    foreach ($m in [regex]::Matches($text, "(?m)^FAIL (.*)$")) { [void]$script:fails.Add("${name}: " + $m.Groups[1].Value.Trim()) }
    foreach ($m in [regex]::Matches($text, "(?m)^NOTE (.*)$")) { [void]$script:notes.Add("${name}: " + $m.Groups[1].Value.Trim()) }
    $ended = $text -match "(?m)^RESULT "
    if (-not $ended -or "$code" -eq "timeout") {
        [void]$script:fails.Add("${name}: did not run to its end (exit $code)")
        Say "    FAIL $name did not run to its end (exit $code). Its last lines:"
        ($text -split "`n" | Select-Object -Last 12) | ForEach-Object { Say "      $_" }
        ($etext -split "`n" | Where-Object { $_.Trim() } | Select-Object -Last 25) | ForEach-Object { Say "      ! $_" }
        return 99
    }
    $crit = ([regex]::Matches($etext, "(?i)critical|traceback")).Count
    if ($crit) { Say "    $crit line(s) with 'critical' or 'traceback' in its messages:"; ($etext -split "`n" | Where-Object { $_ -match "(?i)critical|traceback|error" } | Select-Object -First 8) | ForEach-Object { Say "      ! $_" } }
    return $fail
}

function Seed-Data($dir, $extra) {
    # settings as of someone who has used Mewsic before: the test collection as the library, no first-start questions, nothing looked up online
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $w = $env:MEWSIC_TEST_WINDOW -split "x"
    $s = @{ library_dirs = @((Join-Path $Samples "Music")); welcomed = $true; starts = 5; default_asked = $true; scan_on_start = $true; theme = "aurora";
            window = @([int]$w[0], [int]$w[1], $false); art_auto = $false; lyrics_auto = $false; covers_ahead = $true; resume_play = $false }
    foreach ($k in $extra.Keys) { $s[$k] = $extra[$k] }
    [System.IO.File]::WriteAllText((Join-Path $dir "settings.json"), ($s | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding $false))
}

# ---------------------------------------------------------------------------------------------- install
Group "installing, without a click"
$app = Join-Path $env:LOCALAPPDATA "Programs\Mewsic"
$dataHome = Join-Path $env:LOCALAPPDATA "Mewsic"
$uninst = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F0B7C0E-6C0B-4E0B-9C7E-4D6577736963}_is1"
if ($setup) {
    # into a folder that holds other things, among them folders of the same names: it does not go there, and touches nothing
    $other = Join-Path $work "other things"
    foreach ($d in "bin", "lib", "share", "etc", "app") { New-Item -ItemType Directory -Force (Join-Path $other $d) | Out-Null; Set-Content (Join-Path $other "$d\mine.txt") "not Mewsic's" }
    Set-Content (Join-Path $other "notes.txt") "not Mewsic's"
    $p = Start-Process -FilePath $setup.FullName -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$other`" /LOG=`"$Results\install-other.log`"" -PassThru; $null = $p.Handle
    $ended = $p.WaitForExit(300000)
    if (-not $ended) { & taskkill /PID $p.Id /T /F 2>&1 | Out-Null }
    $left = @(Get-ChildItem $other -Recurse -File)
    Check ($ended -and $p.ExitCode -ne 0) "told to install into a folder that holds other things, it does not" "ended: $ended, exit $($p.ExitCode)"
    Check ($left.Count -eq 6 -and -not (Test-Path $uninst)) "... and everything in that folder is as it was" "$($left.Count) files: $(($left | Select-Object -First 8 | ForEach-Object { $_.Name }) -join ', ')"
    $t0 = Get-Date
    $p = Start-Process -FilePath $setup.FullName -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$Results\install.log`"" -PassThru
    $null = $p.Handle
    if (-not $p.WaitForExit(600000)) { & taskkill /PID $p.Id /T /F | Out-Null; Check $false "the installer finishes" "still running after 10 minutes" }
    else { Check ($p.ExitCode -eq 0) "the installer finishes without asking for anything" "exit $($p.ExitCode), $([math]::Round(((Get-Date) - $t0).TotalSeconds)) s" }
}
Check (Test-Path "$app\Mewsic.exe") "Mewsic is in the user's own programs folder (no administrator rights needed)" $app
if (Test-Path $app) {
    $files = @(Get-ChildItem $app -Recurse -File)
    Say "installed: $($files.Count) files, $([math]::Round((($files | Measure-Object Length -Sum).Sum) / 1MB)) MB, in $app"
}
Check (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Mewsic.lnk") "it is in the Start menu"
$cmd = (Get-ItemProperty "HKCU:\Software\Classes\Applications\Mewsic.exe\shell\open\command" -ErrorAction SilentlyContinue).'(default)'
Check ("$cmd" -like "*Mewsic.exe*%1*") "it is offered under 'Open with' for music files" "$cmd"
$owp = Get-ItemProperty "HKCU:\Software\Classes\.flac\OpenWithProgids" -ErrorAction SilentlyContinue
Check ($owp -ne $null -and ($owp.PSObject.Properties.Name -contains "Mewsic.AudioFile")) "FLAC files list it among their apps"
$def = (Get-ItemProperty "HKCU:\Software\Classes\.flac" -ErrorAction SilentlyContinue).'(default)'
$choice = (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.flac\UserChoice" -ErrorAction SilentlyContinue).ProgId
Check ("$def" -notlike "Mewsic*" -and "$choice" -notlike "Mewsic*") "it did not make itself the app that opens FLAC files" "class default '$def', user choice '$choice'"
$u = Get-ItemProperty $uninst -ErrorAction SilentlyContinue
Check ($u -ne $null -and $u.DisplayName -eq "Mewsic") "Windows lists it among the installed apps, to be removed there" "$($u.DisplayName) $($u.DisplayVersion)"
$console = "$app\mewsic-console.exe"

Group "does Mewsic have everything it needs? (mewsic-console.exe --check)"
$chk = ""
if (Test-Path $console) {
    $c = Run-Out $console "--check" 180
    $chk = $c.out; $code = $c.code
    ($chk + "`n" + $c.err) -split "`n" | Where-Object { $_.Trim() } | Select-Object -First 80 | ForEach-Object { Say "  $($_.TrimEnd())" }
    Check ("$code" -eq "0" -and $chk -match "(?m)^Mewsic \d" -and $chk -notmatch "MISSING") "everything needed is there" "exit $code"
    Check ($chk -notmatch "(?m)^\s*absent") "and nothing optional is absent either"
    $v = Run-Out $console "--version" 60
    $ver = $v.out.Trim()
    Check ("$($v.code)" -eq "0" -and $ver -match "^Mewsic \d") "--version answers" "exit $($v.code): $ver $($v.err.Trim())"
    # the window program answers too: into a file or another program when asked that way ...
    $v2 = Run-Out "$env:SystemRoot\System32\cmd.exe" ("/c " + (Q ((Q "$app\Mewsic.exe") + " --version"))) 60
    Check ("$($v2.code)" -eq "0" -and $v2.out.Trim() -eq $ver -and $ver) "Mewsic.exe --version answers as well when its answer is collected" "exit $($v2.code): '$($v2.out.Trim())' $($v2.err.Trim())"
    # ... and in the terminal window when asked from one (the picture terminal_version.jpg shows it)
    $cw = Start-Process -FilePath "$env:SystemRoot\System32\cmd.exe" -ArgumentList ("/k " + (Q ((Q "$app\Mewsic.exe") + " --version"))) -PassThru
    Start-Sleep -Seconds 6
    Shot "terminal_version"
    & taskkill /PID $cw.Id /T /F 2>&1 | Out-Null
}

# ---------------------------------------------------------------------------------------------- the parts without a window
Group "the parts without a window"
$r = Join-Path $Results "base"; New-Item -ItemType Directory -Force -Path $r | Out-Null
$null = Run-Py "t_base" $console "$here\t_base.py" "" 240 @{ MEWSIC_DATA = "$work\base-data" } $r
$null = Run-Py "t_player" $console "$here\t_player.py" "" 300 @{ MEWSIC_DATA = "$work\player-data" } $r
$null = Run-Py "t_onlyone" $console "$here\t_onlyone.py" "" 180 @{ MEWSIC_DATA = "$work\onlyone-data" } $r
# what 2.1.1 mended: a restore that fails at any step, music whose drive is not connected, playlists, settings; the lift and the
# end of a file; the queue and the engine. Each makes its own music and keeps to folders of its own.
$null = Run-Py "t_keep" $console "$here\t_keep.py" "" 420 @{} $r
$null = Run-Py "t_review" $console "$here\t_review.py" "" 420 @{} $r
$null = Run-Py "t_ends" $console "$here\t_ends.py" "" 600 @{} $r
$null = Run-Py "t_queue" $console "$here\t_queue.py" "" 480 @{} $r
# 2.2: moving tracks in the queue and Undo; the sleep timer (after this track, after this album, after a time), with the real engine
$null = Run-Py "t_edit" $console "$here\t_edit.py" "" 300 @{} $r
$null = Run-Py "t_sleep" $console "$here\t_sleep.py" "" 600 @{} $r
# 2.2.2: Next album (the first track ahead from another album; none ahead: one is added, from the albums it is given or the library)
$null = Run-Py "t_next" $console "$here\t_next.py" "" 300 @{} $r
# 2.3: the themes that take their colors from the cover (what a cover is like, the colors for it, always dark, always readable)
$null = Run-Py "t_copycat" $console "$here\t_copycat.py" "" 240 @{} $r
# 2.4.2: the theme that takes its colors from the desktop (the rules, and the real registry: asked, listened to, changed and put back)
$null = Run-Py "t_housecat" $console "$here\t_housecat.py" "" 240 @{} $r
# 2.4: the lines behind the paw, the tone controls, a pause in the instant a track starts, the check for a new version
$null = Run-Py "t_v24" $console "$here\t_v24.py" "" 420 @{} $r
$null = Run-Py "t_check" $console "$here\t_check.py" "" 900 @{} $r
$null = Run-Py "t_light" $console "$here\t_light.py" "" 420 @{} $r
$null = Run-Py "t_stress" $console "$here\t_stress.py" "" 900 @{} $r

Group "through Windows' sound system"
$need = @{ MEWSIC_DATA = "$work\player-data" }
if ($sound.Count -gt 0) { $need["MEWSIC_TEST_NEED_SOUND"] = "1" }
$realFails = Run-Py "t_player_real" $console "$here\t_player.py" "--real" 180 $need $r
$realText = ""; if (Test-Path "$r\t_player_real.out.txt") { $realText = [System.IO.File]::ReadAllText("$r\t_player_real.out.txt") }
$soundWorks = ($realFails -eq 0) -and ($realText -match "PASS a tone plays through Windows' sound system")
Say "  sound output usable on this machine: $soundWorks"
$sinkEnv = @{}
if (-not $soundWorks) { $sinkEnv["MEWSIC_TEST_SINK"] = "fakesink sync=true" }

# ---------------------------------------------------------------------------------------------- the window
Group "the window"
$r = Join-Path $Results "ui"; New-Item -ItemType Directory -Force -Path $r | Out-Null
$e = @{ MEWSIC_DATA = "$work\ui-data" } + $sinkEnv
Seed-Data "$work\ui-data" @{}
$null = Run-Py "t_ui" $console "$here\t_ui.py" "" 300 $e $r
if (Test-Path "$work\ui-data\mewsic.log") { Copy-Item "$work\ui-data\mewsic.log" "$r\mewsic.log" }

# 2.2 in the window, with the real mouse and keyboard: the sleep timer's list, moving tracks in the queue, a click right after a
# menu, the compact player. Then Mewsic is started once more on what that run left behind: it comes up as the compact player.
# The third run only measures the clicks after a menu, with closed popovers kept from hearing the pointer (which is how Mewsic
# runs on X11; see quiet_when_closed in mew\widgets.py), so that both ways can be compared on Windows.
Group "the window, 2.2: sleep timer, moving tracks, compact player"
$r = Join-Path $Results "compact"; New-Item -ItemType Directory -Force -Path $r | Out-Null
$e = @{ MEWSIC_DATA = "$work\compact-data" } + $sinkEnv
Seed-Data "$work\compact-data" @{}
$null = Run-Py "t_compact" $console "$here\t_compact.py" "" 300 $e $r
$null = Run-Py "t_compact_start" $console "$here\t_compact.py" "--start" 180 $e $r
if (Test-Path "$work\compact-data\mewsic.log") { Copy-Item "$work\compact-data\mewsic.log" "$r\mewsic.log" }
$e = @{ MEWSIC_DATA = "$work\compact-menu-data"; MEWSIC_QUIET_POPOVERS = "1" } + $sinkEnv
Seed-Data "$work\compact-menu-data" @{}
$null = Run-Py "t_compact_menu_quiet" $console "$here\t_compact.py" "--menu" 180 $e $r

# ---------------------------------------------------------------------------------------------- 2.2.1: where the windows stand
# Three starts on one data folder: the tour (both windows are moved, the compact player keeps its corner and stays on top),
# then a start that finds the big window where it stood, then one as the compact player, where that stood.
Group "the window, 2.2.1: where the windows stand, and the compact player on top"
$r = Join-Path $Results "place"; New-Item -ItemType Directory -Force -Path $r | Out-Null
$e = @{ MEWSIC_DATA = "$work\place-data" } + $sinkEnv
$null = Run-Py "t_place" $console "$here\t_place.py" "" 180 $e $r
$null = Run-Py "t_place_start" $console "$here\t_place.py" "--start" 120 $e $r
$null = Run-Py "t_place_small" $console "$here\t_place.py" "--small" 120 $e $r
if (Test-Path "$work\place-data\mewsic.log") { Copy-Item "$work\place-data\mewsic.log" "$r\mewsic.log" }

# ---------------------------------------------------------------------------------------------- the very first start
Group "the very first start on a computer: the welcome"
$r = Join-Path $Results "first"; New-Item -ItemType Directory -Force -Path $r | Out-Null
$null = Run-Py "t_first" $console "$here\t_first.py" "" 240 (@{ MEWSIC_DATA = "$work\first-data" } + $sinkEnv) $r

# ---------------------------------------------------------------------------------------------- looking at Mewsic from outside
# The way a person and Windows itself see it: its window (is it there, what does its title say, is it in front), and
# Windows' list of media sessions, which is what the keyboard's media keys and the panel beside the volume go by.
Add-Type -TypeDefinition @"
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public static class MewWin {
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr l);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h, uint cmd);
    [DllImport("user32.dll")] static extern int GetWindowLongW(IntPtr h, int index);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr h, uint msg, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] public static extern bool SystemParametersInfoW(uint action, int param, IntPtr pv, uint ini);
    [DllImport("user32.dll")] public static extern uint GetDpiForSystem();
    // "handle|class|title" of every visible top-level window of that process. GTK's tooltips and menus are windows of the
    // same class as its real ones and carry the app's name: to Windows they are popups that belong to another window, and
    // they are listed with "(popup)" after the class.
    public static string[] Windows(uint pid) {
        List<string> r = new List<string>();
        EnumWindows(delegate(IntPtr h, IntPtr l) {
            uint p; GetWindowThreadProcessId(h, out p);
            if (p == pid && IsWindowVisible(h)) {
                StringBuilder t = new StringBuilder(1024); GetWindowTextW(h, t, 1024);
                StringBuilder c = new StringBuilder(256); GetClassNameW(h, c, 256);
                bool popup = ((uint)GetWindowLongW(h, -16) & 0x80000000u) != 0 && GetWindow(h, 4) != IntPtr.Zero;
                r.Add(h.ToInt64().ToString() + "|" + c.ToString() + (popup ? "(popup)" : "") + "|" + t.ToString());
            }
            return true;
        }, IntPtr.Zero);
        return r.ToArray();
    }
}
"@
function Main-Window($p) {
    # Mewsic's main window: its title is "Mewsic", or "<song> . <artist> . Mewsic" while something is on. Returns @(handle, title) or $null.
    try { $p.Refresh(); if ($p.HasExited) { return $null } } catch { return $null }
    # (GTK gives tooltips and menus windows of their own, all named after the app: they are marked "(popup)" and passed over)
    foreach ($w in [MewWin]::Windows([uint32]$p.Id)) { $f = $w.Split([char[]]"|", 3); if ($f[1] -eq "gdkSurfaceToplevel" -and $f[2] -match "Mewsic$") { return @([IntPtr][int64]$f[0], $f[2]) } }
    return $null
}
function Main-Title($p) { $w = Main-Window $p; if ($w) { return "$($w[1])" }; return "" }
function Mewsic-Up($p) { $w = Main-Window $p; return ($null -ne $w) }
function Close-Mewsic($p) { $w = Main-Window $p; if ($w) { [void][MewWin]::PostMessageW($w[0], 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) } }      # WM_CLOSE: the X in its corner
function Wait-For($seconds, [scriptblock]$cond) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { if (& $cond) { return $true }; Start-Sleep -Milliseconds 300 }
    return [bool](& $cond)
}
function Say-Windows($what) {
    # for looking into a failure: every Mewsic that runs, and the windows each has
    Say "  ${what}: what is running"
    foreach ($q in @(Get-CimInstance Win32_Process -Filter "Name='Mewsic.exe'" -ErrorAction SilentlyContinue)) {
        Say "    process $($q.ProcessId): $("$($q.CommandLine)".Substring(0, [math]::Min(160, "$($q.CommandLine)".Length)))"
        foreach ($w in [MewWin]::Windows([uint32]$q.ProcessId)) { Say "      window $w" }
    }
}
function Mewsic-Count() {
    # Mewsic's own helper (it makes the small copies of covers) runs on the same program, with --helper: it is not a second Mewsic
    @(Get-CimInstance Win32_Process -Filter "Name='Mewsic.exe'" -ErrorAction SilentlyContinue | Where-Object { "$($_.CommandLine)" -notmatch "--helper" }).Count
}
function Left-Running($folder) { @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$folder\*" } | ForEach-Object { $_.Name }) }
$script:media = $null
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $script:asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
    $script:mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
    $script:propsType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime]
} catch { Say "  (Windows' media sessions cannot be looked at from here: $($_.Exception.Message))" }
function Await($op, $type) {
    $task = $script:asTask.MakeGenericMethod($type).Invoke($null, @($op))
    if (-not $task.Wait(15000)) { throw "no answer within 15 seconds" }
    $task.Result
}
try { if ($script:mgrType) { $script:media = Await ($script:mgrType::RequestAsync()) $script:mgrType } } catch { Say "  (Windows' media sessions cannot be looked at from here: $($_.Exception.Message))" }
function Find-Session() {
    if (-not $script:media) { return $null }
    $all = @($script:media.GetSessions())
    $mine = @($all | Where-Object { "$($_.SourceAppUserModelId)" -match "mewsic" })
    if ($mine.Count) { return $mine[0] }
    if ($all.Count -eq 1) { return $all[0] }        # Windows 10 does not always say whose session it is; with a single one there is no doubt
    return $null
}
function Now-Status() { try { $s = Find-Session; if ($s) { return $s.GetPlaybackInfo().PlaybackStatus.ToString() } } catch {}; return "" }
function Now-Title() { try { $s = Find-Session; if ($s) { return "$((Await ($s.TryGetMediaPropertiesAsync()) $script:propsType).Title)" } } catch {}; return "" }
function Now-App() { try { $s = Find-Session; if ($s) { return "$($s.SourceAppUserModelId)" } } catch {}; return "" }
function Press($what) {
    # a media key, as Windows passes it on: pause, play or next
    try {
        $s = Find-Session; if (-not $s) { return $false }
        if ($what -eq "pause") { return [bool](Await ($s.TryPauseAsync()) ([bool])) }
        if ($what -eq "play") { return [bool](Await ($s.TryPlayAsync()) ([bool])) }
        if ($what -eq "next") { return [bool](Await ($s.TrySkipNextAsync()) ([bool])) }
    } catch { Say "  (pressing ${what}: $($_.Exception.Message))" }
    return $false
}
function End-Mewsic($p, $what) {
    # close it the way a person does, and wait for it to be gone
    Close-Mewsic $p
    $gone = $p.WaitForExit(25000)
    if (-not $gone) { Shot "did_not_close_$($p.Id)"; Say-Windows "did not close"; & taskkill /PID $p.Id /T /F 2>&1 | Out-Null }
    return $gone
}

# ---------------------------------------------------------------------------------------------- started the way a person starts it
Group "started the way a person starts it (Mewsic.exe), with files handed to it by later starts"
$idata = "$work\inst-data"
Seed-Data $idata @{}
$env:MEWSIC_DATA = $idata
foreach ($k in $sinkEnv.Keys) { Set-Item "Env:$k" $sinkEnv[$k] }
$exp = [System.IO.File]::ReadAllText((Join-Path $Samples "expected.json"), [System.Text.Encoding]::UTF8) | ConvertFrom-Json
$t0 = Get-Date
$main = Start-Process -FilePath "$app\Mewsic.exe" -PassThru
$null = $main.Handle
$up = Wait-For 60 { Mewsic-Up $main }
Check $up "Mewsic.exe starts and shows its window" "after $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s; still running: $(-not $main.HasExited)$(if ($main.HasExited) { ', ended with ' + $main.ExitCode })"
Say "  its window was there after $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
Start-Sleep -Seconds 3
Shot "real_start"
if (-not $up) {
    if (-not $main.HasExited) { & taskkill /PID $main.Id /T /F 2>&1 | Out-Null }
    if (Test-Path "$idata\mewsic.log") { Say "  the end of its log:"; Get-Content "$idata\mewsic.log" -Tail 30 | ForEach-Object { Say "    $_" } }
}
if ($up) {
    Check ((Left-Running $app) -notcontains "gdbus") "no message-bus helper was started beside it" ((Left-Running $app) -join ", ")
    $flac = Join-Path $Samples "Music\Ada Quill\Harbor Lights (2019)\01 Low Tide.flac"
    $t0 = Get-Date
    $second = Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q $flac) -PassThru
    $null = $second.Handle
    $done = $second.WaitForExit(40000)
    Check ($done -and $second.ExitCode -eq 0) "a second start with a file hands it over and ends at once" "exit $($second.ExitCode), $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
    Say "  the second start was over after $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
    $got = Wait-For 15 { (Main-Title $main) -match "Low Tide" }
    Check $got "the running Mewsic plays that file (its window's title names the song)" (Main-Title $main)
    if (-not $got) { Say-Windows "after the first file" }
    if ($script:media) {
        Check (Wait-For 8 { (Now-Status) -eq "Playing" }) "Windows' own media controls show that it plays" "status '$(Now-Status)'"
        Check ((Now-Title) -eq "Low Tide") "and which song" (Now-Title)
        $appId = Now-App
        if ($appId -match "mewsic") { Check $true "and whose it is" } else { Note "Windows' media controls name the song but not the app here (app name given: '$appId'); on Windows 11 they say Mewsic" }
    } else { Note "Windows' media sessions could not be looked at on this machine; pause, play and next from outside were not tried on the installed Mewsic" }
    Check ((Mewsic-Count) -eq 1) "there is still only one Mewsic" "$(Mewsic-Count)"
    # a file whose folders and name are written in Japanese: the path has to arrive whole
    $jt = @($exp.tracks | Where-Object { $_.year -eq 2018 })[0]
    if ($jt) {
        $jpath = Join-Path $Samples ("Music\" + ($jt.rel -replace "/", "\"))
        Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q $jpath) | Out-Null
        $got = Wait-For 15 { (Main-Title $main).StartsWith($jt.title) }
        Check ($got -and (Test-Path -LiteralPath $jpath)) "a file with a Japanese name, handed over the same way, plays" "title has $((Main-Title $main).Length) letters"
    } else { Check $false "the test collection has its Japanese track" }
    # a playlist file: its songs are put on
    Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q (Join-Path $Samples "Playlists\mix.m3u8")) | Out-Null
    $got = Wait-For 15 { (Main-Title $main) -match "Low Tide" }
    Check $got "a playlist file handed over is put on, from its first song" (Main-Title $main)
    Start-Sleep -Seconds 2
    Shot "real_playlist_put_on"
    # three files of one album, started as Windows does it for a selection: one start each, at the same moment, in no order
    $g = Join-Path $Samples "Music\Gapless Works\One Long Rise"
    foreach ($f in @("03 Rise part 3.flac", "01 Rise part 1.flac", "02 Rise part 2.flac")) { Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q (Join-Path $g $f)) | Out-Null }
    $got = Wait-For 30 { (Main-Title $main) -match "Rise, part 1" }
    Check $got "three files opened at once arrive together and play in their order, from part 1" (Main-Title $main)
    Check ((Wait-For 10 { (Mewsic-Count) -eq 1 })) "and still only one Mewsic" "$(Mewsic-Count)"
    if ($script:media) {
        $null = Press "pause"               # the parts are five seconds long: hold it, so that the next steps find it where it is
        Check (Wait-For 6 { (Now-Status) -eq "Paused" }) "the pause key, as Windows passes it on, pauses" "status '$(Now-Status)'"
        $null = Press "next"
        $got = Wait-For 10 { (Main-Title $main) -match "Rise, part 2" }
        Check $got "the next key goes to part 2" (Main-Title $main)
        $null = Press "pause"
        Check (Wait-For 6 { (Now-Status) -eq "Paused" }) "and the pause key holds it there" "status '$(Now-Status)'"
        $null = Press "play"
        Check (Wait-For 6 { (Now-Status) -eq "Playing" }) "the play key plays" "status '$(Now-Status)'"
        Shot "real_playing"
        $null = Press "pause"
        $held = Wait-For 6 { (Now-Status) -eq "Paused" }
    }
    # a start without files while the window is down in the taskbar: it comes back up
    $w = Main-Window $main
    if ($w) {
        [void][MewWin]::ShowWindow($w[0], 6)          # minimized
        Start-Sleep -Milliseconds 800
        $was = [MewWin]::IsIconic($w[0])
        $again = Start-Process -FilePath "$app\Mewsic.exe" -PassThru; $null = $again.Handle
        $done = $again.WaitForExit(40000)
        $back = Wait-For 8 { -not [MewWin]::IsIconic($w[0]) }
        Check ($was -and $done -and $again.ExitCode -eq 0 -and $back) "a start without files brings the window that is there back out of the taskbar, and ends" "minimized before: $was, ended: $done, back up: $back"
        Say "  and Windows put it in front of the other windows: $([MewWin]::GetForegroundWindow() -eq $w[0]) (a test like this one is not always allowed to; a person's double-click is)"
    }
    # an update started while Mewsic runs: the installer has to notice and leave everything as it is
    if ($setup) {
        $t0 = Get-Date
        $p = Start-Process -FilePath $setup.FullName -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$Results\install-while-running.log`"" -PassThru; $null = $p.Handle
        $ended = $p.WaitForExit(300000)
        if (-not $ended) { & taskkill /PID $p.Id /T /F 2>&1 | Out-Null }
        Check ($ended -and $p.ExitCode -ne 0) "the installer, started while Mewsic runs, notices that and stops" "ended: $ended, exit $($p.ExitCode), $([math]::Round(((Get-Date) - $t0).TotalSeconds)) s"
        Check ((Mewsic-Up $main) -and (Test-Path "$app\app\mewsic.py")) "and Mewsic goes on running, untouched"
    }
    $t0 = Get-Date
    $gone = End-Mewsic $main
    Check $gone "closed by the X in its corner, it closes" "$([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
    if ($gone) { Check ($main.ExitCode -eq 0) "with an ordinary ending" "exit $($main.ExitCode)" }
    $quiet = Wait-For 10 { (Left-Running $app).Count -eq 0 }
    Check $quiet "and nothing of it keeps running afterwards" ((Left-Running $app) -join ", ")
    Check (Test-Path "$idata\session.json") "the queue was saved"
    # the same installer once more, now that Mewsic is closed: this is what an update is
    if ($setup) {
        Set-Content "$app\bin\of-an-older-version.dll" "left over"
        $t0 = Get-Date
        $p = Start-Process -FilePath $setup.FullName -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$Results\install-again.log`"" -PassThru; $null = $p.Handle
        $ended = $p.WaitForExit(600000)
        if (-not $ended) { & taskkill /PID $p.Id /T /F 2>&1 | Out-Null }
        Check ($ended -and $p.ExitCode -eq 0) "installing over the version that is there (an update) goes through" "ended: $ended, exit $($p.ExitCode)"
        Say "  the update took $([math]::Round(((Get-Date) - $t0).TotalSeconds)) s; installed now: $(@(Get-ChildItem $app -Recurse -File).Count) files"
        Check (-not (Test-Path "$app\bin\of-an-older-version.dll")) "and nothing of the version before stays behind"
        # someone keeps things of their own in Mewsic's folder: an update goes through, and leaves them alone
        Set-Content "$app\notes.txt" "mine"; Set-Content "$app\bin\mine.txt" "mine"
        $p = Start-Process -FilePath $setup.FullName -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$Results\install-beside.log`"" -PassThru; $null = $p.Handle
        $ended = $p.WaitForExit(600000)
        if (-not $ended) { & taskkill /PID $p.Id /T /F 2>&1 | Out-Null }
        Check ($ended -and $p.ExitCode -eq 0 -and (Test-Path "$app\notes.txt") -and (Test-Path "$app\bin\mine.txt") -and (Test-Path "$app\app\mewsic.py")) "an update where other files lie beside Mewsic's goes through and leaves them there" "ended: $ended, exit $($p.ExitCode)"
        Remove-Item "$app\notes.txt", "$app\bin\mine.txt" -ErrorAction SilentlyContinue
    }
    # again: the session comes back
    $main = Start-Process -FilePath "$app\Mewsic.exe" -PassThru; $null = $main.Handle
    $up = Wait-For 60 { Mewsic-Up $main }
    if ($script:media -and $held) {
        $back = Wait-For 15 { (Now-Title) -eq "Rise, part 2" }
        Check ($up -and $back) "started again, it is where it was (part 2 of the album)" "'$(Now-Title)'"
        Check ((Now-Status) -ne "Playing") "and waits for Play, as the setting says" (Now-Status)
    } else { Check $up "started again, it comes up" }
    $null = End-Mewsic $main
    # the restart after a restore: a start that waits for another process to end first
    $dummy = Start-Process -FilePath "$env:SystemRoot\System32\ping.exe" -ArgumentList "-n 7 127.0.0.1" -WindowStyle Hidden -PassThru
    $t0 = Get-Date
    $main = Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList "--after $($dummy.Id)" -PassThru; $null = $main.Handle
    Start-Sleep -Seconds 3
    $early = Mewsic-Up $main
    $up = Wait-For 60 { Mewsic-Up $main }
    Check ((-not $early) -and $up) "a start that is told to wait for another program does wait, and then starts" "window after $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s; early: $early"
    $null = End-Mewsic $main
    $null = Wait-For 10 { (Left-Running $app).Count -eq 0 }
    # nothing running, and three files opened at once (a selection in File Explorer, Enter): one Mewsic comes up, with all three
    $kids = @()
    foreach ($f in @("02 Rise part 2.flac", "03 Rise part 3.flac", "01 Rise part 1.flac")) { $kids += Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q (Join-Path $g $f)) -PassThru }
    $one = Wait-For 40 { (Mewsic-Count) -eq 1 -and @($kids | Where-Object { Mewsic-Up $_ }).Count -eq 1 }
    $main = @($kids | Where-Object { Mewsic-Up $_ })[0]
    Check ($one -and $main) "with no Mewsic running, three files opened at once start exactly one" "running: $(Mewsic-Count)"
    if ($main) {
        $got = Wait-For 30 { (Main-Title $main) -match "Rise, part 1" }
        Check $got "and it plays all three in their order, from part 1" (Main-Title $main)
        if (-not $got) { Say-Windows "three at once" }
        if ($script:media) { Say "  Windows' media controls give as the app's name: '$(Now-App)'" }
        if ($script:media) { $null = Press "next"; Check (Wait-For 10 { (Main-Title $main) -match "Rise, part 2" }) "with part 2 after it" (Main-Title $main) }
        Shot "real_three_at_once"
        $null = End-Mewsic $main
    }
    foreach ($k in $kids) { if (-not $k.HasExited) { & taskkill /PID $k.Id /T /F 2>&1 | Out-Null } }
}
$log = "$idata\mewsic.log"
if (Test-Path $log) {
    Copy-Item $log (Join-Path $Results "real-mewsic.log")
    $lt = [System.IO.File]::ReadAllText($log)
    Check ($lt -match "--- Mewsic started") "Mewsic kept a log of its messages (it has no console)"
    $bad = @($lt -split "`n" | Where-Object { $_ -match "Traceback|CRITICAL|Segmentation|Fatal Python" })
    Check ($bad.Count -eq 0) "and the log holds no error" (($bad | Select-Object -First 3) -join " | ")
    $warn = @($lt -split "`n" | Where-Object { $_ -match "WARNING" })
    if ($warn.Count) { Say "  warnings in the log ($($warn.Count)):"; $warn | Select-Object -First 8 | ForEach-Object { Say "    $($_.Trim())" } }
} else { Check $false "Mewsic kept a log of its messages" "no $log" }
Remove-Item Env:MEWSIC_DATA -ErrorAction SilentlyContinue
foreach ($k in $sinkEnv.Keys) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }

# ---------------------------------------------------------------------------------------------- the portable kind
Group "the portable kind, in a folder with spaces and accents"
$pdir = "$work\Mewsic portable " + [char]0xFC + "n" + [char]0xEF        # u-umlaut, n, i-diaeresis: letters outside plain ASCII, on purpose
if ($zip) {
    $t0 = Get-Date
    try { Expand-Archive -Path $zip.FullName -DestinationPath $pdir -Force } catch { Say "  unpacking: $($_.Exception.Message)" }
    $proot = @(Get-ChildItem $pdir -Directory)[0].FullName
    Say "unpacked in $([math]::Round(((Get-Date) - $t0).TotalSeconds)) s to $proot"
    Check ((Test-Path "$proot\Mewsic.exe") -and (Test-Path "$proot\data")) "the zip holds Mewsic.exe and its own data folder"
    $before = Test-Path $dataHome
    $c = Run-Out "$proot\mewsic-console.exe" ("--helper " + (Q "$here\t_where.py")) 120
    $w = $c.out + $c.err
    $j = $null; try { $j = ($w -split "`n" | Where-Object { $_.Trim().StartsWith("{") } | Select-Object -Last 1) | ConvertFrom-Json } catch {}
    Check ($j -ne $null -and $j.portable -and $j.data -eq "$proot\data" -and $j.backups -eq "$proot\backups") "it keeps everything in its own folder" "$($w.Trim())"
    $r = Join-Path $Results "portable"; New-Item -ItemType Directory -Force -Path $r | Out-Null
    $null = Run-Py "t_base_portable" "$proot\mewsic-console.exe" "$here\t_base.py" "" 240 @{} $r
    # the real thing once, from there
    Seed-Data "$proot\data" @{}
    foreach ($k in $sinkEnv.Keys) { Set-Item "Env:$k" $sinkEnv[$k] }
    $main = Start-Process -FilePath "$proot\Mewsic.exe" -PassThru; $null = $main.Handle
    $up = Wait-For 60 { Mewsic-Up $main }
    Check $up "Mewsic.exe starts from there"
    Start-Sleep -Seconds 6
    Shot "portable"
    $null = End-Mewsic $main
    foreach ($k in $sinkEnv.Keys) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }
    Check ((Test-Path "$proot\data\library.db") -and (Test-Path "$proot\data\mewsic.log")) "its index and log are in its own data folder"
    $reg = Get-ItemProperty "HKCU:\Software\Classes\Applications\Mewsic.exe\shell\open\command" -ErrorAction SilentlyContinue
    Check ("$($reg.'(default)')" -notlike "*portable*") "it wrote nothing into Windows' lists"
}

# ---------------------------------------------------------------------------------------------- MilkDrop, drawn in software
if ($Mesa -and (Test-Path "$Mesa\opengl32.dll") -and $zip) {
    Group "MilkDrop, with OpenGL drawn in software (Mesa), since this machine has no graphics chip"
    $mroot = "$work\mesa\Mewsic"
    New-Item -ItemType Directory -Force -Path "$work\mesa" | Out-Null
    Copy-Item -Recurse $proot $mroot
    Remove-Item -Recurse -Force "$mroot\data" -ErrorAction SilentlyContinue
    Get-ChildItem $Mesa -Filter "*.dll" | ForEach-Object { Copy-Item $_.FullName $mroot; Copy-Item $_.FullName "$mroot\bin" }
    $r = Join-Path $Results "mesa"; New-Item -ItemType Directory -Force -Path $r | Out-Null
    Seed-Data "$work\mesa-data" @{}
    $e = @{ MEWSIC_DATA = "$work\mesa-data"; MEWSIC_TEST_NEED_GL = "1"; GALLIUM_DRIVER = "llvmpipe" } + $sinkEnv
    $null = Run-Py "t_ui_mesa" "$mroot\mewsic-console.exe" "$here\t_ui.py" "" 420 $e $r
    if (Test-Path "$work\mesa-data\mewsic.log") { Copy-Item "$work\mesa-data\mewsic.log" "$r\mewsic.log" }
} else { Note "MilkDrop could not be drawn here: no software OpenGL was provided, and the machine has no graphics chip" }

# ---------------------------------------------------------------------------------------------- screens set to 125, 150 and 175 %
# Most laptops are set like this. GTK draws in whole steps only, so Mewsic makes up the difference itself (mew\uiscale.py).
# (175 % is the most Windows offers on a screen of 1920 x 1080, which is what these machines have: 200 % cannot be tried here.)
foreach ($scaling in @(@(150, 2), @(125, 1), @(175, 3))) {
    $pct = $scaling[0]
    Group "on a screen set to $pct %"
    $scaled = $false
    try {
        $scaled = [MewWin]::SystemParametersInfoW(0x009F, $scaling[1], [IntPtr]::Zero, 1)       # so many steps up from what Windows recommends for this screen
        Start-Sleep -Seconds 4
    } catch { Say "  (the screen's scaling could not be changed: $($_.Exception.Message))" }
    Say "  asked Windows for $pct %: $scaled (programs started from now on are told so)"
    $r = Join-Path $Results "ui$pct"; New-Item -ItemType Directory -Force -Path $r | Out-Null
    Seed-Data "$work\ui$pct-data" @{}
    $e = @{ MEWSIC_DATA = "$work\ui$pct-data"; MEWSIC_TEST_SCALED = "$pct" } + $sinkEnv
    $null = Run-Py "t_ui_$pct" $console "$here\t_ui.py" "" 300 $e $r
    if (Test-Path "$work\ui$pct-data\mewsic.log") { Copy-Item "$work\ui$pct-data\mewsic.log" "$r\mewsic.log" }
    if ($pct -eq 150) {
        $r = Join-Path $Results "first150"; New-Item -ItemType Directory -Force -Path $r | Out-Null
        $null = Run-Py "t_first_150" $console "$here\t_first.py" "" 240 (@{ MEWSIC_DATA = "$work\first150-data"; MEWSIC_TEST_SCALED = "150" } + $sinkEnv) $r
        # the compact player, the sleep timer's list and the queue's drag at this size
        $r = Join-Path $Results "compact150"; New-Item -ItemType Directory -Force -Path $r | Out-Null
        Seed-Data "$work\compact150-data" @{}
        $null = Run-Py "t_compact_150" $console "$here\t_compact.py" "" 300 (@{ MEWSIC_DATA = "$work\compact150-data"; MEWSIC_TEST_SCALED = "150" } + $sinkEnv) $r
        # where the windows stand, at this size (the corner's distance and the windows' sizes are 1.5 times as many dots)
        $r = Join-Path $Results "place150"; New-Item -ItemType Directory -Force -Path $r | Out-Null
        $null = Run-Py "t_place_150" $console "$here\t_place.py" "" 180 (@{ MEWSIC_DATA = "$work\place150-data"; MEWSIC_TEST_SCALED = "150" } + $sinkEnv) $r
        $null = Run-Py "t_place_150_start" $console "$here\t_place.py" "--start" 120 (@{ MEWSIC_DATA = "$work\place150-data"; MEWSIC_TEST_SCALED = "150" } + $sinkEnv) $r
        if (Test-Path "$work\mesa\Mewsic\mewsic-console.exe") {
            # once more with OpenGL drawn in software, so that MilkDrop is seen at this size as well
            # (the window itself is drawn by the processor on Windows either way: GTK 4.24 keeps its OpenGL drawing switched off there)
            $r = Join-Path $Results "ui150milk"; New-Item -ItemType Directory -Force -Path $r | Out-Null
            Seed-Data "$work\ui150milk-data" @{}
            $e = @{ MEWSIC_DATA = "$work\ui150milk-data"; MEWSIC_TEST_SCALED = "150"; MEWSIC_TEST_NEED_GL = "1"; GALLIUM_DRIVER = "llvmpipe" } + $sinkEnv
            $null = Run-Py "t_ui_150_milkdrop" "$work\mesa\Mewsic\mewsic-console.exe" "$here\t_ui.py" "" 420 $e $r
        }
    }
}
try { [void][MewWin]::SystemParametersInfoW(0x009F, 0, [IntPtr]::Zero, 1); Start-Sleep -Seconds 3 } catch {}

# ---------------------------------------------------------------------------------------------- the sound output goes away
if ($soundWorks) {
    Group "the sound output goes away in the middle of a song, and comes back"
    $r = Join-Path $Results "unplug"; New-Item -ItemType Directory -Force -Path $r | Out-Null
    $devcon = Join-Path (Get-Location).Path "Scream\Install\helpers\devcon-x64.exe"
    $null = Run-Py "t_player_unplug" $console "$here\t_player.py" "--real" 240 @{ MEWSIC_DATA = "$work\player-data"; MEWSIC_TEST_UNPLUG = "1"; MEWSIC_TEST_DEVCON = $devcon } $r
    if (Test-Path $devcon) { & $devcon enable "*Scream" 2>&1 | Out-Null }
    try { Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -like "*Scream*" } | Enable-PnpDevice -Confirm:$false -ErrorAction SilentlyContinue } catch {}
}

# ---------------------------------------------------------------------------------------------- remove
Group "removing it"
$un = "$app\unins000.exe"
if (Test-Path $un) {
    $p = Start-Process -FilePath $un -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -PassThru; $null = $p.Handle
    $null = $p.WaitForExit(300000)
    Start-Sleep -Seconds 5
    $rest = @(); if (Test-Path $app) { $rest = @(Get-ChildItem $app -Recurse -File -ErrorAction SilentlyContinue) }
    Check ($rest.Count -eq 0) "the programs folder is gone" (($rest | Select-Object -First 5 | ForEach-Object { $_.FullName }) -join ", ")
    Check (-not (Test-Path "HKCU:\Software\Classes\Applications\Mewsic.exe")) "it is no longer offered under 'Open with'"
    $owp = Get-ItemProperty "HKCU:\Software\Classes\.flac\OpenWithProgids" -ErrorAction SilentlyContinue
    Check ($owp -eq $null -or -not ($owp.PSObject.Properties.Name -contains "Mewsic.AudioFile")) "FLAC files no longer list it"
    Check (-not (Test-Path $uninst)) "Windows no longer lists it among the installed apps"
    Check (-not (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Mewsic.lnk")) "it is out of the Start menu"
    if (Test-Path $dataHome) { Say "  what it stored is left where it was, as promised: $dataHome ($(@(Get-ChildItem $dataHome -Recurse -File).Count) files)" }
} else { Check $false "an uninstaller is there" $un }

# ---------------------------------------------------------------------------------------------- the end
Say ""
Say "=== $($script:passes) checks passed, $($script:fails.Count) failed, $($script:notes.Count) notes"
foreach ($f in $script:fails) { Say "  failed: $f" }
foreach ($n in $script:notes) { Say "  note: $n" }
$label = "$($os.Caption)".Replace("Microsoft ", "")
if ($script:fails.Count) { Write-Host "::error::${label}: $($script:fails.Count) failed of $($script:passes + $script:fails.Count): $(($script:fails | Select-Object -First 4) -join ' | ')" }
else { Write-Host "::notice::${label}: all $($script:passes) checks passed ($($script:notes.Count) notes)" }
exit $script:fails.Count
