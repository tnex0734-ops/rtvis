#requires -Version 5.1
# Run directly. No real clipboard, shell profile, or filesystem secret is involved.
$ErrorActionPreference = 'Stop'
$helper = Join-Path $PSScriptRoot '..\New-RtvisMasterKey.ps1'
$rtvisMock = @{ Answer = 'EMPTY'; Writes = 0; Value = ''; Broken = $false }
function Read-Host { param([string] $Prompt) return $rtvisMock.Answer }
function Set-Clipboard {
    [CmdletBinding()]
    param([string] $Value)
    if ($rtvisMock.Broken) { throw "provider failure containing $Value" }
    $rtvisMock.Writes++; $rtvisMock.Value = $Value
}

# Capture every PowerShell stream, not only stdout; never print their contents on failure.
foreach ($n in 1..2) {
    $previous = $rtvisMock.Value
    $output = (& $helper *>&1 | Out-String)
    $key = $rtvisMock.Value
    if ($rtvisMock.Writes -ne $n -or $key -cnotmatch '^[A-Za-z0-9_-]{64}$' -or $key -ceq $previous) {
        throw 'Expected one fresh URL-safe key per confirmed invocation.'
    }
    if ($output.Contains($key) -or $output -notmatch 'history' -or $output -notmatch 'empty target database') {
        throw 'Expected safe messages and no generated key on any output stream.'
    }
}
$rtvisMock.Answer = 'NO'
$output = (& $helper *>&1 | Out-String)
if ($rtvisMock.Writes -ne 2 -or $output -notmatch 'Cancelled') { throw 'Cancellation must not copy a key.' }

$rtvisMock.Answer = 'EMPTY'; $rtvisMock.Broken = $true
$output = (& $helper *>&1 | Out-String)
if ($LASTEXITCODE -ne 1 -or $output -notmatch 'Could not finish' -or $output -match '[A-Za-z0-9_-]{64}') {
    throw 'Clipboard errors must fail without exposing the key or raw provider error.'
}
$rtvisMock.Value = $null; $key = $null; $previous = $null
Write-Host 'PASS: key copied only on confirmation, unique keys, no secret output, safe clipboard failure.'
