# Aktualizacje i bezpieczeństwo danych

Na ekranie **Aktualizacje**, pod Ustawieniami w menu bocznym, sprawdzisz wydania GitHub Releases i samodzielnie zlecisz instalację nowszej wersji. Sprawdzanie niczego nie instaluje. Wersje testowe są opcjonalne; dla instalacji alfa pole jest początkowo zaznaczone. Aktualizator nie pobiera najnowszego commita z main.


Można aktualizować świeżą instalację bez skonfigurowanych głośników i kont. Brakująca konfiguracja pozostaje nieutworzona, a kreator pierwszego uruchomienia nadal wymaga przejścia. Aktualizator nie wprowadza danych demonstracyjnych ani nie oznacza konfiguracji jako zakończonej.

## Jednorazowe przygotowanie

Nowa instalacja rejestruje aktualizator podczas zwykłej instalacji. W istniejącej instalacji najpierw potrzebny jest nowy kod, a potem właściciel uruchamia jednorazowo w katalogu projektu:

```bash
sudo .venv/bin/python linux/install_generic.py --component manager
```

Polecenie aktualizuje jednostki systemd tej instalacji i ograniczoną regułę Polkit, zapisuje wykaz zainstalowanych plików oraz restartuje obsługę głośników i panel. Nie wymaga ponownego parowania. Aktualizator działa jako właściciel projektu, nigdy jako root. Panel nie może przekazać dowolnego polecenia, repozytorium ani adresu pobierania.

## Co jest kodem, a co danymi użytkownika?

`VERSION` określa wersję wydania, a `SOURCE_MANIFEST.json` zawiera wykaz publicznych plików źródłowych. Osobny lokalny wykaz `runtime/updates/installed.json` zapisuje dokładną zawartość zainstalowanego kodu. Tylko pliki należące do wydania mogą zostać nadpisane lub usunięte.

Ustawienia `app/*.json` poza publicznym katalogiem Pipera, wygenerowane klucze i łańcuchy TLS, bootstrap/OAuth, przypisania pokoi, profile, hasło panelu i pozostałe pliki użytkownika w `app` oraz `runtime` pozostają na miejscu i trafiają do lokalnej kopii. Modele i logi projektu poza tymi katalogami pozostają bez zmian i nie są kopiowane przy każdej aktualizacji. Zewnętrzne katalogi kont, w tym logowanie Codexa, nie są zmieniane. Dowiązania są zapisywane jako dowiązania, bez kopiowania zawartości spoza instalacji.

Lokalne zmiany kodu blokują aktualizację, zamiast zostać nadpisane. Wydanie nie może przejąć istniejącego pliku użytkownika. Nie edytuj wykazu własności, aby ominąć te zabezpieczenia.

## Przebieg aktualizacji

1. Pobranie metadanych, archiwum i sum SHA-256 z tego repozytorium przez HTTPS. Kontrola ścieżek, manifestu, wersji i zgodności.
2. Przygotowanie osobnego środowiska Pythona oraz sprawdzenie zależności i importów, gdy głośniki jeszcze działają. Kontrola wolnego miejsca przed przerwą.
3. Zapis dziennika odzyskiwania, zatrzymanie aktywnych usług aplikacji i prywatna lokalna kopia kodu oraz danych użytkownika.
4. Podmiana wyłącznie plików wydania i przełączenie środowiska. Modele, ustawienia i tożsamości urządzeń pozostają na miejscu.
5. Uruchomienie wcześniej aktywnych usług oraz kontrola stabilności procesów i wersji panelu przez lokalny endpoint. To kontrola uruchomienia, nie fizyczny test głosowy.
6. W razie błędu przywrócenie poprzedniego kodu, środowiska i danych z kopii. Niezakończony dziennik pozwala osobnej usłudze odzyskać instalację przed startem głośników po restarcie serwera. Nieudane odzyskanie blokuje start aplikacji na niekompletnym kodzie.

Nie aktualizuj podczas rozmowy ani aktywnego timera. W trakcie przełączenia panel straci połączenie; potem połączy się ponownie lub poprosi o logowanie. Po aktualizacji sprawdź każdy głośnik.

