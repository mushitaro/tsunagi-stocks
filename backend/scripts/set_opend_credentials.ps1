# Configure moomoo OpenD for fully-headless auto-login by writing credentials
# (login_account + login_pwd_md5) into OpenD.xml.
#
# Security note:
#   - Stores MD5-hashed password (not plaintext). MD5 is fast/reversible for
#     short/weak passwords — only use this on a machine *only you* access.
#   - For most users, Option A (GUI "Remember me", which saves credentials
#     encrypted in AppData.dat) is safer.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File set_opend_credentials.ps1
# It will prompt for account + password (password is masked).

$ErrorActionPreference = "Stop"

$cfgPath = "$env:APPDATA\moomoo_OpenD\OpenD.xml"
if (-not (Test-Path $cfgPath)) {
    Write-Error "OpenD.xml not found at $cfgPath. Install OpenD GUI first."
    exit 1
}

$account = Read-Host "moomoo login account (ID / email / phone like +81 90-...)"
$secure = Read-Host "moomoo password" -AsSecureString
$bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $plain = [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
} finally {
    [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}

$md5 = [System.Security.Cryptography.MD5]::Create()
$bytes = [System.Text.Encoding]::UTF8.GetBytes($plain)
$hash = ($md5.ComputeHash($bytes) | ForEach-Object { $_.ToString("x2") }) -join ""

$xml = Get-Content $cfgPath -Raw

# Update <login_account>
$xml = [regex]::Replace($xml, '<login_account>[^<]*</login_account>',
    "<login_account>$account</login_account>")

# Uncomment + set <login_pwd_md5>
$xml = [regex]::Replace($xml,
    '<!--\s*<login_pwd_md5>[^<]*</login_pwd_md5>\s*-->',
    "<login_pwd_md5>$hash</login_pwd_md5>")
# Also handle case where it's not commented but stale
$xml = [regex]::Replace($xml,
    '<login_pwd_md5>[^<]*</login_pwd_md5>',
    "<login_pwd_md5>$hash</login_pwd_md5>")

# Comment out plaintext <login_pwd> if present (so md5 takes precedence)
$xml = [regex]::Replace($xml,
    '<login_pwd>([^<]*)</login_pwd>',
    '<!-- <login_pwd>$1</login_pwd> -->')

# Backup
Copy-Item $cfgPath "$cfgPath.bak.$(Get-Date -Format yyyyMMddHHmmss)" -ErrorAction SilentlyContinue
Set-Content -Path $cfgPath -Value $xml -Encoding UTF8

Write-Host "OpenD.xml updated:"
Write-Host "  account = $account"
Write-Host "  pwd_md5 set ($($hash.Length) chars)"
Write-Host ""
Write-Host "Next: restart OpenD. It will auto-login from XML."
Write-Host "  Get-Process -Name moomoo_OpenD -ErrorAction SilentlyContinue | Stop-Process -Force"
Write-Host "  Start-Process `"`$env:APPDATA\moomoo_OpenD\moomoo_OpenD.exe`""
