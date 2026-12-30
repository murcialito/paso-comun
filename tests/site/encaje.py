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
    def __init__(self, *args: object, sustituir: dict[str, Path], **kwargs: object) -> None:
        self.sustituir = sustituir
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
        cuerpo = _ARNES.replace("__consulta__", consulta).encode()
        self._responder(cuerpo, "text/html; charset=utf-8")

    def _responder(self, cuerpo: bytes, tipo: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, format: str, *args: object) -> None:
        pass


def medir_ficha(
    chrome: str, ine: str, tramo: str, perfil: Path, sustituir: dict[str, Path] | None = None
) -> dict[str, float]:
    """`sobra` son los píxeles entre «Acercar»/«Copiar enlace» y el fin de la zona visible.

    `sustituir`: ruta del sitio -> fichero que se sirve en su lugar (datos de prueba fijos).
    """
    manejador = functools.partial(_Servidor, directory=str(SITE), sustituir=sustituir or {})
    with ThreadingHTTPServer(("127.0.0.1", 0), manejador) as servidor:
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        url = (
            f"http://127.0.0.1:{servidor.server_address[1]}/__arnes__"
            f"?municipio={ine}&tramo={tramo}&modo=cuida"
        )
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
    assert hallado, "la ficha no llegó a medirse"
    medida: dict[str, float] = json.loads(hallado.group(1).replace("&quot;", '"'))
    return medida
