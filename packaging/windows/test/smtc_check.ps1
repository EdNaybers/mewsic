# Looks at Mewsic from outside, the way Windows' own media panel and the keyboard's media keys do: through the list of
# media sessions that Windows keeps. Reads what Mewsic published there (title, artist, cover) and presses pause, play
# and next. Started by t_ui.py while Mewsic plays. Needs Windows PowerShell 5.1, which can use Windows' WinRT interfaces.
param([string]$Out)
$ErrorActionPreference = "Stop"
Set-Content -Path $Out -Value "" -Encoding UTF8
function Log($s) { Add-Content -Path $Out -Value $s -Encoding UTF8 }
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
    function Await($op, $resultType) {
        $task = $asTaskGeneric.MakeGenericMethod($resultType).Invoke($null, @($op))
        if (-not $task.Wait(15000)) { throw "no answer within 15 seconds" }
        $task.Result
    }
    $mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
    $propsType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime]
    $mgr = Await ($mgrType::RequestAsync()) $mgrType
} catch {
    Log "NOAPI $($_.Exception.Message)"
    exit 0
}
try {
    $sessions = @($mgr.GetSessions())
    Log "SESSIONS=$($sessions.Count)"
    $mine = $null
    foreach ($s in $sessions) {
        Log "SESSION '$($s.SourceAppUserModelId)'"
        if ("$($s.SourceAppUserModelId)" -match 'mewsic') { $mine = $s }
    }
    if (-not $mine -and $sessions.Count -eq 1) {
        # Windows 10 does not always say whose session it is. With a single session there is no doubt.
        $mine = $sessions[0]
        Log "UNNAMED the only media session there is carries no app name"
    }
    if (-not $mine) { Log "NOT FOUND"; exit 0 }
    Log "FOUND session '$($mine.SourceAppUserModelId)'"
    function Until($ms, [scriptblock]$cond) {
        $end = (Get-Date).AddMilliseconds($ms)
        while ((Get-Date) -lt $end) { if (& $cond) { return $true }; Start-Sleep -Milliseconds 150 }
        return [bool](& $cond)
    }
    $p = Await ($mine.TryGetMediaPropertiesAsync()) $propsType
    Log "TITLE=$($p.Title)"
    Log "ARTIST=$($p.Artist)"
    Log "ALBUM=$($p.AlbumTitle)"
    Log "ALBUMARTIST=$($p.AlbumArtist)"
    Log "TRACK=$($p.TrackNumber)"
    # The cover can reach Windows a moment after the title does. Before saying that there is none, look again for up to
    # five seconds, and write down how long it took (0: it was there at the first look).
    $waited = 0
    if (-not $p.Thumbnail) {
        $t0 = Get-Date
        $null = Until 5000 { $script:again = Await ($mine.TryGetMediaPropertiesAsync()) $propsType; [bool]$script:again.Thumbnail }
        if ($script:again -and $script:again.Thumbnail) { $p = $script:again }
        $waited = [int]((Get-Date) - $t0).TotalMilliseconds
    }
    Log "THUMBWAIT=$waited"
    try {
        if ($p.Thumbnail) {
            $streamType = [Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType = WindowsRuntime]
            $st = Await ($p.Thumbnail.OpenReadAsync()) $streamType
            # (asked for by name: PowerShell does not see by itself that this stream can be read the ordinary way)
            $inType = [Windows.Storage.Streams.IInputStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
            $asStream = [System.IO.WindowsRuntimeStreamExtensions].GetMethod("AsStreamForRead", [Type[]]@($inType))
            $net = $asStream.Invoke($null, @($st))
            $ms = New-Object System.IO.MemoryStream
            $net.CopyTo($ms)
            $b = $ms.ToArray()
            $kind = "unknown"
            if ($b.Length -gt 3 -and $b[0] -eq 0xFF -and $b[1] -eq 0xD8) { $kind = "jpeg" }
            if ($b.Length -gt 3 -and $b[0] -eq 0x89 -and $b[1] -eq 0x50) { $kind = "png" }
            Log "THUMB=$($b.Length) bytes $kind"
        } else { Log "THUMB=none" }
    } catch { Log "THUMB=0 error $($_.Exception.Message)" }
    function Status() { $mine.GetPlaybackInfo().PlaybackStatus.ToString() }
    function Title() { (Await ($mine.TryGetMediaPropertiesAsync()) $propsType).Title }
    Log "STATUS=$(Status)"
    # Mewsic is paused while this runs, so that the song cannot change by itself in between
    $r = Await ($mine.TryPlayAsync()) ([bool])
    $ok = Until 4000 { (Status) -eq 'Playing' }
    Log "AFTER-PLAY=$(Status) accepted=$r"
    if ($ok) { Log "PLAYING-BY-KEY ok" }
    $r = Await ($mine.TryPauseAsync()) ([bool])
    $ok = Until 4000 { (Status) -eq 'Paused' }
    Log "AFTER-PAUSE=$(Status) accepted=$r"
    if ($ok) { Log "PAUSED-BY-KEY ok" }
    $t0 = Title
    $r = Await ($mine.TrySkipNextAsync()) ([bool])
    $ok = Until 5000 { (Title) -ne $t0 }
    Log "AFTER-NEXT=$(Title) (was $t0) accepted=$r"
    if ($ok) { Log "NEXT-BY-KEY ok" }
    $r = Await ($mine.TryPauseAsync()) ([bool])
    $null = Until 3000 { (Status) -eq 'Paused' }
    Log "END=$(Status)"
} catch {
    Log "ERROR $($_.Exception.Message)"
}
