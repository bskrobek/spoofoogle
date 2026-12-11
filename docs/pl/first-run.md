# Kreator pierwszej konfiguracji

Kreator otwiera się po pierwszym zalogowaniu do panelu i wraca do zapisanego etapu, dopóki jawnie go nie zakończysz. Same istniejące profile głośników nie oznaczają ukończenia. Wrócisz do niego przez **Konfiguracja początkowa** w menu. Postęp jest zapisywany na serwerze, więc odświeżenie przeglądarki nie rozpoczyna konfiguracji od nowa.

## 1. Sparuj głośniki w Google Home

Dodaj każdy Google Home Mini (Gen1) lub Nest Mini (Gen2) w **aplikacji Google Home**, połącz z Wi-Fi i sprawdź, czy działają jego elementy sterowania. Telefon, głośnik i serwer Spoofoogle muszą móc komunikować się w LAN. Podczas parowania w Google Home zapewnij głośnikowi Internet.

Jeśli Spoofoogle już obsługuje urządzenia, kliknij **Wstrzymaj wszystkie głośniki**. Przed parowaniem lub resetem poczekaj na potwierdzenie zatrzymania przechwytywania. Dotyczy to tylko tego serwera; inne uruchomione instalacje sprawdź osobno. Kreator nie zmienia reguł routera. Po kliknięciu panel pokazuje zatrzymywanie, a następnie potwierdzenie wstrzymania. Przejście dalej odblokowuje przygotowanie, ale pozostawia głośniki wyłączone. Obsługę każdego uruchamia się osobno przyciskiem „Przygotuj głośnik” w etapie Testy głośników.

## 2. Połącz AI

Wybierz razem dostawcę i model: **Codex CLI** (domyślny, własne logowanie ChatGPT), **OpenAI API** lub **DeepSeek API** (osobne klucze dostawców). Odśwież listę modeli i zapisz. Adaptery API są eksperymentalne; test dostępu nie sprawdza środków ani słyszalnej odpowiedzi. Home Assistant jest opcjonalny dla wszystkich trzech. Później te same pola są w **Asystent AI → Połączenia**, a effort/styl w **Odpowiedziach**. [Konta, saldo i limity](configuration.md).

## 3. Wykryj głośniki

Kreator automatycznie uruchamia lokalny skan mDNS Google Cast. Wybierz urządzenia do przygotowania. Nazwy pochodzą z Cast, ale nie są identyfikatorami. Sprawdzenie połączenia korzysta z UUID, adresu LAN i MAC urządzenia.

Wynik skanu jest uznawany za świeży przez pięć minut. Jeśli po konfiguracji jednego urządzenia kolejny nieprzygotowany głośnik wymaga nowego wykrycia, przygotowanie automatycznie ponawia skan. Gdy nadal go nie ma, sprawdź zasilanie, Google Home i LAN, ponów skan i wybierz aktualny wpis. Po resecie fabrycznym nie wybieraj starej tożsamości.

## 4. Wybierz HA i pokoje

Do rozmów i natywnych timerów wybierz **Pomiń HA na razie**. Możesz utworzyć lokalne pokoje i nazwy wyświetlane bez Home Assistant. Taka nazwa nie zmienia nazwy głośnika w Google Home ani jego tożsamości w HA.

