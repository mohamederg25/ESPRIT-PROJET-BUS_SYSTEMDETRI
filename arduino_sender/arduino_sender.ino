
#include <RF24.h>
#include <Wire.h>
#include <Adafruit_TCS34725.h>
#include <math.h>
#include <string.h>
#include <DigitalIO.h>
RF24 radio(7, 8);

const byte address[6] = "00001";
// ================= CONFIGURATION =================
#define DS1621 0x48
#define SEUIL_CONFORMITE 25.0

Adafruit_TCS34725 tcs(
  TCS34725_INTEGRATIONTIME_154MS,
  TCS34725_GAIN_4X
);

int cycleCount = 0;
bool dernierEtatVide = false;

// Background calibration values
uint16_t fondR = 0;
uint16_t fondG = 0;
uint16_t fondB = 0;
uint16_t fondC = 0;

// Minimum change needed to detect a piece
const uint16_t SEUIL_PRESENCE_MIN = 80;

// ==================================================
// DS1621 TEMPERATURE SENSOR
// ==================================================
float lireTemperature() {
  Wire.beginTransmission(DS1621);
  Wire.write(0xAA);

  if (Wire.endTransmission(false) != 0) {
    return -999.0;
  }

  if (Wire.requestFrom(DS1621, 2) != 2) {
    return -999.0;
  }

  int partieEntiere = Wire.read();
  uint8_t partieFractionnaire = Wire.read();
  float temperature = (int8_t)partieEntiere;

  if (partieFractionnaire & 0x80) {
    temperature += 0.5;
  }

  return temperature;
}

bool initialiserTemperature() {
  Wire.beginTransmission(DS1621);
  Wire.write(0xAC);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(DS1621, 1) != 1) return false;

  uint8_t configuration = Wire.read();
  configuration &= ~0x01; // continuous conversion

  Wire.beginTransmission(DS1621);
  Wire.write(0xAC);
  Wire.write(configuration);
  if (Wire.endTransmission() != 0) return false;

  Wire.beginTransmission(DS1621);
  Wire.write(0xEE);
  if (Wire.endTransmission() != 0) return false;

  delay(800);
  return true;
}

// ==================================================
// BACKGROUND CALIBRATION
// ==================================================
void calibrerFond() {
  const int N = 20;
  uint32_t sommeR = 0, sommeG = 0, sommeB = 0, sommeC = 0;

  Serial.println();
  Serial.println(F("=== CALIBRATION DU FOND ==="));
  Serial.println(F("Retirez la piece."));
  Serial.println(F("Ne changez pas l'eclairage."));
  delay(2000);

  for (int i = 0; i < N; i++) {
    uint16_t r, g, b, c;
    tcs.getRawData(&r, &g, &b, &c);
    sommeR += r; sommeG += g; sommeB += b; sommeC += c;
    delay(180);
  }

  fondR = sommeR / N;
  fondG = sommeG / N;
  fondB = sommeB / N;
  fondC = sommeC / N;

  Serial.println(F("Fond calibre :"));
  Serial.print(F("R=")); Serial.println(fondR);
  Serial.print(F("G=")); Serial.println(fondG);
  Serial.print(F("B=")); Serial.println(fondB);
  Serial.print(F("C=")); Serial.println(fondC);
  Serial.println(F("=========================="));
  Serial.println();
}

// ==================================================
// PIECE DETECTION
// ==================================================
bool piecePresente(uint16_t r, uint16_t g, uint16_t b, uint16_t c) {
  int32_t dr = abs((int32_t)r - fondR);
  int32_t dg = abs((int32_t)g - fondG);
  int32_t db = abs((int32_t)b - fondB);
  int32_t dc = abs((int32_t)c - fondC);

  uint16_t seuilR = max((uint16_t)SEUIL_PRESENCE_MIN, (uint16_t)(fondR / 5));
  uint16_t seuilG = max((uint16_t)SEUIL_PRESENCE_MIN, (uint16_t)(fondG / 5));
  uint16_t seuilB = max((uint16_t)SEUIL_PRESENCE_MIN, (uint16_t)(fondB / 5));
  uint16_t seuilC = max((uint16_t)SEUIL_PRESENCE_MIN, (uint16_t)(fondC / 5));

  return (dr > seuilR || dg > seuilG || db > seuilB || dc > seuilC);
}

// ==================================================
// COLOR CLASSIFICATION
// ==================================================
const char* couleur(uint16_t r, uint16_t g, uint16_t b, uint16_t c) {
  uint32_t somme = (uint32_t)r + g + b;
  if (somme == 0) return "INCONNUE";

  float nr = (float)r / somme;
  float ng = (float)g / somme;
  float nb = (float)b / somme;

  float maximum = max(r, max(g, b));
  float minimum = min(r, min(g, b));
  float saturation = (maximum == 0) ? 0 : (maximum - minimum) / maximum;

  if (c < 150) return "NOIR";

  if (c > 1000 &&
      nr > 0.28 && nr < 0.38 &&
      ng > 0.28 && ng < 0.38 &&
      nb > 0.28 && nb < 0.38 &&
      saturation < 0.22) {
    return "BLANC";
  }

  if (saturation < 0.12) return "GRIS";

  if (nr > 0.38 && ng > 0.32 && nb < 0.20 && r > b && g > b) return "JAUNE";
  if (nr > 0.48 && ng > 0.22 && ng < 0.38 && nb < 0.18) return "ORANGE";
  if (nr > 0.30 && nb > 0.30 && ng < 0.27) return "VIOLET";
  if (nr > 0.43 && nr > ng * 1.25 && nr > nb * 1.25) return "ROUGE";
  if (ng > 0.40 && ng > nr * 1.15 && ng > nb * 1.15) return "VERT";
  if (nb > 0.38 && nb > nr * 1.15 && nb > ng * 1.10) return "BLEU";

  return "INCONNUE";
}

