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

function Run-Py($name, $console, $script, $extraArgs, $timeoutSec, $envExtra, $resultsDir) {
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
    Say "  ${name}: $pass passed, $fail failed, exit $code, $secs s"
    foreach ($m in [regex]::Matches($text, "(?m)^(FAIL|NOTE) .*$")) { Say "    $($m.Value.Trim())" }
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

# ---------------------------------------------------------------------------------------------- started the way a person starts it
Group "started the way a person starts it (Mewsic.exe), with files handed to it by a second start"
$gdbus = "$app\bin\gdbus.exe"
$script:busError = ""
function Mpris-Call($rest) {
    # what Mewsic answers over the media-key interface, or "" if nothing answers (the reason is kept in $script:busError)
    $c = Run-Out $gdbus "call --session --timeout 8 --dest org.mpris.MediaPlayer2.mewsic --object-path /org/mpris/MediaPlayer2 --method $rest" 20
    if ("$($c.code)" -ne "0") { $script:busError = "exit $($c.code): $($c.err.Trim())"; return "" }
    return $c.out
}
function Mpris-Get($iface, $prop) { Mpris-Call "org.freedesktop.DBus.Properties.Get $iface $prop" }
function Mpris-Do($method) { Mpris-Call $method }
function Mewsic-Up() { (Mpris-Get "org.mpris.MediaPlayer2" "Identity") -cmatch "'Mewsic'" }
function Wait-For($seconds, [scriptblock]$cond) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { if (& $cond) { return $true }; Start-Sleep -Milliseconds 300 }
    return [bool](& $cond)
}
function Mewsic-Count() {
    # Mewsic's own helper (it makes the small copies of covers) runs on the same program, with --helper: it is not a second Mewsic
    @(Get-CimInstance Win32_Process -Filter "Name='Mewsic.exe'" -ErrorAction SilentlyContinue | Where-Object { "$($_.CommandLine)" -notmatch "--helper" }).Count
}
$idata = "$work\inst-data"
Seed-Data $idata @{}
$env:MEWSIC_DATA = $idata
foreach ($k in $sinkEnv.Keys) { Set-Item "Env:$k" $sinkEnv[$k] }
$t0 = Get-Date
$main = Start-Process -FilePath "$app\Mewsic.exe" -PassThru
$null = $main.Handle
$up = Wait-For 60 { Mewsic-Up }
Check $up "Mewsic.exe starts and answers" "$([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s; $($script:busError); running: $(-not $main.HasExited)$(if ($main.HasExited) { ', ended with ' + $main.ExitCode })"
Say "  it answered after $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
Start-Sleep -Seconds 3
Shot "real_start"
if (-not $up) {
    if (-not $main.HasExited) { & taskkill /PID $main.Id /T /F 2>&1 | Out-Null }
    if (Test-Path "$idata\mewsic.log") { Say "  the end of its log:"; Get-Content "$idata\mewsic.log" -Tail 30 | ForEach-Object { Say "    $_" } }
}
if ($up) {
    $flac = Join-Path $Samples "Music\Ada Quill\Harbor Lights (2019)\01 Low Tide.flac"
    $t0 = Get-Date
    $second = Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q $flac) -PassThru
    $null = $second.Handle
    $done = $second.WaitForExit(40000)
    Check ($done -and $second.ExitCode -eq 0) "a second start with a file hands it over and ends at once" "exit $($second.ExitCode), $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
    $got = Wait-For 15 { (Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata") -match "Low Tide" }
    Check $got "the running Mewsic plays that file" ((Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata").Trim())
    Check ((Mpris-Get "org.mpris.MediaPlayer2.Player" "PlaybackStatus") -match "Playing") "and it is playing"
    Check ((Mewsic-Count) -eq 1) "there is still only one Mewsic" "$(Mewsic-Count)"
    # a file whose folders and name are written in Japanese: the path has to arrive whole
    $exp = [System.IO.File]::ReadAllText((Join-Path $Samples "expected.json"), [System.Text.Encoding]::UTF8) | ConvertFrom-Json
    $jt = @($exp.tracks | Where-Object { $_.year -eq 2018 })[0]
    if ($jt) {
        $jpath = Join-Path $Samples ("Music\" + ($jt.rel -replace "/", "\"))
        $leaf = [System.Uri]::EscapeDataString((Split-Path $jpath -Leaf))
        Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q $jpath) | Out-Null
        $got = Wait-For 15 { (Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata") -match [regex]::Escape($leaf) }
        Check ($got -and (Test-Path -LiteralPath $jpath)) "a file with a Japanese name, handed over the same way, plays" "looked for $leaf in: $((Mpris-Get 'org.mpris.MediaPlayer2.Player' 'Metadata').Trim())"
    } else { Check $false "the test collection has its Japanese track" }
    # a playlist file: Mewsic takes it in as one of its playlists (looked up in its index once it has closed, further down)
    Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q (Join-Path $Samples "Playlists\mix.m3u8")) | Out-Null
    Start-Sleep -Seconds 4
    Shot "real_playlist_taken_in"
    # three files of one album, started as Windows does it for a selection: one start each, at the same moment, in no order
    $g = Join-Path $Samples "Music\Gapless Works\One Long Rise"
    foreach ($f in @("03 Rise part 3.flac", "01 Rise part 1.flac", "02 Rise part 2.flac")) { Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList (Q (Join-Path $g $f)) | Out-Null }
    $got = Wait-For 30 { (Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata") -match "Rise, part 1" }
    $null = Mpris-Do "org.mpris.MediaPlayer2.Player.Pause"      # the parts are five seconds long: hold it, so that the next steps find it where it is
    Check $got "three files opened at once arrive together and play in their order, from part 1" ((Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata").Trim())
    Start-Sleep -Seconds 1
    $null = Mpris-Do "org.mpris.MediaPlayer2.Player.Next"
    $got = Wait-For 10 { (Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata") -match "Rise, part 2" }
    Check $got "'next' goes to part 2" ((Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata").Trim())
    $null = Mpris-Do "org.mpris.MediaPlayer2.Player.Play"
    Check (Wait-For 5 { (Mpris-Get "org.mpris.MediaPlayer2.Player" "PlaybackStatus") -match "Playing" }) "and plays it"
    Shot "real_playing"
    $null = Mpris-Do "org.mpris.MediaPlayer2.Player.Pause"
    Check (Wait-For 5 { (Mpris-Get "org.mpris.MediaPlayer2.Player" "PlaybackStatus") -match "Paused" }) "'pause' holds it there"
    Check ((Wait-For 10 { (Mewsic-Count) -eq 1 })) "and still only one Mewsic" "$(Mewsic-Count)"
    # an update started while Mewsic runs: the installer has to notice and leave everything as it is
    if ($setup) {
        $t0 = Get-Date
        $p = Start-Process -FilePath $setup.FullName -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$Results\install-while-running.log`"" -PassThru; $null = $p.Handle
        $ended = $p.WaitForExit(300000)
        if (-not $ended) { & taskkill /PID $p.Id /T /F 2>&1 | Out-Null }
        Check ($ended -and $p.ExitCode -ne 0) "the installer, started while Mewsic runs, notices that and stops" "ended: $ended, exit $($p.ExitCode), $([math]::Round(((Get-Date) - $t0).TotalSeconds)) s"
        Check ((Mewsic-Up) -and (Test-Path "$app\app\mewsic.py")) "and Mewsic goes on running, untouched"
    }
    $t0 = Get-Date
    $null = Mpris-Do "org.mpris.MediaPlayer2.Quit"
    $gone = $main.WaitForExit(20000)
    Check $gone "asked to close, it closes" "$([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
    if (-not $gone) { & taskkill /PID $main.Id /T /F | Out-Null }
    else { Check ($main.ExitCode -eq 0) "with an ordinary ending" "exit $($main.ExitCode)" }
    Start-Sleep -Seconds 2
    $left = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$app\*" } | ForEach-Object { $_.Name })
    Check (@($left | Where-Object { $_ -ne "gdbus" }).Count -eq 0) "nothing of Mewsic keeps running afterwards" ($left -join ", ")
    Check (Test-Path "$idata\session.json") "the queue was saved"
    $quiet = Wait-For 20 { @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$app\*" }).Count -eq 0 }
    Check $quiet "a few seconds later nothing at all is left running from its folder" ((Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$app\*" } | ForEach-Object { $_.Name }) -join ", ")
    $c = Run-Out $console ("--helper " + (Q "$here\t_lists.py")) 60
    $pl = $null; try { $pl = ($c.out -split "`n" | Where-Object { $_.Trim().StartsWith("{") } | Select-Object -Last 1) | ConvertFrom-Json } catch {}
    $mix = @($pl.playlists | Where-Object { $_.name -eq "mix" })
    Check ($mix.Count -eq 1 -and $mix[0].tracks -eq @($exp.playlist.found).Count) "the playlist file handed over became a playlist, with the songs it names that are in the library" "$($c.out.Trim()) $($c.err.Trim())"
    # the same installer once more, now that Mewsic is closed: this is what an update is
    if ($setup) {
        $t0 = Get-Date
        $p = Start-Process -FilePath $setup.FullName -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$Results\install-again.log`"" -PassThru; $null = $p.Handle
        $ended = $p.WaitForExit(600000)
        if (-not $ended) { & taskkill /PID $p.Id /T /F 2>&1 | Out-Null }
        Check ($ended -and $p.ExitCode -eq 0) "installing over the version that is there (an update) goes through" "ended: $ended, exit $($p.ExitCode)"
        Say "  the update took $([math]::Round(((Get-Date) - $t0).TotalSeconds)) s; installed now: $(@(Get-ChildItem $app -Recurse -File).Count) files"
    }
    # again: the session comes back
    $main = Start-Process -FilePath "$app\Mewsic.exe" -PassThru; $null = $main.Handle
    $up = Wait-For 60 { Mewsic-Up }
    $back = Wait-For 10 { (Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata") -match "Rise, part 2" }
    Check ($up -and $back) "started again, it is where it was (part 2 of the album)" ((Mpris-Get "org.mpris.MediaPlayer2.Player" "Metadata").Trim())
    $st = Mpris-Get "org.mpris.MediaPlayer2.Player" "PlaybackStatus"
    Check ($st -match "Paused|Stopped") "and waits for Play, as the setting says" $st.Trim()
    $null = Mpris-Do "org.mpris.MediaPlayer2.Quit"
    if (-not $main.WaitForExit(20000)) { & taskkill /PID $main.Id /T /F | Out-Null }
    # the restart after a restore: a start that waits for another process to end first
    $dummy = Start-Process -FilePath "$env:SystemRoot\System32\ping.exe" -ArgumentList "-n 6 127.0.0.1" -WindowStyle Hidden -PassThru
    $t0 = Get-Date
    $main = Start-Process -FilePath "$app\Mewsic.exe" -ArgumentList "--after $($dummy.Id)" -PassThru; $null = $main.Handle
    Start-Sleep -Seconds 2
    $early = Mewsic-Up
    $up = Wait-For 60 { Mewsic-Up }
    Check ((-not $early) -and $up) "a start that is told to wait for another program does wait, and then starts" "answered after $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s; early: $early"
    $null = Mpris-Do "org.mpris.MediaPlayer2.Quit"
    if (-not $main.WaitForExit(20000)) { & taskkill /PID $main.Id /T /F | Out-Null }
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
    $up = Wait-For 60 { Mewsic-Up }
    Check $up "Mewsic.exe starts from there" $script:busError
    Start-Sleep -Seconds 6
    Shot "portable"
    $null = Mpris-Do "org.mpris.MediaPlayer2.Quit"
    if (-not $main.WaitForExit(20000)) { & taskkill /PID $main.Id /T /F | Out-Null }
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
