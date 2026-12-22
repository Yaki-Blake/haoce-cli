[Console]::OutputEncoding=[Text.Encoding]::UTF8
$root='E:\好工具\好策刷时长'
$log=Join-Path $root 'brush_latest.log'
$allProcs=Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python' -and $_.CommandLine -match 'brush_time\.py' }
$tp=$null
foreach($x in $allProcs){ $tp=$x; break }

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
  if($sec -lt 3600){ return ([math]::Floor($sec/60)).ToString()+' 分钟' }
  $h=[math]::Floor($sec/3600); $m=[math]::Floor(($sec%3600)/60)
  return ($h.ToString()+' 小时 '+$m.ToString()+' 分')
}
function Bar([double]$pct) {
  $n=[math]::Round($pct/10)
  if($n -lt 0){$n=0}; if($n -gt 10){$n=10}
  return ('█'*$n)+('░'*(10-$n))
}

if(-not (Test-Path $log)){
  Write-Host '还没有刷时长日志。先在菜单里选 3 开始刷时长，再来看。'
  return
}

$f=Get-Item $log
$cur=0; $target=0; $book=''; $mode=''; $progressLines=@()
foreach($line in (Get-Content $log -Encoding UTF8)){
  if($line -match 'book\s+(\d+)'){ $book=$Matches[1] }
  if($line -match '模式=(\w+)'){ $mode=$Matches[1] }
  if($line -match '\[\s*(\d+)\s*/\s*(\d+)\s*\]'){
    $cur=[int]$Matches[1]; $target=[int]$Matches[2]
    $progressLines += $line
  }
}
if($tp -and $target -eq 0 -and $tp.CommandLine -match '--target\s+(\d+)'){ $target=[int]$Matches[1] }
if($tp -and $book -eq '' -and $tp.CommandLine -match '--book\s+(\d+)'){ $book=$Matches[1] }

Write-Host '========== 刷时长进度 =========='
if($tp){ Write-Host '状态：正在刷' } else { Write-Host '状态：没在跑（上次任务已经停了）' }
if($book -ne ''){ Write-Host ('书号：'+$book) }
if($target -gt 0){
  $pct=[math]::Round(100*$cur/$target,1)
  $left=[math]::Max(0,$target-$cur)
  Write-Host ('进度：'+(Bar $pct)+'  '+$cur+' / '+$target+' 秒（'+$pct+'%）')
  Write-Host ('已经刷了：'+(DurText $cur)+'，目标：'+(DurText $target)+'，大概还要：'+(DurText $left))
}
if($mode -ne ''){
  $modeText=if($mode -eq 'WRITE'){'真实写到平台'}else{'演练，没写平台'}
  Write-Host ('模式：'+$modeText)
}
$age=(Get-Date)-$f.LastWriteTime
Write-Host ('最近有动静：'+$f.LastWriteTime.ToString('HH:mm:ss')+'（'+(AgeText $f.LastWriteTime)+'）')
if($tp -and $age.TotalSeconds -gt 180){ Write-Host '⚠ 日志超过 3 分钟没更新，可能卡住了' }
Write-Host ''
Write-Host '最近记录（人话版）：'
$last=$progressLines | Select-Object -Last 3
if($last){
  foreach($line in $last){
    if($line -match '\[\s*(\d+)\s*/\s*(\d+)\s*\].*?cp=(\d+).*?page=(\d+).*?\+(\d+)s\s*->\s*(\d+)s'){
      Write-Host ('  第 '+$Matches[3]+' 章 / 第 '+$Matches[4]+' 页：这次记了 '+$Matches[5]+' 秒，这一章累计 '+$Matches[6]+' 秒')
    } else {
      Write-Host ('  '+$line)
    }
  }
} else {
  Write-Host '  日志里还没有进度记录，刚启动可以等一分钟再看。'
}
