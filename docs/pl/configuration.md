# Konfiguracja

Po nowej instalacji zacznij od [kreatora pierwszej konfiguracji](first-run.md). Te same zapisane ustawienia zmienisz później w zwykłych zakładkach panelu; ponowne przejście kreatora jest opcjonalne.

## AI i opcjonalne Home Assistant

Domyślny backend to **Codex CLI** z własnym logowaniem ChatGPT. Instalator zachowuje obecny CLI lub pobiera przypiętą oficjalną paczkę po sprawdzeniu SHA-256. Zaloguj się w **AI → Codex CLI**. Paczka nie zawiera danych logowania.

**OpenAI API jest alternatywą eksperymentalną.** Zapisz klucz, wybierz dostępny model i użyj testu połączenia w panelu. Jeśli HA jest skonfigurowane, test sprawdza też dostęp i narzędzia MCP; bez HA sprawdza połączenie z AI. Testy adaptera nie potwierdzają działania fizycznego głośnika, salda konta ani przyszłych kosztów. API jest rozliczane oddzielnie od ChatGPT.

HA jest opcjonalne dla obu backendów. Bez niego przygotuj głośnik z wyborem **Na razie bez Home Assistant** do rozmów i natywnych timerów. Lokalne pokoje i nazwy wyświetlane są dostępne bez HA. Każde urządzenie nadal wymaga sparowania w Google Home, własnego przygotowania bootstrap/OAuth oraz słyszalnego testu głosowego.