Kopie są w `runtime/updates/backups/` i dostęp ma tylko właściciel. Zawierają sekrety: nie wysyłaj ich do zgłoszeń. Ta wersja zachowuje kopie i przygotowane środowiska, bez automatycznego kasowania. Kontroluj miejsce i zachowaj ostatnią działającą kopię przed ręcznym usuwaniem starych, zakończonych katalogów aktualizacji. Nie usuwaj katalogu trwającej transakcji ani środowiska wskazywanego przez `.venv`.

## Polecenia w terminalu

Uruchamiaj jako właściciel instalacji:

```bash
bash update.sh status
bash update.sh check
bash update.sh check --prereleases
bash update.sh install --version 0.8.1
```

Wstaw wersję zwróconą przez sprawdzanie. Instalacja korzysta z tej samej usługi co panel. Diagnostyka zależności jest w prywatnym pliku `runtime/updates/worker.log`. Stan usługi: `journalctl -u mini-update.service` i `runtime/updates/status.json`. Jeśli automatyczne odzyskanie przerwanej operacji nie powiodło się, ponowienie to `systemctl start mini-update.service`; przed kolejną aktualizacją trzeba wyjaśnić przyczynę błędu odzyskiwania.

## Zgodność i publikowanie wydań

Aktualizator obsługuje format danych 1, format usług 1 i protokół aktualizacji 1. Wydania wymagające innego formatu lub migracji są odrzucane przed instalacją. Ta wersja nie próbuje zgadywać migracji nieznanych danych. Przyszłe zmiany formatu muszą otrzymać przetestowaną migrację i możliwość cofnięcia. Pakiety systemowe, nowszy Python oraz zmiany systemd/Polkit wymagają osobnego działania administratora.

