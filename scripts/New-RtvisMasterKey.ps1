#requires -Version 5.1
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
try {
    Write-Warning 'Turn off clipboard history, cloud sync and clipboard managers before continuing. If you cannot, cancel and use your password manager instead.'
    Write-Warning 'Use this only for a new, empty target database. If it has encrypted RTVIS data, restore its original key instead. This tool cannot check your database.'
    $confirmation = Read-Host 'Type EMPTY to confirm the target database is new and empty, or press Enter to cancel'
    if ($confirmation -cne 'EMPTY') {
        Write-Host 'Cancelled; no key was generated or copied.'
        return
    }

    $rng = $null
    $bytes = $null
    $masterKey = $null
    try {
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        if ($null -eq $rng) { throw 'RNG unavailable' }
        $bytes = New-Object -TypeName 'System.Byte[]' -ArgumentList 48
        $rng.GetBytes($bytes)
        $masterKey = ([Convert]::ToBase64String($bytes)).Replace('+', '-').Replace('/', '_')
        if ($masterKey.Length -ne 64 -or $masterKey -notmatch '^[A-Za-z0-9_-]+$') { throw 'RNG output invalid' }
        Set-Clipboard -Value $masterKey -ErrorAction Stop
    }
    finally {
        if ($null -ne $bytes) { [Array]::Clear($bytes, 0, $bytes.Length) }
        if ($null -ne $rng) { $rng.Dispose() }
        $masterKey = $null
    }
    Write-Host 'Key copied. Save it in your password manager and paste it into the RTVIS_MASTER_KEY secret, then copy harmless text to replace it on the clipboard.'
}
catch {
    Write-Error -ErrorAction Continue -Message 'Could not finish copying the key. Clear the clipboard and try again on a trusted Windows computer.'
    exit 1
}
