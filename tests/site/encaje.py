"""Mide en un Chrome sin interfaz si el primer nivel de la ficha cabe en un móvil de 375×812.

Historia #1128 (CA8). Sin dependencias: un servidor local sirve `site/` y una página arnés que
carga el visor en un `iframe` de 375×812, amplía la ficha y escribe la medida en el DOM, que
Chrome vuelca con `--dump-dom`. Toda petición fuera de 127.0.0.1 queda bloqueada.
"""

from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tests.site.nodo import SITE

_MAC = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

_ARNES = """<!doctype html><meta charset="utf-8"><body style="margin:0">
<iframe id="f" width="375" height="812" style="border:0" src="/?__consulta__"></iframe>
<script>
const f = document.getElementById("f");
const espera = (ms) => new Promise((ok) => setTimeout(ok, ms));
(async () => {
  const d = () => f.contentDocument;
  for (let i = 0; i < 200 && !d()?.querySelector("#ficha-cuerpo .pc-ficha__acciones"); i++) {
    await espera(100);
  }
  await d().fonts.ready;
  await espera(500);
  d().getElementById("ficha-ampliar").click();
  await espera(1000);
  const cuerpo = d().getElementById("ficha-cuerpo");
  const acciones = cuerpo.querySelector(".pc-ficha__acciones").getBoundingClientRect();
  const caja = cuerpo.getBoundingClientRect();
  document.body.dataset.medida = JSON.stringify({
    ancho: f.contentWindow.innerWidth,
    sobra: caja.bottom - acciones.bottom,
    alto: acciones.height,
    scroll: cuerpo.scrollTop,
    informativos: cuerpo.querySelectorAll(".ficha-informativo").length,
  });
})();
</script>"""


def buscar_chrome() -> str | None:
    candidatos = [
        os.environ.get("CHROME"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        _MAC,
    ]
    return next((c for c in candidatos if c and Path(c).is_file()), None)


class _Servidor(SimpleHTTPRequestHandler):
    def __init__(
        self, *args: object, sustituir: dict[str, Path], arnes: str, **kwargs: object
    ) -> None:
        self.sustituir = sustituir
        self.arnes = arnes
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]

    def do_GET(self) -> None:
        sustituto = self.sustituir.get(self.path.partition("?")[0])
        if sustituto is not None:
            self._responder(sustituto.read_bytes(), "application/geo+json")
            return
        if not self.path.startswith("/__arnes__"):
            super().do_GET()
            return
        consulta = self.path.partition("?")[2]
        cuerpo = self.arnes.replace("__consulta__", consulta).encode()
        self._responder(cuerpo, "text/html; charset=utf-8")

    def _responder(self, cuerpo: bytes, tipo: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, format: str, *args: object) -> None:
        pass


_ARNES_VIA = """<!doctype html><meta charset="utf-8"><body style="margin:0">
<iframe id="f" width="375" height="812" style="border:0" src="/?__consulta__"></iframe>
<script>
const f = document.getElementById("f");
const espera = (ms) => new Promise((ok) => setTimeout(ok, ms));
(async () => {
  const d = () => f.contentDocument;
  const botones = [".pc-resumen__tramos", ".pc-via-tramos__boton", ".pc-via-tramos__cuida"];
  for (let i = 0; i < 200 && !botones.every((s) => d()?.querySelector(s)); i++) await espera(100);
  await d().fonts.ready;
  const alto = (s) => d().querySelector(s).getBoundingClientRect().height;
  const medida = { ancho: f.contentWindow.innerWidth };
  medida[botones[0]] = alto(botones[0]);
  d().querySelector(botones[1]).click();
  await espera(1000);
  medida[botones[1]] = alto(botones[1]);
  medida[botones[2]] = alto(botones[2]);
  medida[".pc-cuida__fila"] = Math.min(
    ...[...d().querySelectorAll(".pc-via-tramos .pc-cuida__fila")].map(
      (b) => b.getBoundingClientRect().height,
    ),
  );
  const cuerpo = d().getElementById("ficha-cuerpo");
  medida.desborde = Math.max(
    d().documentElement.scrollWidth - f.contentWindow.innerWidth,
    cuerpo.scrollWidth - cuerpo.clientWidth,
  );
  document.body.dataset.medida = JSON.stringify(medida);
})();
</script>"""


