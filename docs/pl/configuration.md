# Konfiguracja

Zacznij od [kreatora pierwszej konfiguracji](first-run.md). Kreator i zwykłe zakładki używają tej samej zapisanej konfiguracji. **Konfiguracja początkowa** jest na górnej belce; ponowne przejście zachowuje dane logowania, pokoje i OAuth urządzeń oraz wymaga nowych potwierdzeń odpowiedzi głosowych.

## Sekcje panelu i zakres ustawień

| Miejsce | Ustawienia i zakres |
| --- | --- |
| **Asystent AI → Połączenia** | Dostawca i model AI dla całego domu, saldo/limity konta i wspólne połączenie HA MCP |
| **Asystent AI → Odpowiedzi** | Effort i styl odpowiedzi: domyślne dla głośników lub osobne dla urządzenia |
| **Asystent AI → Kontekst** | Wspólne instrukcje domu oraz dodatkowy kontekst głośnika |
| **Mowa i pokoje → Głos** | Whisper, Piper, języki rozpoznawania/odpowiedzi i nasłuch: domyślne lub dla urządzenia |
| **Mowa i pokoje → Komendy** | Frazy lokalne, jednostki czasu, liczebniki i aliasy muzyki: domyślne lub dla urządzenia |
| **Mowa i pokoje → Pokoje** | Wspólne pokoje lokalne, nazwy głośników i jawne mapowania HA |
| **Ustawienia** | Sieć, wspólny wybór odpowiadającego głośnika, lokalne HA i retencja transkrypcji |
| **Timery / Diagnostyka** | Zdarzenia wszystkich głośników lub wybranego urządzenia |

Etykiety określają ustawienia wspólne, domyślne i nadpisania urządzenia. Selektor głośnika jest ukryty w globalnych połączeniach i pokojach. Odświeżanie w tle aktualizuje dane, zachowując edycję, rozwinięte szczegóły, fokus i zaznaczony tekst. Panel ma jeden ciemny motyw. PL/EN jest preferencją przeglądarki, niezależną od języka mowy.

## Połączenia AI i modele

W **Asystent AI → Połączenia** wybierz **Codex CLI**, **OpenAI API** lub **DeepSeek API**, tam wybierz model i zapisz. Ten wybór dotyczy wszystkich głośników; rozmowy i kontekst pozostają osobne. Sama zmiana selektora nie aktywuje niezapisanego wyboru.

| Dostawca | Konfiguracja | Informacje o koncie |
| --- | --- | --- |
| Codex CLI, domyślny po instalacji | Zaloguj własne obsługiwane konto ChatGPT i odśwież listę dostępnych modeli | Okna limitów, terminy odnowienia i dzienne dane tokenów, jeśli obsługuje je zainstalowany CLI |
| OpenAI API, eksperymentalny | Wpisz klucz OpenAI API, odśwież modele, wybierz model i zapisz | Link do rozliczeń OpenAI; zwykły klucz projektu nie udostępnia tu salda kredytów |
| DeepSeek API, eksperymentalny | Wpisz osobny klucz DeepSeek, odśwież modele, wybierz model i zapisz | Saldo i waluta zwrócone przez DeepSeek |

Codex korzysta z istniejącego CLI lub przypiętej oficjalnej paczki instalatora po sprawdzeniu SHA-256. **Domyślny model Codexa** korzysta z konfiguracji CLI. Zapis wspólnego modelu ma pierwszeństwo przed dawnymi ustawieniami modelu poszczególnych głośników; aktualizacja zachowuje stare wybory do zapisania wspólnego modelu. Przegląd odczytuje rzeczywistą konfigurację.

OpenAI i DeepSeek zachowują osobne klucze i wybory modeli. Puste pole klucza zachowuje zapisany klucz; przeglądarka nie otrzymuje jego wartości. **Usuń klucz API** usuwa tylko lokalnie zapisany klucz danego dostawcy, zachowując backend i model. Bez zapisanego klucza przycisk jest nieaktywny. Po usunięciu klucza aktywnego API dodaj nowy lub samodzielnie wybierz inny backend. Klucz ze środowiska zmienia się na serwerze. Usunięcie go z panelu nie unieważnia klucza u dostawcy.