Dla autorów obowiązuje [flow gałęzi](development.md#gałęzie-i-wydania). Publikowanie wydania jest osobnym, świadomym działaniem:
1. Na gałęzi `release/WERSJA` utworzonej od `develop` uruchom `python3 -B tools/prepare_release.py --version 0.8.1`. Polecenie ujednolica `VERSION`, metadane npm i wersję zapasową panelu oraz odświeża manifest źródeł. Każde publiczne wydanie musi mieć nową wersję; nie używaj ponownie tagów.
2. Przejrzyj zmiany, testy i audyt prywatności, zapisz źródła w commicie i scal PR wydania do `main`. Następnie na zatwierdzonym commicie `main` utwórz i wyślij zgodny tag, np. `v0.8.1`. Są to działania autora, nie aktualizatora.
3. W GitHub **Actions → Publish tested release → Run workflow** wybierz `main` i wpisz istniejący tag. Uruchomienie z innej gałęzi lub tag spoza historii `origin/main` jest odrzucany. Workflow musi być już obecny na domyślnej gałęzi. Nie publikuj wcześniej wydania ręcznie.
4. Workflow ustala commit tagu i uruchamia pełne testy Python 3.12/3.13 oraz przeglądarkowe dokładnie dla tego commita. Potem buduje i audytuje eksport z listy dozwolonych plików. Niezgodność tagu i wersji zatrzymuje budowę.
5. Zadanie publikujące tworzy lub wznawia szkic według jego liczbowego ID, wysyła `spoofoogle-VERSION.tar.gz`, `release.json` i `SHA256SUMS`, pobiera każdy plik przez ID zasobu i porównuje SHA-256 wszystkich trzech plików z lokalnymi. Przed publikacją przez ID ponownie sprawdza zasoby szkicu i commit tagu. Błąd wysyłania lub kontroli pozostawia szkic; publiczne wydanie nigdy nie jest nadpisywane.
6. Wersja z przyrostkiem, np. `0.8.1-beta.1`, otrzymuje oznaczenie prerelease i wymaga włączenia tej opcji w aktualizatorze. Wydania stabilne są oferowane w kanale stabilnym.
7. Pierwsze wydanie przetestuj na osobnej instalacji Ubuntu/Debian: zachowanie konfiguracji, uruchomienie usług i rzeczywistą odpowiedź głosową. Testy automatyczne korzystają z danych syntetycznych i atrap sterowania usługami; nie potwierdzają przeprowadzenia prawdziwej aktualizacji opublikowanego wydania.

Workflow korzysta z wbudowanego `GITHUB_TOKEN` repozytorium i nie wymaga osobistego tokenu. Prawo zapisu otrzymuje wyłącznie zadanie publikujące. Warto włączyć niezmienność wydań w GitHub, aby blokować późniejsze zmiany tagu i plików. Poprawek nie dogrywaj do publicznego wydania; wydaj nową wersję.

Budowanie i audyt lokalnie, bez publikacji:

```bash
python3 -B tools/build_release.py --version 0.8.1 --output /tmp/spoofoogle-release
python3 -B tools/audit_release.py /tmp/spoofoogle-release/spoofoogle-0.8.1
```

Sumy kontrolne wykrywają uszkodzone lub niespójne pliki. Nie są niezależnym podpisem autora: zaufanie opiera się na HTTPS i kontroli nad repozytorium oraz wydaniem GitHub.

## Dane utworzone przez nieudane wydanie

Podczas aktualizacji ??dania POST zmieniaj?ce konfiguracj? s? blokowane; logowanie, wylogowanie i odczyt stanu pozostaj? dost?pne. Przy wycofaniu kopia okre?la, kt?re pliki danych i dowi?zania istnia?y wcze?niej. Nowe pliki nieb?d?ce kodem zarz?dzanym przez manifest w `app`/`runtime` s? przenoszone z bie??cej konfiguracji do `rollback-new-data/` wewn?trz prywatnej kopii tej aktualizacji. Ich pierwotne ?cie?ki zapisuje `quarantine.json`. Zawarto?? pozostaje zachowana, r?wnie? gdy plik powsta? niezale?nie od aktualizacji. Kod jest obs?ugiwany osobno. Wcze?niejsze pliki u?ytkownika i dowi?zania s? przywracane z kopii; modele i zewn?trzne cele dowi?za? nie s? odczytywane przy przenoszeniu. Przed r?cznym odzyskaniem plik?w do starszej wersji sprawd? ich zgodno??.

Instalator mened?era rozpoznaje w?asne us?ugi aktualizacji i odzyskiwania oraz us?ugi aplikacji. Mo?na ponownie wykona? opisane polecenie przygotowania w tej samej instalacji. Us?ugi nale??ce do innej instalacji nadal s? odrzucane.


Odzyskiwanie odtwarza dok?adny pierwotny cel dowi?zania, r?wnie? gdy nieudana wersja zast?pi?a dowi?zanie zwyk?ym plikiem lub katalogiem. Zast?pione obiekty r?wnie? pozostaj? w kopii. Ka?dy zachowany obiekt otrzymuje osobny prywatny podkatalog, aby zachowane dowi?zanie nie przekierowa?o zapisu przy kolejnym odzyskiwaniu. Pierwotne ?cie?ki wskazuje quarantine.json.


### Ponowienie nieudanej publikacji szkicu

Szkic odczytujemy przez ID wydania i plików, nie przez endpoint opublikowanego wydania po tagu. Po poprawce narzędzia publikacji scal sprawdzony PR do `main` i wybierz **nowe Run workflow** z `main`, z tym samym istniejącym tagiem. Opcja **Re-run failed jobs** starego przebiegu korzysta ze starego commita workflow. Narzędzie publikacji i jego osobne testy są przypięte do nowego commita uruchomienia (`github.sha`); testy aplikacji, budowanie i publikowane źródła nadal są przypięte do istniejącego commita tagu. Pozwala to naprawić publikację bez przesuwania tagu, zmieniania zatwierdzonej paczki ani nadpisywania publicznego wydania. Prawo zapisu tokenu workflow nadal otrzymuje wyłącznie zadanie publikujące.

Jeśli szkic zostanie ręcznie opublikowany podczas działania zadania, kolejna próba zatrzyma się zamiast go nadpisywać. Zmiana ID/metadanych plików albo przesunięcie tagu również blokuje publikację. Błędy CLI pokazują operację i dostępny status HTTP bez wypisywania surowych danych mogących zawierać poświadczenia.
