# Praca nad kodem i czysta paczka

Użyj Pythona 3.12+ i venv. `.venv/bin/python tools/run_tests.py` eksportuje do katalogu tymczasowego dozwolone źródła, izoluje HOME i blokuje połączenia zewnętrzne, surowe gniazda oraz zmiany usług. Nie uruchamiaj testów wykrywania/transportu bezpośrednio na działającej instalacji.

Praca nad panelem wymaga Node 22+:

```bash
npm ci
npm run build:i18n
npm run check:i18n
.venv/bin/python tools/check_backend_i18n.py
.venv/bin/python tools/check_docs.py
node node_modules/playwright-core/cli.js install chromium
.venv/bin/python tools/make_ui_fixture.py --output runtime/ui-test-fixtures.json
npm run test:ui
node tools/ui_onboarding_smoke.cjs runtime/ui-test-fixtures.json
node tools/ui_commands_smoke.cjs runtime/ui-test-fixtures.json
node tools/ui_deepseek_smoke.cjs runtime/ui-test-fixtures.json
node tools/ui_instructions_smoke.cjs runtime/ui-test-fixtures.json
node tools/ui_updates_smoke.cjs runtime/ui-test-fixtures.json
node tools/ui_room_ha_smoke.cjs runtime/ui-test-fixtures.json
node tools/ui_i18n_audit.cjs runtime/ui-test-fixtures.json
```

Teksty UI używają `uiT`, `uiH` i `uiText`. Tłumacz etykiety i komunikaty backendu w app/locales/ui.en.json. Nie tłumacz nazw głośników, pokoi, transkrypcji, własnego kontekstu ani identyfikatorów encji. `uiH` tłumaczy statyczny szkielet HTML przed wstawieniem zabezpieczonych danych. Po zmianie katalogu przebuduj pakiet JS. Język mowy jest niezależny od języka panelu.

Testy przeglądarkowe mają dane syntetyczne. Sprawdzają PL/EN, komputer/telefon, pustą listę i wykryte urządzenia, zablokowany storage, nieaktualny wybór głośnika oraz zmianę języka z niezapisanym formularzem. Osobny test kreatora sprawdza logowanie AI, wykrywanie i wybór, pominięcie HA, lokalne pokoje, potwierdzanie odpowiedzi każdego urządzenia, wznowienie po odświeżeniu i usuwanie starego profilu w PL/EN na komputerze/telefonie. Zmienione instrukcje konfiguracji muszą być spójne w app.js, onboarding.js, komunikatach backendu i angielskim katalogu tłumaczeń. Rzeczywiste modele testuje się osobno. Atrapy transportu nie potwierdzają zgodności firmware.

## Testy API i tłumaczeń

`ui_deepseek_smoke.cjs` sprawdza wybór dostawcy/modelu, osobne klucze, usuwanie klucza bez zmiany backendu, odczyt zapisanego konta, instrukcje natywnych timerów i opisy rozliczeń. `ui_i18n_audit.cjs` bada strony EN, rozwinięte sekcje i etapy kreatora oraz oznaczenie polskiej komendy jako danych profilu PL zamiast tłumaczenia jej na niewykonywalne polecenie. `check_backend_i18n.py` sprawdza literalne błędy i komunikaty stanu backendu w angielskim katalogu. Kontrole są w workflow CI; lokalna zmiana workflow nie publikuje projektu na GitHub.

Testy dostawców używają atrap/lokalnego HTTP, m.in. OpenAI HTTP 429 `credit_balance_exhausted`, DeepSeek HTTP 402, limitów zapytań, osobnych kluczy i pierwszeństwa niepotwierdzonej akcji. Sprawdzaj brak automatycznych ponowień, powtórzeń akcji i zmiany dostawcy po wysłaniu polecenia. Metryki zawierają wyłącznie bezpieczne kategorie/status/kody, nigdy surowe wyjątki SDK ani klucze. Dane salda dotyczą konta i mają cache w pamięci; ostatnie błędy są prywatnymi danymi runtime.

