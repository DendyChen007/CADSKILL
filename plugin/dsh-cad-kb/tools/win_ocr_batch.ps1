# Batch offline Chinese OCR using Windows.Media.Ocr (WinRT).
# ASCII-only on purpose (Windows PowerShell 5.1 reads BOM-less .ps1 as ANSI).
# Input manifest JSON: [{"key": "col:page", "path": "C:\\...\\img.png"}, ...]
# Output JSON (UTF-8 no BOM): {"col:page": "recognized text", ...}
param(
    [Parameter(Mandatory=$true)][string]$ManifestPath,
    [Parameter(Mandatory=$true)][string]$OutPath,
    [string]$LangTag = 'zh-Hans-CN'
)
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$lang = [Windows.Globalization.Language]::new($LangTag)
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if (-not $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if (-not $engine) {
    throw "Windows.Media.Ocr engine unavailable for language: $LangTag"
}

$manifestJson = [System.IO.File]::ReadAllText($ManifestPath, [System.Text.Encoding]::UTF8)
$items = $manifestJson | ConvertFrom-Json
$results = @{}

foreach ($item in $items) {
    $k = [string]$item.key
    $p = [string]$item.path
    if (-not $p -or -not (Test-Path -LiteralPath $p)) {
        $results[$k] = ''
        continue
    }
    $stream = $null
    $bmp = $null
    try {
        $sf = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
        $stream = Await-WinRT ($sf.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await-WinRT ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        if ($res -and $res.Text) {
            $results[$k] = [string]$res.Text
        } else {
            $results[$k] = ''
        }
    } catch {
        $results[$k] = ''
    } finally {
        if ($bmp -and ($bmp -is [System.IDisposable])) { try { $bmp.Dispose() } catch {} }
        if ($stream -and ($stream -is [System.IDisposable])) { try { $stream.Dispose() } catch {} }
    }
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$jsonOut = $results | ConvertTo-Json -Compress -Depth 3
if (-not $jsonOut) { $jsonOut = '{}' }
[System.IO.File]::WriteAllText($OutPath, $jsonOut, $utf8NoBom)