Do HA służy wspólny formularz **AI → Połączenie z Home Assistant**. Zapisz pełny adres zgodnego serwera HTTP MCP, razem z tajną ścieżką, jeśli występuje, i sprawdź połączenie. Standardowy dodatek/aplikacja ha-mcp używa tajnej ścieżki URL i zwykle nie wymaga tokenu Bearer; inny serwer HTTP może go wymagać. Adres panelu HA nie jest adresem MCP. Formularz konfiguruje lokalnego klienta i Codex CLI użytkownika usługi; Codex nie wymaga klucza OpenAI API. [Instrukcja HA](first-run.md#połączenie-z-home-assistant) opisuje Cast, udostępnianie encji Assistowi i wymagany interfejs `ha_*`.

Aby później podłączyć HA do samodzielnego głośnika, wyłącz jego obsługę, przypisz rzeczywisty pokój HA i uruchom ponownie. Zapis pokoju HA przełącza urządzenie na tryb HA. **Ustawienia → Preferuj lokalne Home Assistant** wybiera najpierw natywny Assist dla obsługiwanych poleceń domowych; tryb bez HA z niego nie korzysta.

## Głośniki, nazwy i pokoje

W zakładce **Głośniki** skanujesz, przygotowujesz, testujesz, włączasz/wyłączasz obsługę i usuwasz nieaktywny profil. Przy przygotowaniu wykonaj [sekwencję pobierania i testu z oknem pięciu minut](first-run.md#5-przygotuj-i-sprawdź-każdy-głośnik), w tym zmianę **głośności tego głośnika w aplikacji Google Home** po restarcie. Generowanie TLS odbywa się automatycznie; nie przygotowujesz ręcznie certyfikatu dla każdego urządzenia.

Wykrywanie korzysta z lokalnych ogłoszeń mDNS Google Cast, a nie z HA. Początkowa nazwa pochodzi z głośnika. Tożsamość jest sprawdzana przez UUID/MAC. Wynik skanu jest świeży przez pięć minut; przygotowanie automatycznie próbuje ponownie wykryć nieprzygotowane urządzenie, gdy wcześniejszy wynik nie jest już użyteczny. Reset fabryczny może utworzyć nowy UUID, więc wybierz aktualny wpis.

| Element | Źródło i działanie |
| --- | --- |
| Tożsamość głośnika | UUID Cast ze sprawdzeniem LAN/MAC; sama zgodność nazwy lub IP nie wystarcza |
| Nazwa wyświetlana | Początkowo Cast; edytowalna etykieta Spoofoogle nie zmienia nazwy w Google Home ani HA |
| Pokój lokalny | Tworzony w **Mowa i pokoje**, ma stałe lokalne ID i działa bez HA |
| Pokój HA | Odczytywany z HA po dopasowaniu UUID Cast, zapisywany ze stałymi ID pokoju/urządzenia HA |
| Mapowanie HA | Jawnie zmapuj pokój lokalny, potem zastosuj przypisanie do każdego głośnika; nazwy nie są dopasowywane automatycznie |

Zmiana nazwy lokalnego pokoju zachowuje ID i istniejące przypisania. Mapowanie nie zmienia nazwy pokoju w HA. Zapis pokoju HA dla głośnika wymaga potwierdzenia odczytem; przed zmianą przypisania HA lub trybu HA wyłącz obsługę danego urządzenia. Bez Google Cast w HA przygotowanie głosu w trybie samodzielnym działa; integracja jest potrzebna do powiązania z HA.

**Wszystkie głośniki** wybierają wspólne wartości w zwykłych zakładkach ustawień; konkretne urządzenie może mieć nadpisania. Kreator ma własną listę wybranych urządzeń i nie pokazuje globalnego selektora głośnika. Obie drogi zapisują tę samą konfigurację.

## Odczytywanie statusu

Karta przygotowania pokazuje jeden status, bieżącą instrukcję i działania dostępne w danym etapie. **Szczegóły i diagnostyka** zawierają TLS, własne dane OAuth/bootstrap urządzenia, publiczną konfigurację oraz zdarzenia transportu.

Potwierdzony test konfiguracji jest dowodem wcześniejszego działania. **Aktywny** zależy od bieżącej gotowości głosu; po restarcie usługi lub serwera skonfigurowany głośnik może czekać na nowe połączenie lub pytanie. Sam działający proces i gotowe pliki nie potwierdzają aktualnej możliwości odpowiedzi. Nie potwierdzaj słyszalnej odpowiedzi tylko dlatego, że serwer zgłasza jej wysłanie.

Natywne odpowiedzi głosowe nie wymagają poprawnego logowania `play.googleapis.com`. Problemy usług pomocniczych są diagnostyką; odrzucenie połączenia S3 wpływa na gotowość głosu. Nie zastępuj działających certyfikatów S3 tylko po to, aby usunąć pomocnicze zdarzenie.

## Transkrypcje

Po świeżej instalacji transkrypcje w panelu są włączone z **retencją 24 godzin**. Wyłączysz zapis lub zmienisz retencję w **Ustawieniach**. Nagrywanie dźwięku pozostaje domyślnie wyłączone. Ponowne uruchomienie instalatora zachowuje Twoje wybory prywatności. Więcej: [prywatność i przepływ danych](privacy.md).

## Mowa

**Mowa i pokoje** rozdziela język rozpoznawania, odpowiedzi i panelu. Pobierz model Whispera przed wybraniem. `tiny/base` potrzebują mniej pamięci; większe modele mogą poprawić rozpoznawanie kosztem opóźnienia. Automatyczne wykrywanie może pomylić język krótkiego polecenia. Podpowiedź Whispera jest słownikiem, nie poleceniem ani automatyczną zamianą transkrypcji.

Wybierz język odpowiedzi i pasujący głos Pipera, pobierz go, odsłuchaj próbkę w przeglądarce i zapisz. Własne nadpisania innych głośników pozostają w mocy. Zmiana języka nie tłumaczy własnych komend, aliasów pokojów ani kontekstu domu. Profile komend wynikają z zapisanego języka Whispera: PL używa polskiego, EN, auto i inne języki mają angielski wariant zapasowy. Frazy timerów, zatrzymywania dzwonka, kończenia rozmowy i synchronizacji HA dodasz lub zastąpisz w **Mowa i pokoje → Komendy lokalne**. Są zapisywane osobno dla języków rozpoznawania, we wspólnych ustawieniach lub dla głośnika. Więcej: [własne komendy i jednostki czasu](voice-commands.md). HA Assist domyślnie otrzymuje wybrany język mowy; zaawansowana polityka lokalna może go nadpisać. Reguły muzyczne mają osobny wybór języka.

Natywne timery są przypisane do głośnika. Podaj liczbę i jednostkę, np. „ustaw timer na dwie minuty”. Przy kilku timerach używaj nazw. Wyłączenie wymaga aktywnej sesji głosowej właściciela; zdalne wyłączanie timera innego głośnika nie jest zaimplementowane. Niepotwierdzone wyłączenie nie jest przedstawiane jako fizycznie wykonane. To wydanie nie włącza zastępczego dzwonka Cast.

Arbitraż ogranicza podwójne odpowiedzi, ale nie gwarantuje wygranej najbliższego mikrofonu: firmware, regulacja wzmocnienia, akustyka i czas zgłoszenia są różne. Sprawdzaj sąsiednie pokoje prawdziwymi wypowiedziami; zgłoszenia powinny zawierać odtwarzalne kroki i oczyszczoną diagnostykę.
### Odświeżanie urządzeń Home Assistant głosem

Powiedz **„zsynchronizuj urządzenia”** lub **„odśwież listę urządzeń”**, aby odświeżyć wspólny katalog nazw encji, urządzeń i pokoi w Spoofoogle. Komenda działa lokalnie. Domyślne frazy PL/EN wynikają z zapisanego profilu Whispera; własne mogą używać innych języków. Odpowiedź jest po polsku przy polskim języku odpowiedzi, w pozostałych przypadkach po angielsku.

Odświeżanie zwykle trwa sekundy, zależnie od HA i połączenia MCP. Po 1,5 sekundy głośnik może potwierdzić kontynuację w tle; zadanie ma budżet 30 sekund. Wynik sprawdzisz komendą **„status synchronizacji urządzeń”**. Równoczesne wywołania korzystają z jednego zadania, a ponowienia przez 10 sekund z ostatniego wyniku. Nieudana próba zachowuje poprzedni katalog. Zapisywane są tylko nazwy, identyfikatory i pokoje, bez bieżących stanów urządzeń.

Synchronizacja nie przeładowuje integracji HA, nie paruje sprzętu ani nie udostępnia encji Assistowi. Jeśli urządzenie działa w HA, ale nie reaguje na głos, sprawdź też jego **udostępnienie w Assist**. Zgodny serwer MCP musi obsługiwać odczyt przez WebSocket w `ha_call_service`: `get_states` oraz rejestry encji, urządzeń i pokoi.
