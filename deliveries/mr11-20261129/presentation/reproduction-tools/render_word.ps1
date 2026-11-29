param([Parameter(Mandatory=$true)][string]$DocxPath,[Parameter(Mandatory=$true)][string]$PdfPath)
$ErrorActionPreference='Stop'
$root='C:\Users\52697\Documents\Codex\2026-09-22\new-chat\presentation-20261129\recent_progress_20261129'
$inputPath=(Resolve-Path -LiteralPath $DocxPath).Path
$outputPath=[IO.Path]::GetFullPath($PdfPath)
if(-not $inputPath.StartsWith($root+'\') -or -not $outputPath.StartsWith($root+'\')) { throw 'Path escaped owned presentation directory' }
$app=New-Object -ComObject Word.Application
$before=$app.Documents.Count
$doc=$null
try {
 if($before -eq 0){$app.Visible=$false}
 $doc=$app.Documents.Open($inputPath,$false,$true,$false)
 $doc.ExportAsFixedFormat($outputPath,17)
 Write-Output ('Word rendered to '+$outputPath)
} finally {
 if($null -ne $doc){$doc.Close(0);[Runtime.InteropServices.Marshal]::ReleaseComObject($doc)|Out-Null}
 if($before -eq 0 -and $app.Documents.Count -eq 0){$app.Quit()}
 [Runtime.InteropServices.Marshal]::ReleaseComObject($app)|Out-Null
}
