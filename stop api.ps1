Get-NetTCPConnection -LocalPort 8090 -State Listen | ForEach-Object {
  Stop-Process -Id $_.OwningProcess -Force
}