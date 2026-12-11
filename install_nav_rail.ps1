# Run from C:\Users\vamsi\avengers : adds the hover-expand side rail to lab\panel.css
$f = Join-Path (Get-Location) 'lab\panel.css'
$css = Get-Content $f -Raw
if ($css -match 'hover-expand side rail') { Write-Host 'Already installed.'; exit }
$add = @'
/* ===== hover-expand side rail (Supabase style) ===== */
#panel{grid:minmax(0,1fr)/72px minmax(0,1fr);column-gap:12px}
#panel nav{position:relative;z-index:30;justify-self:start;align-self:stretch;width:72px;padding:12px 11px;gap:6px;overflow-x:hidden;overflow-y:auto;scrollbar-width:none;border:1px solid #17325a;border-radius:16px;background:linear-gradient(180deg,#0c1d3a,#07111f);transition:width .24s cubic-bezier(.2,.8,.2,1),background .2s,box-shadow .24s,border-color .2s}
#panel nav::-webkit-scrollbar{display:none}
#panel nav:hover,#panel nav:has(:focus-visible){width:236px;border-color:#2f8cff;background:linear-gradient(180deg,#0f2650f7,#08162cf7);box-shadow:0 0 0 1px #2f8cff44,18px 0 44px #000d,0 0 28px #1f7bff44;backdrop-filter:blur(12px)}
#panel nav .row{gap:6px}
#panel nav button{position:relative;width:100%;height:46px;padding:0 14px;gap:16px;align-items:center;white-space:nowrap;overflow:hidden;border-radius:12px;color:#b9cbe6;transition:background .15s,border-color .15s,box-shadow .15s,color .15s}
#panel nav button svg{flex:none;width:22px;height:22px}
#panel nav button:hover{background:#12305c;border-color:#2f8cff55;color:#fff}
#panel nav button span{display:inline!important;opacity:0;transform:translateX(-8px);transition:opacity .15s,transform .22s;pointer-events:none}
#panel nav:hover button span,#panel nav:has(:focus-visible) button span{opacity:1;transform:none;transition-delay:.07s}
#panel nav button.on{color:#fff}
#panel nav .row button.on::after{content:"";position:absolute;right:9px;top:9px;width:7px;height:7px;border-radius:50%;background:#3ddc84;box-shadow:0 0 8px #3ddc84}
#panel nav:hover .row button.on::after{top:50%;right:16px;margin-top:-3.5px}
#panel nav hr{margin:4px 0;border-top-color:#1b3a68}
#panel nav .danger{margin-top:auto;color:#ffd9dc}
'@
Add-Content -Path $f -Value ("`n" + $add) -Encoding UTF8
Write-Host 'Side rail added to lab\panel.css'
