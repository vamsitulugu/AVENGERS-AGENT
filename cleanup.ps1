# Safe cleanup for the AVENGERS project folder.
#   .\cleanup.ps1            -> only SHOWS what it would move (nothing changes)
#   .\cleanup.ps1 -Apply     -> MOVES those files into _cleanup_trash\<date-time> (nothing is deleted)
# After you test the app, delete the _cleanup_trash folder yourself. To undo, move the files back.
param([switch]$Apply)
$root = (Get-Location).Path
if (-not (Test-Path "$root\avengers_core.py")) { Write-Host "Run this inside C:\Users\vamsi\avengers (avengers_core.py not found)."; exit 1 }

$skip = '\\(\.venv|\.git|_cleanup_trash)(\\|$)'
$items = @()

# A. junk that is made by tools or already applied
$items += Get-ChildItem $root -File -Filter *.patch
$items += Get-ChildItem $root -File -Filter *.bak
$items += Get-ChildItem $root -File -Filter *.log
$items += Get-ChildItem $root -File -Filter "@AutomationLog*"
$items += Get-ChildItem $root -Directory -Recurse -Force -Include __pycache__, .pytest_cache -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch $skip }

# B. nothing in the code uses these (checked in the repo)
$unused = 'guy.mp3','eric.mp3','brian.mp3','fix_names.py','hand_report.json','hand_report.mjs','fix-brain-order.ps1','README_ZH.md','avatars_skeleton.json'
foreach ($n in $unused) { $p = Join-Path $root $n; if (Test-Path $p) { $items += Get-Item $p } }

$items = $items | Where-Object { $_.FullName -notmatch $skip } | Sort-Object FullName -Unique
# do not list a file that sits inside a folder that is already listed
$dirs = $items | Where-Object { $_.PSIsContainer } | ForEach-Object { $_.FullName + '\' }
$items = $items | Where-Object { $f = $_.FullName; -not ($dirs | Where-Object { $f.StartsWith($_) -and $f + '\' -ne $_ }) }

if (-not $items) { Write-Host "Nothing to clean."; exit 0 }
$total = 0
foreach ($i in $items) {
  $size = if ($i.PSIsContainer) { (Get-ChildItem $i.FullName -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum } else { $i.Length }
  $total += [long]$size
  "{0,10:N0} KB  {1}" -f ([math]::Round($size/1KB)), $i.FullName.Substring($root.Length + 1)
}
Write-Host ("`n{0} items, about {1:N1} MB" -f $items.Count, ($total/1MB))

if (-not $Apply) { Write-Host "Nothing was changed. If the list looks right, run:  .\cleanup.ps1 -Apply"; exit 0 }
$dest = Join-Path $root ("_cleanup_trash\" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $dest -Force | Out-Null
foreach ($i in $items) {
  $rel = $i.FullName.Substring($root.Length + 1)
  $target = Join-Path $dest $rel
  New-Item -ItemType Directory -Path (Split-Path $target) -Force | Out-Null
  Move-Item -LiteralPath $i.FullName -Destination $target -Force -ErrorAction SilentlyContinue
}
Write-Host "Moved to $dest. Now run:  python run_tests.py   and start the app. If all is fine, delete the _cleanup_trash folder."
