/*
   Copyright (c) 2021 Aaron Christophel ATCnetz.de
   SPDX-License-Identifier: GPL-3.0-or-later
*/

#include <Arduino.h>

#ifdef ENABLE_OTA
#include <ArduinoOTA.h>
#endif

#include "web.h"
#include "glitcher.h"
#include "nrf_swd.h"
#include "swd.h"

// M3 UART configuration
#ifndef M3_UART_RX
#define M3_UART_RX 3
#endif

#ifndef M3_UART_TX
#define M3_UART_TX -1
#endif

#ifndef M3_UART_BAUD
#define M3_UART_BAUD 115200
#endif

void setup()
{
  // USB serial monitor
  Serial.begin(115200);
  delay(2000);

  // M3 UART receiver
  Serial1.begin(M3_UART_BAUD, SERIAL_8N1, M3_UART_RX, M3_UART_TX);

  Serial.println();
  Serial.println("=== ESP32 SWD Flasher ===");
  Serial.printf("M3 UART RX: GPIO %d\n", M3_UART_RX);
  Serial.printf("M3 UART Baud: %d\n", M3_UART_BAUD);
  Serial.println("M3 UART receiver initialized");

  // Existing SWD initialization
  swd_begin();
  glitcher_begin();
  init_web();

  Serial.printf("SWD Id: 0x%08x\r\n", nrf_begin());

#ifdef ENABLE_OTA
  ArduinoOTA.begin();
#endif
}

void loop()
{
#ifdef ENABLE_OTA
  ArduinoOTA.handle();
#endif

  // Forward M3 UART messages to USB serial monitor
  while (Serial1.available())
  {
    Serial.write(Serial1.read());
  }

  if (get_glitcher())
  {
    do_glitcher();
  }
  else
  {
    do_nrf_swd();
  }
}