#!/usr/bin/env bash
# LUMNA - instalação no Raspberry Pi (Raspberry Pi OS 64 bits)
# Uso:  cd lumna && bash instalar.sh
set -e

PASTA="$(cd "$(dirname "$0")" && pwd)"
USUARIO="${SUDO_USER:-$(whoami)}"

echo "==> Instalando pacotes do sistema (pede a senha do Raspberry)..."
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip libportaudio2 avahi-daemon

echo "==> Criando o ambiente Python e instalando as bibliotecas (pode demorar bastante no Pi 3)..."
python3 -m venv "$PASTA/venv"
"$PASTA/venv/bin/pip" install --upgrade pip
"$PASTA/venv/bin/pip" install -r "$PASTA/requirements.txt"

echo "==> Permitindo o uso do microfone pelo usuário $USUARIO..."
sudo usermod -aG audio "$USUARIO"

echo "==> Permitindo que o site desligue o Raspberry (botão Desligar)..."
echo "$USUARIO ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff" | sudo tee /etc/sudoers.d/lumna > /dev/null
sudo chmod 440 /etc/sudoers.d/lumna
sudo visudo -cf /etc/sudoers.d/lumna

echo "==> Nome do aparelho na rede: lumna (o site fica em http://lumna.local:8080)"
sudo hostnamectl set-hostname lumna || true
sudo sed -i "s/127.0.1.1.*/127.0.1.1\tlumna/" /etc/hosts || true
sudo systemctl restart avahi-daemon || true

echo "==> Configurando para iniciar sozinho quando o Raspberry ligar..."
sudo tee /etc/systemd/system/lumna.service > /dev/null <<EOF
[Unit]
Description=LUMNA - reconhecimento de sons e alertas visuais
After=network-online.target sound.target
Wants=network-online.target

[Service]
User=$USUARIO
WorkingDirectory=$PASTA
ExecStart=$PASTA/venv/bin/python $PASTA/lumna.py
Environment=PYTHONUNBUFFERED=1
Environment=LUMNA_PORTA=8080
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable lumna
sudo systemctl restart lumna

echo
echo "✅ Pronto! Na primeira vez o modelo YAMNet é baixado da internet (depois funciona offline)."
echo "   Abra no celular, no mesmo Wi-Fi:  http://lumna.local:8080"
echo "   Ver o que o sistema está fazendo:  journalctl -u lumna -f"
