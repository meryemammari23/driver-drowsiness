/*
  drowsiness_alert.ino - Alertes materielles du projet "Detection de fatigue"
  Le PC envoie un caractere par USB : '0' Normal, '1' Attention, '2' Fatigue, '3' Somnolence.

  Branchements (Arduino Uno / Nano) :
    LED verte  -> broche 8  (via resistance 220 ohms vers GND)
    LED orange -> broche 9  (via resistance 220 ohms vers GND)
    LED rouge  -> broche 10 (via resistance 220 ohms vers GND)
    Buzzer     -> broche 11 (autre patte vers GND)
  Sans composants : la LED integree (broche 13) clignote selon l'etat.
*/
const int LED_GREEN = 8, LED_ORANGE = 9, LED_RED = 10, BUZZER = 11, LED_BUILTIN_PIN = 13;

int state = 0;
unsigned long lastToggle = 0;
bool phase = false;

void setup() {
  pinMode(LED_GREEN, OUTPUT); pinMode(LED_ORANGE, OUTPUT);
  pinMode(LED_RED, OUTPUT);   pinMode(BUZZER, OUTPUT);
  pinMode(LED_BUILTIN_PIN, OUTPUT);
  Serial.begin(9600);
}

void allOff() {
  digitalWrite(LED_GREEN, LOW); digitalWrite(LED_ORANGE, LOW);
  digitalWrite(LED_RED, LOW);   digitalWrite(LED_BUILTIN_PIN, LOW);
  noTone(BUZZER);
}

void loop() {
  // 1) Lecture de l'etat envoye par le PC (non bloquant)
  while (Serial.available() > 0) {
    char c = Serial.read();
    if (c >= '0' && c <= '3') { state = c - '0'; allOff(); phase = false; lastToggle = millis(); }
  }

  // 2) Comportement selon l'etat (sans delay() pour rester reactif)
  unsigned long now = millis();
  switch (state) {
    case 0:                                   // NORMAL : vert fixe
      digitalWrite(LED_GREEN, HIGH);
      break;
    case 1:                                   // ATTENTION : orange fixe, pas de son
      digitalWrite(LED_ORANGE, HIGH);
      break;
    case 2:                                   // FATIGUE : orange clignotant + bip lent
      if (now - lastToggle >= 600) {
        lastToggle = now; phase = !phase;
        digitalWrite(LED_ORANGE, phase); digitalWrite(LED_BUILTIN_PIN, phase);
        if (phase) tone(BUZZER, 600, 200); 
      }
      break;
    case 3:                                   // SOMNOLENCE : rouge clignotant rapide + alarme
      if (now - lastToggle >= 200) {
        lastToggle = now; phase = !phase;
        digitalWrite(LED_RED, phase); digitalWrite(LED_BUILTIN_PIN, phase);
        if (phase) tone(BUZZER, 1000, 150);
      }
      break;
  }
}