Backend/model AI są wspólne, effort/styl mają zakres głośnika. Sprawdzaj zachowanie dawnych modeli Codexa do jawnego zapisu wspólnego modelu oraz odczyt przez proces/sesję przy kolejnym pytaniu. public_state i UI muszą być spójne po usunięciu klucza aktywnego API: bez samoczynnego przełączenia na Codex.

Eksportuj do nowego katalogu:

```bash
.venv/bin/python tools/build_source.py --source . --output /tmp/Spoofoogle
.venv/bin/python tools/audit_release.py /tmp/Spoofoogle
```

Eksporter dopuszcza kod, dokumentację, protokołowe dane testowe i publiczne certyfikaty CA. Pomija konfigurację, sekrety, nagrania, wagi modeli, zależności i historię git. Tworzy SOURCE_MANIFEST.json i tar.gz. Audyt uruchamiaj na eksporcie, nie działającej instalacji. Prywatne `--denylist PLIK` pozwala szukać znanych identyfikatorów bez umieszczania ich w publicznym kodzie. Taki plik pozostaje poza eksportem. Przed wysłaniem obejrzyj manifest i zawartość archiwum.

Przed publikacją sprawdź licencję i informacje o komponentach, włącz prywatne zgłaszanie podatności GitHub i uruchom testy. Publiczne CI nie ma prawdziwego HA ani głośników. Oddzielaj wyniki testów sprzętowych/firmware od automatycznych. Nie dołączaj raportów prywatnej instalacji do źródeł.

Paczki aktualizacji publikuj przez przetestowany proces ze szkicem opisany w [instrukcji aktualizacji](updates.md). Wersje plików przygotuj przez `tools/prepare_release.py`; nie publikuj ręcznie niekompletnego wydania.

## Regresje konfiguracji i odzyskiwania

Izolowane testy obejmują dziedziczenie ustawień wspólnych/głośnika, odrzucanie niezgodnych nadpisań głosu przed zapisem, przywracanie częściowego zapisu i nieudanego odczytu kontrolnego oraz wznowienie przerwanej transakcji. Trwale zatwierdzony zapis musi pozostać poprawny, gdy nie powiedzie się sprzątanie pliku transakcji lub pomocniczy dziennik zmian.

Testy aktualizatora obejmują nowe dane użytkownika, dokładne odtworzenie zmienionych celów dowiązań, zastąpienie dowiązania plikiem/katalogiem, zastąpienie pliku katalogiem, niebezpieczne dowiązania nadrzędne i powtarzanie odzyskiwania. Przesunięte dane zachowuj jako osobne prywatne obiekty; nie przechodź przez zachowane dowiązania i nie uznawaj plików użytkownika za kod. Sprawdzenie właściciela usług musi akceptować ponowną instalację panelu/menedżera/aktualizatora/odzyskiwania w tym samym projekcie i odrzucać inny projekt. Timery mają testy anulowania wszystkich przy pustej bazie i zachowania operacji natywnych; komunikaty limitu czasu korzystają z języka odpowiedzi bez powtarzania poleceń.

Katalogi JSON komend, instrukcji i pomocniczego słownictwa HA są kodem zarządzanym; nadpisania użytkownika i pliki migracji/transakcji nim nie są. Nowe pliki fabryczne uwzględniaj w eksporterze, liście aktualizatora i identyfikatorze wersji procesu, jeśli dotyczy. `speech_pipeline.py` to wewnętrzny moduł routingu głosu; aplikację uruchamiaj przez zarządzane usługi/panel.

Katalogi komend lokalnych obejmują PL/EN/DE/FR/ES/IT/NL. `test_multilingual_local_commands.py` sprawdza liczebniki, nazwane timery z czasem złożonym, czynności, zapis słownictwa i istniejące nadpisania. `ui_commands_smoke.cjs` wyświetla rzeczywiste katalogi w obu językach panelu na komputerze i telefonie. Tłumaczenia odpowiedzi synchronizacji są osobno w `app/assets/ha_intents/ha_sync.json` i zależą od Pipera. Muzyka zachowuje własne zestawy PL/EN/DE/FR/ES/IT/NL oraz EN jako zestaw zapasowy w trybie automatycznym.
