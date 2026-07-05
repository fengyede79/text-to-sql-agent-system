param(
    [string]$HtmlPath = "E:\agent\my agent\resume\zhangle_resume_main_20260701.html",
    [string]$OutputDir = "E:\agent\my agent\resume",
    [string]$BaseName = "zhangle_resume",
    [switch]$RenderPreview
)

$edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
$userDataDir = "E:\agent\my agent\resume\.edge-headless"
$previewPrefix = "E:\agent\my agent\resume\final-check"
$poppler = "C:\Users\lenovo\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\poppler\Library\bin\pdftoppm.exe"
$python = "C:\Users\lenovo\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$htmlPreview = "E:\agent\my agent\resume\verify-html.png"
$pdfPreviewPrefix = "E:\agent\my agent\resume\verify-pdf"
$pdfPreview = "E:\agent\my agent\resume\verify-pdf.png"
$Version = $null
$VersionedHtmlPath = $null
$PdfPath = $null

function Wait-ForFile {
    param(
        [string]$Path,
        [int]$TimeoutMs = 15000
    )

    $elapsed = 0
    while ($elapsed -lt $TimeoutMs) {
        if (Test-Path $Path) {
            return
        }
        Start-Sleep -Milliseconds 200
        $elapsed += 200
    }

    throw "Timed out waiting for file: $Path"
}

function Get-NextVersion {
    param(
        [string]$Directory,
        [string]$Prefix
    )

    $files = Get-ChildItem -Path $Directory -File -ErrorAction SilentlyContinue |
        Where-Object { $_.BaseName -match "^$Prefix-v(\d{3})$" }

    if (!$files) {
        return 1
    }

    $max = ($files | ForEach-Object {
        [int]([regex]::Match($_.BaseName, 'v(\d{3})$').Groups[1].Value)
    } | Measure-Object -Maximum).Maximum

    return ($max + 1)
}

if (!(Test-Path $HtmlPath)) {
    throw "HTML not found: $HtmlPath"
}

if (!(Test-Path $edge)) {
    throw "Edge not found: $edge"
}

if (!(Test-Path $python)) {
    throw "Python not found: $python"
}

if (!(Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir | Out-Null
}

if (!(Test-Path $userDataDir)) {
    New-Item -ItemType Directory -Path $userDataDir | Out-Null
}

$Version = Get-NextVersion -Directory $OutputDir -Prefix $BaseName
$VersionedHtmlPath = Join-Path $OutputDir ("{0}-v{1:000}.html" -f $BaseName, $Version)
$PdfPath = Join-Path $OutputDir ("{0}-v{1:000}.pdf" -f $BaseName, $Version)

Copy-Item -LiteralPath $HtmlPath -Destination $VersionedHtmlPath -Force
Wait-ForFile -Path $VersionedHtmlPath

$htmlUri = "file:///" + (($VersionedHtmlPath -replace "\\", "/") -replace " ", "%20")

& $edge --headless=new --disable-gpu --user-data-dir="$userDataDir" --print-to-pdf="$PdfPath" "$htmlUri"
Wait-ForFile -Path $PdfPath

if (!(Test-Path $PdfPath)) {
    throw "PDF export failed: $PdfPath"
}

# Export verification artifacts and verify key content before we claim success.
& $edge --headless=new --disable-gpu --user-data-dir="$userDataDir" --window-size=1400,1900 --screenshot="$htmlPreview" "$htmlUri" | Out-Null
Wait-ForFile -Path $htmlPreview
& $poppler -f 1 -singlefile -png $PdfPath $pdfPreviewPrefix
Wait-ForFile -Path $pdfPreview

if (!(Test-Path $htmlPreview) -or !(Test-Path $pdfPreview)) {
    throw "Verification preview generation failed."
}

$compareScript = @'
from pathlib import Path
from pypdf import PdfReader

pdf_path = Path(r"__PDF_PATH__")
text = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)

required = [
    "Agent",
    "github.com/fengyede79",
    "2023060393@buct.edu.cn",
    "BUCT",
    "FastAPI",
]
missing = [item for item in required if item not in text]
if missing:
    print("missing=" + ",".join(missing))
    raise SystemExit(2)

print("verify_text=ok")
'@

$compareScript = $compareScript.Replace("__PDF_PATH__", $PdfPath.Replace("\", "\\"))
$result = $compareScript | & $python -
if ($LASTEXITCODE -ne 0) {
    throw "Verification failed: HTML and PDF renderings diverged."
}
Write-Output $result

if ($RenderPreview) {
    & $poppler -png $PdfPath $previewPrefix
}

Get-Item $VersionedHtmlPath, $PdfPath | Select-Object FullName, Length, LastWriteTime
