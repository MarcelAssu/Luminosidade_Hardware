const int PIR = 2;
const int LDR = A0;
const int LED = 9;
const int BUZZER = 8;

// Defina aqui o limite de corte entre claro e escuro:
// Abaixo de 300 = escuro | Acima de 300 = claro
// IMPORTANTE: calibre esse valor olhando o "luminosidade" no Monitor Serial
// com o ambiente claro e depois escuro, e ajuste para um valor entre os dois.
const int LIMITE_LUZ = 300;

// Tempo que o LED continua ligado depois que a presença para de ser
// detectada (em milissegundos). 7000 = 7 segundos.
const unsigned long TEMPO_DESLIGAR_MS = 7000;

bool ultimoEstado = false; // usado só para o buzzer (bipe único na detecção)

bool ledLigado = false;          // estado atual do LED
unsigned long momentoSemPresenca = 0; // quando a presença deixou de ser detectada
bool contandoParaApagar = false;      // true enquanto está dentro da janela dos 7s

void setup() {
  pinMode(PIR, INPUT);
  pinMode(LED, OUTPUT);
  pinMode(BUZZER, OUTPUT);
  Serial.begin(9600);
}

void loop() {
  int presenca = digitalRead(PIR);
  int luz = analogRead(LDR);
  unsigned long agora = millis();

  // ==========================================
  // 1. LÓGICA DO LED (Escuro + Presença + atraso de 7s para apagar)
  // ==========================================
  int estadoLed = 0;

  if (presenca == HIGH) {
    // Tem presença agora: cancela qualquer contagem pendente para apagar.
    contandoParaApagar = false;

    // Liga o LED se estiver escuro. Se já estava ligado, continua ligado
    // mesmo que a luz mude depois (não verificamos de novo aqui).
    if (luz < LIMITE_LUZ) {
      ledLigado = true;
    }

  } else {
    // Presença sumiu agora.
    if (ledLigado && !contandoParaApagar) {
      // Começa a contar os 7s a partir de agora
      contandoParaApagar = true;
      momentoSemPresenca = agora;
    }

    if (contandoParaApagar && (agora - momentoSemPresenca >= TEMPO_DESLIGAR_MS)) {
      ledLigado = false;
      contandoParaApagar = false;
    }
  }

  if (ledLigado) {
    digitalWrite(LED, HIGH);
    estadoLed = 1;
  } else {
    digitalWrite(LED, LOW);
    estadoLed = 0;
  }

  // ==========================================
  // 2. LÓGICA DO ALARME (Buzzer)
  // ==========================================
  if (presenca == HIGH) {
    if (!ultimoEstado) { // Só apita uma vez quando detecta
      tone(BUZZER, 1500, 150);
    }
  } else {
    noTone(BUZZER);
  }

  ultimoEstado = presenca;

  // ==========================================
  // 3. SAÍDA NO MONITOR SERIAL (JSON)
  // ==========================================
  Serial.print("{");
  Serial.print("\"presenca\":");
  Serial.print(presenca);
  Serial.print(",");
  Serial.print("\"luminosidade\":");
  Serial.print(luz);
  Serial.print(",");
  Serial.print("\"led\":");
  Serial.print(estadoLed);
  Serial.println("}");

  delay(100);
}
