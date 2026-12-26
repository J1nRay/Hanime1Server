param([switch]$NewKey)
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:LOCALAPPDATA 'Hanime1ServerSigning'
$store = Join-Path $dir 'android.p12'
$secret = Join-Path $dir 'android.dpapi'
$tools = Join-Path $env:ANDROID_HOME 'build-tools/35.0.0'
$keytool = Join-Path $env:JAVA_HOME 'bin/keytool.exe'
$apk = Join-Path $PSScriptRoot 'build/outputs/apk/release/Hanime1Server-release-unsigned.apk'
if (!(Test-Path $apk)) { throw 'Build the release APK first' }
$version = (Get-Content "$PSScriptRoot/../../frontend/package.json" -Raw | ConvertFrom-Json).version
New-Item -ItemType Directory -Force "$PSScriptRoot/../../release" | Out-Null
$out = "$PSScriptRoot/../../release/Hanime1Server-$version-android.apk"
try {
    if ($NewKey) {
        if ((Test-Path $secret) -or (Test-Path $store)) { throw 'Signing material already exists' }
        New-Item -ItemType Directory -Force $dir | Out-Null
        $bytes = New-Object byte[] 32
        [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $env:H1_SIGN_PASS = [Convert]::ToBase64String($bytes)
        ConvertTo-SecureString $env:H1_SIGN_PASS -AsPlainText -Force | ConvertFrom-SecureString | Set-Content $secret
        & $keytool -genkeypair -keystore $store -storetype PKCS12 -alias hanime -keyalg RSA -keysize 3072 -validity 10950 -dname "CN=Hanime1Server" -storepass:env H1_SIGN_PASS
        if ($LASTEXITCODE) { throw 'Key creation failed' }
    }
    $pass = Get-Content $secret | ConvertTo-SecureString
    $env:H1_SIGN_PASS = [Net.NetworkCredential]::new('', $pass).Password
    & "$tools/apksigner.bat" sign --ks $store --ks-key-alias hanime --ks-pass env:H1_SIGN_PASS --v4-signing-enabled false --out $out $apk
    if ($LASTEXITCODE) { throw 'Signing failed' }
    & "$tools/apksigner.bat" verify --verbose --print-certs $out
    if ($LASTEXITCODE) { throw 'Verification failed' }
    & "$tools/zipalign.exe" -c -P 16 4 $out
    if ($LASTEXITCODE) { throw 'Alignment failed' }
} finally { Remove-Item Env:H1_SIGN_PASS -ErrorAction SilentlyContinue }
