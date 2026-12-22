[Console]::OutputEncoding=[Text.Encoding]::UTF8
$root='E:\好工具\好策刷时长'
$timeLog=Join-Path $root 'brush_latest.log'
$progLog=Join-Path $root 'brush_progress_latest.log'
$allProcs=Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python' -and $_.CommandLine -match 'brush_time|brush_progress' }

function FindProc([string]$pattern) {
  foreach($x in $allProcs){ if($x.CommandLine -match $pattern){ return $x } }
  return $null
}
function AgeText($dt) {
  if(-not $dt){ return '未知' }
  $s=[int]((Get-Date)-$dt).TotalSeconds
  if($s -lt 60){ return ($s.ToString()+' 秒前') }
  if($s -lt 3600){ return ([int]($s/60)).ToString()+' 分钟前' }
  return ([int]($s/3600)).ToString()+' 小时前'
}
function DurText([double]$sec) {
  $sec=[math]::Max(0,[int]$sec)
  if($sec -lt 60){ return ($sec.ToString()+' 秒') }
  if($sec -lt 3600){ return ([int]($sec/60)).ToString()+' 分钟' }
  $h=[int]($sec/3600); $m=[int](($sec%3600)/60)
  return ($h.ToString()+' 小时 '+$m.ToString()+' 分')
}
function Bar([double]$pct) {
  $n=[math]::Round($pct/10)
  if($n -lt 0){$n=0}; if($n -gt 10){$n=10}
  return ('█'*$n)+('░'*(10-$n))
}

$tp=FindProc 'brush_time\.py'
$pp=FindProc 'brush_progress\.py'
$tf=Get-Item $timeLog -ErrorAction SilentlyContinue
$pf=Get-Item $progLog -ErrorAction SilentlyContinue

$cur=0; $target=0; $book=''; $mode=''
if($tf){
  foreach($line in (Get-Content $tf.FullName -Encoding UTF8)){
    if($line -match 'book\s+(\d+)'){ $book=$Matches[1] }
    if($line -match '模式=(\w+)'){ $mode=$Matches[1] }
    if($line -match '\[\s*(\d+)\s*/\s*(\d+)\s*\]'){ $cur=[int]$Matches[1]; $target=[int]$Matches[2] }
  }
}
if($tp -and $target -eq 0 -and $tp.CommandLine -match '--target\s+(\d+)'){ $target=[int]$Matches[1] }
if($tp -and $book -eq '' -and $tp.CommandLine -match '--book\s+(\d+)'){ $book=$Matches[1] }

Write-Host '========== 后台任务状态 =========='
Write-Host ''
Write-Host '1）刷时长'
if($tp){
  $run=DurText (((Get-Date)-$tp.CreationDate).TotalSeconds)
  Write-Host ('   状态：正在刷（已经跑了 '+$run+'）')
} elseif($tf){
  Write-Host '   状态：没在跑（上次任务已经停了）'
} else {
  Write-Host '   状态：还没开始刷'
}
if($target -gt 0){
  $pct=[math]::Round(100*$cur/$target,1)
  $left=[math]::Max(0,$target-$cur)
  Write-Host ('   进度：'+(Bar $pct)+'  '+$cur+' / '+$target+' 秒（'+$pct+'%）')
  Write-Host ('   大概还要：'+(DurText $left))
}
if($book -ne ''){ Write-Host ('   书号：'+$book) }
if($mode -ne ''){
  $modeText=if($mode -eq 'WRITE'){'真实写到平台'}else{'演练，没写平台'}
  Write-Host ('   模式：'+$modeText)
}
if($tf){
  $age=(Get-Date)-$tf.LastWriteTime
  Write-Host ('   最近有动静：'+$tf.LastWriteTime.ToString('HH:mm:ss')+'（'+(AgeText $tf.LastWriteTime)+'）')
  if($tp -and $age.TotalSeconds -gt 180){ Write-Host '   ⚠ 日志超过 3 分钟没更新，可能卡住了' }
}

Write-Host ''
Write-Host '2）刷阅读进度'
$done=0; $total=0; $finished=$false; $chapBook=''
if($pf){
  foreach($line in (Get-Content $pf.FullName -Encoding UTF8)){
    if($line -match 'book\s+(\d+).*?(\d+)章'){ $chapBook=$Matches[1]; $total=[int]$Matches[2] }
    if($line -match '进度回读\s+10000%'){ $done++ }
    if($line -match '已读满\s+(\d+)/(\d+)\s+章'){ $done=[int]$Matches[1]; $total=[int]$Matches[2]; $finished=$true }
  }
}
if($pp){
  Write-Host '   状态：正在刷'
} elseif($finished){
  Write-Host '   状态：没在跑，上次已经刷完了'
} elseif($pf){
  Write-Host '   状态：没在跑，上次没刷完就停了'
} else {
  Write-Host '   状态：还没刷过'
}
if($total -gt 0){
  $pct2=[math]::Round(100*$done/$total,1)
  Write-Host ('   进度：'+(Bar $pct2)+'  '+$done+' / '+$total+' 章（'+$pct2+'%）')
  Write-Host ('   还剩：'+($total-$done)+' 章')
}
if($chapBook -ne ''){ Write-Host ('   书号：'+$chapBook) }
if($pf){
  $age2=(Get-Date)-$pf.LastWriteTime
  Write-Host ('   最近有动静：'+$pf.LastWriteTime.ToString('HH:mm:ss')+'（'+(AgeText $pf.LastWriteTime)+'）')
  if($pp -and $age2.TotalSeconds -gt 180){ Write-Host '   ⚠ 日志超过 3 分钟没更新，可能卡住了' }
}

Write-Host ''
Write-Host '想看明细：双击“看刷时长进度.bat”或“看阅读进度.bat”。'
