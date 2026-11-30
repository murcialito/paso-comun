// Tests de la historia #383: menos CPU por petición con las mismas garantías de #368.
// Sin red. Los nombres `H383 CA4: …` los filtra `tests/acceptance/test_historia_383.py`.

import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash, createHmac } from "node:crypto";

import { sha256Hex } from "../src/almacen.js";
import { huellaIp } from "../src/limite.js";
import { manejar, TOPE_ENVIO } from "../src/manejador.js";

const DIA = "2026-11-29";
const IP = "203.0.113.77";

function esperado(secreto, ip) {
  return createHmac("sha256", secreto).update(`${DIA}|${ip}`).digest("hex").slice(0, 32);
}

test("H383 CA4: la clave HMAC se importa una vez y la firma es la misma que sin caché", async () => {
  const original = crypto.subtle.importKey.bind(crypto.subtle);
  let llamadas = 0;
  crypto.subtle.importKey = (...args) => {
    llamadas += 1;
    return original(...args);
  };
  try {
    const secreto = "secreto-de-cache-383";
    const uno = await huellaIp(secreto, DIA, IP);
    const dos = await huellaIp(secreto, DIA, IP);
    const otra = await huellaIp(secreto, DIA, "203.0.113.9");
    assert.equal(llamadas, 1);
    assert.equal(uno, esperado(secreto, IP));
    assert.equal(dos, uno);
    assert.equal(otra, esperado(secreto, "203.0.113.9"));
  } finally {
    crypto.subtle.importKey = original;
  }
});

test("H383 CA4: cambiar el secreto cambia la clave en caché y la huella", async () => {
  const a = await huellaIp("secreto-a-383", DIA, IP);
  const b = await huellaIp("secreto-b-383", DIA, IP);
  const otraVez = await huellaIp("secreto-a-383", DIA, IP);
  assert.notEqual(a, b);
  assert.equal(otraVez, a);
  assert.equal(b, esperado("secreto-b-383", IP));
});

test("H383 CA4: el sha256 de una foto es el real de sus bytes", async () => {
  const bytes = new Uint8Array(1000).map((_, k) => (k * 31) & 0xff);
  assert.equal(await sha256Hex(bytes), createHash("sha256").update(bytes).digest("hex"));
});

test("H383 CA4: el tope del cuerpo sigue dando 413 tras el cambio del lector", async () => {
  const r = await manejar(
    new Request("https://w.example/avisos", {
      method: "POST",
      headers: {
        "Content-Type": "multipart/form-data; boundary=x",
        "Content-Length": "100",
        Origin: "https://pasocomun.org",
      },
      body: new Uint8Array(TOPE_ENVIO + 1),
    }),
    { ORIGEN_PERMITIDO: "https://pasocomun.org" },
    { ahora: () => new Date("2026-11-29T10:00:00Z") },
  );
  assert.equal(r.status, 413);
});