Możesz też skonfigurować i sprawdzić wspólne połączenie HA MCP, a następnie zmapować lokalne pokoje z obszarami HA i przypisać głośniki. Zobacz [Połączenie z Home Assistant](#połączenie-z-home-assistant). Późniejsze dodanie HA nie wymaga reinstalacji Spoofoogle.

## 5. Przygotuj i sprawdź każdy głośnik

Przygotowuj wybrane urządzenia kolejno:

1. Kliknij **Przygotuj głośnik**. Pliki TLS zostaną sprawdzone lub przygotowane automatycznie. Zgoda na jednorazowe pobranie danych jest domyślnie zaznaczona; można ją odznaczyć. Brakujące dane urządzenia nadal wymagają ich pobrania.
2. Gdy pojawi się **Rozpocznij pobranie i restart urządzenia**, kliknij przycisk **przed** odłączeniem zasilania. Poczekaj na instrukcję potwierdzającą otwarcie okna pobierania.
3. Odłącz wskazany głośnik na **10 sekund** i podłącz ponownie. Okno pobierania trwa **do 5 minut**; zamyka się wcześniej po zapisaniu wymaganych danych.
4. Powiedz **„Hey Google”** i zadaj krótkie pytanie, gdy licznik nadal odlicza. Ten etap pobiera własną konfigurację bootstrap/OAuth urządzenia; certyfikaty TLS są przygotowywane osobno.
5. Wykonuj bieżącą instrukcję. Po wysłaniu odpowiedzi kliknij **Słyszałem odpowiedź bez błędu** tylko wtedy, gdy rzeczywiście była słyszalna i poprawna. W przeciwnym razie wybierz wynik negatywny i sprawdź problem przed kontynuacją.

Karta pokazuje jeden status przygotowania i bieżącą instrukcję. **Szczegóły i diagnostyka** zawierają dane TLS, własne pliki bootstrap/OAuth urządzenia, publiczną konfigurację oraz problemy transportu. Uruchomiony proces, gotowe pliki czy HTTP 200 nie potwierdzają słyszalnej odpowiedzi.

Jeśli okno OAuth zakończy się bez żądania, ponów przygotowanie tego głośnika, uruchom pobieranie, wykonaj restart i zadaj pytanie. Pytanie zadane po zakończeniu licznika nie otwiera ponownie okna. Wystarczy restart zasilania; reset fabryczny nie jest potrzebny.

Ponowne sprawdzenie aktywnego głośnika zachowuje jego proces i wymaga nowej odpowiedzi; wcześniejsze potwierdzenie nie zalicza nowego testu. Jeśli po zatrzymaniu obsługi głośnik nie zestawi połączenia głosowego, panel pokaże wskazówkę dla komunikatu „Something went wrong” i odliczanie. Restart zasilania wykonaj w czasie aktywnego sprawdzenia. Przy wskazówce pozostają do 3 minut na ponowne połączenie, a cały test głosu trwa najwyżej 5 minut. Brak połączenia S3, brak audio i brak wysłanej odpowiedzi mają osobne komunikaty błędów; nie wymagają automatycznie nowego pobierania OAuth.

## 6. Zakończ lub konfiguruj później

Zakończenie jest dostępne po potwierdzonym teście każdego wybranego głośnika. Poza kreatorem korzystaj z tych samych ustawień:

| Ustawienie | Miejsce w panelu |
| --- | --- |
| Backend/model AI, saldo/limity i HA MCP | **Asystent AI → Połączenia** |
| Effort, styl odpowiedzi i dodatkowy kontekst | **Asystent AI → Odpowiedzi / Kontekst** |
| Przygotowanie, test, włączenie/wyłączenie i usunięcie profilu | **Głośniki** |
| Lokalne pokoje, nazwy głośników i jawne mapowania HA | **Mowa i pokoje** |
| Sieć, preferencja lokalnego HA, zapis i retencja transkrypcji | **Ustawienia** |
| Błędy transportu i szczegółowe zdarzenia | **Diagnostyka** |

Kreator i te zakładki zapisują tę samą konfigurację. Przed zmianą trybu HA lub użyciem ręcznego edytora pokoju urządzenia wyłącz obsługę; bezpośredni wybór pokoju HA i mapowania lokalne same zarządzają zatrzymaniem/wznowieniem. Zmiana lokalnej etykiety nie zastępuje identyfikatorów urządzeń.

Przy dostępnych pokojach HA wybierz pokój bezpośrednio przy głośniku; nie trzeba tworzyć ani mapować jego lokalnej kopii. Zapis aktualizuje przypisanie również w HA i potwierdza odczyt przed uznaniem operacji za zakończoną. Sekcja **Pokoje lokalne i mapowanie HA** jest domyślnie zwinięta. Pozostaje rozwinięta bez HA, przy pustej lub niedostępnej liście HA oraz gdy wybrany głośnik nadal korzysta z niemapowanego pokoju lokalnego. Dodanie HA nie zmienia automatycznie istniejących przypisań.

## Połączenie z Home Assistant

1. Dodaj w HA integrację [Google Cast](https://www.home-assistant.io/integrations/cast/), sprawdź wykrycie głośników i przypisz ich urządzenia do pomieszczeń. Integracja jest potrzebna do powiązania urządzeń i pokoi HA, a nie do samych rozmów bez HA.
2. Dla natywnej obsługi lokalnych poleceń HA [udostępnij wybrane encje Assistowi](https://www.home-assistant.io/voice_control/voice_remote_expose_devices/). Ten tor korzysta z wbudowanego agenta rozmowy Assist przez to samo MCP. Spoofoogle zapewnia Whisper i Piper; nie wymaga drugiego toru rozpoznawania i syntezy w HA. Udostępnienie encji Assistowi nie jest ograniczeniem dostępu wszystkich narzędzi MCP.
3. Zainstaluj i uruchom zgodny [Home Assistant MCP Server](https://github.com/homeassistant-ai/ha-mcp/blob/master/homeassistant-addon/DOCS.md#installation) albo wykorzystaj już działający serwer. Musi mieć narzędzia `ha_*` wymienione w [README](../../README.pl.md#wymagania); wbudowana integracja MCP w HA nie jest zamiennikiem.
4. W **Asystent AI → Połączenia** skopiuj pełny endpoint swojego HA-MCP: dla integracji HA włącz Sieć lokalna w Konfiguruj, otwórz ponownie i skopiuj URL direct access (zwykle port 9584); dla dodatku/aplikacji skopiuj **MCP Server URL** z Logów (zwykle port 9583). Zachowaj ścieżkę `/private_…`, jeśli występuje. Typowy wariant z tajnym URL pozostawia Bearer pusty. Nie wpisuj adresu panelu HA ani samego hosta/portu. Pełny tajny URL traktuj jak dane logowania. [Instrukcje endpointu](configuration.md#home-assistant).
5. Zapisz, sprawdź połączenie i odśwież pokoje. To samo połączenie służy lokalnemu HA, Codex CLI i obu adapterom API. Potwierdzone połączenie włącza **Preferuj lokalne Home Assistant** tylko wtedy, gdy nie zapisano wyboru; jawne wyłączenie jest zachowane. Zielony status MCP dotyczy aktualnie sprawdzonych danych. Po zmianie MCP uruchom ponownie obsługę działających głośników.
6. Jeśli głośniki przygotowano bez HA, otwórz **Mowa i pokoje → Pokoje**, wybierz pokój HA dla ich lokalnego pokoju i zapisz mapowanie. Menedżer zastosuje je do przypisanych głośników, wyłączy tryb bez HA po potwierdzeniu przypisania i wznowi wcześniej aktywną obsługę. Postęp i błędy są widoczne przy pokojach; poczekaj na potwierdzenie przed dalszym przygotowaniem głosu. Nie trzeba ponawiać pobierania OAuth ani parowania.

Pokoje lokalne mają własne stałe ID, a pomieszczenia i urządzenia HA zachowują swoje ID. Mapowanie nie zmienia nazw pokoi ani głośników i dotyczy tylko urządzeń przypisanych do danego lokalnego pokoju. Przypisanie głośnika do już zmapowanego pokoju uruchamia ten sam sprawdzany proces. Pozostałe pokoje i jawne preferencje lokalnego HA pozostają zachowane. Samo wspólne połączenie MCP nie włącza HA dla wszystkich głośników; robi to jawne mapowanie.

## Ponowne uruchomienie kreatora

W trakcie konfiguracji możesz klikać osiągnięte wcześniejsze etapy; dalsze wymagają sprawdzenia warunków. Po zakończeniu nawigacja etapów jest zablokowana do **Uruchom kreator ponownie**. Zwykła edycja ustawień w panelu pozostaje dostępna.

**Uruchom kreator ponownie** jest dostępne podczas konfiguracji i po jej zakończeniu. Czyści roboczy wybór głośników, decyzję o HA i potwierdzenie Google Home; wymaga też nowych potwierdzeń głosowych. Zapisane dane AI/MCP, pokoje oraz własne dane OAuth urządzeń pozostają zachowane. Nowe zapisane wybory zastępują odpowiednie ustawienia; samo otwarcie lub restart kreatora nie kasuje instalacji ani nie resetuje sprzętu.

## Reset fabryczny i stare profile

Reset fabryczny może zmienić UUID Cast mimo tego samego IP i MAC. Ponów skan i wybierz nowy wpis. Prywatne dane OAuth nie są kopiowane między tożsamościami.

Na nieaktywnym profilu wybierz **Usuń profil ze Spoofoogle** i potwierdź dokładną nazwę/adres. Operacja dotyczy tylko tej tożsamości i zachowuje prywatne archiwum w `runtime/retired_speakers/`; nie resetuje sprzętu ani nie usuwa urządzeń w Google Home/HA. Inny aktywny profil pod tym samym IP/MAC pozostaje zachowany. Danych runtime nie publikuj.
