#include <SPI.h>
#include <SD.h>
#include <RF24.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <Servo.h>
#include <string.h>

// ================= PINS =================
#define SD_CS 4
#define NRF_CE 7
#define NRF_CSN 8
#define SERVO_PIN 6
#define RED 3
#define GREEN 2
#define BUZER 5

// ================= LCD =================
LiquidCrystal_I2C lcd(0x27, 16, 2);

// ================= SERVO =================
Servo triServo;
const int SERVO_CONFORME_ANGLE = 0;
const int SERVO_NON_CONFORME_ANGLE = 180;
const int SERVO_NEUTRAL_ANGLE = 90;

// ================= NRF / SD =================
RF24 radio(NRF_CE, NRF_CSN);
const byte address[6] = "00001";

const char* LOG_FILENAME = "TRAMES.TXT";
#define SD_REFRESH 60000UL

unsigned long lastRefresh = 0;
bool sdReady = false;
bool nrfReady = false;

// ================= FUNCTION DECLARATIONS =================
void updateIndicators(bool conforme, bool rien);
void handleReceivedMessage(const char* message);

// ================= SPI HELPERS =================
void deselectAllSpi() {
  digitalWrite(NRF_CSN, HIGH);
  digitalWrite(SD_CS, HIGH);
}

void lcdPrint2Lines(const char* line1, const char* line2) {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(line1);
  lcd.setCursor(0, 1);
  lcd.print(line2);
}

bool startsWithIgnoreCase(const char* s, const char* prefix) {
  while (*prefix) {
    if (!*s) return false;

    char a = *s++;
    char b = *prefix++;

    if (a >= 'a' && a <= 'z') a = a - 'a' + 'A';
    if (b >= 'a' && b <= 'z') b = b - 'a' + 'A';

    if (a != b) return false;
  }
  return true;
}

bool isConformeStatus(const char* status) {
  if (startsWithIgnoreCase(status, "NON")) return false;
  if (startsWithIgnoreCase(status, "RIEN")) return false;
  return startsWithIgnoreCase(status, "CONFORME");
}

bool isRienStatus(const char* status) {
  return startsWithIgnoreCase(status, "RIEN");
}

// ================= LED + BUZZER =================
void updateIndicators(bool conforme, bool rien) {
  if (conforme) {
    digitalWrite(GREEN, HIGH);
    digitalWrite(RED, LOW);
    noTone(BUZER);
  } else if (rien) {
    digitalWrite(GREEN, LOW);
    digitalWrite(RED, LOW);
    noTone(BUZER);
  } else {
    digitalWrite(GREEN, LOW);
    digitalWrite(RED, HIGH);
    tone(BUZER, 1000);
  }
}

// ================= DECISION / SERVO =================
void applyDecision(const char* status) {
  if (isConformeStatus(status)) {
    triServo.write(SERVO_CONFORME_ANGLE);
    updateIndicators(true, false);
  } else if (isRienStatus(status)) {
    triServo.write(SERVO_NEUTRAL_ANGLE);
    updateIndicators(false, true);
  } else {
    triServo.write(SERVO_NON_CONFORME_ANGLE);
    updateIndicators(false, false);
  }
}

// ================= FRAME PARSING =================
// Expected format: <id,temp,color,status>
bool parseFrame(const char* msg,
                char* idOut, size_t idSz,
                char* tempOut, size_t tempSz,
                char* colorOut, size_t colorSz,
                char* statusOut, size_t statusSz) {
  if (!msg || msg[0] != '<') return false;

  const char* start = msg + 1;
  const char* end = strchr(start, '>');
  if (!end) return false;

  size_t len = (size_t)(end - start);
  if (len == 0 || len >= 48) return false;

  char buf[48];
  memcpy(buf, start, len);
  buf[len] = '\0';

  char* p1 = strtok(buf, ",");
  char* p2 = strtok(NULL, ",");
  char* p3 = strtok(NULL, ",");
  char* p4 = strtok(NULL, ",");

  if (!p1 || !p2 || !p3 || !p4) return false;
  if (idSz < 2 || tempSz < 2 || colorSz < 2 || statusSz < 2) return false;

  strncpy(idOut, p1, idSz - 1);
  idOut[idSz - 1] = '\0';

  strncpy(tempOut, p2, tempSz - 1);
  tempOut[tempSz - 1] = '\0';

  strncpy(colorOut, p3, colorSz - 1);
  colorOut[colorSz - 1] = '\0';

  strncpy(statusOut, p4, statusSz - 1);
  statusOut[statusSz - 1] = '\0';

  return true;
}

