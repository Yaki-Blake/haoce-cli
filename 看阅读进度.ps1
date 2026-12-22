[Console]::OutputEncoding=[Text.Encoding]::UTF8
$root='E:\好工具\好策刷时长'
$log=Join-Path $root 'brush_progress_latest.log'
$allProcs=Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python' -and $_.CommandLine -match 'brush_progress\.py' }
$pp=$null
foreach($x in $allProcs){ $pp=$x; break }

function AgeText($dt) {
  if(-not $dt){ return '未知' }
  $s=[int]((Get-Date)-$dt).TotalSeconds
  if($s -lt 60){ return ($s.ToString()+' 秒前') }
  if($s -lt 3600){ return ([int]($s/60)).ToString()+' 分钟前' }
  return ([int]($s/3600)).ToString()+' 小时前'
}
function Bar([double]$pct) {
  $n=[math]::Round($pct/10)
  if($n -lt 0){$n=0}; if($n -gt 10){$n=10}
  return ('█'*$n)+('░'*(10-$n))
}

if(-not (Test-Path $log)){
  Write-Host '还没有阅读进度日志。先在菜单里选 9 开始刷阅读进度，再来看。'
  return
}

$f=Get-Item $log
$done=0; $total=0; $finished=$false; $book=''; $events=@()
foreach($line in (Get-Content $log -Encoding UTF8)){
  if($line -match 'book\s+(\d+).*?(\d+)章'){ $book=$Matches[1]; $total=[int]$Matches[2] }
  if($line -match '进度回读\s+10000%'){ $done++ }
  if($line -match '已读满\s+(\d+)/(\d+)\s+章'){ $done=[int]$Matches[1]; $total=[int]$Matches[2]; $finished=$true }
  if($line -match '--\s*cp=(\d+)\s+起始进度\s+(\d+)%'){ $events += ('开始刷第 '+$Matches[1]+' 章（开始进度 '+$Matches[2]+'%）') }
  elseif($line -match '\[\s*(\d+)/10\]\s+cp=(\d+)\s+page=(\d+)/(\d+)'){ $events += ('第 '+$Matches[2]+' 章：第 '+$Matches[1]+'/10 小段，看到第 '+$Matches[3]+'/'+$Matches[4]+' 页') }
  elseif($line -match 'cp=(\d+)\s+进度回读\s+10000%'){ $events += ('第 '+$Matches[1]+' 章：已读完 ✔') }
  elseif($line -match '结束：.*?已读满\s+(\d+)/(\d+)\s+章'){ $events += ('全部完成：'+$Matches[1]+'/'+$Matches[2]+' 章') }
}

Write-Host '========== 阅读进度 =========='
if($pp){
  Write-Host '状态：正在刷'
} elseif($finished){
  Write-Host '状态：没在跑，上次已经刷完了'
} elseif($f){
  Write-Host '状态：没在跑，上次没刷完就停了'
} else {
  Write-Host '状态：还没刷过'
}
if($book -ne ''){ Write-Host ('书号：'+$book) }
if($total -gt 0){
  $pct=[math]::Round(100*$done/$total,1)
  Write-Host ('进度：'+(Bar $pct)+'  '+$done+' / '+$total+' 章（'+$pct+'%）')
  Write-Host ('还剩：'+($total-$done)+' 章')
}
$age=(Get-Date)-$f.LastWriteTime
Write-Host ('最近有动静：'+$f.LastWriteTime.ToString('HH:mm:ss')+'（'+(AgeText $f.LastWriteTime)+'）')
if($pp -and $age.TotalSeconds -gt 180){ Write-Host '⚠ 日志超过 3 分钟没更新，可能卡住了' }

Write-Host ''
Write-Host '最近记录（人话版）：'
$last=$events | Select-Object -Last 5
if($last){
  foreach($e in $last){ Write-Host ('  '+$e) }
} else {
  Write-Host '  日志里还没有能看懂的进度记录。'
}
