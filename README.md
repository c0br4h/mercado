# Market Analyzer
Informe diario automático: índices, acciones, ETFs, criptomonedas, meme coins, materias primas y divisas.
Incluye dividendos, PER, coste anual de fondos, selector de divisa, tema claro/oscuro y avisos al móvil.

## Pasos
1. Crea cuenta en github.com y un repositorio **público** nuevo (p. ej. `mercado`).
2. Sube todo el contenido de esta carpeta (incluida `.github/`) con "Add file > Upload files".
3. Settings > Pages > Source: "Deploy from a branch", rama `main`, carpeta `/docs`.
4. Actions > "Informe diario" > Run workflow. Tras 1-2 minutos aparece `docs/index.html`.
5. Tu informe vive en `https://TU_USUARIO.github.io/mercado/`. Ábrelo y guárdalo en favoritos.
6. Avisos: instala la app **ntfy** (iOS/Android), pulsa "+", y suscríbete a un tema inventado largo, p. ej. `mercado-k8x2q9p4w7`.
7. En GitHub: Settings > Secrets and variables > Actions > New repository secret. Nombre `NTFY_TOPIC`, valor: tu tema.
8. Actions > Run workflow marcando "Enviar solo un aviso de prueba". Debe sonarte el móvil.

## Telegram (alternativa)
Habla con @BotFather > /newbot, guarda el token (`TELEGRAM_TOKEN`). Escribe algo a tu bot y abre
`https://api.telegram.org/bot<TOKEN>/getUpdates` para ver tu `chat.id` (`TELEGRAM_CHAT_ID`). Ambos como secretos.

## Personalizar
Edita `WATCHLIST` en `analyzer.py` (tickers de Yahoo Finance). Los tickers sin datos se omiten solos.
Si un ETF no muestra coste anual, añádelo en `TER_MANUAL` mirando su documento KID.

Prueba local: `pip install -r requirements.txt && python analyzer.py --demo`
