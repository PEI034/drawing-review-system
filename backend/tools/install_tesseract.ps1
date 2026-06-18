$url = "https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe"
$out = [System.IO.Path]::GetTempFileName() + ".exe"
Write-Output "Downloading Tesseract..."
$wc = New-Object System.Net.WebClient
$wc.DownloadFile($url, $out)
Write-Output "Downloaded, installing silently..."
Start-Process -Wait -FilePath $out -ArgumentList "/S /D=C:\Program Files\Tesseract-OCR"
Write-Output "Installation done"
Write-Output "Adding to PATH..."
[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";C:\Program Files\Tesseract-OCR", "User")
Write-Output "Complete"