Lista modeli i test dostępu korzystają z wybranego dostawcy/klucza. Udany test potwierdza dostęp do modelu i opcjonalnie narzędzi MCP, a nie środki ani słyszalną odpowiedź. **Połączono** odzwierciedla ostatni test albo logowanie Codexa; znany błąd API jest pokazywany osobno. Samo logowanie Codexa nie jest testem odpowiedzi. API jest rozliczane oddzielnie od ChatGPT. Wykonaj próbę głosową na własnym urządzeniu; testy adapterów nie potwierdzają zgodności fizycznych głośników z backendami API.

### Parametry odpowiedzi

Effort i styl pozostają w **Odpowiedziach**, z wartościami domyślnymi lub nadpisaniem głośnika. OpenAI używa wybranego effortu. DeepSeek mapuje Niski na wyłączenie rozumowania (`none`), Średni na `low`, Wysoki na `high`. Wyższy effort może zwiększyć opóźnienie. Obsługiwane lokalne komendy HA/timerów są wykonywane przed AI; nieudane lub niepotwierdzone akcje domowe nie są automatycznie powtarzane ani przenoszone do innego dostawcy.

## DeepSeek API

Utwórz własny klucz w [DeepSeek Platform](https://platform.deepseek.com/), wybierz **DeepSeek API**, odśwież modele i zapisz. Początkowy model to `deepseek-flash`; dostępność dla konta sprawdzaj przez zwróconą listę. Adapter używa [Responses API](https://api-docs.deepseek.com/guides/responses_api/) pod `https://api.deepseek.com`, z lokalnym wykonywaniem narzędzi HA MCP. Wyszukiwanie WWW DeepSeek nie jest włączone w tej integracji. Opcja wyszukiwania OpenAI dotyczy tylko OpenAI.

## Saldo, limity i błędy API

Przycisk **Odśwież saldo / limity** odczytuje zapisane konto wybranego dostawcy, z cache 60 sekund. Nie wysyła pytania AI ani akcji HA i nie korzysta z niezapisanego szkicu klucza.

- **DeepSeek:** dostępne saldo, waluta i informacja o dostępności środków. Ten endpoint nie zwraca kosztów dziennych ani tygodniowych.
- **Codex CLI:** rzeczywiste długości okien limitów i terminy odnowienia, zwykle pięć godzin i tydzień. Krótsze okno nie jest nazywane limitem dziennym. Gdy CLI to obsługuje, panel pokazuje tokeny dziś i z ostatnich siedmiu dni, według UTC. Dane obejmują inne sesje tego samego konta. Starszy CLI może udostępniać limity bez statystyk tokenów.
- **OpenAI:** link do panelu rozliczeń. Organizacyjne Costs/Usage wymaga osobnego klucza administracyjnego; Spoofoogle o niego nie prosi i nie zapisuje go do tej funkcji.

Aktywność i Diagnostyka rozróżniają **Brak środków API**, **Limit wydatków**, **Środki / limit API**, **Limit zapytań**, odrzucony klucz, niedostępny model, przekroczenie czasu i awarię dostawcy. Odpowiednie komunikaty głosowe są w PL/EN. Znany błąd wpływa na stan połączenia; zmiana klucza unieważnia ten status, a udana odpowiedź głosowego API go usuwa. Test dostępu do modelu nie usuwa błędu salda. Starszy wpis bez kodu pozostaje ogólnym błędem API. Po wysłaniu akcji HA pierwszeństwo ma brak potwierdzenia jej wykonania: przed ponowieniem sprawdź stan urządzenia. [Rozwiązywanie problemów](troubleshooting.md#środki-api-i-limity-zapytań).

## Home Assistant

HA jest opcjonalny dla wszystkich trzech backendów. Bez niego przygotuj głośnik z wyborem **Na razie bez Home Assistant**, do rozmów i natywnych timerów. Każde urządzenie nadal wymaga sparowania w Google Home, własnego bootstrap/OAuth i słyszalnego testu.

Wspólny formularz MCP jest w **Asystent AI → Połączenia**. Używaj jednego zgodnego [serwera ha-mcp](https://github.com/homeassistant-ai/ha-mcp) z interfejsem `ha_*` opisanym w [README](../../README.pl.md#wymagania). Wbudowana integracja MCP w HA nie jest jego bezpośrednim zamiennikiem. Pomoc **Skąd wziąć adres HA-MCP?** opisuje oba warianty:

| Instalacja HA-MCP | Skąd pobrać pełny endpoint |
| --- | --- |
| Integracja HA-MCP Server wewnątrz HA | Ustawienia → Urządzenia i usługi → HA-MCP → Konfiguruj; włącz Sieć lokalna, zatwierdź, otwórz ponownie i skopiuj lokalny URL direct access, zwykle port 9584 |
| Aplikacja/dodatek Home Assistant MCP Server | Ustawienia → Aplikacje/Dodatki → Home Assistant MCP Server → uruchom → Logi; skopiuj pełny MCP Server URL, zwykle port 9583 |

Wklej cały URL z tajną ścieżką. Typowy wariant z tajnym URL pozostawia Bearer pusty; inny zgodny serwer może wymagać tokenu. Adres panelu HA ani sam host/port nie są endpointem. Puste pole zapisanego URL zachowuje adres; zmiana adresu bez tokenu usuwa stary token. Zapisz i sprawdź dostęp: **Połączono** pojawia się po udanym teście bieżącego połączenia. Zmiana danych unieważnia test. Po zmianie MCP uruchom ponownie obsługę działających głośników.

To samo połączenie służy lokalnemu HA, Codex CLI i obu adapterom API. Po udanym teście MCP **Preferuj lokalne Home Assistant** włącza się, jeśli nie zapisano wcześniej wyboru; jawne wyłączenie jest zachowane. Bez potwierdzonego połączenia nie włącza się automatycznie. Udostępnij wybrane encje Assistowi dla natywnej ścieżki lokalnej; to nie ogranicza wszystkich narzędzi MCP. [Pełna instrukcja HA](first-run.md#połączenie-z-home-assistant).

## Głośniki, nazwy, pokoje i firmware

Wykrywanie odczytuje ogłoszenia mDNS Google Cast i początkowo nazwę podaną przez głośnik. Nie wymaga HA. Tożsamość weryfikuje UUID/MAC; sama nazwa lub IP nie wystarcza. Skan jest świeży przez pięć minut. Przygotowanie może ponowić wykrywanie nieprzygotowanego urządzenia. Reset fabryczny może zmienić UUID: wybierz aktualny wpis i usuń nieaktywny stary profil.

| Element | Działanie |
| --- | --- |
| Nazwa w Spoofoogle | Edytowalna etykieta lokalna; nie zmienia Google Home/HA ani tożsamości |
| Pokój lokalny | Stały lokalny ID, dostępny bez HA; zmiana nazwy zachowuje przypisania |
| Pokój HA | Stabilne ID obszaru/urządzenia z HA, dopasowanie przez UUID Cast głośnika |
| Mapowanie do HA | Jawne; nazwy nie są automatycznie dopasowywane, a samo mapowanie nie przenosi wszystkich głośników |
| Firmware/kompilacja | Odczytane metadane Cast z ostatniego skanu, zachowane w cache; brak danych oznacza nieudany odczyt |

Przypisanie HA wymaga wykrycia głośnika przez Google Cast w HA. Wyłącz obsługę przed zmianą pokoju lub trybu HA, zastosuj przypisanie do każdego wybranego urządzenia i sprawdź zapis. Późniejsze dodanie HA nie wymaga reinstalacji. Informacja o firmware pokazuje wersję; nie pobiera, nie wgrywa ani nie aktualizuje firmware.

Wykonaj [sekwencję przygotowania](first-run.md#5-przygotuj-i-sprawdź-każdy-głośnik): wspólny TLS jest automatyczny, a okno pobierania urządzenia trwa do pięciu minut. Po restarcie wskazanego głośnika zadaj pytanie podczas odliczania. Jeśli Gen1 nadal nie wysyła żądania OAuth, możesz spróbować zmienić jego głośność w Google Home przy otwartym przechwytywaniu i ponowić pytanie. To wskazówka przy brakujących danych bootstrap/OAuth Gen1, a nie etap certyfikatów TLS ani wymóg każdego głośnika. Potwierdź wyłącznie faktycznie słyszalną, poprawną odpowiedź.

Udany test konfiguracji jest dowodem historycznym. Sam proces menedżera albo pliki TLS nie potwierdzają bieżącej gotowości głosu. Po restarcie głośnik może czekać na nowe pytanie/połączenie głosowe. Pomocnicze zdarzenia `play.googleapis.com`/`www.googleapis.com` pozostają diagnostyczne, gdy natywna mowa działa; odrzucenie połączenia głosowego S3 wpływa na gotowość.

## Mowa i lokalne komendy

Sekcja **Głos** oddziela język/model rozpoznawania Whisper od języka odpowiedzi/głosu Piper. Pobierz i sprawdź model przed zapisaniem wyboru. Samo pobranie nie przełącza modelu. Automatyczne rozpoznawanie może pomylić język krótkiej komendy. Zaawansowane podpowiedzi Whispera kierują słownictwem, a nie zastępują transkrypcji.

Zapisany język Whispera wybiera profil komend: PL ma domyślne polskie frazy, EN/auto/inne języki angielskie. Język UI nie tłumaczy własnych fraz, jednostek, aliasów pokojów ani kontekstu domu. Angielski panel z polskim rozpoznawaniem celowo pokazuje polskie przykłady mówienia, z oznaczeniem języka rozpoznawania. Inne komendy wybiera się w ustawieniach Whispera/profilu. [Edytowalne frazy, jednostki i liczebniki](voice-commands.md).

### Odświeżanie urządzeń Home Assistant głosem

Domyślne frazy synchronizacji i statusu PL/EN zależą od profilu Whispera. „Zsynchronizuj urządzenia” odświeża wspólne metadane encji/urządzeń/pokojów, a nie bieżące stany, parowanie sprzętu ani integracje HA. Po krótkim potwierdzeniu praca może trwać w tle; zadanie ma budżet 30 sekund. Równoległe żądania współdzielą zadanie, a szybkie powtórzenie używa jego wyniku. Nieudana synchronizacja zachowuje stary katalog. Dla nowych encji sprawdź udostępnienie Assistowi. [Działanie komend](voice-commands.md).

## Timery natywne

Timer należy do głośnika; dla niezależnych timerów używaj nazw. Ustawianie, odczyt, anulowanie i zatrzymanie wykonuj głosem przy właścicielu. Wyłączenie timera innego głośnika nie jest zaimplementowane. Niepotwierdzone wyłączenie pozostaje niepotwierdzone.

Do testu dzwonka wybierz głośnik w **Timerach** i wykonaj pokazaną komendę na pięć sekund. Przykład korzysta z zapisanych fraz i jednostki sekund. Zatrzymaj dzwonek pokazaną frazą. Natywne operacje wymagają rozmowy głosowej; nie ma testu jednym kliknięciem ani ustawiania natywnego timera z panelu. Dawny trzysekundowy test lokalny/Cast jest widoczny tylko dla starszego transportu. Nie włączamy zastępczego dzwonka Cast. [Problemy z timerami](troubleshooting.md#test-dzwonka-timera).

## Wybór odpowiadającego głośnika i transkrypcje

Wspólny tryb arbitrażu jest w **Ustawienia → Który głośnik odpowiada?**, a szczegółowe porównania w **Diagnostyce**. To reguła dla domu, nie pojedynczego profilu. Wydanie nie zmienia istniejącego trybu ani nie gwarantuje wygranej najbliższego mikrofonu. Porównuj prawdziwe wypowiedzi w sąsiednich pokojach: wzmocnienie, akustyka i czas zgłoszeń się różnią.

Świeża instalacja włącza transkrypcje z **retencją sześciu godzin**; nagrania są wyłączone. Zapis i retencję zmienisz w **Ustawieniach**. Aktualizacja zachowuje wybory prywatności. [Przepływ danych i klucze](privacy.md).
