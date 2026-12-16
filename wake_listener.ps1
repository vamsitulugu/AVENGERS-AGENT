# Waits for "open AVENGERS" while the app is closed, then starts it. Offline: uses the speech engine built into Windows.
Add-Type -AssemblyName System.Speech
$me = New-Object System.Threading.Mutex($false, 'AvengersWakeListener')
if (-not $me.WaitOne(0)) { exit }   # one listener is enough
$bat = Join-Path $PSScriptRoot 'start_avengers_lab.bat'
$words = New-Object System.Speech.Recognition.Choices
$words.Add([string[]]@('open avengers', 'start avengers', 'wake up avengers'))
$ear = $null
while ($true) {
    if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) {
        # the app is running: give up the microphone completely
        if ($ear) { $ear.Dispose(); $ear = $null }
        Start-Sleep -Seconds 3
        continue
    }
    try {
        if (-not $ear) {
            $ear = New-Object System.Speech.Recognition.SpeechRecognitionEngine
            $g = New-Object System.Speech.Recognition.GrammarBuilder
            $g.Culture = $ear.RecognizerInfo.Culture
            $g.Append($words)
            $ear.LoadGrammar((New-Object System.Speech.Recognition.Grammar($g)))
            $ear.SetInputToDefaultAudioDevice()
        }
        $heard = $ear.Recognize([TimeSpan]::FromSeconds(5))
        if ($heard -and $heard.Confidence -ge 0.75) {
            Start-Process $bat -WorkingDirectory $PSScriptRoot -WindowStyle Minimized
            Start-Sleep -Seconds 30   # time to start up
        }
    } catch {
        # no microphone right now: try again shortly
        if ($ear) { $ear.Dispose(); $ear = $null }
        Start-Sleep -Seconds 10
    }
}