void showFrameOnLcd(const char* id, const char* temp,
                    const char* color, const char* status) {
  char line1[17];
  char line2[17];

  // First LCD line: temperature and detected color
  snprintf(line1, sizeof(line1), "T:%s %s", temp, color);

  // Second LCD line: clear sorting result
  if (startsWithIgnoreCase(status, "NON")) {
    snprintf(line2, sizeof(line2), "NON CONFORME");
  } else if (startsWithIgnoreCase(status, "CONFORME")) {
    snprintf(line2, sizeof(line2), "CONFORME");
  } else if (startsWithIgnoreCase(status, "RIEN")) {
    snprintf(line2, sizeof(line2), "RIEN");
  } else {
    snprintf(line2, sizeof(line2), "STATUT INCONNU");
  }

  lcdPrint2Lines(line1, line2);
}

// ================= PROCESS RECEIVED FRAME =================
void handleReceivedMessage(const char* message) {
  char id[12];
  char temp[12];
  char color[12];
  char status[20];

  if (parseFrame(message,
                 id, sizeof(id),
                 temp, sizeof(temp),
                 color, sizeof(color),
                 status, sizeof(status))) {
    applyDecision(status);
    showFrameOnLcd(id, temp, color, status);

    Serial.print(F("DECISION|"));
    Serial.println(status);
  } else {
    Serial.println(F("INVALID_FRAME"));
    lcdPrint2Lines("Trame invalide", "Verifier format");
    applyDecision("INVALID");
  }
}

// ================= SD HELPERS =================
bool appendLineToSd(const char* line) {
  if (!sdReady) return false;

  if (nrfReady) radio.stopListening();

  deselectAllSpi();
  File f = SD.open(LOG_FILENAME, FILE_WRITE);

  if (!f) {
    Serial.println(F("SD_APPEND_ERROR"));
    deselectAllSpi();
    if (nrfReady) radio.startListening();
    return false;
  }

  f.println(line);
  f.close();
  deselectAllSpi();

  if (nrfReady) radio.startListening();
  return true;
}

// ================= SEND FILE TO PC =================
void sendFile(File file) {
  Serial.print(F("FILE|"));
  Serial.print(file.name());
  Serial.print('|');
  Serial.println(file.size());

  byte buffer[32];

  while (file.available()) {
    int count = file.read(buffer, sizeof(buffer));

    Serial.print(F("CHUNK|"));
    for (int i = 0; i < count; i++) {
      if (buffer[i] < 16) Serial.print('0');
      Serial.print(buffer[i], HEX);
    }
    Serial.println();
  }

  Serial.println(F("FILE_END"));
  file.close();
}

void scanDirectory(File dir) {
  while (true) {
    File entry = dir.openNextFile();
    if (!entry) break;

    if (entry.isDirectory()) {
      entry.close();
    } else {
      sendFile(entry);
    }
  }
}

// ================= SD SNAPSHOT =================
void sendSDSnapshot() {
  if (!sdReady) return;

  if (nrfReady) radio.stopListening();

  deselectAllSpi();
  Serial.println(F("SD_BEGIN"));

  File root = SD.open("/");
  if (root) {
    scanDirectory(root);
    root.close();
  } else {
    Serial.println(F("SD_OPEN_ROOT_ERROR"));
  }

  deselectAllSpi();
  Serial.println(F("SD_END"));

  if (nrfReady) radio.startListening();
  lastRefresh = millis();
}

