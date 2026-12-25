# Fixtures de DeepSeek (historia #1053)

`vision_ok.json`: respuesta SINTÉTICA con la forma de Chat Completions de `deepseek-flash`
(`choices[0].message.content` con el JSON de `prompt_revision_ia@1` y `usage`). No es una
respuesta real: el contrato real (modo `json_object` con imágenes, nombres de `usage`, precio y
nombre de modelo) lo comprueba el CA8, en local con `DEEPSEEK_API_KEY`. Ninguna llamada real en CI.
