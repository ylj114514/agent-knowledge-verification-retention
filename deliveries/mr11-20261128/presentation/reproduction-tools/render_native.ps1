param([Parameter(Mandatory=$true)][string]$PptxPath,[Parameter(Mandatory=$true)][string]$OutputRoot)
$ErrorActionPreference='Stop'
$absolutePptx=(Resolve-Path -LiteralPath $PptxPath).Path
$allowedRoot='C:\Users\52697\Documents\Codex\2026-09-22\new-chat\presentation-20261128\recent_progress_20261128'
$absoluteOut=[System.IO.Path]::GetFullPath($OutputRoot)
if(-not $absolutePptx.StartsWith($allowedRoot+'\') -or -not $absoluteOut.StartsWith($allowedRoot+'\')) { throw 'Output or input escaped owned presentation directory' }
New-Item -ItemType Directory -Path $absoluteOut -Force | Out-Null
$app=New-Object -ComObject PowerPoint.Application
$before=$app.Presentations.Count
$presentation=$null
try {
 $presentation=$app.Presentations.Open($absolutePptx,$true,$false,$false)
 $presentation.SaveAs((Join-Path $absoluteOut '近期成果汇报_20261128.pdf'),32)
 foreach($slide in $presentation.Slides){$dest=Join-Path $absoluteOut ('slide-{0:D2}.png' -f $slide.SlideIndex);$slide.Export($dest,'PNG',1600,900)}
 Write-Output ('Rendered '+$presentation.Slides.Count+' native PowerPoint slides to '+$absoluteOut)
} finally {
 if($null -ne $presentation){$presentation.Close();[System.Runtime.InteropServices.Marshal]::ReleaseComObject($presentation)|Out-Null}
 if($before -eq 0 -and $app.Presentations.Count -eq 0){$app.Quit()}
 [System.Runtime.InteropServices.Marshal]::ReleaseComObject($app)|Out-Null
}


