# Waits for "open AVENGERS" while the app is closed, then starts it. Offline: uses the speech engine built into Windows.
Add-Type -AssemblyName System.Speech
$me = New-Object System.Threading.Mutex($false, 'AvengersWakeListener')
if (-not $me.WaitOne(0)) { exit }   # one listener is enough
$bat = Join-Path $PSScriptRoot 'start_avengers_lab.bat'
$words = New-Object System.Speech.Recognition.Choices
# add your own sentences to this list, then press STOP and RUN in AVENGERS Voice
$say = @('avengers wake up', 'wake up avengers', 'avengers awake', 'avengers awake up', 'awake avengers', 'avengers open lab',
         'avengers open the lab', 'open avengers', 'open avengers lab', 'open the avengers lab', 'avengers open', 'start avengers',
         'avengers start', 'avengers come online', 'avengers assemble', 'avengers are you there')
foreach ($start in @('', 'hey ', 'hi ', 'ok ')) { $words.Add([string[]]@($say | ForEach-Object { "$start$_" })) }
$ear = $null
# the voice app shows this file, so you can see what was heard
$note = Join-Path $env:TEMP 'avengers_heard.txt'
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
        if ($heard) {
            $result = if ($heard.Confidence -ge 0.45) { 'opening' } else { 'not sure, say it again' }
            "$(Get-Date -Format 'h:mm:ss tt')  '$($heard.Text)'  $([int]($heard.Confidence * 100))% - $result" | Set-Content $note
        }
        if ($heard -and $heard.Confidence -ge 0.45) {
            Start-Process $bat -WorkingDirectory $PSScriptRoot -WindowStyle Minimized
            Start-Sleep -Seconds 30   # time to start up
        }
    } catch {
        # no microphone right now: try again shortly
        if ($ear) { $ear.Dispose(); $ear = $null }
        Start-Sleep -Seconds 10
    }
}
