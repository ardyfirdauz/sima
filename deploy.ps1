# Deploy SIMA ke Vercel (produksi) lalu arahkan sima.vercel.app ke deployment terbaru.
# Jalankan dari folder sima-umum:  .\deploy.ps1
Set-Location $PSScriptRoot
$hasil = cmd /c "npx --yes vercel deploy --prod --yes 2>&1" | Out-String
$url = [regex]::Match($hasil, 'https://sima-umum-[a-z0-9]+-[a-z0-9-]+\.vercel\.app').Value
if (-not $url) { Write-Host $hasil; Write-Error "Alamat deployment tidak ditemukan."; exit 1 }
Write-Host "Deployment: $url"
cmd /c "npx --yes vercel alias set $url sima.vercel.app 2>&1" | Select-String "Success|Error" | ForEach-Object { Write-Host $_.Line.Trim() }
Write-Host "Selesai: https://sima.vercel.app dan https://sima-umum.vercel.app"