_ARNES_RECORRE = """<!doctype html><meta charset="utf-8"><body style="margin:0">
<iframe id="f" width="__ancho__" height="__alto__" style="border:0" src="/?__consulta__"></iframe>
<script>
const f = document.getElementById("f");
const seguir = __seguir__;
const espera = (ms) => new Promise((ok) => setTimeout(ok, ms));
const caja = (e) => {
  if (!e) return null;
  const b = e.getBoundingClientRect();
  return b.width && b.height ? { t: b.top, b: b.bottom, l: b.left, r: b.right } : null;
};
const cruza = (a, b) => !!a && !!b && a.t < b.b && b.t < a.b && a.l < b.r && b.l < a.r;
(async () => {
  const d = () => f.contentDocument;
  const listo = () => d()?.querySelector(".pc-ruta__contactos-titulo");
  for (let i = 0; i < 200 && !listo(); i++) await espera(100);
  await d().fonts.ready;
  await espera(500);
  if (seguir) {
    const coords = { latitude: 40.228481, longitude: -3.480976, accuracy: 10 };
    const punto = { coords, timestamp: 0 };
    const geo = f.contentWindow.Geolocation.prototype;
    geo.watchPosition = (ok) => { setTimeout(() => ok(punto), 50); return 1; };
    geo.getCurrentPosition = (ok) => setTimeout(() => ok(punto), 50);
    geo.clearWatch = () => {};
    d().querySelector(".pc-ruta__seguir").click();
    await espera(500);
    [...d().querySelectorAll("button")].find((b) => /Entendido/.test(b.textContent))?.click();
    const tarjeta = () => caja(d().querySelector(".pc-recorrer__tarjeta"));
    for (let i = 0; i < 50 && !tarjeta(); i++) await espera(100);
  }
  const medir = () => {
    const atribucion = caja(d().querySelector(".pc-atrib-control"));
    const encima = [...d().querySelectorAll(".pc-recorrer button, .pc-recorrer__tarjeta")];
    const cajas = encima.map(caja);
    const dock = caja(d().querySelector(".pc-dock"));
    const via = caja(d().querySelector(".pc-ruta__via"));
    const titulo = caja(d().querySelector(".pc-ruta__contactos-titulo"));
    const respeto = encima.find((b) => /respeto/i.test(b.textContent));
    const alto = f.contentWindow.innerHeight;
    const km = caja(d().querySelector(".pc-recorrer__tarjeta"));
    const nota = caja(d().querySelector(".pc-recorrer__km-aviso"));
    return {
      alto,
      ancho: f.contentWindow.innerWidth,
      siguiendo: d().body.dataset.recorrer === "activo",
      atribucion: !!atribucion && atribucion.t >= 0 && atribucion.b <= alto,
      atribucion_tapada: cajas.some((e) => cruza(e, atribucion)) || cruza(dock, atribucion),
      respeto: !!caja(respeto) && !cruza(dock, caja(respeto)),
      titulo: !!titulo && !!via && titulo.t >= via.t - 1 && titulo.b <= via.b + 1,
      salvedad: !!nota && !!km && nota.t >= km.t && nota.b <= km.b && /sin hitos[.]$/.test(
        d().querySelector(".pc-recorrer__km-aviso").textContent),
      cajas: JSON.stringify([atribucion, dock, via, ...cajas]),
    };
  };
  // Con la máquina cargada, el tiempo virtual de Chrome avanza sin pintar y el ResizeObserver que
  // recoloca la atribución sobre el dock (`medirDock` en app.js) puede no llegar a correr: se le
  // avisa con un `resize`, que también escucha, y se mide cuando dos lecturas seguidas coinciden
  // (como mucho 15 s).
  let antes = null;
  let medida = medir();
  for (let i = 0; i < 50 && medida.cajas !== antes; i++) {
    f.contentWindow.dispatchEvent(new Event("resize"));
    await espera(300);
    antes = medida.cajas;
    medida = medir();
  }
  delete medida.cajas;
  document.body.dataset.medida = JSON.stringify(medida);
})();
</script>"""


def medir_recorre(
    chrome: str, consulta: str, perfil: Path, ancho: int, alto: int, seguir: bool
) -> dict[str, float]:
    """Encaje de Recorre en un móvil de `ancho`×`alto` (#1151): si la atribución de la cartografía
    se ve entera y sin tapar por los botones de Recorre, la tarjeta de km ni el dock; si «Aviso
    de respeto» se ve, y si el título de la lista de contactos cabe en la tarjeta sin desplazar.
    `salvedad` (#1159): si la nota «sin hitos» de la tarjeta de km se lee entera sin desplazar
    (sin seguir no hay tarjeta de km y vale `false`).
    Con `seguir`, simula una posición sobre vp-2809101 y pulsa «Seguir esta vía»."""
    arnes = (
        _ARNES_RECORRE.replace("__ancho__", str(ancho))
        .replace("__alto__", str(alto))
        .replace("__seguir__", "true" if seguir else "false")
    )
    return _medir(chrome, consulta, perfil, arnes, None)


def medir_ficha(
    chrome: str, ine: str, tramo: str, perfil: Path, sustituir: dict[str, Path] | None = None
) -> dict[str, float]:
    """`sobra` son los píxeles entre «Acercar»/«Copiar enlace» y el fin de la zona visible.

    `sustituir`: ruta del sitio -> fichero que se sirve en su lugar (datos de prueba fijos).
    """
    consulta = f"municipio={ine}&tramo={tramo}&modo=cuida"
    return _medir(chrome, consulta, perfil, _ARNES, sustituir)


def medir_botones_via(
    chrome: str, ine: str, trozo: str, perfil: Path, sustituir: dict[str, Path] | None = None
) -> dict[str, float]:
    """Alto real, a 375 px, de los botones de la tarjeta de Conoce y de la ficha de una vía con
    su lista de tramos desplegada (#1129, CA8), y `desborde` horizontal."""
    return _medir(chrome, f"municipio={ine}&tramo={trozo}", perfil, _ARNES_VIA, sustituir)


def _medir(
    chrome: str, consulta: str, perfil: Path, arnes: str, sustituir: dict[str, Path] | None
) -> dict[str, float]:
    manejador = functools.partial(
        _Servidor, directory=str(SITE), sustituir=sustituir or {}, arnes=arnes
    )
    with ThreadingHTTPServer(("127.0.0.1", 0), manejador) as servidor:
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{servidor.server_address[1]}/__arnes__?{consulta}"
        try:
            salida = subprocess.run(
                [
                    chrome,
                    "--headless=new",
                    "--no-sandbox",
                    "--disable-gpu",
                    "--hide-scrollbars",
                    "--no-first-run",
                    f"--user-data-dir={perfil}",
                    "--window-size=800,900",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                    "--virtual-time-budget=30000",
                    "--dump-dom",
                    url,
                ],
                capture_output=True,
                text=True,
                timeout=120,
                check=True,
            ).stdout
        finally:
            servidor.shutdown()
    hallado = re.search(r'data-medida="([^"]*)"', salida)
    assert hallado, "no se llegó a medir"
    medida: dict[str, float] = json.loads(hallado.group(1).replace("&quot;", '"'))
    return medida
