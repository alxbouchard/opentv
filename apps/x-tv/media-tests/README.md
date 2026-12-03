# Tests du contrôleur média (`../web/media.mjs`)

Depuis `apps/x-tv` :

```sh
node --test media-tests/media.test.mjs          # faux DOM déterministe (19 cas)
node --test media-tests/browser.test.mjs        # vrai Chromium, hors ligne, vraies touches, niveau audio mesuré
node media-tests/run-mutants.mjs [--browser]    # chaque garde doit faire échouer la suite
```

`browser.test.mjs` cherche `playwright-core`/`playwright` dans `OPENTV_TEST_PLAYWRIGHT` (défaut
`~/openclaw/node_modules/playwright-core`) et Chromium dans `OPENTV_TEST_CHROME` (défaut Chrome for Testing 1248 du
cache Playwright). Absents : le test est **sauté** et le dit ; un saut ne prouve rien.

`fixture/` = mini-UI de test seulement (jamais livrée) ; médias = tonalités WAV synthétiques générées par `serve.mjs`.
Stratégie HDMI, banc ALSA isolé et limites : `../audio/README.md`.
