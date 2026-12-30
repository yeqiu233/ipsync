$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
$version = (Get-Content version.json -Raw | ConvertFrom-Json).version
$out = Join-Path $PWD 'dist/IPSync'
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force $out | Out-Null
python windows/generate_icons.py
if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed' }
dotnet publish windows/IPSync.csproj -c Release -r win-x64 --self-contained true -o $out
if ($LASTEXITCODE -ne 0) { throw 'dotnet publish failed' }
# Native dialog geometry and credential masking are checked only during a manual Windows build.
$dialogSmoke = Start-Process -FilePath "$out/IPSync.exe" -ArgumentList '--dialog-smoke' -Wait -PassThru
if ($dialogSmoke.ExitCode -ne 0) { throw 'Windows native dialog smoke test failed' }
$pythonRoot = python -c "import sys; print(sys.base_prefix)"
$runtime = Join-Path $out 'runtime'
robocopy $pythonRoot $runtime /E /XD Scripts __pycache__ /XF '*.pyc' | Out-Null
if ($LASTEXITCODE -ge 8) { throw 'Python runtime copy failed' }
$global:LASTEXITCODE=0
python -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt -r windows/requirements.txt --target "$runtime/Lib/site-packages" --upgrade
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
Copy-Item app "$out/app" -Recurse
New-Item -ItemType Directory -Force "$out/windows" | Out-Null
Copy-Item windows/host.py,windows/requirements.txt,windows/IPSync.csproj,windows/Program.cs,windows/WpsDocuments.cs "$out/windows/"
Copy-Item requirements.txt,version.json,config.yaml,windows/README.md "$out/"
Copy-Item windows/IPSync.ico "$out/"
Copy-Item windows/icons "$out/icons" -Recurse
& "$runtime/python.exe" -c "import pathlib,sys,yaml; p=pathlib.Path(sys.argv[1]); cfg=yaml.safe_load(p.read_bytes()); cfg['tasks']=[]; cfg['dns_tasks']=[]; p.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')" "$out/config.yaml"
if ($LASTEXITCODE -ne 0) { throw 'Config initialization failed' }
# Run smoke test against the actual portable runtime and source.
& "$runtime/python.exe" -m compileall -q "$out/app" "$out/windows"
if ($LASTEXITCODE -ne 0) { throw 'Python compile check failed' }
& "$runtime/python.exe" windows/smoke.py $out
if ($LASTEXITCODE -ne 0) { throw 'Windows backend smoke test failed' }
$zip = Join-Path $PWD "dist/IPSync-v$version-windows-x64.zip"
Compress-Archive -Path $out -DestinationPath $zip -Force
(Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() + '  ' + (Split-Path $zip -Leaf) | Set-Content -Encoding ascii "$zip.sha256"
