# Praca nad kodem i czysta paczka

Użyj Pythona 3.12+ i venv. `.venv/bin/python tools/run_tests.py` eksportuje do katalogu tymczasowego dozwolone źródła, izoluje HOME i blokuje połączenia zewnętrzne, surowe gniazda oraz zmiany usług. Nie uruchamiaj testów wykrywania/transportu bezpośrednio na działającej instalacji.

Praca nad panelem wymaga Node 22+:

```bash
npm ci
npm run build:i18n
npm run check:i18n
node node_modules/playwright-core/cli.js install chromium
.venv/bin/python tools/make_ui_fixture.py --output runtime/ui-test-fixtures.json
npm run test:ui
node tools/ui_onboarding_smoke.cjs runtime/ui-test-fixtures.json
node tools/ui_commands_smoke.cjs runtime/ui-test-fixtures.json
```

Teksty UI używają `uiT`, `uiH` i `uiText`. Tłumacz etykiety i komunikaty backendu w app/locales/ui.en.json. Nie tłumacz nazw głośników, pokoi, transkrypcji, własnego kontekstu ani identyfikatorów encji. `uiH` tłumaczy statyczny szkielet HTML przed wstawieniem zabezpieczonych danych. Po zmianie katalogu przebuduj pakiet JS. Język mowy jest niezależny od języka panelu.

Testy przeglądarkowe mają dane syntetyczne. Sprawdzają PL/EN, komputer/telefon, pustą listę i wykryte urządzenia, zablokowany storage, nieaktualny wybór głośnika oraz zmianę języka z niezapisanym formularzem. Osobny test kreatora sprawdza logowanie AI, wykrywanie i wybór, pominięcie HA, lokalne pokoje, potwierdzanie odpowiedzi każdego urządzenia, wznowienie po odświeżeniu i usuwanie starego profilu w PL/EN na komputerze/telefonie. Zmienione instrukcje konfiguracji muszą być spójne w app.js, onboarding.js, komunikatach backendu i angielskim katalogu tłumaczeń. Rzeczywiste modele testuje się osobno. Atrapy transportu nie potwierdzają zgodności firmware.

Eksportuj do nowego katalogu:

```bash
.venv/bin/python tools/build_source.py --source . --output /tmp/Spoofoogle
.venv/bin/python tools/audit_release.py /tmp/Spoofoogle
```

Eksporter dopuszcza kod, dokumentację, protokołowe dane testowe i publiczne certyfikaty CA. Pomija konfigurację, sekrety, nagrania, wagi modeli, zależności i historię git. Tworzy SOURCE_MANIFEST.json i tar.gz. Audyt uruchamiaj na eksporcie, nie działającej instalacji. Prywatne `--denylist PLIK` pozwala szukać znanych identyfikatorów bez umieszczania ich w publicznym kodzie. Taki plik pozostaje poza eksportem. Przed wysłaniem obejrzyj manifest i zawartość archiwum.

Przed publikacją sprawdź licencję i informacje o komponentach, włącz prywatne zgłaszanie podatności GitHub i uruchom testy. Publiczne CI nie ma prawdziwego HA ani głośników. Oddzielaj wyniki testów sprzętowych/firmware od automatycznych. Nie dołączaj raportów prywatnej instalacji do źródeł.
