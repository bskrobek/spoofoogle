# Konfiguracja

## AI i Home Assistant

Domyślnym backendem jest **Codex CLI z własnym logowaniem ChatGPT**. Nowa instalacja automatycznie pobiera przypięty oficjalny CLI, jeśli go brakuje, i sprawdza SHA-256 paczki. Istniejący CLI i konfiguracja konta są zachowywane. W **AI → Codex CLI** zaloguj się na własne konto.

Skonfiguruj zgodny serwer HTTP MCP o nazwie `home-assistant` w `~/.codex/config.toml` użytkownika usługi. Musi udostępniać narzędzia `ha_*` wskazane w README, w tym odkrywanie pokoi/urządzeń i `ha_get_skill_guide`. Wbudowane MCP Home Assistanta nie zastępuje tego interfejsu. Adres, token i dostęp do HA skonfiguruj według dokumentacji swojego serwera MCP. Poza zaufaną siecią używaj HTTPS. Nie kopiuj cudzego auth.json.

**OpenAI API jest opcjonalnym backendem eksperymentalnym.** Adapter ma testy automatyczne; pełna obsługa głosowa z fizycznym głośnikiem nie została potwierdzona. Aby go wypróbować, wybierz **AI → OpenAI API**, wpisz klucz, wybierz dostępny model, podaj adres/token MCP, kliknij **Sprawdź API i MCP** i zapisz. Test sprawdza dostęp i listę narzędzi, a nie działanie fizyczne ani saldo. API jest rozliczane oddzielnie od ChatGPT. Pola MCP w formularzu OpenAI konfigurują lokalnego klienta API; ustawienia MCP Codexa pozostają osobne.

## Dodawanie głośników

1. Dodaj głośnik do integracji Google Cast w HA i przypisz jego urządzenie do pokoju.
2. Sprawdź **Ustawienia → Sieć**: interfejs, adres serwera, podsieć i router. Aplikacja nie zgaduje wyboru przy kilku pasujących trasach.
3. W **Głośnikach** uruchom skanowanie i wybierz Mini. Tożsamość opiera się na UUID/MAC oraz urządzeniu HA, nie tylko nazwie. Sprawdź połączenie i pokój.
4. Uruchom przygotowanie. Jeśli potrzebne jest jednorazowe pobranie własnej konfiguracji bootstrap/OAuth tego urządzenia, wyraźnie uruchom ten etap. Wykonuj pogrubione instrukcje, w tym odłączenie zasilania na 10 sekund, gdy panel o to poprosi. Reset fabryczny usuwa stan głośnika; może być potrzebne ponowne przygotowanie.
5. Powiedz „Hey Google” i zadaj krótkie pytanie przy tym urządzeniu. Potwierdź, czy odpowiedź była słyszalna i bez błędu. Gotowe pliki ani uruchomiony proces nie potwierdzają gotowości głosu.
6. Powtórz dla pozostałych głośników. Każdy ma osobny kontekst i zasoby transportu. **Wszystkie głośniki** zmieniają wartości wspólne; wybór urządzenia pozwala je nadpisać.

Wykrywanie korzysta z lokalnych ogłoszeń mDNS Google Cast i nazwy podanej przez głośnik. Pokój pochodzi z rejestru pomieszczeń Home Assistant, po dopasowaniu UUID Cast. Nazwa wyświetlana jest zapisywana osobno od stałych identyfikatorów pokoju i urządzenia HA; zmiana nazwy głośnika nie przenosi go do innego pokoju. Bez integracji Google Cast w HA skanowanie może wykryć głośnik, ale przygotowanie zatrzyma się z komunikatem o wymaganej integracji.


Poprawne odpowiedzi nie wymagają działającego pomocniczego logowania `play.googleapis.com`. Problemy usług pomocniczych są diagnostyką; odrzucenie natywnego połączenia głosowego S3 wpływa na gotowość. Nie zmieniaj działających certyfikatów S3 tylko po to, żeby usunąć pomocniczy komunikat.

## Mowa

**Mowa i pokoje** rozdziela język rozpoznawania, odpowiedzi i panelu. Pobierz model Whispera przed wybraniem. `tiny/base` potrzebują mniej pamięci; większe modele mogą poprawić rozpoznawanie kosztem opóźnienia. Automatyczne wykrywanie może pomylić język krótkiego polecenia. Podpowiedź Whispera jest słownikiem, nie poleceniem ani automatyczną zamianą transkrypcji.

Wybierz język odpowiedzi i pasujący głos Pipera, pobierz go, odsłuchaj próbkę w przeglądarce i zapisz. Własne nadpisania innych głośników pozostają w mocy. Zmiana języka nie tłumaczy własnych komend kończących, aliasów pokojów ani kontekstu domu — trzeba je dostosować samodzielnie. HA Assist domyślnie otrzymuje wybrany język mowy; zaawansowana polityka lokalna może go nadpisać. Reguły muzyczne mają osobny wybór języka.

Natywne timery są przypisane do głośnika. Podaj liczbę i jednostkę, np. „ustaw timer na dwie minuty”. Przy kilku timerach używaj nazw. Wyłączenie wymaga aktywnej sesji głosowej właściciela; zdalne wyłączanie timera innego głośnika nie jest zaimplementowane. Niepotwierdzone wyłączenie nie jest przedstawiane jako fizycznie wykonane. To wydanie nie włącza zastępczego dzwonka Cast.

Arbitraż ogranicza podwójne odpowiedzi, ale nie gwarantuje wygranej najbliższego mikrofonu: firmware, regulacja wzmocnienia, akustyka i czas zgłoszenia są różne. Sprawdzaj sąsiednie pokoje prawdziwymi wypowiedziami; zgłoszenia powinny zawierać odtwarzalne kroki i oczyszczoną diagnostykę.
