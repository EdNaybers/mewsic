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
        Log "SESSION $($s.SourceAppUserModelId)"
        if ($s.SourceAppUserModelId -match 'mewsic') { $mine = $s }
    }
    if (-not $mine) { Log "NOT FOUND"; exit 0 }
    Log "FOUND session $($mine.SourceAppUserModelId)"
    $p = Await ($mine.TryGetMediaPropertiesAsync()) $propsType
    Log "TITLE=$($p.Title)"
    Log "ARTIST=$($p.Artist)"
    Log "ALBUM=$($p.AlbumTitle)"
    Log "ALBUMARTIST=$($p.AlbumArtist)"
    Log "TRACK=$($p.TrackNumber)"
    try {
        if ($p.Thumbnail) {
            $streamType = [Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType = WindowsRuntime]
            $st = Await ($p.Thumbnail.OpenReadAsync()) $streamType
            Log "THUMB=$($st.Size) bytes $($st.ContentType)"
        } else { Log "THUMB=none" }
    } catch { Log "THUMB=0 error $($_.Exception.Message)" }
    function Status() { $mine.GetPlaybackInfo().PlaybackStatus.ToString() }
    Log "STATUS=$(Status)"
    $r = Await ($mine.TryPauseAsync()) ([bool]); Start-Sleep -Milliseconds 1300
    $s1 = Status; Log "AFTER-PAUSE=$s1 accepted=$r"
    if ($s1 -eq 'Paused') { Log "PAUSED-BY-KEY ok" }
    $r = Await ($mine.TryPlayAsync()) ([bool]); Start-Sleep -Milliseconds 1300
    $s2 = Status; Log "AFTER-PLAY=$s2 accepted=$r"
    if ($s2 -eq 'Playing') { Log "PLAYING-BY-KEY ok" }
    $t0 = (Await ($mine.TryGetMediaPropertiesAsync()) $propsType).Title
    $r = Await ($mine.TrySkipNextAsync()) ([bool]); Start-Sleep -Milliseconds 2000
    $t1 = (Await ($mine.TryGetMediaPropertiesAsync()) $propsType).Title
    Log "AFTER-NEXT=$t1 (was $t0) accepted=$r"
    if ($t1 -ne $t0) { Log "NEXT-BY-KEY ok" }
} catch {
    Log "ERROR $($_.Exception.Message)"
}