// ================= NRF INITIALIZATION =================
void initializeNRF() {
  deselectAllSpi();

  if (!radio.begin()) {
    Serial.println(F("NRF_ERROR"));
    nrfReady = false;
    return;
  }

  radio.setPALevel(RF24_PA_LOW);
  radio.setDataRate(RF24_250KBPS);
  radio.setChannel(76);
  radio.setPayloadSize(32);
  radio.openReadingPipe(1, address);
  radio.startListening();

  nrfReady = true;
  Serial.println(F("NRF_READY"));
}

// ================= NRF RECEIVER =================
void receiveNRF() {
  if (!nrfReady) return;

  while (radio.available()) {
    char message[33] = {0};
    radio.read(message, 32);
    message[32] = '\0';

    Serial.print(F("NRF|"));
    Serial.println(message);

    handleReceivedMessage(message);
    appendLineToSd(message);
  }
}

// ================= SERIAL SIMULATION =================
// Enter a frame in Serial Monitor, e.g. <43,27.0,VERT,CONFORME>
// Set Serial Monitor baud to 115200 and line ending to Newline.
void simulateNRF() {
  if (!Serial.available()) return;

  char message[33] = {0};
  size_t len = Serial.readBytesUntil('\n', message, 32);
  message[len] = '\0';

  if (len > 0 && message[len - 1] == '\r') {
    message[len - 1] = '\0';
  }

  if (message[0] == '<') {
    Serial.print(F("NRF|"));
    Serial.println(message);

    handleReceivedMessage(message);
    appendLineToSd(message);

    Serial.println(F("SIMULATION_PROCESSED"));
  }
}

// ================= SETUP =================
void setup() {
  Serial.begin(115200);

  pinMode(10, OUTPUT);       // Keep UNO in SPI master mode
  pinMode(SD_CS, OUTPUT);
  pinMode(NRF_CSN, OUTPUT);
  pinMode(NRF_CE, OUTPUT);

  pinMode(RED, OUTPUT);
  pinMode(GREEN, OUTPUT);
  pinMode(BUZER, OUTPUT);

  digitalWrite(10, HIGH);
  digitalWrite(SD_CS, HIGH);
  digitalWrite(NRF_CSN, HIGH);
  digitalWrite(NRF_CE, LOW);

  digitalWrite(RED, LOW);
  digitalWrite(GREEN, LOW);
  noTone(BUZER);

  SPI.begin();

  // LCD
  lcd.init();
  lcd.backlight();
  lcdPrint2Lines("Systeme Bus", "Initialisation");

  // Servo
  triServo.attach(SERVO_PIN);
  triServo.write(SERVO_NEUTRAL_ANGLE);

  Serial.println(F("SYSTEM_START"));

  // SD card
  sdReady = SD.begin(SD_CS);
  Serial.println(sdReady ? F("SD_READY") : F("SD_ERROR"));

  // NRF24L01
  initializeNRF();

  if (sdReady && nrfReady) {
    lcdPrint2Lines("SD OK  NRF OK", "En attente...");
  } else if (!sdReady && nrfReady) {
    lcdPrint2Lines("SD ERR NRF OK", "En attente...");
  } else if (sdReady && !nrfReady) {
    lcdPrint2Lines("SD OK  NRF ERR", "Verifier NRF");
  } else {
    lcdPrint2Lines("SD ERR NRF ERR", "Verifier carte");
  }

  sendSDSnapshot();
}

// ================= MAIN LOOP =================
void loop() {
  receiveNRF();
  simulateNRF();

  if (millis() - lastRefresh >= SD_REFRESH) {
    sendSDSnapshot();
  }
}