# SonoWalk — installation sur un PC Windows (Docker Desktop requis : https://www.docker.com/products/docker-desktop/)
# Dans PowerShell :
#   irm https://raw.githubusercontent.com/tchangy-studio/SonoWalk/main/deploy/installation/installer.ps1 | iex
# Rien n'est envoyé ailleurs : tout tourne sur ce PC. Pour désinstaller : cd $HOME\SonoWalk ; docker compose down
$ErrorActionPreference = 'Stop'
$Source = if ($env:SONOWALK_SOURCE) { $env:SONOWALK_SOURCE } else { 'https://raw.githubusercontent.com/tchangy-studio/SonoWalk/main/deploy/installation' }
$Dossier = Join-Path $HOME 'SonoWalk'
$Port = if ($env:SONOWALK_PORT) { $env:SONOWALK_PORT } else { '8090' }

function Dire($t) { Write-Host "`n♪ $t" -ForegroundColor Yellow }
function Stop($t) { Write-Host "`n✗ $t" -ForegroundColor Red; exit 1 }

Dire 'Installation de SonoWalk'
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Stop "Docker Desktop n'est pas installé : https://www.docker.com/products/docker-desktop/ , puis relance cette commande." }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Stop "Docker Desktop n'est pas lancé : ouvre-le, attends qu'il soit prêt, puis relance cette commande." }

# dossier de la musique : fenêtre de choix
Add-Type -AssemblyName System.Windows.Forms
$choix = New-Object System.Windows.Forms.FolderBrowserDialog
$choix.Description = 'Choisis le dossier de ta musique (SonoWalk le lit sans jamais le modifier)'
$choix.SelectedPath = [Environment]::GetFolderPath('MyMusic')
if ($choix.ShowDialog() -ne 'OK') { Stop 'Aucun dossier choisi.' }
$Musique = $choix.SelectedPath

New-Item -ItemType Directory -Force -Path $Dossier | Out-Null
Set-Location $Dossier
Invoke-WebRequest -UseBasicParsing "$Source/docker-compose.yml" -OutFile 'docker-compose.yml'
$Ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.PrefixOrigin -in 'Dhcp', 'Manual' -and $_.IPAddress -notlike '169.*' -and $_.InterfaceAlias -notlike '*vEthernet*' } | Select-Object -First 1).IPAddress
if (-not $Ip) { $Ip = 'localhost' }
@("MUSIQUE_DIR=$Musique", "SONOWALK_PORT=$Port", "SONOWALK_URL_LAN=http://${Ip}:$Port") | Set-Content -Encoding ascii '.env'

Dire 'Téléchargement et démarrage (une à deux minutes la première fois)…'
docker compose pull -q
docker compose up -d
if ($LASTEXITCODE -ne 0) { Stop "Le démarrage a échoué : regarde « docker compose logs » dans $Dossier." }

# le pare-feu de Windows doit laisser passer le téléphone
try { New-NetFirewallRule -DisplayName 'SonoWalk' -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Private -ErrorAction Stop | Out-Null } catch { Write-Host "(Pare-feu : autorise le port $Port en réseau privé si le téléphone ne trouve pas le serveur.)" }

for ($i = 0; $i -lt 60; $i++) {
  try { Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$Port/api/profils" -TimeoutSec 3 | Out-Null; break } catch { Start-Sleep 2 }
}
Dire 'SonoWalk est prêt !'
Write-Host "  • Sur le téléphone : appli SonoWalk → « Mon serveur SonoWalk » → « Chercher sur le réseau »"
Write-Host "  • Ou dans un navigateur : http://${Ip}:$Port"
Write-Host "  Docker Desktop doit rester lancé (réglage « Start Docker Desktop when you sign in »)."
Start-Process "http://localhost:$Port"