// ==================================================
// CONFORMITY
// ==================================================
bool conformeSelonTemperature(float temperature, const char* col) {
  if (temperature == -999.0) return false;

  if (temperature <= SEUIL_CONFORMITE) {
    return (strcmp(col, "ROUGE") == 0 || strcmp(col, "VERT") == 0);
  } else {
    return (strcmp(col, "BLEU") == 0 ||
            strcmp(col, "BLANC") == 0 ||
            strcmp(col, "NOIR") == 0 ||
            strcmp(col, "VIOLET") == 0);
  }
}

// ==================================================
// SERIAL FRAME (debug)
// Format: <cycle,temperature,color,status>
// ==================================================
void envoyerTrameSerial(float temperature, const char* col, const char* etat) {
  Serial.print('<');
  Serial.print(cycleCount);
  Serial.print(',');
  if (temperature == -999.0) {
    Serial.print("ERREUR");
  } else {
    Serial.print(temperature, 1);
  }
  Serial.print(',');
  Serial.print(col);
  Serial.print(',');
  Serial.print(etat);
  Serial.println('>');
}

// ==================================================
// NRF SEND (text frame for receiver/dashboard)
// Receiver expects a readable text payload and prints: NRF|<payload>
// ==================================================
bool envoyerTrameRadio(float temperature, const char* col, const char* etat) {
  char msg[32];
  char tempBuf[10];

  if (temperature == -999.0) {
    strcpy(tempBuf, "ERR");
  } else {
    dtostrf(temperature, 0, 1, tempBuf); // e.g. "27.0"
  }

  // Keep it within 32 bytes (including '\0')
  snprintf(msg, sizeof(msg), "<%d,%s,%s,%s>", cycleCount, tempBuf, col, etat);

  bool ok = radio.write(&msg, sizeof(msg)); // send fixed 32-byte payload
  return ok;
}

void setup() {
  Serial.begin(9600);

  Serial.println(F("Systeme de controle de couleur"));
  Serial.println(F("Initialisation..."));

  if (!radio.begin()) {
    Serial.println(F("Radio FAILED!"));
    while (1) { delay(1000); }
  }

  // IMPORTANT: must match receiver settings
  radio.setPALevel(RF24_PA_LOW);
  radio.setDataRate(RF24_250KBPS);
  radio.setChannel(76);
  radio.setPayloadSize(32);
  radio.openWritingPipe(address);
  radio.stopListening();

  Serial.println(F("Transmitter ready"));

  Wire.begin();

  if (!initialiserTemperature()) {
    Serial.println(F("ERREUR: DS1621 non detecte."));
    while (true) { delay(1000); }
  }

  if (!tcs.begin()) {
    Serial.println(F("ERREUR: TCS34725 non detecte."));
    while (true) { delay(1000); }
  }

  Serial.println(F("DS1621 OK"));
  Serial.println(F("TCS34725 OK"));

  calibrerFond();
  Serial.println(F("Systeme pret."));
}

void loop() {
  uint16_t r, g, b, c;
  tcs.getRawData(&r, &g, &b, &c);

  // No piece detected
  if (!piecePresente(r, g, b, c)) {
    if (!dernierEtatVide) {
      cycleCount++;
      float temperature = lireTemperature();

      bool succes = envoyerTrameRadio(temperature, "RIEN", "RIEN");
      envoyerTrameSerial(temperature, "RIEN", "RIEN");

      if (succes) Serial.println(F("Transmission radio OK"));
      else Serial.println(F("Transmission radio FAILED"));

      Serial.println(F("AUCUNE PIECE DETECTEE"));
      Serial.println(F("----------------------------"));
      dernierEtatVide = true;
    }
    delay(100);
    return;
  }

  // Object detected: wait for stable detection
  delay(150);
  tcs.getRawData(&r, &g, &b, &c);
  if (!piecePresente(r, g, b, c)) return;

  dernierEtatVide = false;

  const char* col = couleur(r, g, b, c);
  float temperature = lireTemperature();
  bool result = conformeSelonTemperature(temperature, col);
  const char* etatRadio = result ? "CONFORME" : "NON_CONF"; // compact for 32-byte NRF payload
  const char* etatSerial = result ? "CONFORME" : "NON_CONFORME";

  cycleCount++;

  bool succes = envoyerTrameRadio(temperature, col, etatRadio);

  // Print full status on serial debug
  envoyerTrameSerial(temperature, col, etatSerial);

  if (succes) Serial.println(F("Transmission radio OK"));
  else Serial.println(F("Transmission radio FAILED"));
  Serial.println(F("----------------------------"));

  delay(200);
}
