"""
Smart Lighting Campus - Dashboard Raspberry Pi
=================================================
Lê os dados do Arduino via Serial USB (formato JSON),
salva histórico em CSV, calcula estimativa de economia
de energia e exibe um dashboard web em tempo real (Flask).

Como rodar:
    pip3 install flask pyserial
    python3 app.py

Acesse no navegador: http://<ip-do-raspberry>:5000
"""

import csv
import json
import os
import threading
import time
from datetime import datetime

import serial
from flask import Flask, jsonify, render_template

# ==========================================
# CONFIGURAÇÕES - AJUSTE AQUI SE NECESSÁRIO
# ==========================================
PORTA_SERIAL = "/dev/ttyACM0"   # confirme com: arduino-cli board list
BAUD_RATE = 9600
CSV_PATH = os.path.join(os.path.dirname(__file__), "historico.csv")

# Potência estimada da lâmpada REAL que o LED está simulando (em Watts).
# Ajuste para o valor da luminária que seria usada de fato no corredor.
POTENCIA_LAMPADA_W = 15.0

# Custo da energia elétrica (R$/kWh) - ajuste para a tarifa local
CUSTO_KWH = 0.95

# ==========================================
# ESTADO COMPARTILHADO EM MEMÓRIA
# ==========================================
# Protegido por lock pois é acessado pela thread serial E pelas rotas Flask
estado_lock = threading.Lock()
estado_atual = {
    "presenca": 0,
    "luminosidade": 0,
    "led": 0,
    "conectado": False,
    "ultima_leitura": None,
}

# Controla o tempo total (segundos) que o LED ficou ligado, para a
# estimativa de economia de energia
tempo_led_ligado_acumulado = 0.0
momento_ligou = None  # timestamp de quando o LED ligou pela última vez


# ==========================================
# CSV - HISTÓRICO
# ==========================================
def garantir_csv():
    """Cria o CSV com cabeçalho se ele ainda não existir."""
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, mode="w", newline="", encoding="utf-8") as f:
            escritor = csv.writer(f)
            escritor.writerow(
                ["timestamp", "presenca", "luminosidade", "led", "evento"]
            )


def registrar_no_csv(presenca, luminosidade, led, evento):
    """Adiciona uma linha ao histórico CSV."""
    with open(CSV_PATH, mode="a", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        escritor.writerow(
            [
                datetime.now().isoformat(timespec="seconds"),
                presenca,
                luminosidade,
                led,
                evento,
            ]
        )


# ==========================================
# THREAD DE LEITURA SERIAL
# ==========================================
def thread_leitura_serial():
    """
    Roda em background, sempre tentando ler do Arduino.
    Se a conexão cair, tenta reconectar automaticamente.
    """
    global tempo_led_ligado_acumulado, momento_ligou

    led_anterior = 0

    while True:
        try:
            print(f"[Serial] Tentando conectar em {PORTA_SERIAL}...")
            with serial.Serial(PORTA_SERIAL, BAUD_RATE, timeout=2) as ser:
                print("[Serial] Conectado!")
                time.sleep(2)  # tempo para o Arduino reiniciar após abrir a porta

                with estado_lock:
                    estado_atual["conectado"] = True

                while True:
                    linha = ser.readline().decode("utf-8", errors="ignore").strip()
                    if not linha:
                        continue

                    try:
                        dados = json.loads(linha)
                    except json.JSONDecodeError:
                        # Linha corrompida/incompleta, ignora e segue
                        continue

                    presenca = int(dados.get("presenca", 0))
                    luminosidade = int(dados.get("luminosidade", 0))
                    led = int(dados.get("led", 0))

                    with estado_lock:
                        estado_atual["presenca"] = presenca
                        estado_atual["luminosidade"] = luminosidade
                        estado_atual["led"] = led
                        estado_atual["conectado"] = True
                        estado_atual["ultima_leitura"] = datetime.now().isoformat(
                            timespec="seconds"
                        )

                    # Detecta MUDANÇA de estado do LED para calcular tempo ligado
                    # e para não poluir o CSV com uma linha a cada 100ms
                    if led != led_anterior:
                        agora = time.time()
                        if led == 1:
                            momento_ligou = agora
                            evento = "led_ligou"
                        else:
                            if momento_ligou is not None:
                                tempo_led_ligado_acumulado += agora - momento_ligou
                                momento_ligou = None
                            evento = "led_apagou"

                        registrar_no_csv(presenca, luminosidade, led, evento)
                        led_anterior = led

        except serial.SerialException as e:
            print(f"[Serial] Erro de conexão: {e}. Tentando de novo em 3s...")
            with estado_lock:
                estado_atual["conectado"] = False
            time.sleep(3)
        except Exception as e:
            print(f"[Serial] Erro inesperado: {e}. Tentando de novo em 3s...")
            with estado_lock:
                estado_atual["conectado"] = False
            time.sleep(3)


# ==========================================
# CÁLCULO DE ECONOMIA DE ENERGIA
# ==========================================
def calcular_economia():
    """
    Estima a economia de energia comparando o cenário REAL (LED só liga
    quando necessário) com o cenário ANTIGO (luz ficaria sempre ligada
    durante o tempo monitorado).
    """
    with estado_lock:
        tempo_ligado = tempo_led_ligado_acumulado
        if momento_ligou is not None:
            tempo_ligado += time.time() - momento_ligou

    # Tempo total monitorado = desde a criação do CSV até agora
    tempo_total_monitorado = tempo_monitorado_segundos()

    energia_real_kwh = (POTENCIA_LAMPADA_W * tempo_ligado) / 3600 / 1000
    energia_sempre_ligada_kwh = (
        (POTENCIA_LAMPADA_W * tempo_total_monitorado) / 3600 / 1000
    )

    economia_kwh = max(0.0, energia_sempre_ligada_kwh - energia_real_kwh)
    economia_reais = economia_kwh * CUSTO_KWH

    percentual_economia = 0.0
    if energia_sempre_ligada_kwh > 0:
        percentual_economia = (economia_kwh / energia_sempre_ligada_kwh) * 100

    return {
        "tempo_led_ligado_segundos": round(tempo_ligado, 1),
        "tempo_total_monitorado_segundos": round(tempo_total_monitorado, 1),
        "energia_real_kwh": round(energia_real_kwh, 5),
        "energia_sempre_ligada_kwh": round(energia_sempre_ligada_kwh, 5),
        "economia_kwh": round(economia_kwh, 5),
        "economia_reais": round(economia_reais, 4),
        "percentual_economia": round(percentual_economia, 1),
    }


_inicio_monitoramento = time.time()


def tempo_monitorado_segundos():
    return time.time() - _inicio_monitoramento


# ==========================================
# ROTAS FLASK
# ==========================================
app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    with estado_lock:
        dados = dict(estado_atual)
    dados["economia"] = calcular_economia()
    return jsonify(dados)


@app.route("/api/historico")
def api_historico():
    """Retorna as últimas N linhas do CSV para exibir no gráfico/tabela."""
    limite = 100
    linhas = []
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, mode="r", encoding="utf-8") as f:
            leitor = csv.DictReader(f)
            linhas = list(leitor)
    return jsonify(linhas[-limite:])


if __name__ == "__main__":
    garantir_csv()

    thread = threading.Thread(target=thread_leitura_serial, daemon=True)
    thread.start()

    app.run(host="0.0.0.0", port=5000, debug=False)