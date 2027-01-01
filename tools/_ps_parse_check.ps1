$files = Get-ChildItem -Path (Join-Path $PSScriptRoot '*.ps1')
foreach ($f in $files) {
    $tokens = $null
    $errs = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$tokens, [ref]$errs)
    if ($errs -and $errs.Count -gt 0) {
        Write-Output "FAIL $($f.Name): $($errs | Out-String)"
        exit 1
    }
    Write-Output "OK $($f.Name)"
}
exit 0
