# Creates .env and a private Postman environment with new random values. Does nothing if .env already exists.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$envFile = Join-Path $root '.env'
if (Test-Path $envFile) { Write-Host '.env already exists, so nothing was changed.'; exit 0 }

function New-Random([int]$count) {
    $bytes = New-Object byte[] $count
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    return -join ($bytes | ForEach-Object { $_.ToString('x2') })
}

$key = New-Random 16
$password = 'Aa1' + (New-Random 8)
$lines = @(
    "DB_PASSWORD=$(New-Random 16)",
    "JWT_SECRET=$(New-Random 32)",
    'TEST_MODE=true',
    "TEST_KEY=$key",
    "SEED_PASSWORD=$password"
)
# Without a byte order mark, which Docker would read as part of the first name.
$utf8 = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllText($envFile, ($lines -join "`n") + "`n", $utf8)

$template = [System.IO.File]::ReadAllText((Join-Path $root 'postman/environment.template.json'))
$filled = $template.Replace('__TEST_KEY__', $key).Replace('__SEED_PASSWORD__', $password)
[System.IO.File]::WriteAllText((Join-Path $root 'postman/local.postman_environment.json'), $filled, $utf8)
Write-Host 'Created .env and postman/local.postman_environment.json. Next: docker compose up --build'
